"""
Layer Farm services — coordinate the accounting core (post_voucher) and
inventory (record_movement), and accumulate per-flock cost (FlockCost rows).

Pattern mirrors chicken_center: each action is atomic; money + stock + flock
cost move together. WhatsApp fires after commit, best-effort.
"""
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum as models_Sum
from django.core.exceptions import ValidationError
from accounting.models import Account, CostCentre, Party
from accounting.services import post_voucher, reverse_voucher, allocate, check_credit
from inventory.models import Item
from inventory.services import record_movement, reverse_movements_for_voucher
from invoicing.services import create_invoice, invoice_text
from ..models import (
    BUSINESS, LayerFlock, FlockCost, Purchase, FeedBatch, FeedBatchInput,
    FeedToFlock, Application, EggSale, Collection, Allocation, Payment, Expense,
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


def _charge_flock(flock, date, category, amount, note='', voucher=None):
    """Add a cost line to a flock."""
    FlockCost.objects.create(flock=flock, date=date, category=category,
                             amount=D(amount), note=note, voucher=voucher)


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
    if kind == 'CHICK' and not flock:
        raise ValidationError("Chick purchase must be tagged to a flock.")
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
        if kind == 'CHICK':
            _charge_flock(flock, date, 'CHICK', amount,
                          note=f"{int(qty)} chicks", voucher=v)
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
    batches = FeedBatch.objects.filter(feed_item=feed_item)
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
        _charge_flock(flock, date, 'FEED', amount, note=note, voucher=v)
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
        _charge_flock(flock, date, kind, amount, note=note, voucher=v)
        return Application.objects.create(
            flock=flock, kind=kind, item=item, date=date, qty=D(qty),
            amount=amount, note=note, voucher=v, created_by=user,
        )


# ───────────────────── EXPENSE (split across flocks) ─────────────────────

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

    # Who carries the expense: one flock, or active flocks by their share of live birds.
    shares = []
    if flock:
        shares = [(flock, amount)]
    elif split_across_flocks:
        active = list(LayerFlock.objects.filter(status='ACTIVE'))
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
    category = 'LABOUR' if account_code == 'LABOUR' else 'OVERHEAD'

    with transaction.atomic():
        # One expense line per flock it is charged to, tagged to that flock's cost centre (C12).
        debit_lines = ([{'account': exp, 'debit': amt, 'cost_centre': flock_centre(f)} for f, amt in shares]
                       or [{'account': exp, 'debit': amount}])
        v = post_voucher(
            date=date, vtype='EXPENSE', narration=note or exp.name,
            business=BUSINESS, source_module='layer.expense', user=user,
            lines=debit_lines + [{'account': _acc(mode_acc), 'credit': amount}],
        )
        for f, amt in shares:
            _charge_flock(f, date, category, amt, note=note if flock else f"{note} (split)", voucher=v)
        return Expense.objects.create(
            date=date, account_code=account_code, amount=amount, mode=mode,
            split_across_flocks=split_across_flocks, note=note, voucher=v,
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
    eggs_needed = trays * EGGS_PER_TRAY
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
    with transaction.atomic():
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
        allocate(payment=v, party=party, against=against or [], user=user)
        remaining = amount
        picked = {int(a['bill']): D(a['amount']) for a in (against or []) if D(a['amount']) > 0}
        pending = list(EggSale.objects
                       .filter(party=party, status__in=['PENDING', 'PARTLY'])
                       .exclude(voucher__is_reversed=True)
                       .order_by('date', 'id').select_for_update(of=('self',)))
        for bill in [b for b in pending if b.voucher_id in picked]:      # the bills picked, first
            applied = min(bill.amount_due, picked[bill.voucher_id], remaining)
            if applied > 0:
                Allocation.objects.create(collection=coll, egg_sale=bill, amount=applied)
                bill.amount_received += applied
                bill.recompute_status()
                bill.save(update_fields=['amount_received', 'status'])
                remaining -= applied
        for bill in pending:
            if remaining <= 0:
                break
            due = bill.amount_due
            if due <= 0:
                continue
            applied = min(due, remaining)
            Allocation.objects.create(collection=coll, egg_sale=bill, amount=applied)
            bill.amount_received += applied
            bill.recompute_status()
            bill.save(update_fields=['amount_received', 'status'])
            remaining -= applied
        if remaining > 0:
            coll.advance = remaining
            coll.save(update_fields=['advance'])

    balance = party.balance()
    res = wa.send_whatsapp(party.phone, wa.build_collection_message(
        customer_name=party.name, amount=amount, mode=mode, balance=balance))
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
    """Undo a layer transaction: money, stock, flock-cost, and bill allocations
    together."""
    with transaction.atomic():
        # Collection: undo allocations
        coll = Collection.objects.filter(voucher=voucher).first()
        if coll:
            for a in coll.allocations.select_related('egg_sale'):
                b = a.egg_sale
                b.amount_received -= a.amount
                if b.amount_received < 0:
                    b.amount_received = D(0)
                b.recompute_status()
                b.save(update_fields=['amount_received', 'status'])
            coll.allocations.all().delete()
        # Egg sale reversed: drop allocations pointing to it -> advance
        sale = EggSale.objects.filter(voucher=voucher).first()
        if sale:
            for a in sale.allocations.select_related('collection'):
                c = a.collection
                c.advance += a.amount
                c.save(update_fields=['advance'])
            sale.allocations.all().delete()
        # Remove any flock-cost lines tied to this voucher
        FlockCost.objects.filter(voucher=voucher).delete()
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
