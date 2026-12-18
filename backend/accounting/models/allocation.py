from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from ..validators import known_business
from .voucher import Voucher


class AllocationRule(models.Model):
    """How one expense ledger of a business is shared across its cost centres at month end.
    `base` is the key of a base the business's app has registered (services/allocation.py)."""
    business = models.CharField(max_length=20, validators=[known_business])
    account_code = models.CharField(max_length=32)
    base = models.CharField(max_length=40)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['business', 'account_code']
        constraints = [models.UniqueConstraint(fields=['business', 'account_code'], name='one_allocation_rule_per_ledger')]

    def __str__(self):
        return f"{self.account_code} by {self.base}"


class AllocationRun(models.Model):
    """One ledger shared for one month. The money is the voucher (the ledger debited once per cost centre,
    tagged to it, and credited once untagged); `detail` keeps the figures the shares were worked from."""
    business = models.CharField(max_length=20, validators=[known_business])
    month = models.DateField(help_text="First day of the month shared")
    account_code = models.CharField(max_length=32)
    base = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    detail = models.JSONField(default=list, help_text="[{centre, ref, name, base, amount}] as worked out")
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='allocation_run')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', 'account_code', '-id']

    def __str__(self):
        return f"{self.account_code} {self.month:%b %Y}: ₹{self.amount}"
