from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

prefix_chars = RegexValidator(r'^[A-Za-z0-9-]+$', 'Use letters, numbers and dashes only.')


class Business(models.Model):
    """One business and its settings (B1). Every other table names a business by this `code`;
    it stays a plain text column there, checked against this table (accounting/validators.py)."""
    STOCK_METHOD = [('PERPETUAL', 'Stock is booked as it moves'),
                    ('PERIODIC', 'Purchases are expensed; stock on hand is counted back as closing stock')]

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    legal_name = models.CharField(max_length=160, blank=True)
    address = models.TextField(blank=True)
    state = models.CharField(max_length=60, blank=True)
    state_code = models.CharField(max_length=2, blank=True, help_text='GST state code, e.g. 36')
    phone = models.CharField(max_length=20, blank=True)
    pan = models.CharField(max_length=10, blank=True)
    gst_registered = models.BooleanField(default=False)
    gstin = models.CharField(max_length=15, blank=True)
    gst_registered_from = models.DateField(null=True, blank=True,
                                           help_text="Documents dated from this day are taxed as a registered business's")
    invoice_prefix = models.CharField(max_length=16, validators=[prefix_chars])
    bill_prefix = models.CharField(max_length=18, validators=[prefix_chars])
    stock_method = models.CharField(max_length=9, choices=STOCK_METHOD, default='PERPETUAL')
    fy_start_month = models.PositiveSmallIntegerField(default=4,
                                                      validators=[MinValueValidator(1), MaxValueValidator(12)])
    whatsapp_name = models.CharField(max_length=120, blank=True)
    active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['code']
        verbose_name_plural = 'businesses'

    def __str__(self):
        return self.name

    @property
    def business(self):
        """So the shared audit trail files a change under this business's own app."""
        return self.code
