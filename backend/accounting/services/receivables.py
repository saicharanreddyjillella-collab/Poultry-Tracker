"""
Receivables and payables (C10) — bill by bill, for any app.

A party's *bills* are the vouchers that put money on their account (a sale for a customer, a
purchase bill for a supplier, an opening balance); their *payments* are the ones that take it off
(receipts, payments, credit notes). Payments set against a bill (BillAllocation) count there
first; everything else pays the oldest open bills first. Reversed vouchers drop out on both
sides, so a reversal needs no clean-up here.

side='receivable': what a party owes us (bills are net debits to the party).
side='payable':    what we owe a party (bills are net credits).
"""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import BillAllocation, Entry, Party, Voucher

ZERO = Decimal('0')
BUCKETS = (('0_30', 0, 30), ('31_60', 31, 60), ('61_plus', 61, None))


def _sign(side):
    if side not in ('receivable', 'payable'):
        raise ValueError(side)
    return 1 if side == 'receivable' else -1


def _movements(party, side, upto=None):
    """(bills, payments): {voucher_id: dict} of live vouchers touching the party."""
    qs = Entry.objects.filter(party=party, voucher__is_reversed=False, voucher__reverses__isnull=True)
    if upto:
        qs = qs.filter(voucher__date__lte=upto)
    rows = (qs.values('voucher_id', 'voucher__date', 'voucher__type', 'voucher__narration')
              .annotate(d=Sum('debit'), c=Sum('credit')).order_by('voucher__date', 'voucher_id'))
    s = _sign(side)
    bills, pays = {}, {}
    for r in rows:
        net = s * ((r['d'] or ZERO) - (r['c'] or ZERO))
        rec = {'voucher_id': r['voucher_id'], 'date': r['voucher__date'], 'type': r['voucher__type'],
               'narration': r['voucher__narration'], 'amount': abs(net)}
        if net > 0:
            bills[r['voucher_id']] = rec
        elif net < 0:
            pays[r['voucher_id']] = rec
    return bills, pays


NOTE_TYPES = ('CREDIT_NOTE', 'DEBIT_NOTE')


def _settle_split(party, bills, pays):
    """({bill voucher id: set off}, {bill voucher id: of which by credit/debit notes}, money left over).
    Payments set against a bill count there first; the rest of each payment, oldest payment first, pays the
    oldest open bills. A note reduces what a bill is worth; a payment is money in or out, so the two are kept apart."""
    paid = {v: ZERO for v in bills}
    noted = {v: ZERO for v in bills}
    left = {v: p['amount'] for v, p in pays.items()}
    for a in BillAllocation.objects.filter(party=party, bill_id__in=bills, payment_id__in=pays).order_by('id'):
        room = min(a.amount, bills[a.bill_id]['amount'] - paid[a.bill_id], left[a.payment_id])
        if room > 0:
            paid[a.bill_id] += room
            left[a.payment_id] -= room
            if pays[a.payment_id]['type'] in NOTE_TYPES:
                noted[a.bill_id] += room
    pool = ZERO
    for v, p in pays.items():                               # dict keeps date order
        rest = left[v]
        for b in bills:
            take = min(rest, bills[b]['amount'] - paid[b])
            if take > 0:
                paid[b] += take
                rest -= take
                if p['type'] in NOTE_TYPES:
                    noted[b] += take
        pool += rest
    return paid, noted, pool


def _settle(party, bills, pays):
    """{bill voucher id: paid} and the money left over (advance)."""
    paid, _, pool = _settle_split(party, bills, pays)
    return paid, pool


def paid_by_bill(party, side='receivable', upto=None):
    """({voucher id: bill}, {voucher id: paid}) for every bill up to `upto`, settled bills included."""
    bills, pays = _movements(party, side, upto)
    return bills, _settle(party, bills, pays)[0]


def settle_split(party, side='receivable', upto=None):
    """(bills, paid, credited) per bill voucher id up to `upto`: `paid` is everything set off against the bill,
    `credited` the part of it that credit/debit notes account for (not money changing hands)."""
    bills, pays = _movements(party, side, upto)
    paid, noted, _ = _settle_split(party, bills, pays)
    return bills, paid, noted


def open_items(party, side='receivable', upto=None, today=None):
    """Bills still open (part-paid or unpaid), oldest first, and money paid in advance.

    {'bills': [{voucher_id, date, type, narration, amount, paid, due, age_days, due_date,
                overdue_days}], 'advance': x, 'total': due - advance}

    Known limit: overdue days are counted from the party's CURRENT credit_days, not the due date
    stored on each invoice, so changing a party's credit days changes the overdue days of old bills."""
    today = today or upto or timezone.localdate()
    bills, pays = _movements(party, side, upto)
    paid, pool = _settle(party, bills, pays)
    days = party.credit_days
    out = []
    for v, b in bills.items():
        due = b['amount'] - paid[v]
        if due <= 0:
            continue
        due_date = b['date'] + timedelta(days=days) if days is not None else None
        out.append({**b, 'date': str(b['date']), 'paid': paid[v], 'due': due,
                    'age_days': (today - b['date']).days,
                    'due_date': str(due_date) if due_date else None,
                    'overdue_days': max((today - due_date).days, 0) if due_date else None})
    total_due = sum((b['due'] for b in out), ZERO)
    return {'bills': out, 'advance': pool, 'total': total_due - pool}


def ageing(business, side='receivable', as_of=None):
    """One row per party with money open on this side: 0–30, 31–60, 61+ days by bill date, money
    paid in advance, the total, overdue (past the party's credit days) and the credit limit."""
    as_of = as_of or timezone.localdate()
    rows = []
    for p in Party.objects.filter(business=business).order_by('name'):
        o = open_items(p, side, upto=as_of, today=as_of)
        if not o['bills'] and not o['advance']:
            continue
        b = {k: ZERO for k, _, _ in BUCKETS}
        for bill in o['bills']:
            for k, lo, hi in BUCKETS:
                if bill['age_days'] >= lo and (hi is None or bill['age_days'] <= hi):
                    b[k] += bill['due']
        overdue = sum((x['due'] for x in o['bills'] if x['overdue_days']), ZERO)
        rows.append({'party_id': p.id, 'name': p.name, 'phone': p.phone, **b,
                     'advance': o['advance'], 'total': o['total'], 'overdue': overdue,
                     'oldest_days': max((x['age_days'] for x in o['bills']), default=None),
                     'credit_limit': p.credit_limit, 'credit_days': p.credit_days,
                     'over_limit': side == 'receivable' and p.credit_limit is not None and o['total'] > p.credit_limit})
    rows.sort(key=lambda r: r['total'], reverse=True)
    totals = {k: sum((r[k] for r in rows), ZERO) for k in ('0_30', '31_60', '61_plus', 'advance', 'total', 'overdue')}
    return {'side': side, 'as_of': str(as_of), 'rows': rows, 'totals': totals}


@transaction.atomic
def allocate(*, payment, party, against, side='receivable', user=None):
    """Set a receipt/payment voucher against open bills: against = [{'bill': voucher id, 'amount': x}].
    Each amount must fit what is still due on that bill and, together, the payment."""
    if not against:
        return []
    bills, pays = _movements(party, side)
    if payment.id not in pays:
        raise ValidationError("That payment isn't on this party's account.")
    # what is due on each bill before this payment (the payment itself not counted)
    BillAllocation.objects.filter(payment=payment).delete()
    others = {v: p for v, p in pays.items() if v != payment.id}
    paid, _ = _settle(party, bills, others)
    due = {v: b['amount'] - paid[v] for v, b in bills.items()}
    total, made = ZERO, []
    for a in against:
        bid, amt = int(a['bill']), Decimal(str(a['amount']))
        if amt <= 0:
            continue
        if bid not in bills:
            raise ValidationError(f"Bill #{bid} isn't an open bill of {party.name}.")
        if amt > due.get(bid, ZERO):
            raise ValidationError(f"Bill #{bid} has only ₹{due.get(bid, ZERO):,.2f} due.")
        total += amt
        made.append(BillAllocation(party=party, payment=payment, bill_id=bid, amount=amt, created_by=user))
    if total > pays[payment.id]['amount']:
        raise ValidationError(f"Set against ₹{total:,.2f} but the payment is ₹{pays[payment.id]['amount']:,.2f}.")
    return BillAllocation.objects.bulk_create(made)


def credit_problem(party, more):
    """Why a new credit sale of `more` would break the party's credit terms, or None."""
    if party.credit_limit is None:
        return None
    owing = open_items(party, 'receivable')['total']
    if owing + Decimal(str(more)) > party.credit_limit:
        return (f"{party.name} would owe ₹{owing + Decimal(str(more)):,.0f}, over their credit limit of "
                f"₹{party.credit_limit:,.0f} (owes ₹{owing:,.0f} now).")
    return None


def check_credit(party, more, allow_over=False):
    """Raise if the sale takes the party over their credit limit, unless the owner allowed it."""
    problem = credit_problem(party, more)
    if problem and not allow_over:
        raise ValidationError(problem + " Only the owner can allow it.")
    return problem


def statement_text(party, *, business_name, reminder=False, as_of=None):
    """WhatsApp text: each open bill with what is due, and the total."""
    o = open_items(party, 'receivable', upto=as_of)
    lines = [f"*{business_name}*", f"Namaste {party.name},"]
    if reminder:
        lines.append("A reminder of the bills still open:")
    else:
        lines.append(f"Your statement as of {as_of or timezone.localdate():%d %b %Y}:")
    for b in o['bills']:
        part = f" (₹{b['paid']:,.0f} paid)" if b['paid'] else ""
        lines.append(f"• {b['date']} — ₹{b['due']:,.0f} due{part}")
    if o['advance']:
        lines.append(f"Advance with us: ₹{o['advance']:,.0f}")
    lines.append(f"*Total due: ₹{o['total']:,.0f}*")
    lines.append("Thank you!")
    return "\n".join(lines)
