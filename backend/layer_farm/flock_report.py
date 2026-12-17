"""The flock report (accounting core, step 3): one flock — or a whole farm — on any date, with
figures to date and for a chosen period.

Nothing is stored for it. Money is read from the flock's cost centre in the books, birds, eggs and
feed from the daily entries, and what has been received from core receivables.

A farm's figures are its flocks' raw sums added up, and the ratios worked out from those sums, so
a farm percentage is never an average of percentages."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from accounting.models import Entry
from accounting.services.receivables import BUCKETS, paid_by_bill

from .models import DailyEntryGrade, EggGrade, Expense
from .production import daily_rows

ZERO = Decimal('0')
EGGS_PER_TRAY = 30

# The report's cost and income lines, in the order they are shown.
COST_LINES = [('chicks', 'Chicks'), ('feed', 'Feed (at batch cost)'), ('medicine', 'Medicine and vaccines'),
              ('labour', 'Labour and supervision'), ('shed_share', 'Shed share'), ('other', 'Other costs')]
INCOME_LINES = [('eggs', 'Egg sales billed'), ('hens', 'Cull and spent-hen sales'), ('manure', 'Manure'),
                ('other_income', 'Other income')]
_BY_CODE = {'CHICKPUR': 'chicks', 'FEEDUSED': 'feed', 'RAWPUR': 'feed', 'PREMIXPUR': 'feed',
            'MEDUSED': 'medicine', 'MEDPUR': 'medicine', 'VACCINEPUR': 'medicine', 'LABOUR': 'labour',
            'EGGSALES': 'eggs', 'CULLSALES': 'hens', 'MANURESALES': 'manure'}
_LABOUR_WORDS = ('labour', 'salar', 'wage', 'supervis')
PAYBACK_DAYS = 28        # "at the current rate" = the last four weeks


def _money(x):
    return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _per(amount, n, places='0.01'):
    return (Decimal(amount) / n).quantize(Decimal(places), rounding=ROUND_HALF_UP) if n else None


def _pct(part, whole, places=1):
    return round(part / whole * 100, places) if whole else None


# ───────────────────── one flock's records, read once ─────────────────────

class FlockBooks:
    """Everything the report needs about one flock up to `as_of`, read once; `raw()` then cuts it to a
    window."""

    def __init__(self, flock, as_of):
        self.flock, self.as_of = flock, as_of
        rows, _ = daily_rows(flock)
        self.days = [r for r in rows if r['_date'] <= as_of]
        self.laying_from = next((r['_date'] for r in self.days if r['eggs'] > 0), None)
        live = [s for s in flock.bird_sales.all() if not (s.voucher_id and s.voucher.is_reversed)]
        self.bird_sales = [s for s in live if s.date <= as_of]
        self.egg_sales = list(flock.egg_sales.exclude(voucher__is_reversed=True).filter(date__lte=as_of))
        self.entries = list(flock.daily_entries.filter(date__lte=as_of))
        self.grades = list(DailyEntryGrade.objects.filter(entry__flock=flock, entry__date__lte=as_of)
                           .values_list('entry_id', 'entry__date', 'grade_id', 'eggs'))
        self.money = self._money_lines()                 # [(date, line, amount, is_income, Entry)]

    def _money_lines(self):
        centre = self.flock.cost_centre()
        if centre is None:
            return []
        qs = (Entry.objects.filter(cost_centre=centre, voucher__is_reversed=False, voucher__reverses__isnull=True,
                                   voucher__date__lte=self.as_of, account__type__in=('INCOME', 'EXPENSE'))
              .select_related('account', 'voucher').order_by('voucher__date', 'voucher_id', 'id'))
        entries = list(qs)
        # An expense entered for the whole farm and split across flocks is this flock's "shed share".
        shared = set(Expense.objects.filter(split_across_flocks=True, voucher_id__in=[e.voucher_id for e in entries])
                     .values_list('voucher_id', flat=True))
        out = []
        for e in entries:
            income = e.account.type == 'INCOME'
            amount = (e.credit - e.debit) if income else (e.debit - e.credit)
            line = _BY_CODE.get(e.account.code)
            if income:
                line = line if line in ('eggs', 'hens', 'manure') else 'other_income'
            elif line in ('eggs', 'hens', 'manure', None):
                line = 'labour' if any(w in e.account.name.lower() for w in _LABOUR_WORDS) else None
            if line is None:
                line = 'shed_share' if e.voucher_id in shared or e.voucher.source_module == 'layer.overhead' else 'other'
            out.append((e.voucher.date, line, amount, income, e))
        return out

    # ─── money received against this flock's bills ───

    def collected(self, day, cache):
        """(received, {party: [(bill date, still due)]}) for this flock's sales up to `day`, by what had
        been paid by then. A sale with no party on it (cash) counts as received.

        "Paid" is whatever took the bill off the party's account, so a credit note would count as money
        received; credit notes arrive with B3, which has to take them out here."""
        income = {}
        for d, _, amount, is_income, e in self.money:
            if is_income and d <= day:
                income[e.voucher_id] = income.get(e.voucher_id, ZERO) + amount
        parties = {}
        for e in (Entry.objects.filter(voucher_id__in=list(income), party__isnull=False)
                  .select_related('party').order_by('id')):
            parties.setdefault(e.voucher_id, e.party)
        received, due = ZERO, {}
        for voucher_id, amount in income.items():
            party = parties.get(voucher_id)
            if party is None:
                received += amount
                continue
            key = (party.id, day)
            if key not in cache:
                cache[key] = paid_by_bill(party, 'receivable', upto=day)
            bills, paid = cache[key]
            bill = bills.get(voucher_id)
            if bill is None:                              # the party is on it but owes nothing for it
                received += amount
                continue
            got = _money(amount * paid[voucher_id] / bill['amount'])
            received += got
            if amount - got > 0:
                due.setdefault(party, []).append((bill['date'], amount - got))
        return received, due

    # ─── raw sums for a window ───

    def raw(self, start, end, cache):
        """Plain sums for start..end (start None = from placement); birds and stock are as at `end`."""
        f = self.flock
        inside = lambda d: d <= end and (start is None or d >= start)
        days = [r for r in self.days if inside(r['_date'])]
        laying = [r for r in days if self.laying_from and r['_date'] >= self.laying_from]
        upto = [r for r in self.days if r['_date'] <= end]
        sales = [s for s in self.egg_sales if inside(s.date)]
        all_sales = [s for s in self.egg_sales if s.date <= end]

        sold_trays = sum((s.trays for s in sales), ZERO)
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
        money = {k: ZERO for k, _ in COST_LINES + INCOME_LINES}
        for d, line, amount, _, _ in self.money:
            if inside(d):
                money[line] += amount

        received, due = self.collected(end, cache)
        if start is not None:
            received -= self.collected(start - timedelta(days=1), cache)[0]

        placed = f.bird_count if f.placement_date <= end else 0
        return {
            'placed': placed,
            'died': sum(r['mortality'] for r in days), 'culled': sum(r['culls'] for r in days),
            'sold_birds': sum(s.birds for s in self.bird_sales if inside(s.date)),
            'alive': (placed - sum(r['mortality'] + r['culls'] for r in upto)
                      - sum(s.birds for s in self.bird_sales if s.date <= end)),
            'laid': sum(r['eggs'] for r in days), 'broken': sum(r['broken'] for r in days),
            'laying_eggs': sum(r['eggs'] for r in laying), 'laying_bird_days': sum(r['live_birds'] for r in laying),
            'eggs_sold': int(sold_trays * EGGS_PER_TRAY), 'egg_sale_amount': sum((s.amount for s in sales), ZERO),
            'in_stock': (sum(r['eggs'] - r['broken'] for r in upto)
                         - int(sum((s.trays for s in all_sales), ZERO) * EGGS_PER_TRAY)),
            'stock_value': self._stock_value(end),
            'feed_kg': sum((Decimal(str(r['feed_kg'])) for r in days), ZERO),
            'feed_bird_days': sum(r['live_birds'] for r in days if r['feed_kg']),
            'grades': grades, 'money': money, 'received': received,
        }

    def _stock_value(self, end):
        """Eggs on hand at `end` at the lower of what they cost to produce (the flock's costs ÷ eggs
        laid so far) and what they have lately sold for (this flock's egg sales in the last four weeks;
        cost when there were none) — stock is never shown above what it would fetch. An estimate for this
        report; the books don't carry egg stock."""
        upto = [r for r in self.days if r['_date'] <= end]
        laid = sum(r['eggs'] for r in upto)
        stock = (sum(r['eggs'] - r['broken'] for r in upto)
                 - int(sum((s.trays for s in self.egg_sales if s.date <= end), ZERO) * EGGS_PER_TRAY))
        if not laid or stock <= 0:
            return ZERO
        cost = sum((a for d, _, a, income, _ in self.money if not income and d <= end), ZERO)
        value = cost * stock / laid
        recent = [s for s in self.egg_sales if end - timedelta(days=PAYBACK_DAYS) < s.date <= end]
        sold = int(sum((s.trays for s in recent), ZERO) * EGGS_PER_TRAY)
        if sold:
            value = min(value, sum((s.amount for s in recent), ZERO) * stock / sold)
        return _money(value)


def _empty():
    """The sums of no flocks at all (a farm with nothing placed yet)."""
    keys = ('placed', 'died', 'culled', 'sold_birds', 'alive', 'laid', 'broken', 'laying_eggs', 'laying_bird_days',
            'eggs_sold', 'in_stock', 'feed_bird_days')
    return {**{k: 0 for k in keys}, **{k: ZERO for k in ('egg_sale_amount', 'stock_value', 'feed_kg', 'received')},
            'grades': {}, 'money': {k: ZERO for k, _ in COST_LINES + INCOME_LINES}}


def _add(raws):
    total = {}
    for r in raws:
        for k, v in r.items():
            if isinstance(v, dict):
                into = total.setdefault(k, {})
                for kk, vv in v.items():
                    into[kk] = into.get(kk, 0) + vv
            else:
                total[k] = total.get(k, 0) + v
    return total


# ───────────────────── sums → the figures shown ─────────────────────

def _column(s, *, to_date, grade_names, grading):
    """One column of the report. In a period column, figures that only mean something as a total to
    date (stock value, total earned) are left out."""
    placed, laid = s['placed'], s['laid']
    costs = {}
    total_cost = sum((s['money'][k] for k, _ in COST_LINES), ZERO)
    for key, amount in [(k, s['money'][k]) for k, _ in COST_LINES] + [('total', total_cost)]:
        costs[key] = {'total': amount, 'per_bird': _per(amount, placed), 'per_egg': _per(amount, laid)}
    income = {k: s['money'][k] for k, _ in INCOME_LINES}
    billed = sum(income.values(), ZERO)
    stock_value = s['stock_value'] if to_date else None
    earned = billed + stock_value if to_date else None
    other_income = billed - income['eggs']
    break_even = _per(max(total_cost - other_income, ZERO), laid, '0.0001')
    feed_kg = s['feed_kg']
    grades = sorted(s['grades'].items(), key=lambda kv: grade_names.get(kv[0], (9999, '')))
    return {
        'birds': {'placed': placed, 'died': s['died'], 'culled': s['culled'], 'sold': s['sold_birds'],
                  'alive': s['alive'], 'mortality_pct': _pct(s['died'], placed, 2)},
        'eggs': {'laid': laid, 'hen_day_pct': _pct(s['laying_eggs'], s['laying_bird_days']),
                 'per_hen_housed': round(laid / placed, 1) if placed else None,
                 'sold': s['eggs_sold'], 'broken': s['broken'], 'in_stock': s['in_stock'],
                 'by_grade': ([{'grade': g, 'name': grade_names.get(g, (9999, 'Not graded'))[1], 'eggs': n} for g, n in grades]
                              if grading else [])},
        'feed': {'kg': feed_kg,
                 'per_bird_day_g': round(float(feed_kg) * 1000 / s['feed_bird_days'], 1) if s['feed_bird_days'] else None,
                 'per_dozen_kg': round(float(feed_kg) * 12 / laid, 3) if laid else None},
        'costs': costs,
        'income': {**income, 'billed': billed,
                   'egg_rate_per_egg': _per(s['egg_sale_amount'], s['eggs_sold'], '0.0001'),
                   'egg_rate_per_tray': _per(s['egg_sale_amount'] * EGGS_PER_TRAY, s['eggs_sold']),
                   'stock_value': stock_value, 'earned': earned, 'received': s['received']},
        'standing': {'profit': billed - total_cost,
                     'profit_with_stock': earned - total_cost if to_date else None,
                     'tied_up': total_cost - s['received'] if to_date else None,
                     'cost_per_egg': _per(total_cost, laid, '0.0001'),
                     'sale_rate_per_egg': _per(s['egg_sale_amount'], s['eggs_sold'], '0.0001'),
                     'break_even_per_egg': break_even,
                     'break_even_per_tray': _money(break_even * EGGS_PER_TRAY) if break_even is not None else None},
    }


def _payback(money, end, flock=None, closed=False):
    """When what the flock earned covered what it cost — or, still short, how many weeks more at the
    last four weeks' rate. status: paid | weeks | not | none (no costs yet)."""
    flows = {}
    for d, _, amount, income, _ in money:
        flows[d] = flows.get(d, ZERO) + (amount if income else -amount)
    if not any(not income for _, _, _, income, _ in money):
        return {'status': 'none'}
    running, since = ZERO, None
    for d in sorted(flows):
        running += flows[d]
        if running < 0:
            since = None
        elif since is None:
            since = d
    if running >= 0:
        return {'status': 'paid', 'date': str(since), 'week': flock.age_on(since) // 7 if flock else None}
    recent = sum((v for d, v in flows.items() if d > end - timedelta(days=PAYBACK_DAYS)), ZERO)
    if recent > 0 and not closed:
        return {'status': 'weeks', 'weeks': ceil(-running / (recent / (PAYBACK_DAYS // 7)))}
    return {'status': 'not'}


def _due_rows(dues, as_of):
    """Still owed for these sales, by customer and by the age of the bill."""
    rows = {}
    for due in dues:
        for party, bills in due.items():
            row = rows.setdefault(party.id, {'party_id': party.id, 'name': party.name,
                                             **{k: ZERO for k, _, _ in BUCKETS}, 'total': ZERO})
            for day, amount in bills:
                age = (as_of - day).days
                for k, lo, hi in BUCKETS:
                    if age >= lo and (hi is None or age <= hi):
                        row[k] += amount
                row['total'] += amount
    return sorted(rows.values(), key=lambda r: (-r['total'], r['name']))


def _shed_rows(books, start, end, shed_names):
    """Birds, eggs and feed by shed (only where daily entries name a shed). Money isn't split by
    shed until overhead sharing exists."""
    sheds = {}
    for b in books:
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


def _build(books, as_of, period):
    from core import app_settings
    from .models import Shed
    grading = bool(app_settings.get('layer_egg_grading'))
    grade_names = {g.id: (g.sort_order, g.name) for g in EggGrade.objects.all()}
    shed_names = dict(Shed.objects.values_list('id', 'name'))
    cache = {}
    raws = [b.raw(None, as_of, cache) for b in books]
    for b, r in zip(books, raws):
        b.to_date = r
    columns = {'to_date': _column(_add([_empty(), *raws]), to_date=True, grade_names=grade_names, grading=grading),
               'period': None}
    if period:
        columns['period'] = _column(_add([_empty(), *(b.raw(period[0], period[1], cache) for b in books)]),
                                    to_date=False, grade_names=grade_names, grading=grading)
    due = _due_rows([b.collected(as_of, cache)[1] for b in books], as_of)
    from .services.overheads import waiting_before
    return {
        'as_of': str(as_of),
        # Shared costs of months already over that haven't been split across the flocks yet.
        'unshared': waiting_before(as_of.replace(day=1)),
        'period_dates': {'from': str(period[0]), 'to': str(period[1])} if period else None,
        **columns,
        'cost_lines': [{'key': k, 'name': n} for k, n in COST_LINES],
        'income_lines': [{'key': k, 'name': n} for k, n in INCOME_LINES],
        'due': due, 'due_total': sum((r['total'] for r in due), ZERO),
        'sheds': (_shed_rows(books, period[0] if period else None, as_of, shed_names)
                  if app_settings.get('layer_track_by_shed') else []),
    }


def flock_report(flock, as_of, period=None):
    books = FlockBooks(flock, as_of)
    report = _build([books], as_of, period)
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
            'phase': 'Laying' if books.laying_from else 'Rearing',
            'sheds': [s['name'] for s in report['sheds'] if s['alive'] > 0],
        },
        'payback': _payback(books.money, as_of, flock, closed),
    })
    return report


def farm_report(flocks, farm, as_of, period=None):
    """The same report for every flock of a farm (all farms when farm is None) placed by `as_of`."""
    books = [FlockBooks(f, as_of) for f in flocks if f.placement_date <= as_of]
    report = _build(books, as_of, period)
    per_flock = []
    for b in books:
        s = b.to_date
        cost = sum((s['money'][k] for k, _ in COST_LINES), ZERO)
        income = sum((s['money'][k] for k, _ in INCOME_LINES), ZERO)
        per_flock.append({'flock_id': b.flock.id, 'name': b.flock.name, 'alive': s['alive'], 'eggs': s['laid'],
                          'cost': cost, 'income': income, 'profit': income - cost})
    report.update({
        'scope': 'farm', 'farm': {'id': farm.id if farm else None, 'name': farm.name if farm else 'All farms'},
        'flocks': per_flock,
        'payback': _payback([m for b in books for m in b.money], as_of),
    })
    return report


def line_entries(flocks, line, as_of, period=None):
    """The entries behind one cost or income line: what the line's total is made of."""
    out = []
    for f in flocks:
        for d, key, amount, _, e in FlockBooks(f, as_of).money:
            if key == line and (period is None or period[0] <= d <= period[1]):
                out.append({'date': str(d), 'voucher_id': e.voucher_id, 'flock': f.name,
                            'account': e.account.name, 'narration': e.voucher.narration, 'amount': amount})
    return sorted(out, key=lambda x: (x['date'], x['voucher_id']))
