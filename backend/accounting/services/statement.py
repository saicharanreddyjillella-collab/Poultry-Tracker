"""The cost-centre statement: what one centre (or several together) has cost and earned on any date, to
date and for a period — costs and income by report line, money received and still due, profit, payback,
cost per unit, and stock at the lower of cost or sale value.

Nothing is stored for it. Money is read from the books by cost centre, what has been received from
receivables, and which line an entry goes on from the business's ReportLine rows. What a centre *produces*
is the app's to know: it registers a Provider for its business (`register`), the way inventory fills
`ledger.STOCK_VALUER`.

Several centres together are their raw sums added up, and the ratios worked out from those sums, so a
combined percentage is never an average of percentages."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from django.db import transaction

from ..models import Account, AccountGroup, AllocationRun, Entry, ReportLine, ReportLineAssignment, Voucher
from .receivables import BUCKETS, NOTE_TYPES, settle_split

ZERO = Decimal('0')
RATE_DAYS = 28        # "at the current rate" and "what it has lately sold for" = the last four weeks


class Production:
    """One centre's production up to a report date, as its app knows it. Apps subclass this."""
    closed_on = None

    def window(self, start, end):
        """Plain sums for start..end (start None = from the beginning; stock is as at `end`):
        {'units': {unit: n},    what costs are divided by, e.g. {'animal': 40, 'litre': 9000}
         'produced': n,         units of output, for cost per unit and break-even
         'in_stock': n, 'sold_qty': n, 'sold_amount': Decimal,   output on hand, and output sold
         'extra': {...}}        the app's own figures; numbers (or dicts of numbers), so they add up"""
        raise NotImplementedError

    def week_on(self, day):
        """The centre's week of life on `day`, shown with the payback date. None when it has no age."""
        return None


class Provider:
    """What a business's app registers so its cost centres can have a statement."""
    units = ()           # the keys of window()['units'], in the order shown
    pack_size = 1        # output units in a sale pack; rates and break-even are also given per pack
    default_lines = ()   # [(key, name, side, role)] made the first time the business needs its lines
    default_ledgers = {}  # {ledger code: line key} assigned with them

    def open(self, centre, as_of):
        """The Production of one cost centre up to `as_of`."""
        raise NotImplementedError

    def empty_extra(self):
        """window()['extra'] for no centres at all."""
        return {}

    def shared_vouchers(self, voucher_ids):
        """Vouchers, besides allocation runs, whose costs count as this centre's share of shared costs."""
        return set()


PROVIDERS = {}


def register(business, provider):
    PROVIDERS[business] = provider


def money(x):
    return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def per(amount, n, places='0.01'):
    return (Decimal(amount) / n).quantize(Decimal(places), rounding=ROUND_HALF_UP) if n else None


# ───────────────────── which line an entry goes on ─────────────────────

def ensure_lines(business):
    """Make sure the business has the report lines its statement needs, and that each of its built-in
    ledgers is on a line. The default lines are made when there is no catch-all cost line yet (so a line the
    owner added first doesn't leave the statement without one); a built-in ledger with no line gets its
    default, wherever it came from (a ledger made after the lines were). Anything the owner has set is left."""
    provider = PROVIDERS[business]
    with transaction.atomic():
        if not ReportLine.objects.filter(business=business, side=ReportLine.COST, role=ReportLine.OTHER).exists():
            for sort, (key, name, side, role) in enumerate(provider.default_lines):
                ReportLine.objects.get_or_create(business=business, key=key,
                                                 defaults={'name': name, 'side': side, 'role': role, 'sort': sort})
        placed = set(ReportLineAssignment.objects.filter(business=business, account__isnull=False)
                     .values_list('account__code', flat=True))
        missing = [c for c in provider.default_ledgers if c not in placed]
        if missing:
            by_key = {l.key: l for l in ReportLine.objects.filter(business=business)}
            for acc in Account.objects.filter(code__in=missing):
                line = by_key.get(provider.default_ledgers[acc.code])
                if line:
                    ReportLineAssignment.objects.get_or_create(business=business, account=acc, defaults={'line': line})


class Lines:
    """A business's report lines, read once. An entry goes on its ledger's line, else the line of the
    nearest group above the ledger, else the catch-all for its side — except that a cost with no line
    of its own, on a voucher that shares costs out, goes on the shared-costs line."""

    def __init__(self, business):
        ensure_lines(business)
        rows = list(ReportLine.objects.filter(business=business).order_by('sort', 'id'))
        self.costs = [(l.key, l.name) for l in rows if l.side == ReportLine.COST]
        self.incomes = [(l.key, l.name) for l in rows if l.side == ReportLine.INCOME]
        self.role = {(l.side, l.role): l.key for l in rows if l.role}
        self.by_account, self.by_group = {}, {}
        for a in ReportLineAssignment.objects.filter(business=business).select_related('line'):
            found = (a.line.key, a.line.side)
            if a.account_id:
                self.by_account[a.account_id] = found
            else:
                self.by_group[a.group_id] = found
        self.parents = dict(AccountGroup.objects.values_list('id', 'parent_id')) if self.by_group else {}

    @property
    def keys(self):
        return [k for k, _ in self.costs + self.incomes]

    def own(self, account, side):
        """The line assigned to the ledger or to a group above it, if it is on the right side."""
        found = self.by_account.get(account.id)
        group = account.group_id
        while found is None and group is not None and self.by_group:
            found = self.by_group.get(group)
            group = self.parents.get(group)
        return found[0] if found and found[1] == side else None


# ───────────────────── one centre's books, read once ─────────────────────

class CentreBooks:
    """Everything the statement needs about one cost centre up to `as_of`, read once; `raw()` then cuts
    it to a window."""

    def __init__(self, business, centre, as_of, lines=None):
        self.centre, self.as_of = centre, as_of
        self.provider = PROVIDERS[business]
        self.lines = lines or Lines(business)
        self.production = self.provider.open(centre, as_of)
        self.money = self._money_lines()                 # [(date, line, amount, is_income, Entry)]
        self.to_date = None                              # raw() from the beginning to as_of, once worked out

    def _money_lines(self):
        qs = (Entry.objects.filter(cost_centre=self.centre, voucher__is_reversed=False, voucher__reverses__isnull=True,
                                   voucher__date__lte=self.as_of, account__type__in=('INCOME', 'EXPENSE'))
              .select_related('account', 'voucher').order_by('voucher__date', 'voucher_id', 'id'))
        entries = list(qs)
        ids = [e.voucher_id for e in entries]
        shared = set(AllocationRun.objects.filter(voucher_id__in=ids).values_list('voucher_id', flat=True))
        shared |= set(self.provider.shared_vouchers(ids))
        role = self.lines.role
        out = []
        for e in entries:
            income = e.account.type == 'INCOME'
            amount = (e.credit - e.debit) if income else (e.debit - e.credit)
            side = ReportLine.INCOME if income else ReportLine.COST
            line = self.lines.own(e.account, side)
            if line is None:
                split = None if income or e.voucher_id not in shared else role.get((side, ReportLine.SHARED))
                line = split or role[(side, ReportLine.OTHER)]
            out.append((e.voucher.date, line, amount, income, e))
        return out

    def collected(self, day, cache):
        """(received, {party: [(bill date, still due)]}) for this centre's sales up to `day`, by what had
        been paid by then. A sale with no party on it (cash) counts as received.

        A credit note is not money received: it makes the sale worth less. What was paid in cash is the bill's
        set-off less what notes account for, and it is shared over the centre's part of the sale. The note's own
        voucher is skipped here: it lowers the centre's income, which `earned` already reads from the books."""
        income = {}
        for d, _, amount, is_income, e in self.money:
            if is_income and d <= day:
                income[e.voucher_id] = income.get(e.voucher_id, ZERO) + amount
        notes = set(Voucher.objects.filter(id__in=list(income), type__in=NOTE_TYPES).values_list('id', flat=True))
        parties = {}
        for e in (Entry.objects.filter(voucher_id__in=list(income), party__isnull=False)
                  .select_related('party').order_by('id')):
            parties.setdefault(e.voucher_id, e.party)
        received, due = ZERO, {}
        for voucher_id, amount in income.items():
            if voucher_id in notes:
                continue
            party = parties.get(voucher_id)
            if party is None:
                received += amount
                continue
            key = (party.id, day)
            if key not in cache:
                cache[key] = settle_split(party, 'receivable', upto=day)
            bills, paid, credited = cache[key]
            bill = bills.get(voucher_id)
            if bill is None:                              # the party is on it but owes nothing for it
                received += amount
                continue
            got = money(amount * (paid[voucher_id] - credited[voucher_id]) / bill['amount'])
            worth = money(amount * (bill['amount'] - credited[voucher_id]) / bill['amount'])
            received += got
            if worth - got > 0:
                due.setdefault(party, []).append((bill['date'], worth - got))
        return received, due

    def raw(self, start, end, cache):
        """Plain sums for start..end (start None = from the beginning): production, money by line, received."""
        sums = self.production.window(start, end)
        by_line = {k: ZERO for k in self.lines.keys}
        for d, line, amount, _, _ in self.money:
            if d <= end and (start is None or d >= start):
                by_line[line] += amount
        received = self.collected(end, cache)[0]
        if start is not None:
            received -= self.collected(start - timedelta(days=1), cache)[0]
        return {**sums, 'stock_value': self.stock_value(end), 'money': by_line, 'received': received}

    def stock_value(self, end):
        """Output on hand at `end` at the lower of what it cost to produce (the centre's costs ÷ units
        produced so far) and what it has lately sold for (sales in the last four weeks; cost when there
        were none) — stock is never shown above what it would fetch. An estimate for the statement; it
        is not posted."""
        so_far = self.production.window(None, end)
        produced, stock = so_far['produced'], so_far['in_stock']
        if not produced or stock <= 0:
            return ZERO
        cost = sum((a for d, _, a, income, _ in self.money if not income and d <= end), ZERO)
        value = cost * stock / produced
        recent = self.production.window(end - timedelta(days=RATE_DAYS - 1), end)
        if recent['sold_qty']:
            value = min(value, recent['sold_amount'] * stock / recent['sold_qty'])
        return money(value)


# ───────────────────── sums → figures ─────────────────────

def _empty(provider, lines):
    return {'units': {u: 0 for u in provider.units}, 'produced': 0, 'in_stock': 0, 'sold_qty': 0,
            'sold_amount': ZERO, 'extra': provider.empty_extra(), 'stock_value': ZERO,
            'money': {k: ZERO for k in lines.keys}, 'received': ZERO}


def add_up(raws):
    """Raw sums of several centres added together, nested dicts included."""
    total = {}
    for r in raws:
        for k, v in r.items():
            if isinstance(v, dict):
                total[k] = add_up([total.get(k, {}), v])
            else:
                total[k] = total.get(k, 0) + v
    return total


def column(s, lines, pack_size, to_date):
    """One column of the statement from raw sums. In a period column, figures that only mean something
    as a total to date (stock value, total earned) are left out."""
    costs = {}
    total_cost = sum((s['money'][k] for k, _ in lines.costs), ZERO)
    for key, amount in [(k, s['money'][k]) for k, _ in lines.costs] + [('total', total_cost)]:
        costs[key] = {'total': amount, **{f'per_{u}': per(amount, n) for u, n in s['units'].items()}}
    income = {k: s['money'][k] for k, _ in lines.incomes}
    billed = sum(income.values(), ZERO)
    stock_value = s['stock_value'] if to_date else None
    earned = billed + stock_value if to_date else None
    main = lines.role.get((ReportLine.INCOME, ReportLine.MAIN))
    other_income = billed - income[main] if main else ZERO
    break_even = per(max(total_cost - other_income, ZERO), s['produced'], '0.0001')
    return {
        'raw': s,
        'costs': costs,
        'income': income,
        'billed': billed,
        'rate_per_unit': per(s['sold_amount'], s['sold_qty'], '0.0001'),
        'rate_per_pack': per(s['sold_amount'] * pack_size, s['sold_qty']),
        'stock_value': stock_value, 'earned': earned, 'received': s['received'],
        'profit': billed - total_cost,
        'profit_with_stock': earned - total_cost if to_date else None,
        'tied_up': total_cost - s['received'] if to_date else None,
        'cost_per_unit': per(total_cost, s['produced'], '0.0001'),
        'break_even_per_unit': break_even,
        'break_even_per_pack': money(break_even * pack_size) if break_even is not None else None,
    }


def payback(entries, end, production=None):
    """When what was earned covered what it cost — or, still short, how many weeks more at the last four
    weeks' rate. status: paid | weeks | not | none (no costs yet). `production` is the centre's, when the
    statement is for one: it gives the week of life, and a closed centre will not earn any more."""
    flows = {}
    for d, _, amount, income, _ in entries:
        flows[d] = flows.get(d, ZERO) + (amount if income else -amount)
    if not any(not income for _, _, _, income, _ in entries):
        return {'status': 'none'}
    running, since = ZERO, None
    for d in sorted(flows):
        running += flows[d]
        if running < 0:
            since = None
        elif since is None:
            since = d
    if running >= 0:
        return {'status': 'paid', 'date': str(since), 'week': production.week_on(since) if production else None}
    recent = sum((v for d, v in flows.items() if d > end - timedelta(days=RATE_DAYS)), ZERO)
    closed = bool(production and production.closed_on and production.closed_on <= end)
    if recent > 0 and not closed:
        return {'status': 'weeks', 'weeks': ceil(-running / (recent / (RATE_DAYS // 7)))}
    return {'status': 'not'}


def due_rows(dues, as_of):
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


# ───────────────────── the statement ─────────────────────

def centre_statement(business, centres, as_of, period=None, single=False):
    """The statement for `centres` added up, as at `as_of`, with a second column for period=(from, to).
    `single` means the statement is about one centre, so payback can use its age and closing date."""
    lines = Lines(business)
    provider = PROVIDERS[business]
    books = [CentreBooks(business, c, as_of, lines) for c in centres]
    cache = {}

    def col(start, end, to_date):
        raws = [b.raw(start, end, cache) for b in books]
        if to_date:
            for b, r in zip(books, raws):
                b.to_date = r
        return column(add_up([_empty(provider, lines), *raws]), lines, provider.pack_size, to_date)

    to_date = col(None, as_of, True)
    due = due_rows([b.collected(as_of, cache)[1] for b in books], as_of)
    return {
        'lines': lines,
        'books': books,
        'to_date': to_date,
        'period': col(period[0], period[1], False) if period else None,
        'by_centre': [{'centre': b.centre, 'raw': b.to_date,
                       **{k: v for k, v in _totals(b.to_date, lines).items()}} for b in books],
        'due': due, 'due_total': sum((r['total'] for r in due), ZERO),
        'payback': payback([m for b in books for m in b.money], as_of,
                           books[0].production if single and books else None),
    }


def _totals(raw, lines):
    cost = sum((raw['money'][k] for k, _ in lines.costs), ZERO)
    income = sum((raw['money'][k] for k, _ in lines.incomes), ZERO)
    return {'cost': cost, 'income': income, 'profit': income - cost}


def line_entries(business, centres, line, as_of, period=None):
    """The entries behind one line: what the line's total is made of."""
    lines = Lines(business)
    out = []
    for c in centres:
        for d, key, amount, _, e in CentreBooks(business, c, as_of, lines).money:
            if key == line and (period is None or period[0] <= d <= period[1]):
                out.append({'date': str(d), 'voucher_id': e.voucher_id, 'centre': c,
                            'account': e.account.name, 'narration': e.voucher.narration, 'amount': amount})
    return sorted(out, key=lambda x: (x['date'], x['voucher_id']))
