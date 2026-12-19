from django.contrib.auth.models import User
from django.db import models

from ..validators import known_business
from .voucher import Voucher


class GstSetOff(models.Model):
    """One month's set-off of input tax against output tax: a single journal (the voucher). The figures kept here are
    what the month's return shows; the books hold the real balances."""
    business = models.CharField(max_length=20, validators=[known_business])
    month = models.DateField(help_text="First day of the month")
    voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='gst_setoff')
    figures = models.JSONField(default=dict)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month', '-id']
