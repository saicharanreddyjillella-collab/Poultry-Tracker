"""Overhead sharing (G3): shared costs — electricity, rent, fuel… — are posted for the farm as a whole
(no flock), and at month end one journal per head moves each flock's share onto the flock.

The journal debits the head once per flock (tagged to that flock's cost centre) and credits it once
untagged, so the business's profit doesn't move; only who carries the cost does. What is waiting is simply
the head's untagged entries for the month, so running a month again shares only what has come in since,
and undoing a run puts the cost back among the shared costs."""
import calendar
import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from accounting.models import Account, Entry
from accounting.services import post_voucher
from core import app_settings

from ..models import BUSINESS, DailyEntry, LayerFlock, OverheadRule, OverheadRun
from .core import flock_centre

SETTING = 'layer_overhead_rules'
METHODS = dict(OverheadRule.METHODS)
ZERO = Decimal('0')


def sharing_from():
    """The day sharing was switched on (None while it is off). Only expenses from that day are shared."""
    if not app_settings.get(SETTING):
        return None
    return app_settings.changed_on(SETTING) or datetime.date.min


def waits_for_month_end(code, day):
    """True when an expense of this head, dated `day`, is left for the month-end run instead of being split
    across the flocks on the spot."""
    since = sharing_from()
    return bool(since and day >= since and OverheadRule.objects.filter(account_code=code).exists())


def eligible_heads():
    """Expense heads a rule can be set for: running costs, not purchases or what flocks are charged."""
    return Account.objects.filter(type='EXPENSE', pnl_group='OPEX', active=True,
                                  business__in=[BUSINESS, 'common']).order_by('name')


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


def check_month(month):
    """(first, last) of a month that may be shared, or a plain-words refusal."""
    since = sharing_from()
    if since is None:
        raise ValidationError("Share overheads is switched off (Settings).")
    first, last = month_bounds(month)
    if last >= timezone.localdate():
        raise ValidationError(f"{first:%B %Y} isn't over yet. Share it after {last:%d %b}.")
    if last < since:
        raise ValidationError(f"Sharing starts from {since:%d %b %Y}; {first:%B %Y} was already split flock by flock.")
    return first, last


def waiting(code, first, last):
    """What is waiting to be shared for a head in a month: its untagged entries, from the day sharing began."""
    since = sharing_from()
    qs = Entry.objects.filter(account__code=code, cost_centre__isnull=True, voucher__business=BUSINESS,
                              voucher__is_reversed=False, voucher__reverses__isnull=True,
                              voucher__date__gte=max(first, since) if since else first, voucher__date__lte=last)
    agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
    return (agg['d'] or ZERO) - (agg['c'] or ZERO)


def waiting_now():
    """[(head name, amount)] for heads with a rule that have money waiting today, the current month included."""
    since = sharing_from()
    if not since:
        return []
    out = []
    for r in OverheadRule.objects.all():
        amount = waiting(r.account_code, since, timezone.localdate())
        if amount > 0:
            name = Account.objects.filter(code=r.account_code).values_list('name', flat=True).first()
            out.append((r.account_code, name or r.account_code, amount))
    return out


def waiting_before(day):
    """Waiting amount of all heads with a rule, for everything before `day` (earlier months not yet shared)."""
    since = sharing_from()
    if not since:
        return ZERO
    return sum((waiting(r.account_code, since, day - datetime.timedelta(days=1))
                for r in OverheadRule.objects.all()), ZERO) if since < day else ZERO


# ───────────────────── the bases ─────────────────────

def _bird_days(flock, first, last):
    """Birds kept each day of the month, added up: counted at the end of each day, from the placement day;
    deaths, culls and spent hens sold leave on the day they happen."""
    leaves = {}
    for e in flock.daily_entries.filter(date__lte=last):
        leaves[e.date] = leaves.get(e.date, 0) + e.mortality + e.culls
    for s in flock.bird_sales.exclude(voucher__is_reversed=True).filter(date__lte=last):
        leaves[s.date] = leaves.get(s.date, 0) + s.birds
    gone = sum(n for d, n in leaves.items() if d < first)
    total, day = 0, first
    while day <= last:
        gone += leaves.get(day, 0)
        if day >= flock.placement_date and not (flock.closed_on and day > flock.closed_on):
            total += max(flock.bird_count - gone, 0)
        day += datetime.timedelta(days=1)
    return Decimal(total)


def bases(method, first, last):
    """{flock: base} for flocks with something on the base in the month."""
    out = {}
    for f in LayerFlock.objects.filter(placement_date__lte=last).order_by('placement_date', 'id'):
        if method == 'BIRD_DAYS':
            v = _bird_days(f, first, last)
        else:
            field = 'eggs' if method == 'EGGS' else 'feed_kg'
            v = Decimal(f.daily_entries.filter(date__gte=first, date__lte=last).aggregate(t=Sum(field))['t'] or 0)
        if v > 0:
            out[f] = v
    return out


def share(amount, weights):
    """Split `amount` by weight to the paisa, largest remainder first, so the parts add up exactly.
    {key: weight} -> {key: amount}."""
    total = sum(weights.values())
    cents = int((Decimal(amount) * 100).to_integral_value())
    exact = {k: Decimal(cents) * w / total for k, w in weights.items()}
    parts = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: (-(exact[k] - parts[k]), str(k)))[:cents - sum(parts.values())]:
        parts[k] += 1
    return {k: Decimal(v) / 100 for k, v in parts.items()}


# ───────────────────── preview and run ─────────────────────

def _head(rule, first, last):
    acc = Account.objects.filter(code=rule.account_code).first()
    out = {'code': rule.account_code, 'name': acc.name if acc else rule.account_code, 'method': rule.method,
           'method_label': METHODS[rule.method], 'waiting': waiting(rule.account_code, first, last),
           'can_share': False, 'reason': '', 'rows': []}
    if out['waiting'] < 0:
        out['reason'] = (f"₹{-out['waiting']:,.2f} more has been shared than the bills now come to (a bill was undone "
                         f"after sharing). Undo {first:%B}'s share of {out['name']} below, then share the month again.")
        return out
    if out['waiting'] == 0:
        out['reason'] = 'Nothing is waiting.'
        return out
    base = bases(rule.method, first, last)
    if not base:
        out['reason'] = f"No {METHODS[rule.method].split(' (')[0].lower()} recorded in {first:%B %Y}, so it can't be shared by that."
        return out
    parts = share(out['waiting'], {f.id: w for f, w in base.items()})
    out['rows'] = [{'flock': f.id, 'name': f.name, 'base': w, 'amount': parts[f.id]} for f, w in base.items()
                   if parts[f.id] > 0]
    out['can_share'] = True
    return out


def preview(month):
    first, last = check_month(month)
    heads = [_head(r, first, last) for r in OverheadRule.objects.all()]
    return {'month': str(first), 'heads': heads,
            'total': sum((h['waiting'] for h in heads if h['can_share']), ZERO)}


def run(month, user=None):
    """Share every head with a rule for the month. Returns the runs made; heads that can't be shared are
    left waiting and named in `skipped`."""
    first, last = check_month(month)
    made, skipped = [], []
    with transaction.atomic():
        # Lock the rules so two runs at the same moment can't share the same money twice.
        rules = list(OverheadRule.objects.select_for_update().order_by('account_code'))
        for rule in rules:
            h = _head(rule, first, last)
            if not h['can_share']:
                if h['waiting'] > 0:
                    skipped.append({'code': h['code'], 'name': h['name'], 'reason': h['reason']})
                continue
            flocks = {f.id: f for f in LayerFlock.objects.filter(id__in=[r['flock'] for r in h['rows']])}
            v = post_voucher(
                date=last, vtype='JOURNAL', business=BUSINESS, source_module='layer.overhead', user=user,
                narration=f"{h['name']} for {first:%B %Y} shared by {h['method_label'].split(' (')[0].lower()}",
                lines=[{'account': rule.account_code, 'debit': r['amount'], 'cost_centre': flock_centre(flocks[r['flock']])}
                       for r in h['rows']] + [{'account': rule.account_code, 'credit': h['waiting']}])
            made.append(OverheadRun.objects.create(
                month=first, account_code=rule.account_code, method=rule.method, amount=h['waiting'], voucher=v,
                created_by=user, detail=[{'flock': r['flock'], 'name': r['name'], 'base': str(r['base']),
                                          'amount': str(r['amount'])} for r in h['rows']]))
    return made, skipped
