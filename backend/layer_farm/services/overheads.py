"""Overhead sharing for Layer: what the accounting core's month-end allocation needs from this app — the
switch it follows and the three things a cost can be shared by. Waiting, preview, running and the journals
themselves are in accounting/services/allocation.py; the functions here are that service for `layer`."""
import datetime
from decimal import Decimal

from django.db.models import Sum

from accounting.services import allocation
from accounting.services.allocation import month_bounds, share  # noqa: F401
from core import app_settings

from ..models import BUSINESS, LayerFlock
from .core import flock_centre

SETTING = 'layer_overhead_rules'


def sharing_from():
    """The day sharing was switched on (None while it is off). Only expenses from that day are shared."""
    if not app_settings.get(SETTING):
        return None
    return app_settings.changed_on(SETTING) or datetime.date.min


def waits_for_month_end(code, day):
    return allocation.waits_for_month_end(BUSINESS, code, day)


def eligible_heads():
    return allocation.eligible_heads(BUSINESS)


def waiting_now():
    return allocation.waiting_now(BUSINESS)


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


def _per_flock(measure):
    """A base for the core: {flock's cost centre: measure(flock, first, last)}, flocks with nothing left out."""
    def base(first, last):
        out = {}
        for f in LayerFlock.objects.filter(placement_date__lte=last).order_by('placement_date', 'id'):
            v = measure(f, first, last)
            if v > 0:
                out[f.cost_centre() or flock_centre(f)] = v
        return out
    return base


def _entered(field):
    def measure(flock, first, last):
        return Decimal(flock.daily_entries.filter(date__gte=first, date__lte=last).aggregate(t=Sum(field))['t'] or 0)
    return measure


def register():
    allocation.register(BUSINESS, enabled_from=sharing_from, source_module='layer.overhead',
                        split_before='flock by flock')
    allocation.register_base(BUSINESS, 'BIRD_DAYS', 'Bird-days (birds kept each day)', _per_flock(_bird_days))
    allocation.register_base(BUSINESS, 'EGGS', 'Eggs laid', _per_flock(_entered('eggs')))
    allocation.register_base(BUSINESS, 'FEED_KG', 'Feed eaten (kg)', _per_flock(_entered('feed_kg')))


# ───────────────────── the core's answers, in flocks ─────────────────────

def bases(method, first, last):
    return allocation.bases(BUSINESS, method, first, last)


def preview(month):
    p = allocation.preview(BUSINESS, month)
    p['heads'] = [{'code': h['code'], 'name': h['name'], 'method': h['base'], 'method_label': h['base_label'],
                   'waiting': h['waiting'], 'can_share': h['can_share'], 'reason': h['reason'],
                   'rows': [{'flock': int(r['centre'].source_ref), 'name': r['name'], 'base': r['base'], 'amount': r['amount']}
                            for r in h['rows']]}
                  for h in p['heads']]
    return p


def run(month, user=None):
    return allocation.run(BUSINESS, month, user=user)
