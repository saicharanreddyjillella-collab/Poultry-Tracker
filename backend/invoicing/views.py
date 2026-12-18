from django.core.exceptions import ValidationError
from rest_framework import viewsets
from datetime import date

from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounting.models import CostCentre, Party
from accounting.params import business_param
from core.app_access import is_owner
from inventory.models import Item, Unit

from .gst_reports import purchases_gst
from .models import Invoice
from .serializers import InvoiceSerializer
from .services import cancel_invoice, create_invoice, create_note, invoice_text, paid_status


def _err(e):
    return Response({'error': e.messages[0] if hasattr(e, 'messages') else str(e)}, status=400)


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    """Sales invoices and supplier bills. ?business= &kind=SALE|BILL &party= &status=unpaid|part|paid."""
    queryset = Invoice.objects.select_related('party', 'voucher').prefetch_related('lines').all()
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        business_param(self.request)                      # an unknown code answers 400
        for key, field in (('business', 'business'), ('kind', 'kind'), ('party', 'party_id')):
            if p.get(key):
                qs = qs.filter(**{field: p[key]})
        return qs

    def list(self, request, *args, **kwargs):
        rows = list(self.get_queryset()[:500])
        paid = paid_status(rows)
        want = request.query_params.get('status')
        if want:
            rows = [r for r in rows if paid[r.id]['status'] == want]
        return Response(InvoiceSerializer(rows, many=True, context={'paid': paid}).data)

    def create(self, request):
        """{kind, business, party, date, ref_no?, note?, lines: [{description, item?, qty, unit?, unit_label?,
        rate, discount?, account}], allow_over_limit?}"""
        d = request.data
        try:
            party = Party.objects.get(id=d.get('party'))
            if party.business != d.get('business'):
                raise ValidationError("That party belongs to another business.")
            lines = []
            for ln in d.get('lines') or []:
                ln = dict(ln)
                if ln.get('item'):
                    ln['item'] = Item.objects.get(id=ln['item'])
                if ln.get('unit'):
                    ln['unit'] = Unit.objects.get(id=ln['unit'])
                cc = ln.get('cost_centre') or d.get('cost_centre')
                ln['cost_centre'] = CostCentre.objects.get(id=cc, business=d.get('business')) if cc else None
                lines.append(ln)
            inv = create_invoice(kind=d.get('kind'), business=d.get('business'), party=party, date=d.get('date'),
                                 lines=lines, user=request.user, ref_no=d.get('ref_no', ''), note=d.get('note', ''),
                                 allow_over_limit=bool(d.get('allow_over_limit')) and is_owner(request.user))
        except (Party.DoesNotExist, Item.DoesNotExist, Unit.DoesNotExist, CostCentre.DoesNotExist):
            return Response({'error': 'Unknown party, item, unit or cost centre.'}, status=400)
        except ValidationError as e:
            return _err(e)
        return Response(InvoiceSerializer(inv).data, status=201)

    @action(detail=False, methods=['post'])
    def note(self, request):
        """A credit note (kind CRN, against a sales invoice) or a debit note (DBN, against a supplier bill):
        {kind, against: invoice id, date, note?, lines: [{against_line, qty, rate?, discount?, stock?}]}.
        Without `against`, {business, party} and lines that name their own ledger (`account`)."""
        d = request.data
        try:
            against = Invoice.objects.get(id=d['against']) if d.get('against') else None
            party = Party.objects.get(id=d['party']) if d.get('party') else None
            if party and d.get('business') and party.business != d.get('business'):
                raise ValidationError("That party belongs to another business.")
            lines = []
            for ln in d.get('lines') or []:
                ln = dict(ln)
                for key, model in (('item', Item), ('unit', Unit)):
                    if ln.get(key):
                        ln[key] = model.objects.get(id=ln[key])
                if ln.get('cost_centre'):
                    ln['cost_centre'] = CostCentre.objects.get(id=ln['cost_centre'])
                lines.append(ln)
            inv = create_note(kind=d.get('kind'), against=against, business=d.get('business'), party=party,
                              date=d.get('date'), lines=lines, user=request.user, note=d.get('note', ''),
                              ref_no=d.get('ref_no', ''))
        except (Invoice.DoesNotExist, Party.DoesNotExist, Item.DoesNotExist, Unit.DoesNotExist, CostCentre.DoesNotExist, KeyError):
            return Response({'error': 'Unknown invoice, party, item, unit or cost centre.'}, status=400)
        except ValidationError as e:
            return _err(e)
        return Response(InvoiceSerializer(inv).data, status=201)

    @action(detail=True, methods=['post'])
    def send(self, request, pk=None):
        """Send the invoice on WhatsApp; returns the text too (to share by hand when not connected)."""
        from core import whatsapp as wa
        inv = self.get_object()
        text = invoice_text(inv, wa.business_name(inv.business))
        res = wa.send_whatsapp(inv.party.phone, text) if inv.party.phone else {'status': 'no_phone'}
        Invoice.objects.filter(id=inv.id).update(whatsapp_status=res['status'])
        return Response({'status': res['status'], 'text': text, 'phone': inv.party.phone})

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Owner only: reverse the invoice's money and stock."""
        if not is_owner(request.user):
            raise PermissionDenied('Only the owner cancels an invoice.')
        inv = self.get_object()
        try:
            cancel_invoice(inv, user=request.user)
        except ValidationError as e:
            return _err(e)
        inv.voucher.refresh_from_db()
        return Response(InvoiceSerializer(inv).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def gst_purchases_view(request):
    """GST paid on purchases: ?business=&from=&to=."""
    biz = business_param(request)
    if not biz:
        return Response({'detail': 'business is needed.'}, status=400)
    df, dt = request.query_params.get('from'), request.query_params.get('to')
    return Response(purchases_gst(biz, date.fromisoformat(df) if df else None, date.fromisoformat(dt) if dt else None))
