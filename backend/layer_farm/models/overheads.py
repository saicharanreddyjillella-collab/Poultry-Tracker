from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from accounting.models import Voucher


class OverheadRule(models.Model):
    """How one expense head (electricity, rent, …) is shared across the flocks at month end (G3)."""
    METHODS = [('BIRD_DAYS', 'Bird-days (birds kept each day)'), ('EGGS', 'Eggs laid'), ('FEED_KG', 'Feed eaten (kg)')]
    account_code = models.CharField(max_length=32, unique=True)
    method = models.CharField(max_length=10, choices=METHODS)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['account_code']

    def __str__(self):
        return f"{self.account_code} by {self.get_method_display()}"


class OverheadRun(models.Model):
    """One head shared for one month. The money is the voucher (the head debited once per flock, tagged to
    the flock, and credited once untagged); `detail` keeps the figures the shares were worked from."""
    month = models.DateField(help_text="First day of the month shared")
    account_code = models.CharField(max_length=32)
    method = models.CharField(max_length=10, choices=OverheadRule.METHODS)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    detail = models.JSONField(default=list, help_text="[{flock, name, base, amount}] as worked out")
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='layer_overhead')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', 'account_code', '-id']

    def __str__(self):
        return f"{self.account_code} {self.month:%b %Y}: ₹{self.amount}"
