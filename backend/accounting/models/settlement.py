from decimal import Decimal
from django.db import models
from django.contrib.auth.models import User
from .party import Party
from .voucher import Voucher


class BillAllocation(models.Model):
    """A receipt (or payment) set against one bill of the same party — a part payment.
    Money not set against a bill is applied to the oldest open bills when balances are worked
    out (accounting/services/receivables.py), so nothing here has to be kept in step: reversing
    either voucher simply drops it from the sums."""
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='bill_allocations')
    payment = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='allocations_made')
    bill = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='allocations_received')
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"#{self.payment_id} → bill #{self.bill_id}: {self.amount}"

    @property
    def business(self):                       # the activity log files it under the party's app
        return self.party.business
