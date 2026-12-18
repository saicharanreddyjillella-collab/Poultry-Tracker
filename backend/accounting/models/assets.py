from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from ..validators import known_business
from .account import Account
from .costcentre import CostCentre
from .voucher import Voucher


class FixedAsset(models.Model):
    """Something bought once and used for years (a building, a machine, a vehicle). Its cost sits on an asset
    ledger; each month a share of it is written off as depreciation (services/assets.py)."""
    WDV, SL = 'WDV', 'SL'
    METHODS = [(WDV, 'Reducing balance (WDV)'), (SL, 'Straight line')]

    business = models.CharField(max_length=20, validators=[known_business])
    name = models.CharField(max_length=120)
    asset_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='fixed_assets')
    cost = models.DecimalField(max_digits=14, decimal_places=2)
    in_use_from = models.DateField(help_text="The day it went into use")
    charge_from = models.DateField(help_text="Depreciation is charged from this day (the start of the books, for an old asset)")
    method = models.CharField(max_length=3, choices=METHODS, default=WDV)
    rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="% a year")
    residual = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'),
                                   help_text="Value left at the end of its life; depreciation stops there")
    opening_depreciation = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'),
                                               help_text="Already written off before the books began")
    cost_centre = models.ForeignKey(CostCentre, on_delete=models.PROTECT, null=True, blank=True, related_name='+',
                                    help_text="Empty: the business as a whole carries it")
    notes = models.CharField(max_length=300, blank=True)
    purchase_voucher = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    sold_on = models.DateField(null=True, blank=True)
    sale_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    sale_voucher = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['business', 'name', 'id']

    def __str__(self):
        return self.name


class DepreciationRun(models.Model):
    """One month's depreciation for a business: a single journal (the voucher)."""
    business = models.CharField(max_length=20, validators=[known_business])
    month = models.DateField(help_text="First day of the month")
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='depreciation_run')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', '-id']


class DepreciationLine(models.Model):
    """What one asset lost in one month. It counts while its voucher stands (a month run, or the sale of the
    asset, which carries the part-month); reversing the voucher drops it."""
    asset = models.ForeignKey(FixedAsset, on_delete=models.CASCADE, related_name='lines')
    month = models.DateField(help_text="First day of the month")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    voucher = models.ForeignKey(Voucher, on_delete=models.PROTECT, related_name='+')
    run = models.ForeignKey(DepreciationRun, on_delete=models.CASCADE, null=True, blank=True, related_name='lines')

    class Meta:
        ordering = ['month', 'id']
