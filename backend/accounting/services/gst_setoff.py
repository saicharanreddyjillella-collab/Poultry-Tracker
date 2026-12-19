"""GST month end: set input tax off against output tax, then pay what is left (C9).

The books hold the truth. Output tax sits on GSTOUT_* (credit balances = owed), input tax on GSTIN_* (debit balances =
credit in hand). A month's set-off is one journal dated the last day of the month: Dr output head / Cr input head,
worked out from the balances at that day in the order the law gives:
  IGST credit → IGST, then CGST, then SGST;  CGST credit → CGST, then IGST;  SGST credit → SGST, then IGST.
What is left on the output heads is what to pay (`pay`); input left is carried forward in the books by itself."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .. import gst
from ..models import Account, Business, Entry, GstSetOff
from .allocation import month_bounds
from .businesses import get as get_business
from .posting import CASH_BANK_GROUPS, in_group, post_voucher, reverse_voucher
from django.utils import timezone

ZERO = Decimal('0')
SOURCE = 'accounting.gst_setoff'
HEADS = ('cgst', 'sgst', 'igst')
# (input head, output heads it may pay, in the order the law gives)
ORDER = (('igst', ('igst', 'cgst', 'sgst')), ('cgst', ('cgst', 'igst')), ('sgst', ('sgst', 'igst')))


def balances(business, upto=None):
    """{'out': {head: owed}, 'in': {head: credit in hand}} from the books, up to a day (inclusive)."""
    codes = {**{gst.OUTPUT[h]: ('out', h) for h in HEADS}, **{gst.INPUT[h]: ('in', h) for h in HEADS}}
    qs = Entry.objects.filter(voucher__business=business, voucher__is_reversed=False, voucher__reverses__isnull=True,
                              account__code__in=codes)
    if upto:
        qs = qs.filter(voucher__date__lte=upto)
    out = {'out': {h: ZERO for h in HEADS}, 'in': {h: ZERO for h in HEADS}}
    for code, d, c in qs.values_list('account__code').annotate(d=Sum('debit'), c=Sum('credit')):
        side, head = codes[code]
        net = (d or ZERO) - (c or ZERO)
        out[side][head] += -net if side == 'out' else net
    return out


def plan(owed, credit):
    """The set-off: [(input head, output head, amount)] and what is left of each. Pure, so it is easy to check."""
    owed, credit = dict(owed), dict(credit)
    moves = []
    for src, targets in ORDER:
        for tgt in targets:
            amt = min(credit[src], owed[tgt])
            if amt > 0:
                moves.append((src, tgt, amt))
                credit[src] -= amt
                owed[tgt] -= amt
    return moves, owed, credit


def _figures(before, moves, owed, credit):
    return {'owed_before': {h: str(v) for h, v in before['out'].items()}, 'credit_before': {h: str(v) for h, v in before['in'].items()},
            'moves': [{'from': s, 'to': t, 'amount': str(a)} for s, t, a in moves],
            'to_pay': {h: str(v) for h, v in owed.items()}, 'carried_forward': {h: str(v) for h, v in credit.items()}}


def preview(business, month):
    first, last = month_bounds(month)
    if last >= timezone.localdate():
        raise ValidationError(f"{first:%B %Y} isn't over yet. Set off its GST after {last:%d %b}.")
    bal = balances(business, last)
    moves, owed, credit = plan(bal['out'], bal['in'])
    blocked = ''
    live = GstSetOff.objects.filter(business=business, voucher__is_reversed=False)
    if live.filter(month=first).exists():
        blocked = f"GST for {first:%B %Y} was already set off."
    elif live.filter(month__gt=first).exists():
        blocked = "A later month has been set off. Undo that first, so the months stay in order."
    elif not moves:
        blocked = f"Nothing to set off for {first:%B %Y}: no input tax in hand against tax owed."
    return {'month': str(first), 'moves': moves, 'owed_before': bal['out'], 'credit_before': bal['in'],
            'to_pay': owed, 'carried_forward': credit, 'blocked': blocked}


def run(business, month, user=None):
    first, last = month_bounds(month)
    ledgers = gst.ensure_ledgers()
    with transaction.atomic():
        # Take the business's row first: two requests together take turns, and the second finds the month done.
        Business.objects.select_for_update().get(code=business)
        p = preview(business, month)
        if p['blocked']:
            raise ValidationError(p['blocked'])
        lines = []
        for src, tgt, amt in p['moves']:
            lines.append({'account': ledgers[gst.OUTPUT[tgt]], 'debit': amt})
            lines.append({'account': ledgers[gst.INPUT[src]], 'credit': amt})
        v = post_voucher(date=last, vtype='JOURNAL', narration=f"GST set-off for {first:%B %Y}", business=business,
                         source_module=SOURCE, source_ref=str(first), user=user, lines=lines)
        return GstSetOff.objects.create(business=business, month=first, voucher=v, created_by=user,
                                        figures=_figures({'out': p['owed_before'], 'in': p['credit_before']},
                                                         p['moves'], p['to_pay'], p['carried_forward']))


def undo(setoff, user=None):
    """Only the latest month's set-off can be taken back."""
    with transaction.atomic():
        Business.objects.select_for_update().get(code=setoff.business)
        setoff.refresh_from_db()
        v = setoff.voucher
        if not v or v.is_reversed:
            raise ValidationError("This set-off has already been undone.")
        if GstSetOff.objects.filter(business=setoff.business, month__gt=setoff.month, voucher__is_reversed=False).exists():
            raise ValidationError("Undo the later months first: set-off is taken back from the latest month.")
        return reverse_voucher(v, user=user)


def payable(business, upto=None):
    """What is owed on each output head today."""
    return balances(business, upto)['out']


def pay(business, *, paid_from, on, amounts=None, user=None):
    """Pay GST: Dr each output head / Cr a cash or bank ledger. With no amounts, everything owed."""
    ledgers = gst.ensure_ledgers()
    if paid_from.business not in (business, 'common') or not in_group(paid_from, CASH_BANK_GROUPS):
        raise ValidationError("Pay GST from a cash or bank ledger of this business.")
    with transaction.atomic():
        Business.objects.select_for_update().get(code=business)
        owed = payable(business, on)
        amounts = {h: (amounts or {}).get(h) for h in HEADS}
        amounts = {h: owed[h] if v in (None, '') else Decimal(str(v)) for h, v in amounts.items()}
        lines = []
        for h in HEADS:
            amt = gst.money(amounts[h])
            if amt < 0 or amt > owed[h]:
                raise ValidationError(f"{h.upper()} owed is ₹{owed[h]}; you can't pay ₹{amt}.")
            if amt > 0:
                lines.append({'account': ledgers[gst.OUTPUT[h]], 'debit': amt})
        if not lines:
            raise ValidationError("There is no GST to pay.")
        lines.append({'account': paid_from, 'credit': sum(l['debit'] for l in lines)})
        return post_voucher(date=on, vtype='PAYMENT', narration="GST paid", business=business, source_module='accounting.gst_pay',
                            source_ref=str(on), user=user, lines=lines)
