from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers
from .models import AccountGroup, Business, CostCentre, Account, Party, ReportLine, ReportLineAssignment, Voucher, Entry
from . import gst
from .services import businesses, groups as chart

# Changing these changes how the books are read, so the screen must ask first ({confirm: true}).
WARNINGS = {
    'stock_method': 'Changing how stock is treated changes the profit and balance sheet shown for every '
                    'period, past ones too. Entries already posted are not re-booked.',
    'gst_registered': 'Marking a business as GST-registered changes how its invoices are titled and how '
                      'its books are read.',
}


class BusinessSerializer(serializers.ModelSerializer):
    confirm = serializers.BooleanField(write_only=True, required=False)
    financial_year = serializers.SerializerMethodField()

    class Meta:
        model = Business
        fields = ['code', 'name', 'legal_name', 'address', 'state', 'state_code', 'phone', 'pan',
                  'gst_registered', 'gst_registered_from', 'gstin', 'invoice_prefix', 'bill_prefix', 'stock_method',
                  'fy_start_month', 'whatsapp_name', 'active', 'financial_year', 'confirm']
        read_only_fields = ['code', 'active']

    def get_financial_year(self, obj):
        """Today's financial-year label, as it appears in the next invoice number."""
        return businesses.fy_of(timezone.localdate(), obj.fy_start_month)

    def _prefix(self, field, v):
        if v != getattr(self.instance, field):
            problem = businesses.prefix_problem(self.instance, field, v)
            if problem:
                raise serializers.ValidationError(problem)
        return v

    def validate_invoice_prefix(self, v):
        return self._prefix('invoice_prefix', v)

    def validate_bill_prefix(self, v):
        return self._prefix('bill_prefix', v)

    def validate_fy_start_month(self, v):
        if v != self.instance.fy_start_month and Voucher.objects.filter(business=self.instance.code).exists():
            raise serializers.ValidationError(
                'The financial year can only be changed before the business has any entries.')
        return v

    def validate(self, data):
        confirmed = data.pop('confirm', False)
        inv = data.get('invoice_prefix', self.instance.invoice_prefix)
        bill = data.get('bill_prefix', self.instance.bill_prefix)
        if inv.lower() == bill.lower():
            raise serializers.ValidationError({'bill_prefix': 'Invoices and bills need different prefixes.'})
        problems = {}
        gstin = data.get('gstin', self.instance.gstin)
        if 'gstin' in data or data.get('gst_registered'):
            try:
                data['gstin'] = gstin = gst.validate_gstin(gstin)
            except DjangoValidationError as e:
                problems['gstin'] = e.messages[0]
        if data.get('gst_registered') and not self.instance.gst_registered:
            state = data.get('state_code', self.instance.state_code)
            if not gstin:
                problems.setdefault('gstin', 'Enter the business GSTIN before switching GST on.')
            if not state:
                problems['state_code'] = 'Choose the business state before switching GST on.'
            data.setdefault('gst_registered_from', timezone.localdate())
        if problems:
            raise serializers.ValidationError(problems)
        warnings = [text for field, text in WARNINGS.items()
                    if field in data and data[field] != getattr(self.instance, field)]
        if warnings and not confirmed:
            raise serializers.ValidationError({'confirm': ' '.join(warnings)})
        return data


def _refuse(e):
    """A rule from services/groups.py as an API answer: a confirm question or a plain refusal."""
    if isinstance(e, chart.NeedsConfirm):
        return serializers.ValidationError({'confirm': e.messages[0]})
    return serializers.ValidationError({'group': e.messages[0]})


class AccountGroupSerializer(serializers.ModelSerializer):
    confirm = serializers.BooleanField(write_only=True, required=False)
    path = serializers.CharField(read_only=True)
    parent_name = serializers.CharField(source='parent.name', read_only=True, default=None)
    ledger_count = serializers.SerializerMethodField()

    class Meta:
        model = AccountGroup
        fields = ['id', 'code', 'name', 'parent', 'parent_name', 'path', 'nature', 'affects_gross_profit',
                  'nets_to_zero', 'business', 'reserved', 'ledger_count', 'confirm']
        read_only_fields = ['code', 'nature', 'affects_gross_profit', 'nets_to_zero', 'reserved']

    def get_ledger_count(self, obj):
        return obj.accounts.count()

    def validate(self, data):
        confirmed = data.pop('confirm', False)
        inst = self.instance
        if inst is not None and inst.reserved:
            raise serializers.ValidationError("This is one of the built-in groups and can't be changed.")
        if inst is not None and 'business' in data and data['business'] != inst.business:
            raise serializers.ValidationError({'business': "A group can't change business."})
        parent = data.get('parent', inst.parent if inst else None)
        name = data.get('name', inst.name if inst else '')
        business = data.get('business', inst.business if inst else '')
        try:
            if inst is None or name != inst.name:
                chart.check_group_name(name, business, ignore=inst)
            if inst is None:
                if parent is None:
                    raise DjangoValidationError("A group needs a group to sit under.")
                if parent.nets_to_zero:
                    raise DjangoValidationError(f"Nothing can be put in '{parent.name}'.")
                if parent.business and business and parent.business != business:
                    raise DjangoValidationError(f"{parent.name} belongs to another business.")
            elif parent != inst.parent:
                chart.check_group_move(inst, parent, confirmed)
        except DjangoValidationError as e:
            raise _refuse(e)
        data['_parent'] = parent
        return data

    def create(self, validated):
        parent = validated.pop('_parent')
        validated.pop('parent', None)
        validated['business'] = validated.get('business') or parent.business
        return AccountGroup.objects.create(parent=parent, nature=parent.nature,
                                           affects_gross_profit=parent.affects_gross_profit, **validated)

    def update(self, inst, validated):
        parent = validated.pop('_parent')
        validated.pop('parent', None)
        if 'name' in validated:
            inst.name = validated['name']
        if parent != inst.parent:
            chart.apply_group_move(inst, parent)
        else:
            inst.save()
        return inst


class AccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()
    confirm = serializers.BooleanField(write_only=True, required=False)
    group_name = serializers.CharField(source='group.name', read_only=True, default=None)
    group_path = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ['id', 'code', 'name', 'type', 'pnl_group', 'is_party_control', 'group', 'group_name',
                  'group_path', 'business', 'active', 'balance', 'confirm']
        read_only_fields = ['type', 'pnl_group']

    def get_group_path(self, obj):
        return obj.group.path() if obj.group_id else None

    def validate(self, data):
        confirmed = data.pop('confirm', False)
        inst = self.instance
        if inst is None:
            if not data.get('group'):
                raise serializers.ValidationError({'group': 'Pick the group this ledger belongs under.'})
            probe = Account(**{k: v for k, v in data.items() if k != 'group'})
            probe.group = data['group']
            probe.type = chart.derive(data['group'])[0]
            if data['group'].nets_to_zero:
                raise serializers.ValidationError({'group': f"New ledgers can't go in '{data['group'].name}'."})
            try:
                chart.check_ledger_move(probe, data['group'], True)
            except DjangoValidationError as e:
                raise _refuse(e)
            return data
        if inst.entries.exists() and any(k in data and data[k] != getattr(inst, k) for k in ('code', 'is_party_control', 'business')):
            raise serializers.ValidationError("A ledger with entries can't change its code, business or party control.")
        if data.get('group') and data['group'] != inst.group:
            try:
                chart.check_ledger_move(inst, data['group'], confirmed)
            except DjangoValidationError as e:
                raise _refuse(e)
        return data

    def get_balance(self, obj):
        # The chart of accounts is shared, but a balance is one business's money: use the business
        # asked for (?business=). With none named only the owner gets the all-business total;
        # anyone else gets null so a manager of one business can't read another's totals.
        request = self.context.get('request')
        if request is None:                      # internal use, no caller to protect
            return obj.balance()
        biz = request.query_params.get('business')
        if biz:
            return obj.balance(business=biz)
        from core.app_access import is_owner
        return obj.balance() if is_owner(request.user) else None


class PartySerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()
    control_account_code = serializers.CharField(source='control_account.code', read_only=True)
    # Opening balance captured at creation (write-only; posts an OPENING voucher).
    opening_balance = serializers.DecimalField(max_digits=14, decimal_places=2,
                                               required=False, write_only=True)
    opening_as_of = serializers.DateField(required=False, write_only=True)

    class Meta:
        model = Party
        fields = ['id', 'name', 'phone', 'email', 'address', 'state',
                  'state_code', 'gst_number', 'pan', 'party_type',
                  'control_account', 'control_account_code',
                  'business', 'active', 'balance', 'credit_limit', 'credit_days',
                  'opening_balance', 'opening_as_of']

    def validate(self, data):
        gstin = ''
        if 'gst_number' in data:                      # old free-text numbers stay editable until someone changes them
            try:
                gstin = gst.validate_gstin(data['gst_number'])
            except DjangoValidationError as e:
                raise serializers.ValidationError({'gst_number': e.messages[0]})
        if gstin:
            data['gst_number'] = gstin
            data['state_code'] = gst.state_code_of(gstin)     # the GSTIN's first two digits are the state
        return data

    def validate_credit_limit(self, v):
        if v is not None and v < 0:
            raise serializers.ValidationError('Credit limit cannot be negative.')
        return v

    def validate_business(self, v):
        # A record never moves to another business: that would drag its whole ledger across.
        if self.instance is not None and v != self.instance.business:
            raise serializers.ValidationError('A party cannot be moved to another business.')
        return v

    def get_balance(self, obj):
        return obj.balance()


class EntrySerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)
    account_name = serializers.CharField(source='account.name', read_only=True)
    party_name = serializers.CharField(source='party.name', read_only=True, default=None)

    class Meta:
        model = Entry
        fields = ['id', 'account', 'account_code', 'account_name',
                  'party', 'party_name', 'debit', 'credit']


class VoucherSerializer(serializers.ModelSerializer):
    entries = EntrySerializer(many=True, read_only=True)
    total_debit = serializers.ReadOnlyField()
    total_credit = serializers.ReadOnlyField()
    is_balanced = serializers.ReadOnlyField()

    class Meta:
        model = Voucher
        fields = ['id', 'date', 'type', 'narration', 'business',
                  'source_module', 'source_ref', 'created_at',
                  'is_reversed', 'reverses',
                  'total_debit', 'total_credit', 'is_balanced', 'entries']


class CostCentreSerializer(serializers.ModelSerializer):
    class Meta:
        model = CostCentre
        fields = ['id', 'name', 'kind', 'business', 'parent', 'source_module', 'source_ref', 'active']
        read_only_fields = ['source_module', 'source_ref']


class ReportLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportLine
        fields = ['id', 'business', 'key', 'name', 'side', 'sort', 'role']
        read_only_fields = ['role']                  # the lines a statement needs are made with the business

    def validate(self, attrs):
        for field in ('business', 'key', 'side'):
            if self.instance and field in attrs and attrs[field] != getattr(self.instance, field):
                raise serializers.ValidationError({field: "This can't be changed. Rename the line, or add another."})
        key = attrs.get('key')
        if key == 'total':
            raise serializers.ValidationError({'key': "'total' is used for the statement's total row."})
        return attrs


class ReportLineAssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportLineAssignment
        fields = ['id', 'business', 'line', 'account', 'group']
        read_only_fields = ['business']              # the line's business
        validators = []                              # checked below, in plain words

    def validate(self, attrs):
        def now(field):
            return attrs[field] if field in attrs else getattr(self.instance, field, None)
        line, account, group = now('line'), now('account'), now('group')
        if (account is None) == (group is None):
            raise serializers.ValidationError('Pick a ledger or a group.')
        target = account or group
        if target.business not in ('', 'common', line.business):
            raise serializers.ValidationError(f'{target.name} belongs to another business.')
        side = 'INCOME' if (account.type if account else group.nature) == 'INCOME' else 'COST'
        if (account.type if account else group.nature) not in ('INCOME', 'EXPENSE') or side != line.side:
            raise serializers.ValidationError(f'{target.name} does not go on a {line.get_side_display().lower()} line.')
        taken = ReportLineAssignment.objects.filter(business=line.business,
                                                    **({'account': account} if account else {'group': group}))
        if self.instance:
            taken = taken.exclude(pk=self.instance.pk)
        first = taken.select_related('line').first()
        if first:
            raise serializers.ValidationError(f'{target.name} is already on {first.line.name}. Move it from there.')
        attrs['business'] = line.business
        return attrs
