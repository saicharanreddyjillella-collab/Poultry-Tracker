from rest_framework import serializers

from accounting.services import businesses

from .models import Invoice, InvoiceLine


class InvoiceLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)
    cost_centre_name = serializers.CharField(source='cost_centre.name', read_only=True, default=None)

    class Meta:
        model = InvoiceLine
        fields = ['id', 'item', 'description', 'qty', 'unit', 'unit_label', 'rate', 'discount', 'amount', 'account_code',
                  'cost_centre', 'cost_centre_name', 'against_line', 'hsn', 'gst_rate', 'exempt', 'cgst', 'sgst', 'igst', 'claimed']


class InvoiceSerializer(serializers.ModelSerializer):
    party_name = serializers.CharField(source='party.name', read_only=True)
    party_phone = serializers.CharField(source='party.phone', read_only=True)
    party_address = serializers.CharField(source='party.address', read_only=True)
    party_gst = serializers.CharField(source='party.gst_number', read_only=True)
    cancelled = serializers.BooleanField(read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)
    business_info = serializers.SerializerMethodField()
    due = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    against_number = serializers.CharField(source='against.number', read_only=True, default=None)
    credited = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ['id', 'kind', 'number', 'business', 'party', 'party_name', 'party_phone', 'party_address',
                  'party_gst', 'business_info', 'date', 'due_date', 'ref_no', 'subtotal', 'discount', 'total', 'note',
                  'voucher', 'source_module', 'cancelled', 'whatsapp_status', 'lines', 'due', 'status', 'created_at',
                  'against', 'against_number', 'credited', 'tax_total', 'round_off', 'supply', 'place_of_supply',
                  'intra_state', 'registered', 'reverse_charge']

    def get_business_info(self, obj):
        """The letterhead: who the invoice is from (or the bill is to), as set in the business's settings."""
        seen = self.context.setdefault('businesses', {})
        if obj.business not in seen:
            b = businesses.get(obj.business)
            seen[obj.business] = {k: getattr(b, k) for k in
                                  ('name', 'legal_name', 'address', 'state', 'state_code', 'phone', 'pan',
                                   'gstin', 'gst_registered')}
        return seen[obj.business]

    def _paid(self, obj):
        paid = self.context.get('paid')
        if paid is None or obj.id not in paid:
            from .services import paid_status
            paid = paid_status([obj])
        return paid[obj.id]

    def get_credited(self, obj):
        """What credit or debit notes have taken off this invoice or bill (live notes only)."""
        return sum((n.total for n in obj.notes.select_related('voucher') if not n.cancelled), 0)

    def get_due(self, obj):
        return self._paid(obj)['due']

    def get_status(self, obj):
        return self._paid(obj)['status']
