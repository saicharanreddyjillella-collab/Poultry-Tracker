"""Sharing costs across cost centres at month end.

A cost posted for a business as a whole (no cost centre) on a ledger with an AllocationRule waits, and at
month end one journal per ledger moves each centre's share onto it: the ledger is debited once per centre
(tagged) and credited once untagged, so the business's profit doesn't move; only who carries the cost does.
What is waiting is simply the ledger's untagged entries for the month, so running a month again shares only
what has come in since, and undoing a run puts the cost back among the shared costs.

What a cost is shared *by* is the app's to know. It registers its business here (`register`) and each base
it offers (`register_base`)."""
import calendar
import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import Account, AllocationRule, AllocationRun, Entry
from .posting import post_voucher, reverse_voucher

ZERO = Decimal('0')
_BUSINESSES = {}
_BASES = {}


def register(business, *, enabled_from, source_module, split_before='when its bills were entered'):
    """`enabled_from()` gives the day sharing was switched on for the business, or None while it is off.
    `source_module` is stamped on the business's run vouchers. `split_before` finishes the refusal for a
    month from before sharing began: "<month> was already split …"."""
    _BUSINESSES[business] = {'enabled_from': enabled_from, 'source_module': source_module, 'split_before': split_before}


def register_base(business, key, label, fn):
    """`fn(first, last)` gives {cost centre: weight} for the centres with something on the base in those days."""
    _BASES.setdefault(business, {})[key] = (label, fn)


def base_choices(business):
    return [(k, label) for k, (label, _) in _BASES.get(business, {}).items()]


def base_label(business, key):
    found = _BASES.get(business, {}).get(key)
    return found[0] if found else key


def bases(business, key, first, last):
    return _BASES[business][key][1](first, last)


def sharing_from(business):
    reg = _BUSINESSES.get(business)
    return reg['enabled_from']() if reg else None


def waits_for_month_end(business, code, day):
    """True when a cost on this ledger, dated `day`, is left for the month-end run."""
    since = sharing_from(business)
    return bool(since and day >= since and AllocationRule.objects.filter(business=business, account_code=code).exists())


def eligible_heads(business):
    """Ledgers a rule can be set for: running costs, not purchases or charges that net to nothing."""
    return Account.objects.filter(type='EXPENSE', pnl_group='OPEX', active=True,
                                  business__in=[business, 'common']).order_by('name')


def month_bounds(month):
    """(first day, last day) of a month given as 'YYYY-MM' or a date."""
    if isinstance(month, str):
        try:
            y, m = month.split('-')
            month = datetime.date(int(y), int(m), 1)
        except (ValueError, TypeError):
            raise ValidationError("Enter the month as YYYY-MM.")
    first = month.replace(day=1)
    return first, first.replace(day=calendar.monthrange(first.year, first.month)[1])


def check_month(business, month):
    """(first, last) of a month that may be shared, or a plain-words refusal."""
    since = sharing_from(business)
    if since is None:
        raise ValidationError("Share overheads is switched off (Settings).")
    first, last = month_bounds(month)
    if last >= timezone.localdate():
        raise ValidationError(f"{first:%B %Y} isn't over yet. Share it after {last:%d %b}.")
    if last < since:
        raise ValidationError(f"Sharing starts from {since:%d %b %Y}; {first:%B %Y} was already split {_BUSINESSES[business]['split_before']}.")
    from . import assets                      # depreciation, if it is shared, has to be posted first
    assets.check_ready_for_sharing(business, first)
    return first, last


def waiting(business, code, first, last):
    """What is waiting to be shared on a ledger in a month: its untagged entries, from the day sharing began."""
    since = sharing_from(business)
    qs = Entry.objects.filter(account__code=code, cost_centre__isnull=True, voucher__business=business,
                              voucher__is_reversed=False, voucher__reverses__isnull=True,
                              voucher__date__gte=max(first, since) if since else first, voucher__date__lte=last)
    agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
    return (agg['d'] or ZERO) - (agg['c'] or ZERO)


def waiting_now(business):
    """[(code, name, amount)] for ledgers with a rule that have money waiting today, this month included."""
    since = sharing_from(business)
    if not since:
        return []
    out = []
    for r in AllocationRule.objects.filter(business=business):
        amount = waiting(business, r.account_code, since, timezone.localdate())
        if amount > 0:
            out.append((r.account_code, _name(r.account_code), amount))
    return out


def waiting_before(business, day):
    """Waiting amount of all ledgers with a rule, for everything before `day` (earlier months not yet shared)."""
    since = sharing_from(business)
    if not since or since >= day:
        return ZERO
    return sum((waiting(business, r.account_code, since, day - datetime.timedelta(days=1))
                for r in AllocationRule.objects.filter(business=business)), ZERO)


def _name(code):
    return Account.objects.filter(code=code).values_list('name', flat=True).first() or code


def share(amount, weights, tie=str):
    """Split `amount` by weight to the paisa, largest remainder first (ties in the order of `tie(key)`), so
    the parts add up exactly. {key: weight} -> {key: amount}."""
    total = sum(weights.values())
    cents = int((Decimal(amount) * 100).to_integral_value())
    exact = {k: Decimal(cents) * w / total for k, w in weights.items()}
    parts = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: (-(exact[k] - parts[k]), tie(k)))[:cents - sum(parts.values())]:
        parts[k] += 1
    return {k: Decimal(v) / 100 for k, v in parts.items()}


# ───────────────────── preview, run, undo ─────────────────────

def _head(rule, first, last):
    business = rule.business
    label = base_label(business, rule.base)
    out = {'code': rule.account_code, 'name': _name(rule.account_code), 'base': rule.base, 'base_label': label,
           'waiting': waiting(business, rule.account_code, first, last), 'can_share': False, 'reason': '', 'rows': []}
    if out['waiting'] < 0:
        out['reason'] = (f"₹{-out['waiting']:,.2f} more has been shared than the bills now come to (a bill was undone "
                         f"after sharing). Undo {first:%B}'s share of {out['name']} below, then share the month again.")
        return out
    if out['waiting'] == 0:
        out['reason'] = 'Nothing is waiting.'
        return out
    base = bases(business, rule.base, first, last)
    if not base:
        out['reason'] = f"No {label.split(' (')[0].lower()} recorded in {first:%B %Y}, so it can't be shared by that."
        return out
    # Ties go by the app's own record number, so the odd paisa doesn't depend on when a centre was made.
    parts = share(out['waiting'], base, tie=lambda c: c.source_ref or str(c.id))
    out['rows'] = [{'centre': c, 'name': c.name, 'base': w, 'amount': parts[c]} for c, w in base.items()
                   if parts[c] > 0]
    out['can_share'] = True
    return out


def preview(business, month):
    first, last = check_month(business, month)
    heads = [_head(r, first, last) for r in AllocationRule.objects.filter(business=business)]
    return {'month': str(first), 'heads': heads,
            'total': sum((h['waiting'] for h in heads if h['can_share']), ZERO)}


def run(business, month, user=None):
    """Share every ledger with a rule for the month. Returns (runs made, skipped); ledgers that can't be
    shared are left waiting and named in `skipped`."""
    first, last = check_month(business, month)
    made, skipped = [], []
    with transaction.atomic():
        # Lock the rules so two runs at the same moment can't share the same money twice.
        rules = list(AllocationRule.objects.select_for_update().filter(business=business).order_by('account_code'))
        for rule in rules:
            h = _head(rule, first, last)
            if not h['can_share']:
                if h['waiting'] > 0:
                    skipped.append({'code': h['code'], 'name': h['name'], 'reason': h['reason']})
                continue
            v = post_voucher(
                date=last, vtype='JOURNAL', business=business,
                source_module=_BUSINESSES[business]['source_module'], user=user,
                narration=f"{h['name']} for {first:%B %Y} shared by {h['base_label'].split(' (')[0].lower()}",
                lines=[{'account': rule.account_code, 'debit': r['amount'], 'cost_centre': r['centre']}
                       for r in h['rows']] + [{'account': rule.account_code, 'credit': h['waiting']}])
            made.append(AllocationRun.objects.create(
                business=business, month=first, account_code=rule.account_code, base=rule.base,
                amount=h['waiting'], voucher=v, created_by=user,
                detail=[{'centre': r['centre'].id, 'ref': r['centre'].source_ref, 'name': r['name'],
                         'base': str(r['base']), 'amount': str(r['amount'])} for r in h['rows']]))
    return made, skipped


def undo(allocation_run, user=None):
    """Reverse a run's journal: the cost goes back to waiting."""
    if not allocation_run.voucher or allocation_run.voucher.is_reversed:
        raise ValidationError("This share has already been undone.")
    return reverse_voucher(allocation_run.voucher, user=user)
