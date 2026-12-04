"""Drop alerts for Today: a flock (or shed) whose latest day is off its own recent run.

Margins come from Layer Settings → Alerts; 0 turns that alert off.
- Laying drop: laying % on the latest day this many points below the average of the 7 days before
  it. Two days running is shown as urgent.
- Deaths: deaths + culls on the latest day above this % of the birds that started the day.
- Feed intake drop: feed per bird on the latest day this % below the average of the 7 days before.
Only the latest day counts, and only if it is today or yesterday: an old dip is not news.
"""
from datetime import timedelta

from core import app_settings

from .production import daily_rows

BASELINE_DAYS = 7
MIN_BASELINE = 3          # fewer earlier days than this and there is nothing to compare with


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def _baseline(rows, i, key):
    """Average of `key` over the up-to-7 entered days in the week before row i."""
    day = rows[i]['_date']
    xs = [r[key] for r in rows[:i] if r[key] is not None and day - timedelta(days=BASELINE_DAYS) <= r['_date'] < day]
    return _avg(xs) if len(xs) >= MIN_BASELINE else None


def _laying_drop(rows, i):
    base = _baseline(rows, i, 'laying_pct')
    return (base - rows[i]['laying_pct'], base) if base is not None else (None, None)


def alerts_for(f, today, shed=None, label=None):
    margin_lay = float(app_settings.get('layer_alert_laying_drop') or 0)
    margin_dead = float(app_settings.get('layer_alert_mortality_pct') or 0)
    margin_feed = float(app_settings.get('layer_alert_feed_drop_pct') or 0)
    rows, _ = daily_rows(f, shed, since=today - timedelta(days=BASELINE_DAYS + 2))
    if not rows or rows[-1]['_date'] < today - timedelta(days=1):
        return []
    i = len(rows) - 1
    last = rows[i]
    name = label or f.name
    when = 'today' if last['_date'] == today else 'yesterday'
    base = {'flock_id': f.id, 'flock_name': f.name, 'shed': shed, 'name': name, 'date': last['date']}
    out = []

    if margin_lay > 0:
        drop, avg = _laying_drop(rows, i)
        if drop is not None and drop >= margin_lay:
            prev_drop = None
            if i > 0 and rows[i - 1]['_date'] == last['_date'] - timedelta(days=1):
                prev_drop, _ = _laying_drop(rows, i - 1)
            running = prev_drop is not None and prev_drop >= margin_lay
            out.append({**base, 'kind': 'laying', 'level': 'danger' if running else 'warn',
                        'message': f"{name}: laying {last['laying_pct']}% {when}, {drop:.1f} points below the "
                                   f"last 7 days ({avg:.1f}%)" + (' — 2 days running' if running else '') + '.'})

    if margin_dead > 0 and last['_live_start'] > 0:
        lost = last['mortality'] + last['culls']
        pct = lost / last['_live_start'] * 100
        if pct > margin_dead:
            plural = '' if lost == 1 else 's'
            what = (f"{lost} bird{plural} died {when}" if not last['culls'] else
                    f"{lost} bird{plural} lost {when} ({last['mortality']} died + {last['culls']} culled)")
            out.append({**base, 'kind': 'deaths', 'level': 'danger',
                        'message': f"{name}: {what} ({pct:.2f}% of the flock; alert above {margin_dead:g}%)."})

    if margin_feed > 0 and last['feed_per_bird_g'] is not None:
        avg = _baseline(rows, i, 'feed_per_bird_g')
        if avg:
            drop = (avg - last['feed_per_bird_g']) / avg * 100
            if drop >= margin_feed:
                out.append({**base, 'kind': 'feed', 'level': 'warn',
                            'message': f"{name}: feed {last['feed_per_bird_g']:g} g a bird {when}, {drop:.0f}% below "
                                       f"the last 7 days ({avg:.1f} g)."})
    return out


def dashboard_alerts(flocks, today, split_on):
    """Alerts for every active flock; per shed when the flock is tracked by shed."""
    from .models import Shed
    names = dict(Shed.objects.values_list('id', 'name'))
    out = []
    for f in flocks:
        if f.status != 'ACTIVE':
            continue
        sheds = {sid: n for sid, n in (f.shed_birds() if split_on else {}).items() if n > 0}
        if sheds:
            for sid in sheds:
                out += alerts_for(f, today, shed=sid, label=f"{f.name} · {names.get(sid, 'shed')}")
        else:
            out += alerts_for(f, today)
    order = {'danger': 0, 'warn': 1}
    return sorted(out, key=lambda a: (order[a['level']], a['name']))


def stock_alerts():
    """Feed, medicine and other stock at or below its reorder level (C11)."""
    from inventory.services import low_stock
    return [{'flock_id': None, 'flock_name': None, 'shed': None, 'name': r['name'], 'date': None,
             'kind': 'stock', 'level': 'warn',
             'message': f"{r['name']}: {_n(r['qty'])} {r['unit']} left — reorder level {_n(r['reorder_level'])} {r['unit']}."}
            for r in low_stock('layer')]


def _n(d):
    """8.000 → 8, 2.500 → 2.5"""
    return f"{d.normalize():f}"
