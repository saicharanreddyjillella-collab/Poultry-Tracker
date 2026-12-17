"""
Layer Farm services — coordinate the accounting core (post_voucher, invoices) and
inventory (record_movement). A flock's income and costs are the entries tagged to its cost
centre; what a trader owes, bill by bill, is the core's receivables (C10).

Pattern mirrors chicken_center: each action is atomic; money + stock + flock
cost move together. WhatsApp fires after commit, best-effort.
"""
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum as models_Sum
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date
from accounting.models import Account, CostCentre, Party
from accounting.services import post_voucher, reverse_voucher, allocate, check_credit
from inventory.models import Item
from inventory.services import record_movement, reverse_movements_for_voucher
from invoicing.services import create_invoice, invoice_text
from ..models import (
    BUSINESS, LayerFlock, Shed, Purchase, FeedBatch, FeedBatchInput,
    FeedToFlock, Application, EggSale, BirdSale, Collection, Payment, Expense,
)
# WhatsApp — the shared pluggable sender/messages (core.whatsapp).
from core import whatsapp as wa

EGGS_PER_TRAY = 30


def D(v):
    return Decimal(str(v))


def _acc(code):
    return Account.objects.get(code=code)


def flock_centre(flock):
    """The flock's cost centre (C12): its income and costs are tagged to it."""
    return CostCentre.for_record(source_module='layer.flock', source_ref=flock.id, name=flock.name,
                                 kind='FLOCK', business=BUSINESS)


def _check_flock_day(flock, date, *, need_active=True):
    """Costs and sales are booked against a live flock, on a real day: not after the flock is
    closed (eggs already laid can still be sold — need_active=False), not in the future, not before
    the birds came."""
    if need_active and flock.status != 'ACTIVE':
        raise ValidationError(f"{flock.name} is closed.")
    date = _as_day(date)
    if date > timezone.localdate():
        raise ValidationError("Date cannot be in the future.")
    if date < flock.placement_date:
        raise ValidationError(f"Date is before the flock was placed ({flock.placement_date}).")


def _as_day(date):
    if isinstance(date, str):
        try:
            date = parse_date(date)
        except ValueError:
            date = None
        if date is None:
            raise ValidationError("Enter the date as YYYY-MM-DD.")
    return date


# ───────────────────── PURCHASES (from vendor) ─────────────────────

_PUR_ACCOUNT = {
    'RAW': 'RAWPUR', 'PREMIX': 'PREMIXPUR', 'MEDICINE': 'MEDPUR',
    'VACCINE': 'VACCINEPUR', 'CHICK': 'CHICKPUR',
}
_PUR_STOCK_IN = {'RAW', 'PREMIX', 'MEDICINE', 'VACCINE'}  # these add to item stock


def create_purchase(*, vendor, kind, date, qty, rate, item=None, unit=None,
                    flock=None, note='', user=None, bill_no=''):
    """Buy an input from a vendor. Dr <input purchases> / Cr vendor.
    RAW/PREMIX/MEDICINE/VACCINE add to the item's stock. CHICK is charged
    directly to the flock's cost."""
    qty = D(qty); rate = D(rate)
    if qty <= 0 or rate <= 0:
        raise ValidationError("Quantity and rate must be positive.")
    if kind not in _PUR_ACCOUNT:
        raise ValidationError("Pick what is being bought.")
    if kind == 'CHICK' and not flock:
        raise ValidationError("Chick purchase must be tagged to a flock.")
    if kind in _PUR_STOCK_IN and not item:
        raise ValidationError("Pick the item — it's added to stock.")
    if flock and flock.status != 'ACTIVE':
        raise ValidationError(f"{flock.name} is closed.")
    label = dict(Purchase.KIND).get(kind, kind)

    with transaction.atomic():
        # The supplier's bill (C8): money, and stock for stocked inputs, in one go.
        inv = create_invoice(
            kind='BILL', business=BUSINESS, party=vendor, date=date, user=user, ref_no=bill_no, note=note,
            source_module='layer.purchase', narration=f"{kind} from {vendor.name}",
            lines=[{'description': item.name if item else (f"Chicks for {flock.name}" if flock else label),
                    'item': item, 'unit': unit or (item.base_unit if item else None),
                    'unit_label': '' if item else ('birds' if kind == 'CHICK' else ''),
                    'qty': qty, 'rate': rate, 'account': _PUR_ACCOUNT[kind],
                    'stock': kind in _PUR_STOCK_IN,
                    'cost_centre': flock_centre(flock) if flock else None}])
        v, amount = inv.voucher, inv.total
        return Purchase.objects.create(
            vendor=vendor, kind=kind, item=item, flock=flock, date=date,
            qty=qty, unit=unit, rate=rate, amount=amount, note=note,
            voucher=v, invoice=inv, created_by=user,
        )


# ───────────────────── FEED BATCH (production) ─────────────────────

def create_feed_batch(*, date, feed_item, output_kg, inputs, overhead=0,
                      note='', user=None):
    """Mill run: consume raw materials -> produce feed. inputs is a list of
    {item, qty_kg, cost}. Batch cost = sum(input costs) + overhead; feed carries
    cost_per_kg = total / output. Only stock moves (no money): overhead entered here should be
    costs also booked as expenses (power, labour), so the feed in stock carries its share."""
    output_kg = D(output_kg)
    overhead = D(overhead)
    if output_kg <= 0:
        raise ValidationError("Output kg must be positive.")
    if not inputs:
        raise ValidationError("A feed batch needs at least one material.")

    # Each material must have enough stock on hand.
    for i in inputs:
        need = D(i['qty_kg'])
        have = raw_on_hand(i['item'])
        if need > have:
            raise ValidationError(
                f"Only {have} of {i['item'].name} in stock. Cannot consume {need}. "
                f"Buy more (Purchase) first.")

    materials_cost = sum((D(i['cost']) for i in inputs), Decimal('0'))
    total_cost = (materials_cost + overhead).quantize(Decimal('0.01'))
    cost_per_kg = (total_cost / output_kg).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)

    with transaction.atomic():
        # Making feed only turns stock into other stock: no money moves. The stock movements carry
        # the value (materials at cost in, feed at batch cost out), and the books count stock on
        # hand at average cost. The voucher is a memo, kept so the batch can be dated and undone.
        v = post_voucher(
            date=date, vtype='PRODUCTION',
            narration=f"Feed batch: {output_kg}kg {feed_item.name}",
            business=BUSINESS, source_module='layer.feedbatch', user=user,
            lines=[], memo=True,
        )
        # Consume each raw material from stock; produce feed into stock.
        for i in inputs:
            record_movement(item=i['item'], mtype='CONSUME_OUT', qty=D(i['qty_kg']),
                            unit=i['item'].base_unit, date=date, business=BUSINESS,
                            voucher=v, source_module='layer.feedbatch', value=D(i['cost']))
        record_movement(item=feed_item, mtype='PRODUCE_IN', qty=output_kg,
                        unit=feed_item.base_unit, date=date, business=BUSINESS,
                        voucher=v, source_module='layer.feedbatch', value=total_cost)

        batch = FeedBatch.objects.create(
            date=date, feed_item=feed_item, output_kg=output_kg,
            materials_cost=materials_cost, overhead_cost=overhead,
            total_cost=total_cost, cost_per_kg=cost_per_kg, note=note,
            voucher=v, created_by=user,
        )
        for i in inputs:
            FeedBatchInput.objects.create(batch=batch, item=i['item'],
                                          qty_kg=D(i['qty_kg']), cost=D(i['cost']))
        return batch


def feed_on_hand(feed_item):
    """Feed produced minus feed sent to flocks (reversals excluded)."""
    from ..models import FeedBatch, FeedToFlock
    produced = FeedBatch.objects.filter(feed_item=feed_item).exclude(
        voucher__is_reversed=True).aggregate(t=models_Sum('output_kg'))['t'] or Decimal('0')
    sent = FeedToFlock.objects.filter(feed_item=feed_item).exclude(
        voucher__is_reversed=True).aggregate(t=models_Sum('qty_kg'))['t'] or Decimal('0')
    return produced - sent


def raw_on_hand(item):
    """Raw material stock on hand, from inventory movements."""
    return item.stock_on_hand(business=BUSINESS)


def egg_stock_on_hand(flock):
    """Eggs available for a flock = laid - broken - sold (in eggs)."""
    return flock.egg_stock


def feed_batch_cost(feed_item):
    """Weighted-average cost per kg of feed made so far (for valuing transfers
    when no specific batch is chosen). Falls back to latest batch."""
    batches = FeedBatch.objects.filter(feed_item=feed_item).exclude(voucher__is_reversed=True)   # an undone batch never happened
    tot_kg = sum((b.output_kg for b in batches), Decimal('0'))
    tot_cost = sum((b.total_cost for b in batches), Decimal('0'))
    if tot_kg > 0:
        return (tot_cost / tot_kg).quantize(Decimal('0.0001'))
    return Decimal('0')


# ───────────────────── FEED -> FLOCK (at batch cost) ─────────────────────

def send_feed_to_flock(*, flock, feed_item, date, qty_kg, cost_per_kg=None,
                       note='', user=None):
    """Transfer made feed to a flock, valued at batch cost/kg. Dr Flock WIP /
    Cr Finished Feed Stock. Charges the flock's cost."""
    qty_kg = D(qty_kg)
    if qty_kg <= 0:
        raise ValidationError("Quantity must be positive.")
    _check_flock_day(flock, date)
    avail = feed_on_hand(feed_item)
    if qty_kg > avail:
        raise ValidationError(
            f"Only {avail} kg of {feed_item.name} in stock. Cannot send {qty_kg} kg. "
            f"Produce more in the Feed Mill first.")
    cpk = D(cost_per_kg) if cost_per_kg is not None else feed_batch_cost(feed_item)
    amount = (qty_kg * cpk).quantize(Decimal('0.01'))

    with transaction.atomic():
        v = post_voucher(
            date=date, vtype='JOURNAL',
            narration=f"Feed to {flock.name}: {qty_kg}kg",
            business=BUSINESS, source_module='layer.feedtoflock', user=user,
            # The flock is charged for the feed it ate (its cost centre); the offset keeps the
            # business P&L whole — the feed's cost is already in purchases and the stock count.
            lines=[{'account': _acc('FEEDUSED'), 'debit': amount, 'cost_centre': flock_centre(flock)},
                   {'account': _acc('STOCKUSED'), 'credit': amount}],
        )
        record_movement(item=feed_item, mtype='SALE_OUT', qty=qty_kg,
                        unit=feed_item.base_unit, date=date, business=BUSINESS,
                        voucher=v, source_module='layer.feedtoflock', value=amount)
        return FeedToFlock.objects.create(
            flock=flock, feed_item=feed_item, date=date, qty_kg=qty_kg,
            cost_per_kg=cpk, amount=amount, note=note, voucher=v, created_by=user,
        )


# ───────────────────── APPLY medicine/vaccine/premix ─────────────────────

def apply_to_flock(*, flock, kind, date, amount, item=None, qty=0, note='', user=None):
    """Administer medicine/vaccine/premix to a flock. Dr Flock WIP / Cr Stock
    (value), reduce item stock if tracked, charge the flock."""
    amount = D(amount)
    if amount <= 0:
        raise ValidationError("Amount must be positive.")
    _check_flock_day(flock, date)
    with transaction.atomic():
        v = post_voucher(
            date=date, vtype='JOURNAL',
            narration=f"{kind} to {flock.name}",
            business=BUSINESS, source_module='layer.application', user=user,
            lines=[{'account': _acc('MEDUSED'), 'debit': amount, 'cost_centre': flock_centre(flock)},
                   {'account': _acc('STOCKUSED'), 'credit': amount}],
        )
        if item and D(qty) > 0:
            record_movement(item=item, mtype='SALE_OUT', qty=D(qty),
                            unit=item.base_unit, date=date, business=BUSINESS,
                            voucher=v, source_module='layer.application', value=amount)
        return Application.objects.create(
            flock=flock, kind=kind, item=item, date=date, qty=D(qty),
            amount=amount, note=note, voucher=v, created_by=user,
        )


# ───────────────────── EXPENSE (split across flocks) ─────────────────────

def _waits_for_month_end(code, day):
    """With "Share overheads at month end" on and a rule for this head, a shared expense waits for the run
    instead of being split on the spot (imported here: overheads builds on this module)."""
    from .overheads import waits_for_month_end
    return waits_for_month_end(code, day)


def create_expense(*, date, account_code, amount, mode='CASH',
                   split_across_flocks=True, flock=None, note='', user=None):
    """General expense. Dr <expense head> / Cr Cash. Then charge it to flock
    cost — to one flock, or split across active flocks by bird-count share."""
    amount = D(amount)
    if amount <= 0:
        raise ValidationError("Amount must be positive.")
    exp = _acc(account_code)
    if exp.type != 'EXPENSE':
        raise ValidationError(f"{account_code} is not an expense account.")
    mode_acc = {'CASH': 'CASH', 'UPI': 'UPI', 'BANK': 'BANK'}[mode]
    date = _as_day(date)
    if date > timezone.localdate():
        raise ValidationError("Date cannot be in the future.")

    # Who carries the expense: one flock, or active flocks (already placed on that day) by their share
    # of live birds.
    shares = []
    if flock:
        _check_flock_day(flock, date)
        shares = [(flock, amount)]
    elif split_across_flocks and not _waits_for_month_end(account_code, date):
        active = list(LayerFlock.objects.filter(status='ACTIVE', placement_date__lte=date))
        total_birds = sum(f.live_birds for f in active) or 0
        if active and total_birds > 0:
            allocated = Decimal('0')
            for i, f in enumerate(active):
                if i == len(active) - 1:
                    share = amount - allocated  # last gets remainder
                else:
                    share = (amount * D(f.live_birds) / D(total_birds)).quantize(Decimal('0.01'))
                    allocated += share
                if share > 0:
                    shares.append((f, share))

    with transaction.atomic():
        # One expense line per flock it is charged to, tagged to that flock's cost centre (C12).
        debit_lines = ([{'account': exp, 'debit': amt, 'cost_centre': flock_centre(f)} for f, amt in shares]
                       or [{'account': exp, 'debit': amount}])
        v = post_voucher(
            date=date, vtype='EXPENSE', narration=note or exp.name,
            business=BUSINESS, source_module='layer.expense', user=user,
            lines=debit_lines + [{'account': _acc(mode_acc), 'credit': amount}],
        )
        return Expense.objects.create(
            date=date, account_code=account_code, amount=amount, mode=mode,
            # "Split" means shared by the farm; an expense given to one flock is that flock's own.
            split_across_flocks=split_across_flocks and flock is None, note=note, voucher=v,
            created_by=user,
        )


# ───────────────────── EGG SALE + settlement ─────────────────────

def create_egg_sale(*, party, flock, date, trays, rate_per_tray, note='', user=None, grade=None,
                    allow_over_limit=False):
    """Sell eggs (trays) to a trader, tagged to a flock and, when grading is on, a grade.
    Dr trader / Cr Egg Sales. Stock is checked for that grade (no grade = ungraded eggs)."""
    trays = D(trays); rate = D(rate_per_tray)
    if trays <= 0 or rate <= 0:
        raise ValidationError("Trays and rate must be positive.")
    _check_flock_day(flock, date, need_active=False)      # a closed flock's leftover eggs can still be sold
    eggs_needed = trays * EGGS_PER_TRAY
    with transaction.atomic():
        # Lock the flock so two sales at the same moment can't both sell the same eggs.
        LayerFlock.objects.select_for_update().get(id=flock.id)
        graded = any(k is not None for k in flock.egg_stock_by_grade())
        if grade is not None or graded:
            available = flock.egg_stock_by_grade().get(grade.id if grade else None, 0)
            what = f"{grade.name} eggs" if grade else "ungraded eggs"
        else:
            available, what = egg_stock_on_hand(flock), "eggs"
        if eggs_needed > available:
            avail_trays = round(D(available) / EGGS_PER_TRAY, 2)
            raise ValidationError(
                f"Only {available} {what} ({avail_trays} trays) in stock for {flock.name}. "
                f"Cannot sell {trays} trays." + ("" if grade or graded else " Record daily egg production first."))
        # The sales invoice (C8): numbered, checked against the trader's credit limit (C10).
        inv = create_invoice(
            kind='SALE', business=BUSINESS, party=party, date=date, user=user, note=note,
            source_module='layer.eggsale', allow_over_limit=allow_over_limit,
            narration=f"Egg sale to {party.name}: {trays} trays" + (f" {grade.name}" if grade else ""),
            lines=[{'description': f"Eggs{' — ' + grade.name if grade else ''} ({flock.name})",
                    'qty': trays, 'unit_label': 'trays', 'rate': rate, 'account': 'EGGSALES',
                    'cost_centre': flock_centre(flock)}])
        sale = EggSale.objects.create(
            party=party, flock=flock, grade=grade, date=date, trays=trays,
            rate_per_tray=rate, amount=inv.total, note=note, voucher=inv.voucher, invoice=inv,
            created_by=user,
        )
    res = wa.send_whatsapp(party.phone, invoice_text(inv, wa.business_name(BUSINESS))) if party.phone \
        else {'status': 'no_phone'}
    EggSale.objects.filter(id=sale.id).update(whatsapp_status=res['status'])
    inv.__class__.objects.filter(id=inv.id).update(whatsapp_status=res['status'])
    sale.whatsapp_status = res['status']
    return sale


def create_bird_sale(*, flock, party, date, birds, rate_basis, rate, weight_kg=None, shed=None, note='',
                     user=None, allow_over_limit=False):
    """Sell spent hens to a trader at the end of a flock's life. Dr trader / Cr Cull Hen Sales, tagged
    to the flock's cost centre so the flock's profit includes it. The birds leave the flock's count
    (and the shed's); reversing the sale's voucher puts them back, because counts ignore reversed sales."""
    from ..serializers import by_shed
    if isinstance(date, str):
        date = parse_date(date)
    birds = int(birds)
    rate = D(rate)
    weight = D(weight_kg) if weight_kg not in (None, '') else None
    if flock.status != 'ACTIVE':
        raise ValidationError(f"{flock.name} is closed.")
    if birds <= 0:
        raise ValidationError("Birds sold must be at least 1.")
    if rate <= 0:
        raise ValidationError("Rate must be positive.")
    if rate_basis not in ('PER_KG', 'PER_BIRD'):
        raise ValidationError("Sold by must be per kg or per bird.")
    if rate_basis == 'PER_KG' and (weight is None or weight <= 0):
        raise ValidationError("Enter the total weight in kg when selling per kg.")
    if weight is not None and weight <= 0:
        weight = None
    if date > timezone.localdate():
        raise ValidationError("Date cannot be in the future.")
    if date < flock.placement_date:
        raise ValidationError(f"Date is before the flock was placed ({flock.placement_date}).")

    by_kg = rate_basis == 'PER_KG'
    with transaction.atomic():
        # Lock the flock so two sales at the same moment can't both take the same birds.
        if LayerFlock.objects.select_for_update().get(id=flock.id).status != 'ACTIVE':
            raise ValidationError(f"{flock.name} is closed.")
        # A flock split across sheds sells from one shed at a time; otherwise it is the whole flock.
        per_shed = flock.shed_birds() if by_shed() else {}
        if per_shed:
            if shed is None:
                holding = [sid for sid, n in per_shed.items() if n > 0]
                if len(per_shed) == 1 or len(holding) == 1:           # only one shed to take them from
                    shed = Shed.objects.get(id=(holding or list(per_shed))[0])
                else:
                    raise ValidationError("Pick the shed the birds are sold from — this flock is in more than one.")
            if shed.id not in per_shed:
                raise ValidationError(f"{flock.name} has no birds in {shed.name}.")
            available, where = per_shed[shed.id], f" in {shed.name}"
        else:
            shed, available, where = None, flock.live_birds, ""
        if birds > available:
            raise ValidationError(f"Only {max(available, 0)} birds in {flock.name}{where}.")
        if birds > flock.live_birds:                      # the flock's own count too, not just the shed's
            raise ValidationError(f"Only {max(flock.live_birds, 0)} birds in {flock.name}.")

        amount = ((weight if by_kg else D(birds)) * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        inv = create_invoice(
            kind='SALE', business=BUSINESS, party=party, date=date, user=user, note=note,
            source_module='layer.birdsale', allow_over_limit=allow_over_limit,
            narration=f"Spent hens to {party.name}: {birds} birds",
            lines=[{'description': f"Spent hens ({flock.name}{' · ' + shed.name if shed else ''}) — {birds} birds",
                    'qty': weight if by_kg else birds, 'unit_label': 'kg' if by_kg else 'birds',
                    'rate': rate, 'account': 'CULLSALES', 'cost_centre': flock_centre(flock)}])
        sale = BirdSale.objects.create(
            flock=flock, shed=shed, party=party, date=date, birds=birds, weight_kg=weight,
            rate_basis=rate_basis, rate=rate, amount=inv.total, note=note,
            invoice=inv, voucher=inv.voucher, created_by=user)
    res = wa.send_whatsapp(party.phone, invoice_text(inv, wa.business_name(BUSINESS))) if party.phone \
        else {'status': 'no_phone'}
    inv.__class__.objects.filter(id=inv.id).update(whatsapp_status=res['status'])
    return sale


# ───────────────────── CLOSING A FLOCK ─────────────────────

def close_flock(flock, date=None, user=None):
    """Close a flock once no birds are left in it (sold as spent hens or recorded as deaths).
    Closing also retires its cost centre (the post_save hook in apps.py)."""
    date = date or timezone.localdate()
    if flock.status != 'ACTIVE':
        raise ValidationError(f"{flock.name} is already closed.")
    n = flock.live_birds
    if n != 0:
        raise ValidationError(f"{n} birds are still in {flock.name}: record their sale (spent hens) or their deaths first.")
    if date > timezone.localdate():
        raise ValidationError("Closing date cannot be in the future.")
    last_entry = flock.daily_entries.order_by('-date').values_list('date', flat=True).first()
    last_sale = flock.bird_sales.exclude(voucher__is_reversed=True).order_by('-date').values_list('date', flat=True).first()
    last = max((d for d in (last_entry, last_sale) if d), default=None)
    if last and date < last:
        raise ValidationError(f"Closing date cannot be before the last entry or sale ({last}).")
    if date < flock.placement_date:
        raise ValidationError(f"Closing date is before the flock was placed ({flock.placement_date}).")
    flock.status, flock.closed_on = 'CLOSED', date
    flock.save(update_fields=['status', 'closed_on'])
    return flock


def reopen_flock(flock, user=None):
    """Undo a close (e.g. closed by mistake): the flock is active again."""
    if flock.status != 'CLOSED':
        raise ValidationError(f"{flock.name} is not closed.")
    flock.status, flock.closed_on = 'ACTIVE', None
    flock.save(update_fields=['status', 'closed_on'])
    return flock


def create_collection(*, party, date, amount, mode='CASH', note='', user=None, against=None):
    """Money from a trader; settles the bills picked in `against` ([{bill: voucher id, amount}])
    and then the rest oldest-first; excess held as advance; WhatsApp receipt."""
    amount = D(amount)
    if amount <= 0:
        raise ValidationError("Amount must be positive.")
    mode_acc = {'CASH': 'CASH', 'UPI': 'UPI', 'BANK': 'BANK'}[mode]

    with transaction.atomic():
        v = post_voucher(
            date=date, vtype='RECEIPT',
            narration=f"Received from {party.name} ({mode})",
            business=BUSINESS, source_module='layer.collection', user=user,
            lines=[{'account': _acc(mode_acc), 'debit': amount},
                   {'account': _acc('DEBTORS'), 'party': party, 'credit': amount}],
        )
        coll = Collection.objects.create(
            party=party, date=date, amount=amount, mode=mode, note=note,
            voucher=v, created_by=user,
        )
        # Bills picked are set against first; the rest pays the oldest bills (core receivables).
        allocate(payment=v, party=party, against=against or [], user=user)

    balance = party.balance()
    res = wa.send_whatsapp(party.phone, wa.build_collection_message(
        customer_name=party.name, amount=amount, mode=mode, balance=balance, business=BUSINESS))
    Collection.objects.filter(id=coll.id).update(whatsapp_status=res['status'])
    coll.whatsapp_status = res['status']
    return coll


def create_payment(*, party, date, amount, mode='CASH', note='', user=None, against=None):
    """Pay a vendor. Dr vendor / Cr Cash. `against` sets it against picked bills
    ([{bill: voucher id, amount}]); the rest pays the oldest bills."""
    amount = D(amount)
    if amount <= 0:
        raise ValidationError("Amount must be positive.")
    mode_acc = {'CASH': 'CASH', 'UPI': 'UPI', 'BANK': 'BANK'}[mode]
    with transaction.atomic():
        v = post_voucher(
            date=date, vtype='PAYMENT', narration=f"Paid {party.name} ({mode})",
            business=BUSINESS, source_module='layer.payment', user=user,
            lines=[{'account': _acc('CREDITORS'), 'party': party, 'debit': amount},
                   {'account': _acc(mode_acc), 'credit': amount}],
        )
        allocate(payment=v, party=party, against=against or [], side='payable', user=user)
        return Payment.objects.create(
            party=party, date=date, amount=amount, mode=mode, note=note,
            voucher=v, created_by=user,
        )


# ───────────────────── REVERSAL ─────────────────────

def reverse_transaction(voucher, user=None):
    """Undo a layer transaction: its money and stock together. What it paid or owed, and the
    flock's income and costs, are read from the books, so they follow the reversal."""
    batch = FeedBatch.objects.filter(voucher=voucher).first()
    if batch:
        # Feed already sent to flocks can't be un-made: feed on hand would go below zero.
        short = batch.output_kg - feed_on_hand(batch.feed_item)
        if short > 0:
            raise ValidationError(f"{short.normalize():f} kg of this batch has gone to flocks — undo those first.")
    sold = BirdSale.objects.filter(voucher=voucher).select_related('flock').first()
    if sold and sold.flock.status == 'CLOSED':
        # Undoing a spent-hen sale brings the birds back — a closed flock can't have live birds.
        raise ValidationError(f"{sold.flock.name} is closed. Reopen it first, then undo the sale.")
    with transaction.atomic():
        reverse_movements_for_voucher(voucher)
        return reverse_voucher(voucher, user=user)


# ───────────────────── OPENING BALANCES ─────────────────────

def set_party_opening(*, party, amount, as_of, user=None):
    """Opening balance for a vendor/trader. +ve = they owe us (Dr party /
    Cr OBE); -ve = we owe them. Plain voucher affecting overall balance."""
    amount = D(amount)
    if amount == 0:
        raise ValidationError("Opening balance cannot be zero.")
    obe = _acc('OBE')
    ctrl = party.control_account
    if amount > 0:
        lines = [{'account': ctrl, 'party': party, 'debit': amount},
                 {'account': obe, 'credit': amount}]
    else:
        lines = [{'account': obe, 'debit': -amount},
                 {'account': ctrl, 'party': party, 'credit': -amount}]
    return post_voucher(
        date=as_of, vtype='OPENING', narration=f"Opening balance — {party.name}",
        business=BUSINESS, source_module='layer.opening', user=user, lines=lines)


def set_cash_opening(*, account_code, amount, as_of, user=None):
    """Opening balance for cash/bank (Dr account / Cr OBE)."""
    amount = D(amount)
    if amount == 0:
        raise ValidationError("Opening balance cannot be zero.")
    acc = _acc(account_code)
    obe = _acc('OBE')
    if amount > 0:
        lines = [{'account': acc, 'debit': amount}, {'account': obe, 'credit': amount}]
    else:
        lines = [{'account': obe, 'debit': -amount}, {'account': acc, 'credit': -amount}]
    return post_voucher(
        date=as_of, vtype='OPENING', narration=f"Opening balance — {acc.name}",
        business=BUSINESS, source_module='layer.opening', user=user, lines=lines)
