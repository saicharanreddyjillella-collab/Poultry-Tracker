from decimal import Decimal
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import LayerFlock, FlockCost


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_summary(request, flock_id):
    """The headline per-flock picture: cost accumulated (by category) vs egg
    output + revenue, and where the flock stands."""
    f = LayerFlock.objects.select_related('farm').get(id=flock_id)

    # Cost by category
    by_cat = {}
    for c in f.costs.all():
        by_cat[c.category] = by_cat.get(c.category, Decimal('0')) + c.amount
    cost_lines = [{'category': k, 'amount': v} for k, v in sorted(by_cat.items(), key=lambda x: -x[1])]

    total_cost = f.total_cost
    revenue = f.egg_revenue
    total_eggs = f.total_eggs
    live = f.live_birds
    laying_pct = round((total_eggs / (live * max(1, f.age_days))) * 100, 1) if live > 0 and f.age_days > 0 else 0
    cost_per_egg = round(float(total_cost) / total_eggs, 2) if total_eggs > 0 else None

    return Response({
        'flock_id': f.id, 'flock_name': f.name, 'farm_name': f.farm.name,
        'placement_date': f.placement_date, 'age_days': f.age_days,
        'bird_count': f.bird_count, 'live_birds': live,
        'total_mortality': f.total_mortality, 'total_culls': f.total_culls,
        'cost_lines': cost_lines, 'total_cost': total_cost,
        'total_eggs': total_eggs, 'eggs_sold': f.eggs_sold,
        'egg_stock': f.egg_stock, 'egg_revenue': revenue,
        'net_position': revenue - total_cost,
        'cost_per_egg': cost_per_egg,
        'status': f.status,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard(request):
    """Overview across all layer flocks, plus today's picture: which flocks still need
    today's entry, eggs and laying % today, and the last 14 days of eggs."""
    from datetime import timedelta
    from django.db.models import Sum
    from django.utils import timezone
    from ..models import DailyEntry
    from ..models import Shed
    from ..serializers import by_shed
    today = timezone.localdate()
    split_on = by_shed()
    flocks = list(LayerFlock.objects.select_related('farm').prefetch_related('placements', 'shed_transfers').all())
    latest, todays = {}, {}
    for e in DailyEntry.objects.filter(flock__in=flocks).select_related('created_by').order_by('flock_id', '-date', '-id'):
        latest.setdefault(e.flock_id, e)
        if e.date == today:
            todays.setdefault(e.flock_id, []).append(e)
    shed_names = dict(Shed.objects.values_list('id', 'name'))
    who = lambda e: (e.created_by.get_full_name() or e.created_by.username) if e and e.created_by else None
    rows = []
    tot_cost = tot_rev = Decimal('0')
    tot_birds = eggs_today = due = done = 0
    for f in flocks:
        last = latest.get(f.id)
        live = f.live_birds
        active = f.status == 'ACTIVE'
        today_entries = todays.get(f.id, [])
        per_shed = f.shed_birds() if split_on else {}
        sheds = []
        if per_shed:
            entered = {e.shed_id: e for e in today_entries}
            for sid, n in sorted(per_shed.items(), key=lambda kv: shed_names.get(kv[0], '')):
                if n <= 0 and sid not in entered:
                    continue                      # emptied shed
                e = entered.get(sid)
                sheds.append({'shed': sid, 'name': shed_names.get(sid), 'live_birds': n, 'entry_today': bool(e),
                              'eggs_today': e.eggs if e else None, 'entered_by': who(e),
                              'laying_pct_today': round(e.eggs / n * 100, 1) if e and n > 0 else None})
            units, units_done = len(sheds), sum(1 for x in sheds if x['entry_today'])
        else:
            units, units_done = 1, 1 if today_entries else 0
        entry_today = units > 0 and units_done == units
        if active and f.placement_date < today:
            due += units
            done += units_done
        eggs_f = sum(e.eggs for e in today_entries) if today_entries else None
        lay_today = round(eggs_f / live * 100, 1) if eggs_f is not None and entry_today and live > 0 else None
        rows.append({
            'flock_id': f.id, 'flock_name': f.name, 'farm_name': f.farm.name, 'farm_code': f.farm.code,
            'status': f.status, 'age_days': f.age_days, 'age_weeks': f.age_days // 7, 'live_birds': live,
            'total_cost': f.total_cost, 'egg_revenue': f.egg_revenue,
            'net_position': f.egg_revenue - f.total_cost,
            'egg_stock': f.egg_stock,
            'entry_today': entry_today, 'sheds': sheds,
            'entries_today': {'done': units_done, 'due': units},
            'last_entry': str(last.date) if last else None, 'last_entry_by': who(last),
            'eggs_today': eggs_f, 'laying_pct_today': lay_today,
        })
        tot_cost += f.total_cost
        tot_rev += f.egg_revenue
        if active:
            tot_birds += live
            eggs_today += eggs_f or 0
    start = today - timedelta(days=13)
    per_day = dict(DailyEntry.objects.filter(date__gte=start, date__lte=today)
                   .values_list('date').annotate(t=Sum('eggs')))
    trend = [per_day.get(start + timedelta(days=i), 0) for i in range(14)]
    stock_by_grade = []
    from core import app_settings
    grading = bool(app_settings.get('layer_egg_grading'))
    if grading:
        from ..models import EggGrade
        tot = {}
        for f in flocks:
            if f.status == 'ACTIVE':
                for k, n in f.egg_stock_by_grade().items():
                    tot[k] = tot.get(k, 0) + n
        names = {g.id: g.name for g in EggGrade.objects.all()}
        order = {g.id: (g.sort_order, g.name) for g in EggGrade.objects.all()}
        stock_by_grade = [{'grade': k, 'name': names.get(k, 'Ungraded'), 'eggs': n}
                          for k, n in sorted(tot.items(), key=lambda kv: order.get(kv[0], (9999, '')))
                          if n]
    return Response({
        'flocks': rows,
        'egg_grading': grading, 'egg_stock_by_grade': stock_by_grade,
        'total_cost': tot_cost, 'total_revenue': tot_rev,
        'net_position': tot_rev - tot_cost, 'active_birds': tot_birds,
        'today': str(today), 'eggs_today': eggs_today,
        'laying_pct_today': round(eggs_today / tot_birds * 100, 1) if tot_birds and due and done == due else None,
        'entries_today': {'done': done, 'due': due}, 'track_by_shed': split_on,
        'egg_stock': sum(r['egg_stock'] for r in rows if r['status'] == 'ACTIVE'),
        'trend_eggs': trend,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_production(request, flock_id):
    """Daily production analytics for a flock: per-day laying %, feed per egg,
    cumulative eggs, plus period totals. Drives the production curve."""
    from datetime import date as date_cls
    from django.db.models import Sum
    f = LayerFlock.objects.get(id=flock_id)
    shed = request.query_params.get('shed')
    qs = f.daily_entries.all()
    if shed:
        qs = qs.filter(shed_id=shed)
    # One row per day: a flock split across sheds adds its sheds' entries together.
    days = qs.values('date').annotate(eggs=Sum('eggs'), broken=Sum('broken'), feed_kg=Sum('feed_kg'),
                                      mortality=Sum('mortality'), culls=Sum('culls')).order_by('date')
    if shed:
        start = next((p.birds for p in f.placements.all() if str(p.shed_id) == shed), 0)
        moves = sorted(((t.date, t.birds if str(t.to_shed_id) == shed else -t.birds)
                        for t in f.shed_transfers.all() if shed in (str(t.to_shed_id), str(t.from_shed_id))))
    else:
        start, moves = f.bird_count, []

    rows = []
    cum_eggs = 0
    cum_feed = Decimal('0')
    cum_lost = 0
    for e in days:
        cum_lost += (e['mortality'] or 0) + (e['culls'] or 0)
        live_today = start + sum(n for d, n in moves if d <= e['date']) - cum_lost
        eggs = e['eggs'] or 0
        feed = e['feed_kg'] or Decimal('0')
        cum_eggs += eggs
        cum_feed += feed
        rows.append({
            'date': str(e['date']), 'day': (e['date'] - f.placement_date).days,
            'eggs': eggs, 'broken': e['broken'] or 0, 'feed_kg': float(feed),
            'mortality': e['mortality'] or 0, 'culls': e['culls'] or 0,
            'live_birds': live_today,
            'laying_pct': round(eggs / live_today * 100, 1) if live_today > 0 else 0,
            'feed_per_egg_g': round(float(feed) * 1000 / eggs, 1) if eggs > 0 else None,
            'cumulative_eggs': cum_eggs,
        })

    total_eggs = cum_eggs
    total_feed = cum_feed
    avg_lay = round(sum(r['laying_pct'] for r in rows) / len(rows), 1) if rows else 0
    feed_per_egg = round(float(total_feed) * 1000 / total_eggs, 1) if total_eggs > 0 else None

    return Response({
        'flock_id': f.id, 'flock_name': f.name,
        'rows': rows,
        'total_eggs': total_eggs, 'total_feed_kg': float(total_feed),
        'avg_laying_pct': avg_lay, 'feed_per_egg_g': feed_per_egg,
        'peak_laying_pct': max((r['laying_pct'] for r in rows), default=0),
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def feed_stock(request):
    """Feed on hand per finished-feed item = produced - sent to flocks."""
    from django.db.models import Sum
    from inventory.models import Item
    from ..models import FeedBatch, FeedToFlock
    rows = []
    for it in Item.objects.filter(business='layer', kind='FINISHED', active=True):
        produced = FeedBatch.objects.filter(feed_item=it).exclude(voucher__is_reversed=True).aggregate(t=Sum('output_kg'))['t'] or Decimal('0')
        sent = FeedToFlock.objects.filter(feed_item=it).exclude(voucher__is_reversed=True).aggregate(t=Sum('qty_kg'))['t'] or Decimal('0')
        rows.append({'item_id': it.id, 'name': it.name,
                     'produced_kg': float(produced), 'sent_kg': float(sent),
                     'on_hand_kg': float(produced - sent)})
    return Response({'rows': rows})
