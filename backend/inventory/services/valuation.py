"""Stock valuation and counts (C11).

Average cost of an item = what was paid for everything brought in (purchases, production) ÷ the
quantity brought in, up to a date — the weighted average. Stock on hand is valued at it. Stock
brought in by a voucher that was later reversed doesn't count.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum

from ..models import Item, StockCount, StockCountLine, StockMovement

IN_COST = ('PURCHASE_IN', 'PRODUCE_IN')
ZERO = Decimal('0')


def _live(qs):
    return qs.exclude(voucher__is_reversed=True)


def average_cost(item, business=None, upto=None):
    qs = _live(StockMovement.objects.filter(item=item, type__in=IN_COST))
    if business:
        qs = qs.filter(business=business)
    if upto:
        qs = qs.filter(date__lte=upto)
    agg = qs.aggregate(q=Sum('qty_in_base'), v=Sum('value'))
    q, v = agg['q'] or ZERO, agg['v'] or ZERO
    # Stock sent back to a supplier takes its cost out of what was bought (a debit note), so the average
    # of what is left is the same as before. Sale returns don't touch it: they come back at the average.
    back = _live(StockMovement.objects.filter(item=item, type='PURCH_RETURN'))
    if business:
        back = back.filter(business=business)
    if upto:
        back = back.filter(date__lte=upto)
    gone = back.aggregate(q=Sum('qty_out_base'), v=Sum('value'))
    q, v = q - (gone['q'] or ZERO), v - (gone['v'] or ZERO)
    return (v / q).quantize(Decimal('0.0001')) if q > 0 else ZERO


def qty_on_hand(item, business=None, upto=None):
    qs = item.movements.all()
    if business:
        qs = qs.filter(business=business)
    if upto:
        qs = qs.filter(date__lte=upto)
    agg = qs.aggregate(i=Sum('qty_in_base'), o=Sum('qty_out_base'))
    return (agg['i'] or ZERO) - (agg['o'] or ZERO)


def stock_value(business, upto=None):
    """Every item of the business with stock: qty on hand, average cost, value; and the total."""
    rows, total = [], ZERO
    items = Item.objects.filter(Q(business=business) | Q(movements__business=business)).distinct().select_related('base_unit')
    for it in items.order_by('name'):
        qty = qty_on_hand(it, business, upto)
        avg = average_cost(it, business, upto)
        value = (qty * avg).quantize(Decimal('0.01')) if qty > 0 else ZERO
        low = it.reorder_level is not None and qty <= it.reorder_level
        if qty == 0 and not it.active:
            continue
        rows.append({'item_id': it.id, 'name': it.name, 'unit': it.base_unit.symbol, 'qty': qty, 'avg_cost': avg,
                     'value': value, 'reorder_level': it.reorder_level, 'low': low})
        total += value
    return {'rows': rows, 'total': total}


def stock_value_total(business, upto=None):
    return stock_value(business, upto)['total']


def low_stock(business):
    """Items at or below their reorder level."""
    return [r for r in stock_value(business)['rows'] if r['low']]


@transaction.atomic
def post_count(*, business, date, counts, user=None, note=''):
    """counts = [{'item': Item, 'counted': qty in base units}]. Each difference moves stock at the
    item's average cost: a shortfall goes out as shrinkage, an excess comes in as an adjustment."""
    from .stock import record_movement
    if not counts:
        raise ValidationError("Count at least one item.")
    if not date:
        raise ValidationError("A date is needed.")
    # Refuse a count dated in closed books up front (record_movement checks each line too, but a
    # count with no differences would otherwise still be saved inside the closed period).
    import datetime as dt
    from accounting.services.posting import _check_not_locked
    _check_not_locked(business, dt.date.fromisoformat(date) if isinstance(date, str) else date)
    sc = StockCount.objects.create(business=business, date=date, note=note, created_by=user)
    for c in counts:
        item, counted = c['item'], Decimal(str(c['counted']))
        if counted < 0:
            raise ValidationError(f"{item.name}: the count can't be below 0.")
        book = qty_on_hand(item, business, upto=date)
        avg = average_cost(item, business, upto=date)
        diff = counted - book
        StockCountLine.objects.create(count=sc, item=item, book_qty=book, counted_qty=counted, avg_cost=avg,
                                      value=(diff * avg).quantize(Decimal('0.01')))
        if diff:
            record_movement(item=item, mtype='SHRINKAGE_OUT' if diff < 0 else 'ADJUST', qty=abs(diff),
                            unit=item.base_unit, date=date, business=business,
                            source_module='inventory.count', source_ref=str(sc.id),
                            note=f"Stock count {date}: book {book}, counted {counted}")
    return sc
