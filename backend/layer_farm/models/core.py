"""
Layer Farm domain models — per-flock cost accumulation + egg output.

A layer flock is a long-running cost centre: a long feeding-only phase, then a
long laying phase. Everything sent to a flock (chicks, feed valued at batch
cost, medicine, vaccine, overhead share) accumulates as its cost. Eggs produced
and egg sales accumulate as its output. Each record links to the accounting
Voucher the service posts.

BUSINESS = 'layer'.
"""
from decimal import Decimal
from django.db import models
from django.contrib.auth.models import User
from accounting.models import Party, Voucher
from inventory.models import Item, Unit

BUSINESS = 'layer'


class LayerFarm(models.Model):
    """A physical layer farm/shed. Can run multiple flocks at once."""
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=32, unique=True)
    location = models.CharField(max_length=200, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.code} — {self.name}"


class Shed(models.Model):
    """A shed (house) on a layer farm. The admin adds as many as the farm has.
    Daily figures are kept per shed and rolled up to the flock and the farm."""
    farm = models.ForeignKey(LayerFarm, on_delete=models.PROTECT, related_name='sheds')
    name = models.CharField(max_length=60)
    capacity = models.PositiveIntegerField(default=0, help_text="Birds the shed holds (cages); 0 = not set")
    active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['farm__name', 'sort_order', 'name']
        unique_together = ('farm', 'name')

    def __str__(self):
        return f"{self.name} @ {self.farm.code}"


class EggGrade(models.Model):
    """An egg grade the owner sells by (Large, Medium, …). Used when 'Grade eggs' is on
    (Settings): the daily entry splits good eggs by grade, stock is kept by grade, and each
    grade is sold at its own rate. Broken eggs stay in the entry's own 'broken' count."""
    name = models.CharField(max_length=40, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name


class LayerFlock(models.Model):
    """One batch of layer birds. Costs accumulate here; eggs/sales too."""
    STATUS = [('ACTIVE', 'Active'), ('CLOSED', 'Closed')]
    farm = models.ForeignKey(LayerFarm, on_delete=models.PROTECT, related_name='flocks')
    name = models.CharField(max_length=80, help_text="e.g. Batch-2026-A")
    placement_date = models.DateField()
    bird_count = models.PositiveIntegerField(help_text="Chicks/birds placed")
    age_at_placement_weeks = models.PositiveSmallIntegerField(
        default=0, help_text="0 for day-old chicks reared here; e.g. 17 for point-of-lay birds bought in")
    status = models.CharField(max_length=8, choices=STATUS, default='ACTIVE')
    closed_on = models.DateField(null=True, blank=True, help_text="Day the flock was closed out (all birds gone)")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-placement_date', '-id']

    def __str__(self):
        return f"{self.name} @ {self.farm.code}"

    # ─── derived figures ───
    @property
    def age_days(self):
        from django.utils import timezone
        return self.age_on(timezone.localdate())

    def age_on(self, day):
        """Bird age in days on a date (counts the age they came in at)."""
        return (day - self.placement_date).days + 7 * (self.age_at_placement_weeks or 0)

    @property
    def total_mortality(self):
        return self.daily_entries.aggregate(m=models.Sum('mortality'))['m'] or 0

    @property
    def total_culls(self):
        return self.daily_entries.aggregate(c=models.Sum('culls'))['c'] or 0

    @property
    def birds_sold(self):
        """Spent hens sold to traders. A reversed sale never happened, so its birds are back."""
        return self.bird_sales.exclude(voucher__is_reversed=True).aggregate(n=models.Sum('birds'))['n'] or 0

    @property
    def live_birds(self):
        return self.bird_count - self.total_mortality - self.total_culls - self.birds_sold

    def shed_birds(self):
        """Live birds per shed: placed + moved in − moved out − deaths − culls.
        Returns {shed_id: birds} for every shed this flock was placed in or moved to."""
        out = {}
        for fs in self.placements.all():
            out[fs.shed_id] = out.get(fs.shed_id, 0) + fs.birds
        for t in self.shed_transfers.all():
            out[t.from_shed_id] = out.get(t.from_shed_id, 0) - t.birds
            out[t.to_shed_id] = out.get(t.to_shed_id, 0) + t.birds
        for row in self.daily_entries.values('shed_id').annotate(m=models.Sum('mortality'), c=models.Sum('culls')):
            if row['shed_id'] is not None:
                out[row['shed_id']] = out.get(row['shed_id'], 0) - (row['m'] or 0) - (row['c'] or 0)
        for row in self.bird_sales.exclude(voucher__is_reversed=True).filter(shed__isnull=False).values('shed_id').annotate(n=models.Sum('birds')):
            out[row['shed_id']] = out.get(row['shed_id'], 0) - (row['n'] or 0)
        return out

    @property
    def total_cost(self):
        """Everything charged to this flock — chicks, feed and medicine it used, its share of
        expenses — read from its cost centre in the books (C12)."""
        return sum((x['amount'] for x in self.cost_lines() if x['type'] == 'EXPENSE'), Decimal('0'))

    @property
    def income(self):
        """All sales tagged to this flock (eggs, spent hens…), from its cost centre."""
        return sum((x['amount'] for x in self.cost_lines() if x['type'] == 'INCOME'), Decimal('0'))

    def cost_centre(self):
        from accounting.models import CostCentre
        return CostCentre.objects.filter(source_module='layer.flock', source_ref=str(self.id)).first()

    def cost_lines(self, date_from=None, date_to=None):
        """The flock's money by account, from its cost centre."""
        from accounting.services.ledger import centre_lines
        c = self.cost_centre()
        return centre_lines(c, date_from, date_to) if c else []

    @property
    def total_eggs(self):
        return self.daily_entries.aggregate(e=models.Sum('eggs'))['e'] or 0

    @property
    def eggs_sold(self):
        agg = self.egg_sales.exclude(voucher__is_reversed=True).aggregate(t=models.Sum('trays'))['t'] or 0
        return agg * 30  # trays -> eggs

    @property
    def egg_stock(self):
        """Eggs on hand = laid - sold (in eggs). Broken handled via daily."""
        broken = self.daily_entries.aggregate(b=models.Sum('broken'))['b'] or 0
        return self.total_eggs - broken - self.eggs_sold

    def egg_stock_by_grade(self):
        """{grade_id or None: eggs on hand}. None = eggs entered without grades (before grading
        was switched on, or with it off). Good eggs only; broken never enter stock."""
        from decimal import Decimal as _D
        stock = {}
        for e in self.daily_entries.prefetch_related('grades'):
            graded = list(e.grades.all())
            if graded:
                for g in graded:
                    stock[g.grade_id] = stock.get(g.grade_id, 0) + g.eggs
            else:
                stock[None] = stock.get(None, 0) + e.eggs - e.broken
        for row in self.egg_sales.exclude(voucher__is_reversed=True).values('grade_id').annotate(t=models.Sum('trays')):
            stock[row['grade_id']] = stock.get(row['grade_id'], 0) - int((row['t'] or _D(0)) * 30)
        return stock

    @property
    def egg_revenue(self):
        return self.egg_sales.exclude(voucher__is_reversed=True).aggregate(t=models.Sum('amount'))['t'] or Decimal('0')


class DailyEntryGrade(models.Model):
    """Good eggs of one grade in a daily entry (when 'Grade eggs' is on)."""
    entry = models.ForeignKey('DailyEntry', on_delete=models.CASCADE, related_name='grades')
    grade = models.ForeignKey(EggGrade, on_delete=models.PROTECT, related_name='entry_lines')
    eggs = models.PositiveIntegerField()

    class Meta:
        unique_together = ('entry', 'grade')


class FlockShed(models.Model):
    """Birds of a flock placed in a shed on placement (one row per shed)."""
    flock = models.ForeignKey(LayerFlock, on_delete=models.CASCADE, related_name='placements')
    shed = models.ForeignKey(Shed, on_delete=models.PROTECT, related_name='placements')
    birds = models.PositiveIntegerField()

    class Meta:
        unique_together = ('flock', 'shed')

    def __str__(self):
        return f"{self.flock.name}: {self.birds} in {self.shed.name}"


class ShedTransfer(models.Model):
    """Birds of a flock moved from one shed to another."""
    flock = models.ForeignKey(LayerFlock, on_delete=models.CASCADE, related_name='shed_transfers')
    from_shed = models.ForeignKey(Shed, on_delete=models.PROTECT, related_name='transfers_out')
    to_shed = models.ForeignKey(Shed, on_delete=models.PROTECT, related_name='transfers_in')
    date = models.DateField()
    birds = models.PositiveIntegerField()
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"{self.birds} {self.flock.name}: {self.from_shed.name} → {self.to_shed.name}"


class Purchase(models.Model):
    """Buy an input from a vendor. KIND decides the stock/account.
    RAW/PREMIX/MEDICINE/VACCINE add to their stock item; CHICK is charged
    straight to a flock's cost."""
    KIND = [
        ('RAW', 'Raw Material'), ('PREMIX', 'Premix'),
        ('MEDICINE', 'Medicine'), ('VACCINE', 'Vaccine'), ('CHICK', 'Chicks'),
    ]
    vendor = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='layer_purchases')
    kind = models.CharField(max_length=10, choices=KIND)
    item = models.ForeignKey(Item, on_delete=models.PROTECT, null=True, blank=True, related_name='layer_purchases')
    flock = models.ForeignKey(LayerFlock, on_delete=models.SET_NULL, null=True, blank=True, related_name='purchases',
                              help_text="Set for CHICK purchases (charged to this flock)")
    date = models.DateField()
    qty = models.DecimalField(max_digits=14, decimal_places=3, help_text="kg for materials, birds for chicks")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name='layer_purchases')
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_purchase')
    invoice = models.OneToOneField('invoicing.Invoice', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='layer_purchase')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"{self.get_kind_display()} from {self.vendor.name} ₹{self.amount}"


class FeedBatch(models.Model):
    """A feed-mill production batch: consume raw materials/premix -> produce
    feed. Batch cost = materials consumed + overhead; cost_per_kg = that /
    output. Feed produced carries this cost when sent to a flock."""
    date = models.DateField()
    feed_item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='feed_batches')
    output_kg = models.DecimalField(max_digits=14, decimal_places=3)
    materials_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    overhead_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    cost_per_kg = models.DecimalField(max_digits=12, decimal_places=4, default=Decimal('0'))
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_feedbatch')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"Feed batch {self.date}: {self.output_kg}kg @ ₹{self.cost_per_kg}/kg"


class FeedBatchInput(models.Model):
    """One raw material consumed in a feed batch."""
    batch = models.ForeignKey(FeedBatch, on_delete=models.CASCADE, related_name='inputs')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    qty_kg = models.DecimalField(max_digits=14, decimal_places=3)
    cost = models.DecimalField(max_digits=14, decimal_places=2)

    def __str__(self):
        return f"{self.item.name} {self.qty_kg}kg"


class FeedToFlock(models.Model):
    """Bulk transfer of made feed to a flock, valued at batch cost per kg.
    That rupee value becomes the flock's feed cost."""
    flock = models.ForeignKey(LayerFlock, on_delete=models.PROTECT, related_name='feed_transfers')
    feed_item = models.ForeignKey(Item, on_delete=models.PROTECT)
    date = models.DateField()
    qty_kg = models.DecimalField(max_digits=14, decimal_places=3)
    cost_per_kg = models.DecimalField(max_digits=12, decimal_places=4)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_feedtoflock')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"{self.qty_kg}kg feed -> {self.flock.name}"


class Application(models.Model):
    """Medicine/vaccine/premix administered to a flock (from stock), charged
    to the flock's cost at the item's value."""
    KIND = [('MEDICINE', 'Medicine'), ('VACCINE', 'Vaccine'), ('PREMIX', 'Premix')]
    flock = models.ForeignKey(LayerFlock, on_delete=models.PROTECT, related_name='applications')
    kind = models.CharField(max_length=10, choices=KIND)
    item = models.ForeignKey(Item, on_delete=models.PROTECT, null=True, blank=True)
    date = models.DateField()
    qty = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0'))
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_application')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"{self.get_kind_display()} -> {self.flock.name} ₹{self.amount}"


class DailyEntry(models.Model):
    """Per-flock production diary: eggs laid, feed consumed, mortality, culls,
    broken eggs. Drives laying %, feed/egg, egg stock."""
    flock = models.ForeignKey(LayerFlock, on_delete=models.CASCADE, related_name='daily_entries')
    shed = models.ForeignKey(Shed, on_delete=models.PROTECT, null=True, blank=True, related_name='daily_entries',
                             help_text="The shed these figures are for")
    date = models.DateField()
    eggs = models.PositiveIntegerField(default=0, help_text="Eggs laid (pieces)")
    broken = models.PositiveIntegerField(default=0)
    feed_kg = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'))
    mortality = models.PositiveIntegerField(default=0)
    culls = models.PositiveIntegerField(default=0)
    egg_weight_g = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True,
                                       help_text="Average egg weight from a sample (optional)")
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']
        constraints = [
            models.UniqueConstraint(fields=['flock', 'shed', 'date'], name='layer_entry_one_per_shed_day'),
            models.UniqueConstraint(fields=['flock', 'date'], condition=models.Q(shed__isnull=True),
                                    name='layer_entry_one_per_day_no_shed'),
        ]

    def __str__(self):
        return f"{self.flock.name} {self.date}: {self.eggs} eggs"


class EggSale(models.Model):
    """Egg sale to a trader, in trays (30 eggs), tagged to a flock.
    A bill: settleable oldest-first like Chicken Center."""
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='layer_egg_sales')
    flock = models.ForeignKey(LayerFlock, on_delete=models.PROTECT, related_name='egg_sales')
    grade = models.ForeignKey(EggGrade, on_delete=models.PROTECT, null=True, blank=True, related_name='sales',
                              help_text="Grade sold (when grading is on); empty = ungraded eggs")
    date = models.DateField()
    trays = models.DecimalField(max_digits=12, decimal_places=2, help_text="1 tray = 30 eggs")
    rate_per_tray = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_eggsale')
    invoice = models.OneToOneField('invoicing.Invoice', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='layer_eggsale')
    whatsapp_status = models.CharField(max_length=20, default='pending')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        g = f" {self.grade.name}" if self.grade_id else ''
        return f"Egg sale {self.date} {self.party.name} {self.trays} trays{g}"


class BirdSale(models.Model):
    """Spent hens sold to a trader (a flock's end of life). A sales invoice tagged to the flock's
    cost centre; the birds leave the flock's count until the sale is reversed."""
    BASIS = [('PER_KG', 'Per kg'), ('PER_BIRD', 'Per bird')]
    flock = models.ForeignKey(LayerFlock, on_delete=models.PROTECT, related_name='bird_sales')
    shed = models.ForeignKey(Shed, on_delete=models.PROTECT, null=True, blank=True, related_name='bird_sales',
                             help_text="Shed the birds came from (when the flock is split across sheds)")
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='layer_bird_sales')
    date = models.DateField()
    birds = models.PositiveIntegerField()
    weight_kg = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rate_basis = models.CharField(max_length=8, choices=BASIS)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    invoice = models.OneToOneField('invoicing.Invoice', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='layer_birdsale')
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_birdsale')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"Spent hens {self.date} {self.party.name} {self.birds} birds"


class Collection(models.Model):
    """Money received from a trader (settles egg-sale bills oldest-first)."""
    MODE = [('CASH', 'Cash'), ('UPI', 'UPI'), ('BANK', 'Bank')]
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='layer_collections')
    date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    mode = models.CharField(max_length=6, choices=MODE, default='CASH')
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_collection')
    whatsapp_status = models.CharField(max_length=20, default='pending')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']


class Payment(models.Model):
    """Money paid to a vendor."""
    MODE = [('CASH', 'Cash'), ('UPI', 'UPI'), ('BANK', 'Bank')]
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='layer_payments')
    date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    mode = models.CharField(max_length=6, choices=MODE, default='CASH')
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_payment')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']


class Expense(models.Model):
    """General expense (labour, electricity…). If flock set, charged to that
    flock; else split across active flocks by the service."""
    MODE = [('CASH', 'Cash'), ('UPI', 'UPI'), ('BANK', 'Bank')]
    date = models.DateField()
    account_code = models.CharField(max_length=32)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    mode = models.CharField(max_length=6, choices=MODE, default='CASH')
    split_across_flocks = models.BooleanField(default=True)
    note = models.CharField(max_length=200, blank=True)
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_expense')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']
