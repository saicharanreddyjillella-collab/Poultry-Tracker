from rest_framework import viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounting.params import business_param, checked_business

from .models import Unit, Item, StockMovement, StockGroup
from .serializers import (
    UnitSerializer, ItemSerializer, StockMovementSerializer, StockGroupSerializer,
)


class UnitViewSet(viewsets.ModelViewSet):
    queryset = Unit.objects.all()
    serializer_class = UnitSerializer
    permission_classes = [IsAuthenticated]


class StockGroupViewSet(viewsets.ModelViewSet):
    queryset = StockGroup.objects.select_related('under').all()
    serializer_class = StockGroupSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        biz = business_param(self.request)
        if biz:
            # Ensure the business has a Primary group, then return its groups.
            StockGroup.primary_for(biz)
            qs = qs.filter(business=biz)
        return qs

    def perform_create(self, serializer):
        biz = serializer.validated_data.get('business', 'layer')
        # New groups nest under Primary by default if no parent given.
        if not serializer.validated_data.get('under'):
            serializer.save(under=StockGroup.primary_for(biz))
        else:
            serializer.save()


class ItemViewSet(viewsets.ModelViewSet):
    queryset = Item.objects.select_related('base_unit', 'stock_group').all()
    serializer_class = ItemSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        biz = business_param(self.request)
        kind = self.request.query_params.get('kind')
        group = self.request.query_params.get('stock_group')
        if biz:
            qs = qs.filter(business=biz)
        if kind:
            qs = qs.filter(kind=kind)
        if group:
            qs = qs.filter(stock_group_id=group)
        return qs

    def perform_create(self, serializer):
        biz = serializer.validated_data.get('business', 'layer')
        if not serializer.validated_data.get('stock_group'):
            serializer.save(stock_group=StockGroup.primary_for(biz))
        else:
            serializer.save()


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    """Movements are created via business-module actions, not edited directly."""
    queryset = StockMovement.objects.select_related('item', 'entered_unit').all()
    serializer_class = StockMovementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        item = self.request.query_params.get('item')
        biz = business_param(self.request)
        if item:
            qs = qs.filter(item_id=item)
        if biz:
            qs = qs.filter(business=biz)
        return qs


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def stock_on_hand_view(request):
    """Current stock for every item (optionally filtered by business)."""
    biz = business_param(request)
    qs = Item.objects.select_related('base_unit').filter(active=True)
    if biz:
        qs = qs.filter(business=biz)
    rows = [{
        'item_id': it.id, 'name': it.name, 'kind': it.kind,
        'unit': it.base_unit.symbol,
        'stock': it.stock_on_hand(business=biz),
    } for it in qs]
    return Response({'rows': rows})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def stock_value_view(request):
    """Stock on hand at average cost (C11): ?business=&upto=YYYY-MM-DD."""
    from datetime import date
    from .services import stock_value
    biz = business_param(request)
    if not biz:
        return Response({'detail': 'business is needed.'}, status=400)
    upto = request.query_params.get('upto')
    r = stock_value(biz, date.fromisoformat(upto) if upto else None)
    if request.query_params.get('download') == 'xlsx':
        from accounting.exports import workbook_response
        rows = [[x['name'], x['unit'], x['qty'], x['avg_cost'], x['value']] for x in r['rows']] + [['Total', '', '', '', r['total']]]
        return workbook_response(f'Stock summary {biz}.xlsx', [('Stock summary', ['Item', 'Unit', 'Quantity', 'Average cost', 'Value'], rows)])
    return Response(r)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def stock_counts(request):
    """GET ?business=: past counts with their lines. POST {business, date, note?, counts: [{item, counted}]}:
    post a physical count; each difference moves stock at average cost."""
    from django.core.exceptions import ValidationError
    from .models import StockCount
    from .services import post_count
    biz = checked_business(request.query_params.get('business') or request.data.get('business'))
    if not biz:
        return Response({'detail': 'business is needed.'}, status=400)
    if request.method == 'GET':
        out = []
        for sc in StockCount.objects.filter(business=biz).prefetch_related('lines__item__base_unit')[:50]:
            out.append({'id': sc.id, 'date': str(sc.date), 'note': sc.note, 'difference_value': sc.difference_value,
                        'by': (sc.created_by.get_full_name() or sc.created_by.username) if sc.created_by else '',
                        'lines': [{'item': l.item.name, 'unit': l.item.base_unit.symbol, 'book_qty': l.book_qty,
                                   'counted_qty': l.counted_qty, 'difference': l.difference, 'avg_cost': l.avg_cost,
                                   'value': l.value} for l in sc.lines.all()]})
        return Response(out)
    d = request.data
    try:
        counts = []
        for c in d.get('counts') or []:
            if c.get('counted') in (None, ''):
                continue
            item = Item.objects.get(id=c['item'])
            counts.append({'item': item, 'counted': c['counted']})
        sc = post_count(business=biz, date=d.get('date'), counts=counts, user=request.user, note=d.get('note', ''))
    except Item.DoesNotExist:
        return Response({'error': 'Unknown item.'}, status=400)
    except ValidationError as e:
        return Response({'error': e.messages[0]}, status=400)
    return Response({'id': sc.id, 'difference_value': sc.difference_value}, status=201)
