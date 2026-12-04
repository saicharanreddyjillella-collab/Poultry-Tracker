from django.utils import timezone
from rest_framework import serializers
from .models import Business, CostCentre, Account, Party, Voucher, Entry
from .services import businesses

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
                  'gst_registered', 'gstin', 'invoice_prefix', 'bill_prefix', 'stock_method',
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
        warnings = [text for field, text in WARNINGS.items()
                    if field in data and data[field] != getattr(self.instance, field)]
        if warnings and not confirmed:
            raise serializers.ValidationError({'confirm': ' '.join(warnings)})
        return data


class AccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ['id', 'code', 'name', 'type', 'is_party_control',
                  'business', 'active', 'balance']

    def get_balance(self, obj):
        # The chart of accounts is shared, but a balance is one business's money: use the business
        # asked for (?business=). With none named only the owner gets the all-business total;
        # anyone else gets null so a Layer manager can't read Feeds or Chicken totals.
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
                  'gst_number', 'pan', 'party_type',
                  'control_account', 'control_account_code',
                  'business', 'active', 'balance', 'credit_limit', 'credit_days',
                  'opening_balance', 'opening_as_of']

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
