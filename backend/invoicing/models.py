"""Sales invoices and supplier bills (C8) — shared by every app.

Sits above accounting and inventory: an invoice posts its voucher through the accounting core and
its stock through the inventory core, so apps call one service (invoicing.services.create_invoice)
instead of building vouchers by hand. Cancelling reverses both; an invoice is cancelled when its
voucher is reversed."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models

from accounting.models import Account, CostCentre, Party, Voucher
from accounting.validators import known_business
from inventory.models import Item, Unit


class InvoiceCounter(models.Model):
    """Last number used per business, kind and financial year (April–March)."""
    business = models.CharField(max_length=20, validators=[known_business])
    kind = models.CharField(max_length=4)
    fy = models.CharField(max_length=5)                     # "26-27"
    last = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [('business', 'kind', 'fy')]


class Invoice(models.Model):
    SUPPLY = [('TAX_INVOICE', 'Tax invoice'), ('BILL_OF_SUPPLY', 'Bill of Supply')]
    KIND = [('SALE', 'Sales invoice'), ('BILL', 'Supplier bill'), ('CRN', 'Credit note'), ('DBN', 'Debit note')]

    kind = models.CharField(max_length=4, choices=KIND)
    number = models.CharField(max_length=30, unique=True, help_text="e.g. SRL/26-27/0001")
    business = models.CharField(max_length=20, validators=[known_business])
    party = models.ForeignKey(Party, on_delete=models.PROTECT, related_name='invoices')
    date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    ref_no = models.CharField(max_length=40, blank=True, help_text="The supplier's own bill number")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    note = models.CharField(max_length=300, blank=True)
    # GST (C9): worked out when the document is made and kept, so later changes to settings never rewrite it.
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    round_off = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('0'))
    supply = models.CharField(max_length=14, blank=True, choices=SUPPLY)
    place_of_supply = models.CharField(max_length=2, blank=True)
    intra_state = models.BooleanField(default=True)
    registered = models.BooleanField(default=False, help_text="Taxed as a registered business's document")
    reverse_charge = models.BooleanField(default=False, help_text="Reserved: not supported yet")
    e_docs = models.JSONField(default=dict, blank=True, help_text="Reserved: e-invoice IRN/QR, e-way bill number")
    voucher = models.OneToOneField(Voucher, on_delete=models.PROTECT, related_name='invoice')
    against = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='notes',
                                help_text="A credit or debit note: the invoice or bill it reduces")
    source_module = models.CharField(max_length=40, blank=True)
    source_ref = models.CharField(max_length=40, blank=True)
    whatsapp_status = models.CharField(max_length=20, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f"{self.number} {self.party.name} ₹{self.total}"

    @property
    def cancelled(self):
        return self.voucher.is_reversed


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, null=True, blank=True, related_name='invoice_lines')
    description = models.CharField(max_length=200)
    qty = models.DecimalField(max_digits=14, decimal_places=3)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    unit_label = models.CharField(max_length=20, blank=True, help_text="trays, birds, kg … when there's no unit")
    rate = models.DecimalField(max_digits=14, decimal_places=4)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='+')
    cost_centre = models.ForeignKey(CostCentre, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    hsn = models.CharField(max_length=8, blank=True)
    gst_rate = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('0'))
    exempt = models.BooleanField(default=False)
    cgst = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    sgst = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    igst = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    claimed = models.BooleanField(default=False, help_text="Purchases: the input tax was claimed (else it is part of the cost)")
    against_line = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='returns',
                                     help_text="On a note: the line of the invoice it takes back")

    class Meta:
        ordering = ['id']

    @property
    def business(self):
        return self.invoice.business
