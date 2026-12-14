from datetime import date
from decimal import Decimal

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import LayerFarm, LayerFlock
from ..flock_report import COST_LINES, INCOME_LINES, farm_report, flock_report, line_entries
from ..production import COST_NAMES, production_summary
from ..alerts import dashboard_alerts, stock_alerts


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_summary(request, flock_id):
    """The headline per-flock picture, the same formula as the P&L: what the flock earned (its
    sales) less what it cost (chicks, feed and medicine it used, its share of expenses), all read
    from its cost centre in the books."""
    f = LayerFlock.objects.select_related('farm').get(id=flock_id)

    lines = f.cost_lines()
    cost_lines = [{'category': COST_NAMES.get(x['code'], x['name']), 'code': x['code'], 'amount': x['amount']}
                  for x in lines if x['type'] == 'EXPENSE']
    total_cost = sum((x['amount'] for x in cost_lines), Decimal('0'))
    revenue = sum((x['amount'] for x in lines if x['type'] == 'INCOME'), Decimal('0'))
    total_eggs = f.total_eggs
    live = f.live_birds
    cost_per_egg = round(float(total_cost) / total_eggs, 2) if total_eggs > 0 else None

    return Response({
        'flock_id': f.id, 'flock_name': f.name, 'farm_name': f.farm.name,
        'placement_date': f.placement_date, 'age_days': f.age_days,
        'bird_count': f.bird_count, 'live_birds': live,
        'total_mortality': f.total_mortality, 'total_culls': f.total_culls,
        'cost_lines': cost_lines, 'total_cost': total_cost,
        'total_eggs': total_eggs, 'eggs_sold': f.eggs_sold,
        'egg_stock': f.egg_stock, 'egg_revenue': f.egg_revenue, 'income': revenue,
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
        lines = f.cost_lines()                       # the flock's cost centre: what it earned and cost
        income = sum((x['amount'] for x in lines if x['type'] == 'INCOME'), Decimal('0'))
        cost = sum((x['amount'] for x in lines if x['type'] == 'EXPENSE'), Decimal('0'))
        rows.append({
            'flock_id': f.id, 'flock_name': f.name, 'farm_name': f.farm.name, 'farm_code': f.farm.code,
            'status': f.status, 'age_days': f.age_days, 'age_weeks': f.age_days // 7, 'live_birds': live,
            'total_cost': cost, 'egg_revenue': f.egg_revenue, 'income': income,
            'net_position': income - cost,
            'egg_stock': f.egg_stock,
            'entry_today': entry_today, 'sheds': sheds,
            'entries_today': {'done': units_done, 'due': units},
            'last_entry': str(last.date) if last else None, 'last_entry_by': who(last),
            'eggs_today': eggs_f, 'laying_pct_today': lay_today,
        })
        tot_cost += cost
        tot_rev += income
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
        'alerts': dashboard_alerts(flocks, today, split_on) + stock_alerts(),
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
    """Production of a flock (or one of its sheds with ?shed=); the figures are worked out in
    production.production_summary so the close-out report reads the same numbers."""
    f = LayerFlock.objects.get(id=flock_id)
    return Response(production_summary(f, request.query_params.get('shed')))


def _report_dates(request):
    """(as_of, period or None) from ?as_of=&from=&to=. A period without an end runs to the report date."""
    today = timezone.localdate()

    def day(name, default=None):
        raw = request.query_params.get(name)
        if not raw:
            return default
        try:
            return date.fromisoformat(raw)
        except ValueError:
            raise ValidationError({'detail': 'Enter dates as YYYY-MM-DD.'})

    as_of = day('as_of', today)
    if as_of > today:
        raise ValidationError({'detail': 'The report date cannot be in the future.'})
    start = day('from')
    if start is None:
        return as_of, None
    end = day('to', as_of)
    if start > end:
        raise ValidationError({'detail': 'The period must start on or before it ends.'})
    if end > as_of:
        raise ValidationError({'detail': 'The period must end on or before the report date.'})
    return as_of, (start, end)


def _flock_for_report(flock_id, as_of):
    f = LayerFlock.objects.select_related('farm').filter(id=flock_id).first()
    if f is None:
        raise NotFound('Not found')
    if as_of < f.placement_date:
        raise ValidationError({'detail': f'{f.name} was placed on {f.placement_date:%d %b %Y}.'})
    return f


def _farm_flocks(request):
    """(farm or None for all, its flocks) from ?farm=."""
    flocks = LayerFlock.objects.select_related('farm').order_by('placement_date', 'id')
    raw = request.query_params.get('farm')
    if not raw:
        return None, list(flocks)
    farm = LayerFarm.objects.filter(id=raw).first() if raw.isdigit() else None
    if farm is None:
        raise NotFound('Not found')
    return farm, list(flocks.filter(farm=farm))


def _entries(request, flocks, as_of, period):
    line = request.query_params.get('line')
    if line not in dict(COST_LINES + INCOME_LINES):
        raise ValidationError({'detail': 'Pick a cost or income line.'})
    return Response(line_entries(flocks, line, as_of, period))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_report_view(request, flock_id):
    """The flock report on any date (?as_of=), with a column for a period (?from=&to=)."""
    as_of, period = _report_dates(request)
    return Response(flock_report(_flock_for_report(flock_id, as_of), as_of, period))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def flock_report_entries(request, flock_id):
    """The entries behind one line of a flock's report (?line=)."""
    as_of, period = _report_dates(request)
    return _entries(request, [_flock_for_report(flock_id, as_of)], as_of, period)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def farm_report_view(request):
    """The same report added up for a farm (?farm=), or every farm."""
    as_of, period = _report_dates(request)
    farm, flocks = _farm_flocks(request)
    return Response(farm_report(flocks, farm, as_of, period))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def farm_report_entries(request):
    as_of, period = _report_dates(request)
    return _entries(request, _farm_flocks(request)[1], as_of, period)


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
