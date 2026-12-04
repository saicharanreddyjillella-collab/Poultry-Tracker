"""Day-by-day production of a flock (or one of its sheds): shared by the production report and
the drop alerts, so both read the same numbers."""
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Avg, Sum
from django.utils import timezone

# Friendlier names for the flock's money lines (else the account's own name is shown).
COST_NAMES = {'CHICKPUR': 'Chicks', 'FEEDUSED': 'Feed', 'MEDUSED': 'Medicine, vaccine, premix', 'OTHERUSED': 'Other costs'}
INCOME_NAMES = {'CULLSALES': 'Spent hens', 'EGGSALES': 'Eggs'}


def daily_rows(f, shed=None, since=None):
    """([row per day], birds housed). A flock split across sheds adds its sheds' entries together;
    with `shed`, only that shed (its placement and moves in and out). `since` limits the rows
    returned, but bird counts still use the whole history."""
    shed = str(shed) if shed else None
    qs = f.daily_entries.all()
    if shed:
        qs = qs.filter(shed_id=shed)
    days = qs.values('date').annotate(eggs=Sum('eggs'), broken=Sum('broken'), feed_kg=Sum('feed_kg'),
                                      mortality=Sum('mortality'), culls=Sum('culls'),
                                      egg_weight_g=Avg('egg_weight_g')).order_by('date')
    if shed:
        start = next((p.birds for p in f.placements.all() if str(p.shed_id) == shed), 0)
        moves = sorted(((t.date, t.birds if str(t.to_shed_id) == shed else -t.birds)
                        for t in f.shed_transfers.all() if shed in (str(t.to_shed_id), str(t.from_shed_id))))
    else:
        start, moves = f.bird_count, []
    # Spent hens sold leave on the day of the sale (a reversed sale never happened). They are negative
    # moves, so they lower the live birds but never count as birds housed.
    sales = f.bird_sales.exclude(voucher__is_reversed=True)
    if shed:
        sales = sales.filter(shed_id=shed)
    moves = sorted(moves + [(b.date, -b.birds) for b in sales])
    housed = start + sum(n for _, n in moves if n > 0)          # birds that came into this flock/shed

    rows = []
    cum_eggs, cum_lost = 0, 0
    for e in days:
        live_start = start + sum(n for d, n in moves if d <= e['date']) - cum_lost
        lost = (e['mortality'] or 0) + (e['culls'] or 0)
        cum_lost += lost
        live_today = live_start - lost
        eggs = e['eggs'] or 0
        feed = e['feed_kg'] or Decimal('0')
        cum_eggs += eggs
        w = e['egg_weight_g']
        if since and e['date'] < since:
            continue
        rows.append({
            'date': str(e['date']), '_date': e['date'], 'day': f.age_on(e['date']), 'week': f.age_on(e['date']) // 7,
            'eggs': eggs, 'broken': e['broken'] or 0, 'feed_kg': float(feed),
            'mortality': e['mortality'] or 0, 'culls': e['culls'] or 0,
            'live_birds': live_today, '_live_start': live_start,
            'laying_pct': round(eggs / live_today * 100, 1) if live_today > 0 else 0,
            'feed_per_egg_g': round(float(feed) * 1000 / eggs, 1) if eggs > 0 else None,
            'feed_per_bird_g': round(float(feed) * 1000 / live_today, 1) if live_today > 0 else None,
            'egg_weight_g': round(float(w), 1) if w is not None else None,
            'cumulative_eggs': cum_eggs,
            'hen_housed_eggs': round(cum_eggs / housed, 1) if housed else None,
        })
    return rows, housed


def production_summary(f, shed=None):
    """Production of a flock (or one of its sheds): a row per day, a row per week of age, and period
    totals. Laying % is eggs per live bird-day; hen-housed eggs are eggs per bird placed; feed per
    dozen is kg per 12 eggs; egg weight is the average of the days weighed."""
    rows, housed = daily_rows(f, shed)
    cum_feed = round(sum(r['feed_kg'] for r in rows), 2)
    cum_eggs = rows[-1]['cumulative_eggs'] if rows else 0

    weeks = []
    for r in rows:
        if not weeks or weeks[-1]['week'] != r['week']:
            weeks.append({'week': r['week'], 'from': r['date'], 'to': r['date'], 'days': 0, 'eggs': 0,
                          'feed_kg': 0.0, 'mortality': 0, 'culls': 0, '_bird_days': 0, '_weights': [],
                          '_live_start': r['_live_start']})
        w = weeks[-1]
        w['to'] = r['date']
        w['days'] += 1
        w['eggs'] += r['eggs']
        w['feed_kg'] += r['feed_kg']
        w['mortality'] += r['mortality']
        w['culls'] += r['culls']
        w['_bird_days'] += r['live_birds']
        if r['egg_weight_g'] is not None:
            w['_weights'].append(r['egg_weight_g'])
        w['live_birds'] = r['live_birds']
        w['hen_housed_eggs'] = r['hen_housed_eggs']
    for w in weeks:
        bd, weights, ls = w.pop('_bird_days'), w.pop('_weights'), w.pop('_live_start')
        w['feed_kg'] = round(w['feed_kg'], 2)
        w['laying_pct'] = round(w['eggs'] / bd * 100, 1) if bd else 0
        w['feed_per_bird_g'] = round(w['feed_kg'] * 1000 / bd, 1) if bd else None
        w['feed_per_egg_g'] = round(w['feed_kg'] * 1000 / w['eggs'], 1) if w['eggs'] else None
        w['feed_per_dozen_kg'] = round(w['feed_kg'] * 12 / w['eggs'], 3) if w['eggs'] else None
        w['egg_weight_g'] = round(sum(weights) / len(weights), 1) if weights else None
        w['egg_mass_g'] = (round(w['laying_pct'] / 100 * w['egg_weight_g'], 1)
                           if w['egg_weight_g'] is not None else None)   # egg grams per bird per day
        w['mortality_pct'] = round((w['mortality'] + w['culls']) / ls * 100, 2) if ls else None
    for r in rows:
        r.pop('_live_start')
        r.pop('_date')

    total_feed = float(cum_feed)
    weighed = [r['egg_weight_g'] for r in rows if r['egg_weight_g'] is not None]
    return {
        'flock_id': f.id, 'flock_name': f.name, 'birds_housed': housed,
        'rows': rows, 'weeks': weeks,
        'total_eggs': cum_eggs, 'total_feed_kg': total_feed,
        'avg_laying_pct': round(sum(r['laying_pct'] for r in rows) / len(rows), 1) if rows else 0,
        'peak_laying_pct': max((r['laying_pct'] for r in rows), default=0),
        'peak_week': max(weeks, key=lambda w: w['laying_pct'])['week'] if weeks else None,
        'feed_per_egg_g': round(total_feed * 1000 / cum_eggs, 1) if cum_eggs else None,
        'feed_per_dozen_kg': round(total_feed * 12 / cum_eggs, 3) if cum_eggs else None,
        'hen_housed_eggs': round(cum_eggs / housed, 1) if housed else None,
        'avg_egg_weight_g': round(sum(weighed) / len(weighed), 1) if weighed else None,
    }


def _money(x):
    return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def flock_report(f):
    """The close-out picture of a flock: birds, eggs, feed and what it earned and cost, whole life
    to date (a closed flock's final report). Money is read from the flock's cost centre."""
    s = production_summary(f)
    housed = f.bird_count
    mortality, culls, sold, live = f.total_mortality, f.total_culls, f.birds_sold, f.live_birds
    total_eggs = s['total_eggs']
    broken = f.daily_entries.aggregate(b=Sum('broken'))['b'] or 0
    end = f.closed_on or timezone.localdate()

    lines = f.cost_lines()
    revenue_lines = [{'name': INCOME_NAMES.get(x['code'], x['name']), 'code': x['code'], 'amount': x['amount']}
                     for x in lines if x['type'] == 'INCOME']
    cost_lines = [{'name': COST_NAMES.get(x['code'], x['name']), 'code': x['code'], 'amount': x['amount']}
                  for x in lines if x['type'] == 'EXPENSE']
    revenue = sum((x['amount'] for x in revenue_lines), Decimal('0'))
    cost = sum((x['amount'] for x in cost_lines), Decimal('0'))
    profit = revenue - cost
    per_egg = (lambda v: _money(v / total_eggs) if total_eggs else None)
    return {
        'flock': {
            'id': f.id, 'name': f.name, 'farm_name': f.farm.name, 'status': f.status,
            'placement_date': f.placement_date, 'closed_on': f.closed_on,
            'age_at_placement_weeks': f.age_at_placement_weeks,
            'days_kept': (end - f.placement_date).days,
        },
        'birds': {
            'housed': housed, 'mortality': mortality, 'culls': culls, 'sold': sold, 'live': live,
            'mortality_pct': round(mortality / housed * 100, 2) if housed else None,
            'livability_pct': round((housed - mortality) / housed * 100, 1) if housed else None,
        },
        'eggs': {
            'total_eggs': total_eggs, 'broken': broken,
            'eggs_per_hen_housed': s['hen_housed_eggs'],
            'avg_laying_pct': s['avg_laying_pct'], 'peak_laying_pct': s['peak_laying_pct'],
            'peak_week': s['peak_week'], 'eggs_in_stock': f.egg_stock,
        },
        'feed': {
            'total_feed_kg': s['total_feed_kg'], 'feed_per_egg_g': s['feed_per_egg_g'],
            'feed_per_dozen_kg': s['feed_per_dozen_kg'],
        },
        'money': {
            'revenue_lines': revenue_lines, 'cost_lines': cost_lines,
            'revenue': revenue, 'cost': cost, 'profit': profit,
            'cost_per_egg': per_egg(cost), 'revenue_per_egg': per_egg(revenue), 'profit_per_egg': per_egg(profit),
            'profit_per_bird_housed': _money(profit / housed) if housed else None,
        },
    }
