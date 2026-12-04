from decimal import Decimal
from rest_framework import serializers
from django.db import transaction
from django.db.models import Q
from .models import (
    LayerFarm, Shed, FlockShed, ShedTransfer, LayerFlock, EggGrade, DailyEntryGrade, Purchase, FeedBatch, FeedBatchInput,
    FeedToFlock, Application, DailyEntry, EggSale, BirdSale, Collection, Payment, Expense,
)


class LayerFarmSerializer(serializers.ModelSerializer):
    class Meta:
        model = LayerFarm
        fields = ['id', 'name', 'code', 'location', 'active']


def grading_on(day=None):
    """Admin setting: split good eggs by grade — from the day it was switched on. Entries for
    days before that stay plain egg counts."""
    from core import app_settings
    if not app_settings.get('layer_egg_grading'):
        return False
    since = app_settings.changed_on('layer_egg_grading')
    return day is None or since is None or day >= since


class EggGradeSerializer(serializers.ModelSerializer):
    class Meta:
        model = EggGrade
        fields = ['id', 'name', 'sort_order', 'active']


def by_shed():
    """Admin setting: split flocks across sheds (off = one flock, one daily entry)."""
    from core import app_settings
    return bool(app_settings.get('layer_track_by_shed'))


class ShedSerializer(serializers.ModelSerializer):
    farm_name = serializers.CharField(source='farm.name', read_only=True)

    class Meta:
        model = Shed
        fields = ['id', 'farm', 'farm_name', 'name', 'capacity', 'active', 'sort_order']


class PlacementSerializer(serializers.Serializer):
    shed = serializers.PrimaryKeyRelatedField(queryset=Shed.objects.all())
    birds = serializers.IntegerField(min_value=1)


class LayerFlockSerializer(serializers.ModelSerializer):
    farm_name = serializers.CharField(source='farm.name', read_only=True)
    farm_code = serializers.CharField(source='farm.code', read_only=True)
    age_days = serializers.ReadOnlyField()
    live_birds = serializers.ReadOnlyField()
    total_mortality = serializers.ReadOnlyField()
    total_culls = serializers.ReadOnlyField()
    total_cost = serializers.ReadOnlyField()
    total_eggs = serializers.ReadOnlyField()
    eggs_sold = serializers.ReadOnlyField()
    egg_stock = serializers.ReadOnlyField()
    egg_revenue = serializers.ReadOnlyField()
    birds_sold = serializers.ReadOnlyField()
    placements = PlacementSerializer(many=True, write_only=True, required=False)
    sheds = serializers.SerializerMethodField()

    class Meta:
        model = LayerFlock
        fields = ['id', 'farm', 'farm_name', 'farm_code', 'name',
                  'placement_date', 'bird_count', 'age_at_placement_weeks', 'status', 'closed_on', 'age_days',
                  'live_birds', 'birds_sold', 'total_mortality', 'total_culls', 'total_cost',
                  'total_eggs', 'eggs_sold', 'egg_stock', 'egg_revenue', 'placements', 'sheds']
        read_only_fields = ['closed_on', 'status']      # closing / reopening go through /close/ and /reopen/

    def validate_age_at_placement_weeks(self, v):
        if v > 80:
            raise serializers.ValidationError('Age when placed should be 80 weeks or less.')
        return v

    def get_sheds(self, obj):
        """Sheds this flock is in, with birds placed and live now. Empty when the flock isn't split."""
        live = obj.shed_birds()
        if not live:
            return []
        placed = {p.shed_id: p.birds for p in obj.placements.all()}
        sheds = {sh.id: sh for sh in Shed.objects.filter(id__in=live)}
        return [{'shed': sid, 'name': sheds[sid].name, 'placed': placed.get(sid, 0), 'live_birds': n}
                for sid, n in sorted(live.items(), key=lambda kv: (sheds[kv[0]].sort_order, sheds[kv[0]].name))]

    def validate(self, attrs):
        placements = attrs.get('placements') or []
        f = self.instance
        if f and 'bird_count' in attrs and attrs['bird_count'] != f.bird_count and (
                f.daily_entries.exists() or f.bird_sales.exists() or f.placements.exists()):
            raise serializers.ValidationError({'bird_count': "Birds placed can't change after entries, sales or sheds are "
                                                             "recorded; correct with deaths or culls."})
        if placements:
            if self.instance:
                raise serializers.ValidationError({'placements': 'Sheds are set when the flock is placed; move birds with a transfer.'})
            farm = attrs.get('farm')
            if any(p['shed'].farm_id != farm.id for p in placements):
                raise serializers.ValidationError({'placements': 'Every shed must be on the flock\'s farm.'})
            if len({p['shed'].id for p in placements}) != len(placements):
                raise serializers.ValidationError({'placements': 'Each shed only once.'})
            total = sum(p['birds'] for p in placements)
            if total != attrs.get('bird_count'):
                raise serializers.ValidationError({'placements': f'Birds in sheds add up to {total}, not the {attrs.get("bird_count")} placed.'})
        return attrs

    @transaction.atomic
    def create(self, validated):
        placements = validated.pop('placements', [])
        flock = super().create(validated)
        for p in placements:
            FlockShed.objects.create(flock=flock, shed=p['shed'], birds=p['birds'])
        return flock


class ShedTransferSerializer(serializers.ModelSerializer):
    from_name = serializers.CharField(source='from_shed.name', read_only=True)
    to_name = serializers.CharField(source='to_shed.name', read_only=True)

    class Meta:
        model = ShedTransfer
        fields = ['id', 'flock', 'from_shed', 'from_name', 'to_shed', 'to_name', 'date', 'birds', 'note', 'created_at']

    def validate(self, attrs):
        from django.utils import timezone
        flock, a, b = attrs['flock'], attrs['from_shed'], attrs['to_shed']
        if a.id == b.id:
            raise serializers.ValidationError({'to_shed': 'Pick a different shed.'})
        if b.farm_id != flock.farm_id:
            raise serializers.ValidationError({'to_shed': 'That shed is on another farm.'})
        if attrs['date'] > timezone.localdate() or attrs['date'] < flock.placement_date:
            raise serializers.ValidationError({'date': 'Date must be between placement and today.'})
        if attrs['birds'] < 1:
            raise serializers.ValidationError({'birds': 'Move at least one bird.'})
        have = flock.shed_birds().get(a.id, 0)
        if attrs['birds'] > have:
            raise serializers.ValidationError({'birds': f'{a.name} has {have} birds of this flock.'})
        return attrs


class PurchaseSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source='invoice.number', read_only=True, default=None)
    vendor_name = serializers.CharField(source='vendor.name', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True, default=None)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = Purchase
        fields = ['id', 'vendor', 'vendor_name', 'kind', 'item', 'item_name',
                  'flock', 'date', 'qty', 'unit', 'rate', 'amount', 'note',
                  'is_reversed', 'created_at', 'invoice', 'invoice_number']
        read_only_fields = ['amount']


class FeedBatchInputSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)

    class Meta:
        model = FeedBatchInput
        fields = ['id', 'item', 'item_name', 'qty_kg', 'cost']


class FeedBatchSerializer(serializers.ModelSerializer):
    feed_name = serializers.CharField(source='feed_item.name', read_only=True)
    inputs = FeedBatchInputSerializer(many=True, read_only=True)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = FeedBatch
        fields = ['id', 'date', 'feed_item', 'feed_name', 'output_kg',
                  'materials_cost', 'overhead_cost', 'total_cost', 'cost_per_kg',
                  'note', 'inputs', 'is_reversed', 'created_at']
        read_only_fields = ['materials_cost', 'total_cost', 'cost_per_kg']


class FeedToFlockSerializer(serializers.ModelSerializer):
    flock_name = serializers.CharField(source='flock.name', read_only=True)
    feed_name = serializers.CharField(source='feed_item.name', read_only=True)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = FeedToFlock
        fields = ['id', 'flock', 'flock_name', 'feed_item', 'feed_name', 'date',
                  'qty_kg', 'cost_per_kg', 'amount', 'note', 'is_reversed', 'created_at']
        read_only_fields = ['amount']


class ApplicationSerializer(serializers.ModelSerializer):
    flock_name = serializers.CharField(source='flock.name', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True, default=None)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = Application
        fields = ['id', 'flock', 'flock_name', 'kind', 'item', 'item_name',
                  'date', 'qty', 'amount', 'note', 'is_reversed', 'created_at']


class DailyEntrySerializer(serializers.ModelSerializer):
    entered_by = serializers.SerializerMethodField()
    shed_name = serializers.CharField(source='shed.name', read_only=True, default=None)
    # {grade_id: good eggs} when 'Grade eggs' is on; read back as the same dict.
    grades = serializers.DictField(child=serializers.IntegerField(min_value=0), required=False, write_only=True)

    class Meta:
        model = DailyEntry
        fields = ['id', 'flock', 'shed', 'shed_name', 'date', 'eggs', 'broken', 'feed_kg',
                  'mortality', 'culls', 'egg_weight_g', 'note', 'created_at', 'entered_by', 'grades']
        validators = []          # one-per-day rules are checked in validate(), with plain words

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data['grades'] = {str(g.grade_id): g.eggs for g in obj.grades.all()}
        return data

    def validate_egg_weight_g(self, v):
        if v is not None and not (20 <= v <= 100):
            raise serializers.ValidationError('Egg weight should be between 20 and 100 g.')
        return v

    def _check_grades(self, attrs):
        """Grades given: they must be active, and eggs = graded good eggs + broken (eggs is filled in
        when left out). Grading on and no grades on a new entry with eggs: ask for the split."""
        grades = attrs.get('grades')
        inst = self.instance
        if grades is None:
            day = attrs.get('date', getattr(inst, 'date', None))
            if grading_on(day) and not inst and (attrs.get('eggs') or 0) > 0:
                raise serializers.ValidationError({'grades': 'Grading is on: split the good eggs by grade.'})
            # A graded day keeps its grade lines: changing eggs or broken alone would leave them stale
            # (stock by grade would disagree with egg stock).
            if inst and inst.grades.exists() and (
                    ('eggs' in attrs and attrs['eggs'] != inst.eggs) or ('broken' in attrs and attrs['broken'] != inst.broken)):
                raise serializers.ValidationError({'grades': 'This day is graded — change the eggs by grade.'})
            return
        # New grades must be active; grades already on this entry stay valid even if retired since.
        keep = list(inst.grades.values_list('grade_id', flat=True)) if inst else []
        known = {str(g.id): g for g in EggGrade.objects.filter(Q(active=True) | Q(id__in=keep))}
        bad = [k for k in grades if str(k) not in known]
        if bad:
            raise serializers.ValidationError({'grades': f'Unknown or retired grade: {", ".join(map(str, bad))}.'})
        good = sum(grades.values())
        broken = attrs.get('broken', getattr(self.instance, 'broken', 0)) or 0
        if 'eggs' in attrs and attrs['eggs'] != good + broken:
            raise serializers.ValidationError({'eggs': f'Eggs ({attrs["eggs"]}) should be the graded eggs ({good}) + broken ({broken}) = {good + broken}.'})
        attrs['eggs'] = good + broken
        attrs['_grade_objs'] = {known[str(k)]: n for k, n in grades.items() if n}

    def _save_grades(self, entry, objs):
        if objs is None:
            return
        entry.grades.all().delete()
        DailyEntryGrade.objects.bulk_create([DailyEntryGrade(entry=entry, grade=g, eggs=n) for g, n in objs.items()])

    def create(self, validated):
        validated.pop('grades', None)
        objs = validated.pop('_grade_objs', None)
        entry = super().create(validated)
        self._save_grades(entry, objs)
        return entry

    def update(self, instance, validated):
        validated.pop('grades', None)
        objs = validated.pop('_grade_objs', None)
        entry = super().update(instance, validated)
        self._save_grades(entry, objs)
        return entry

    def get_entered_by(self, obj):
        u = obj.created_by
        return (u.get_full_name() or u.username) if u else None

    def validate(self, attrs):
        flock = attrs.get('flock') or getattr(self.instance, 'flock', None)
        d = attrs.get('date') or getattr(self.instance, 'date', None)
        from django.utils import timezone
        if d and d > timezone.localdate():
            raise serializers.ValidationError({'date': 'Date cannot be in the future.'})
        if flock and d and d < flock.placement_date:
            raise serializers.ValidationError({'date': f'Date is before the flock was placed ({flock.placement_date}).'})
        if flock and flock.status != 'ACTIVE':
            raise serializers.ValidationError({'flock': 'This flock is closed.' if not self.instance
                                               else 'This flock is closed — reopen it to change its entries.'})
        self._check_grades(attrs)
        shed = attrs.get('shed', getattr(self.instance, 'shed', None))
        if flock and d:
            sheds = flock.shed_birds() if by_shed() else {}
            if shed and shed.id not in sheds:
                raise serializers.ValidationError({'shed': 'This flock has no birds in that shed.'})
            if not shed and sheds:
                if len(sheds) == 1:
                    attrs['shed'] = shed = Shed.objects.get(id=next(iter(sheds)))
                else:
                    raise serializers.ValidationError({'shed': 'Pick the shed — this flock is in more than one.'})
            same_day = DailyEntry.objects.filter(flock=flock, date=d)
            if self.instance:
                same_day = same_day.exclude(id=self.instance.id)
            if same_day.filter(shed=shed).exists():
                where = f' for {shed.name}' if shed else ''
                raise serializers.ValidationError({'date': f'There is already an entry{where} on {d}.'})
            if (shed and same_day.filter(shed__isnull=True).exists()) or (not shed and same_day.filter(shed__isnull=False).exists()):
                raise serializers.ValidationError({'date': f'{d} already has an entry made the other way (per flock / per shed).'})
            self._live = sheds.get(shed.id) if shed else flock.live_birds
            inst = self.instance
            if inst and inst.flock_id == flock.id and inst.shed_id == (shed.id if shed else None):
                self._live += (inst.mortality or 0) + (inst.culls or 0)   # this entry's own losses are not yet "gone"
        eggs = attrs.get('eggs', getattr(self.instance, 'eggs', 0)) or 0
        broken = attrs.get('broken', getattr(self.instance, 'broken', 0)) or 0
        if broken > eggs:
            raise serializers.ValidationError({'broken': f'Broken ({broken}) cannot be more than eggs laid ({eggs}).'})
        live = getattr(self, '_live', None)
        lost_now = (attrs.get('mortality', getattr(self.instance, 'mortality', 0)) or 0) + \
                   (attrs.get('culls', getattr(self.instance, 'culls', 0)) or 0)
        if live is not None:
            where = f' in {shed.name}' if shed else ''
            inst = self.instance
            # On a correction only what is being changed is checked — an old day's figures that later
            # sales or deaths have made look big are not blocked when someone fixes the note.
            check_eggs = not inst or eggs != inst.eggs
            check_lost = not inst or lost_now != (inst.mortality or 0) + (inst.culls or 0)
            if check_eggs and eggs > live:
                raise serializers.ValidationError({'eggs': f'{eggs} eggs is more than the {live} live birds{where} — a hen lays at most one a day.'})
            if check_lost and lost_now > live:
                raise serializers.ValidationError({'mortality': f'Mortality + culls ({lost_now}) cannot exceed live birds ({live}){where}.'})
        return attrs


class BirdSaleSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source='invoice.number', read_only=True, default=None)
    party_name = serializers.CharField(source='party.name', read_only=True)
    flock_name = serializers.CharField(source='flock.name', read_only=True)
    shed_name = serializers.CharField(source='shed.name', read_only=True, default=None)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = BirdSale
        fields = ['id', 'flock', 'flock_name', 'shed', 'shed_name', 'party', 'party_name', 'date', 'birds',
                  'weight_kg', 'rate_basis', 'rate', 'amount', 'note', 'invoice', 'invoice_number',
                  'voucher', 'is_reversed', 'created_by', 'created_at']
        read_only_fields = fields


class EggSaleSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source='invoice.number', read_only=True, default=None)
    party_name = serializers.CharField(source='party.name', read_only=True)
    grade_name = serializers.CharField(source='grade.name', read_only=True, default=None)
    flock_name = serializers.CharField(source='flock.name', read_only=True)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)
    # Paid or not comes from the books (core receivables, C10) — Layer keeps no copy.
    amount_due = serializers.SerializerMethodField()
    amount_received = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = EggSale
        fields = ['id', 'party', 'party_name', 'flock', 'flock_name', 'grade', 'grade_name', 'date',
                  'trays', 'rate_per_tray', 'amount', 'amount_received',
                  'amount_due', 'status', 'note', 'whatsapp_status',
                  'is_reversed', 'created_at', 'invoice', 'invoice_number']
        read_only_fields = ['amount', 'whatsapp_status']

    def _due(self, obj):
        dues = self.context.setdefault('_dues', {})
        if obj.party_id not in dues:
            from accounting.services import open_items
            dues[obj.party_id] = {b['voucher_id']: b['due'] for b in open_items(obj.party, 'receivable')['bills']}
        if obj.voucher is None or obj.voucher.is_reversed:
            return Decimal('0')
        return dues[obj.party_id].get(obj.voucher_id, Decimal('0'))

    def get_amount_due(self, obj):
        return self._due(obj)

    def get_amount_received(self, obj):
        return obj.amount - self._due(obj)

    def get_status(self, obj):
        due = self._due(obj)
        return 'PAID' if due <= 0 else ('PARTLY' if due < obj.amount else 'PENDING')


class CollectionSerializer(serializers.ModelSerializer):
    party_name = serializers.CharField(source='party.name', read_only=True)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = Collection
        fields = ['id', 'party', 'party_name', 'date', 'amount',
                  'mode', 'note', 'whatsapp_status', 'is_reversed', 'created_at']
        read_only_fields = ['whatsapp_status']


class PaymentSerializer(serializers.ModelSerializer):
    party_name = serializers.CharField(source='party.name', read_only=True)
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = Payment
        fields = ['id', 'party', 'party_name', 'date', 'amount', 'mode', 'note', 'is_reversed', 'created_at']


class ExpenseSerializer(serializers.ModelSerializer):
    is_reversed = serializers.BooleanField(source='voucher.is_reversed', read_only=True, default=False)

    class Meta:
        model = Expense
        fields = ['id', 'date', 'account_code', 'amount', 'mode',
                  'split_across_flocks', 'note', 'is_reversed', 'created_at']
