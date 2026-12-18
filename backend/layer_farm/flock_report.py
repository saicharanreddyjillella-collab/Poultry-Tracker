"""The flock report: one flock — or a whole farm — on any date, with figures to date and for a chosen period.

The money side (costs and income by line, received, due, profit, payback, stock value) is the accounting
core's cost-centre statement. Layer supplies what only it knows — birds, eggs, feed, grades and sheds —
through `LayerProvider`, and lays the statement out under the names the screens use."""
from datetime import timedelta
from decimal import Decimal

from accounting.models import ReportLine
from accounting.services import allocation, statement

from .models import BUSINESS, DailyEntryGrade, EggGrade, Expense, LayerFlock
from .production import daily_rows
from .services.core import flock_centre

ZERO = Decimal('0')
EGGS_PER_TRAY = 30
COST, INCOME = ReportLine.COST, ReportLine.INCOME


def _pct(part, whole, places=1):
    return round(part / whole * 100, places) if whole else None


# ───────────────────── what Layer tells the core ─────────────────────

class FlockProduction(statement.Production):
    """One flock's birds, eggs and feed up to `as_of`, read once."""

    def __init__(self, flock, as_of):
        self.flock, self.closed_on = flock, flock.closed_on
        rows, _ = daily_rows(flock)
        self.days = [r for r in rows if r['_date'] <= as_of]
        self.laying_from = next((r['_date'] for r in self.days if r['eggs'] > 0), None)
        live = [s for s in flock.bird_sales.all() if not (s.voucher_id and s.voucher.is_reversed)]
        self.bird_sales = [s for s in live if s.date <= as_of]
        self.egg_sales = list(flock.egg_sales.exclude(voucher__is_reversed=True).filter(date__lte=as_of))
        self.entries = list(flock.daily_entries.filter(date__lte=as_of))
        self.grades = list(DailyEntryGrade.objects.filter(entry__flock=flock, entry__date__lte=as_of)
                           .values_list('entry_id', 'entry__date', 'grade_id', 'eggs'))

    def week_on(self, day):
        return self.flock.age_on(day) // 7

    def window(self, start, end):
        f = self.flock
        inside = lambda d: d <= end and (start is None or d >= start)
        days = [r for r in self.days if inside(r['_date'])]
        laying = [r for r in days if self.laying_from and r['_date'] >= self.laying_from]
        upto = [r for r in self.days if r['_date'] <= end]
        sales = [s for s in self.egg_sales if inside(s.date)]
        all_sales = [s for s in self.egg_sales if s.date <= end]

        grades = {}
        for _, d, grade, eggs in self.grades:
            if inside(d):
                grades[grade] = grades.get(grade, 0) + eggs
        # Days entered without a split (before grading was switched on) get their own row, so the rows
        # add up to the good eggs laid.
        graded = {entry_id for entry_id, _, _, _ in self.grades}
        ungraded = sum(e.eggs - e.broken for e in self.entries if e.id not in graded and inside(e.date))
        if ungraded:
            grades[None] = ungraded

        placed = f.bird_count if f.placement_date <= end else 0
        laid = sum(r['eggs'] for r in days)
        return {
            'units': {'bird': placed, 'egg': laid},
            'produced': laid,
            'in_stock': (sum(r['eggs'] - r['broken'] for r in upto)
                         - int(sum((s.trays for s in all_sales), ZERO) * EGGS_PER_TRAY)),
            'sold_qty': int(sum((s.trays for s in sales), ZERO) * EGGS_PER_TRAY),
            'sold_amount': sum((s.amount for s in sales), ZERO),
            'extra': {
                'died': sum(r['mortality'] for r in days), 'culled': sum(r['culls'] for r in days),
                'sold_birds': sum(s.birds for s in self.bird_sales if inside(s.date)),
                'alive': (placed - sum(r['mortality'] + r['culls'] for r in upto)
                          - sum(s.birds for s in self.bird_sales if s.date <= end)),
                'broken': sum(r['broken'] for r in days),
                'laying_eggs': sum(r['eggs'] for r in laying), 'laying_bird_days': sum(r['live_birds'] for r in laying),
                'feed_kg': sum((Decimal(str(r['feed_kg'])) for r in days), ZERO),
                'feed_bird_days': sum(r['live_birds'] for r in days if r['feed_kg']),
                'grades': grades,
            },
        }


class LayerProvider(statement.Provider):
    units = ('bird', 'egg')
    pack_size = EGGS_PER_TRAY
    default_lines = (
        ('chicks', 'Chicks', COST, ''), ('feed', 'Feed (at batch cost)', COST, ''),
        ('medicine', 'Medicine and vaccines', COST, ''), ('labour', 'Labour and supervision', COST, ''),
        ('shed_share', 'Shed share', COST, 'shared'), ('other', 'Other costs', COST, 'other'),
        ('eggs', 'Egg sales billed', INCOME, 'main'), ('hens', 'Cull and spent-hen sales', INCOME, ''),
        ('manure', 'Manure', INCOME, ''), ('other_income', 'Other income', INCOME, 'other'),
    )
    default_ledgers = {
        'CHICKPUR': 'chicks', 'FEEDUSED': 'feed', 'RAWPUR': 'feed', 'PREMIXPUR': 'feed',
        'MEDUSED': 'medicine', 'MEDPUR': 'medicine', 'VACCINEPUR': 'medicine', 'LABOUR': 'labour',
        'EGGSALES': 'eggs', 'CULLSALES': 'hens', 'MANURESALES': 'manure',
    }

    def open(self, centre, as_of):
        flock = LayerFlock.objects.select_related('farm').get(id=int(centre.source_ref))
        return FlockProduction(flock, as_of)

    def empty_extra(self):
        keys = ('died', 'culled', 'sold_birds', 'alive', 'broken', 'laying_eggs', 'laying_bird_days', 'feed_bird_days')
        return {**{k: 0 for k in keys}, 'feed_kg': ZERO, 'grades': {}}

    def shared_vouchers(self, voucher_ids):
        # An expense split across the flocks when it was entered, and month-end shares made before
        # runs moved to the core (those vouchers have their run too, but history is read as it was).
        from accounting.models import Voucher
        split = set(Expense.objects.filter(split_across_flocks=True, voucher_id__in=voucher_ids)
                    .values_list('voucher_id', flat=True))
        return split | set(Voucher.objects.filter(id__in=voucher_ids, source_module='layer.overhead')
                           .values_list('id', flat=True))


# ───────────────────── the statement, laid out for Layer's screens ─────────────────────

def _column(col, grade_names, grading):
    s = col['raw']
    x = s['extra']
    placed, laid, feed_kg = s['units']['bird'], s['produced'], x['feed_kg']
    grades = sorted(x['grades'].items(), key=lambda kv: grade_names.get(kv[0], (9999, '')))
    return {
        'birds': {'placed': placed, 'died': x['died'], 'culled': x['culled'], 'sold': x['sold_birds'],
                  'alive': x['alive'], 'mortality_pct': _pct(x['died'], placed, 2)},
        'eggs': {'laid': laid, 'hen_day_pct': _pct(x['laying_eggs'], x['laying_bird_days']),
                 'per_hen_housed': round(laid / placed, 1) if placed else None,
                 'sold': s['sold_qty'], 'broken': x['broken'], 'in_stock': s['in_stock'],
                 'by_grade': ([{'grade': g, 'name': grade_names.get(g, (9999, 'Not graded'))[1], 'eggs': n} for g, n in grades]
                              if grading else [])},
        'feed': {'kg': feed_kg,
                 'per_bird_day_g': round(float(feed_kg) * 1000 / x['feed_bird_days'], 1) if x['feed_bird_days'] else None,
                 'per_dozen_kg': round(float(feed_kg) * 12 / laid, 3) if laid else None},
        'costs': col['costs'],
        'income': {**col['income'], 'billed': col['billed'],
                   'egg_rate_per_egg': col['rate_per_unit'], 'egg_rate_per_tray': col['rate_per_pack'],
                   'stock_value': col['stock_value'], 'earned': col['earned'], 'received': col['received']},
        'standing': {'profit': col['profit'], 'profit_with_stock': col['profit_with_stock'], 'tied_up': col['tied_up'],
                     'cost_per_egg': col['cost_per_unit'], 'sale_rate_per_egg': col['rate_per_unit'],
                     'break_even_per_egg': col['break_even_per_unit'], 'break_even_per_tray': col['break_even_per_pack']},
    }


def _shed_rows(productions, start, end, shed_names):
    """Birds, eggs and feed by shed (only where daily entries name a shed). Money isn't split by shed."""
    sheds = {}
    for b in productions:
        f = b.flock
        for shed_id in {e.shed_id for e in b.entries if e.shed_id} | {p.shed_id for p in f.placements.all()}:
            rows, _ = daily_rows(f, shed_id)
            alive = sum(p.birds for p in f.placements.all() if p.shed_id == shed_id)
            for t in f.shed_transfers.all():
                if t.date <= end:
                    alive += t.birds * ((t.to_shed_id == shed_id) - (t.from_shed_id == shed_id))
            alive -= sum(e.mortality + e.culls for e in b.entries if e.shed_id == shed_id and e.date <= end)
            alive -= sum(s.birds for s in b.bird_sales if s.shed_id == shed_id and s.date <= end)
            out = sheds.setdefault(shed_id, {'alive': 0, 'days': []})
            out['alive'] += alive
            out['days'] += [(r, b.laying_from) for r in rows if r['_date'] <= end]

    def figures(days, since):
        inside = [(r, laying) for r, laying in days if since is None or r['_date'] >= since]
        laying_days = [r for r, laying in inside if laying and r['_date'] >= laying]
        return {'eggs': sum(r['eggs'] for r, _ in inside),
                'feed_kg': sum((Decimal(str(r['feed_kg'])) for r, _ in inside), ZERO),
                'hen_day_pct': _pct(sum(r['eggs'] for r in laying_days), sum(r['live_birds'] for r in laying_days))}

    return [{'shed': sid, 'name': shed_names.get(sid, '?'), 'alive': v['alive'],
             'to_date': figures(v['days'], None), 'period': figures(v['days'], start) if start else None}
            for sid, v in sorted(sheds.items(), key=lambda kv: shed_names.get(kv[0], ''))]


def _centre(flock):
    return flock.cost_centre() or flock_centre(flock)


def _build(flocks, as_of, period, single=False):
    from core import app_settings
    from .models import Shed
    grading = bool(app_settings.get('layer_egg_grading'))
    grade_names = {g.id: (g.sort_order, g.name) for g in EggGrade.objects.all()}
    shed_names = dict(Shed.objects.values_list('id', 'name'))
    st = statement.centre_statement(BUSINESS, [_centre(f) for f in flocks], as_of, period, single=single)
    report = {
        'as_of': str(as_of),
        # Shared costs of months already over that haven't been split across the flocks yet.
        'unshared': allocation.waiting_before(BUSINESS, as_of.replace(day=1)),
        'period_dates': {'from': str(period[0]), 'to': str(period[1])} if period else None,
        'to_date': _column(st['to_date'], grade_names, grading),
        'period': _column(st['period'], grade_names, grading) if st['period'] else None,
        'cost_lines': [{'key': k, 'name': n} for k, n in st['lines'].costs],
        'income_lines': [{'key': k, 'name': n} for k, n in st['lines'].incomes],
        'due': st['due'], 'due_total': st['due_total'],
        'sheds': (_shed_rows([b.production for b in st['books']], period[0] if period else None, as_of, shed_names)
                  if app_settings.get('layer_track_by_shed') else []),
    }
    return report, st


def flock_report(flock, as_of, period=None):
    report, st = _build([flock], as_of, period, single=True)
    production = st['books'][0].production
    day = min(as_of, flock.closed_on) if flock.closed_on else as_of
    age = flock.age_on(day)
    closed = bool(flock.closed_on and flock.closed_on <= as_of)
    report.update({
        'scope': 'flock',
        'flock': {
            'id': flock.id, 'name': flock.name, 'farm_name': flock.farm.name,
            'status': 'CLOSED' if closed else 'ACTIVE', 'placement_date': str(flock.placement_date),
            'closed_on': str(flock.closed_on) if closed else None,
            'age_weeks': age // 7, 'age_days_over': age % 7, 'days_kept': (day - flock.placement_date).days,
            'phase': 'Laying' if production.laying_from else 'Rearing',
            'sheds': [s['name'] for s in report['sheds'] if s['alive'] > 0],
        },
        'payback': st['payback'],
    })
    return report


def farm_report(flocks, farm, as_of, period=None):
    """The same report for every flock of a farm (all farms when farm is None) placed by `as_of`."""
    flocks = [f for f in flocks if f.placement_date <= as_of]
    report, st = _build(flocks, as_of, period)
    report.update({
        'scope': 'farm', 'farm': {'id': farm.id if farm else None, 'name': farm.name if farm else 'All farms'},
        'flocks': [{'flock_id': f.id, 'name': f.name, 'alive': c['raw']['extra']['alive'], 'eggs': c['raw']['produced'],
                    'cost': c['cost'], 'income': c['income'], 'profit': c['profit']}
                   for f, c in zip(flocks, st['by_centre'])],
        'payback': st['payback'],
    })
    return report


def line_keys():
    return statement.Lines(BUSINESS).keys


def line_entries(flocks, line, as_of, period=None):
    """The entries behind one cost or income line: what the line's total is made of."""
    centres = [_centre(f) for f in flocks]
    names = {c.id: f.name for c, f in zip(centres, flocks)}
    return [{'date': x['date'], 'voucher_id': x['voucher_id'], 'flock': names[x['centre'].id],
             'account': x['account'], 'narration': x['narration'], 'amount': x['amount']}
            for x in statement.line_entries(BUSINESS, centres, line, as_of, period)]
