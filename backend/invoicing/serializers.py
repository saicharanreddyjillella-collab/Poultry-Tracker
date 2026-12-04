from rest_framework import serializers

from .models import Invoice, InvoiceLine


class InvoiceLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)
    cost_centre_name = serializers.CharField(source='cost_centre.name', read_only=True, default=None)

    class Meta:
        model = InvoiceLine
        fields = ['id', 'item', 'description', 'qty', 'unit', 'unit_label', 'rate', 'discount', 'amount', 'account_code',
                  'cost_centre', 'cost_centre_name']


class InvoiceSerializer(serializers.ModelSerializer):
    party_name = serializers.CharField(source='party.name', read_only=True)
    party_phone = serializers.CharField(source='party.phone', read_only=True)
    party_address = serializers.CharField(source='party.address', read_only=True)
    party_gst = serializers.CharField(source='party.gst_number', read_only=True)
    cancelled = serializers.BooleanField(read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)
    due = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ['id', 'kind', 'number', 'business', 'party', 'party_name', 'party_phone', 'party_address',
                  'party_gst', 'date', 'due_date', 'ref_no', 'subtotal', 'discount', 'total', 'note',
                  'voucher', 'source_module', 'cancelled', 'whatsapp_status', 'lines', 'due', 'status', 'created_at']

    def _paid(self, obj):
        paid = self.context.get('paid')
        if paid is None or obj.id not in paid:
            from .services import paid_status
            paid = paid_status([obj])
        return paid[obj.id]

    def get_due(self, obj):
        return self._paid(obj)['due']

    def get_status(self, obj):
        return self._paid(obj)['status']
