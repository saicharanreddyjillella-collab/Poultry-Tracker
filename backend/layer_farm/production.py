"""Day-by-day production of a flock (or one of its sheds): shared by the production report and
the drop alerts, so both read the same numbers."""
from decimal import Decimal

from django.db.models import Avg, Sum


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
