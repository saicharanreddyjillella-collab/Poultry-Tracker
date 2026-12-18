"""
Inventory service — the ONE way stock moves.

record_movement() converts the entered quantity into the item's base unit and
writes a StockMovement. When a movement accompanies a money voucher, the
business module passes that voucher to link them. This app may read accounting
(to link a voucher) but accounting never imports inventory — the dependency
points one way only.
"""
import datetime as dt
from decimal import Decimal
from django.db import transaction
from django.core.exceptions import ValidationError
from accounting.services.businesses import require as require_business
from ..models import Unit, Item, StockMovement

IN_TYPES = {'PURCHASE_IN', 'PRODUCE_IN', 'SALE_RETURN'}
OUT_TYPES = {'SALE_OUT', 'CONSUME_OUT', 'SHRINKAGE_OUT', 'PURCH_RETURN'}


def D(v):
    return Decimal(str(v))


@transaction.atomic
def record_movement(*, item, mtype, qty, unit, date, business='chicken_center',
                    voucher=None, source_module='', source_ref='', note='', value=None):
    """Record one stock movement, converting the entered unit → the item's
    base unit so on-hand math stays consistent. `value` is its cost: pass what was paid for stock
    coming in; stock going out (or a count gain) is valued at the item's average cost when left out."""
    if isinstance(unit, str):
        unit = Unit.objects.get(symbol=unit)
    require_business(business)
    qty = D(qty)
    if qty < 0:
        raise ValidationError("Stock quantity cannot be negative.")

    # A stock movement is part of the business's books (closing stock moves the P&L), so it obeys the
    # same book lock as a voucher: nothing dated on or before the closed-through date.
    if isinstance(date, str):
        try:
            check_date = dt.date.fromisoformat(date)
        except ValueError:
            raise ValidationError("Date should be YYYY-MM-DD.")
    else:
        check_date = date
    if check_date is not None:
        from accounting.services.posting import _check_not_locked
        _check_not_locked(business, check_date)

    # Convert to the item's base unit through a common root unit. Two units can only be converted
    # if they belong to the same family (kg and bag-of-50-kg yes; kg and bags-as-their-own-unit
    # no). Without this check a bag item bought as "100 kg" was silently recorded as 100 bags.
    def root(u):
        return u.base_unit or u

    def factor(u):                       # how many root units one of u is
        return u.factor_to_base if u.base_unit_id else Decimal('1')

    base_unit = item.base_unit
    if root(unit).id != root(base_unit).id:
        raise ValidationError(
            f"{item.name} is counted in {base_unit.symbol}; {unit.symbol} cannot be converted to it "
            f"(different kinds of unit).")
    if unit.id == base_unit.id:
        base_qty = qty
    else:
        base_qty = (qty * factor(unit) / factor(base_unit)).quantize(Decimal('0.001'))

    if mtype in IN_TYPES:
        qty_in, qty_out = base_qty, Decimal('0')
    elif mtype in OUT_TYPES:
        qty_in, qty_out = Decimal('0'), base_qty
    elif mtype == 'ADJUST':
        # Positive qty = increase; caller may pass a negative via two calls.
        qty_in, qty_out = base_qty, Decimal('0')
    else:
        raise ValidationError(f"Unknown movement type: {mtype}")

    if value is None:
        if mtype in ('PURCHASE_IN', 'PRODUCE_IN'):
            value = Decimal('0')
        else:
            from .valuation import average_cost
            value = (base_qty * average_cost(item, business, upto=date)).quantize(Decimal('0.01'))

    return StockMovement.objects.create(
        item=item, date=date, type=mtype,
        qty_in_base=qty_in, qty_out_base=qty_out,
        entered_qty=qty, entered_unit=unit, business=business,
        voucher=voucher, source_module=source_module, source_ref=source_ref,
        note=note, value=D(value),
    )


def stock_on_hand(item, business=None):
    """Convenience wrapper — current base-unit stock for an item."""
    return item.stock_on_hand(business=business)


@transaction.atomic
def reverse_movements_for_voucher(voucher):
    """Reverse every stock movement linked to a voucher (used when the money
    voucher is reversed). Each becomes an opposite ADJUST."""
    for sm in voucher.stock_movements.all():
        StockMovement.objects.create(
            item=sm.item, date=sm.date, type='ADJUST',
            qty_in_base=sm.qty_out_base, qty_out_base=sm.qty_in_base,
            entered_qty=sm.entered_qty, entered_unit=sm.entered_unit,
            business=sm.business, voucher=voucher, value=sm.value,
            note=f"Reversal of movement #{sm.id}",
        )
