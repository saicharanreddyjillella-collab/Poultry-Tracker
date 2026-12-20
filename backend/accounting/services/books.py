"""The core reports, Tally-style: every figure opens to what is under it — group → ledger → entry → the record that
made it. Nothing here knows what a business sells; groups, ledgers and vouchers are all it reads.

A report is plain data: nodes {kind: 'group' | 'ledger', name, …figures, children}. A ledger node carries `account` (its id)
so a screen can open it. Amounts are signed net debit (positive = Dr, negative = Cr) unless a report says otherwise."""
from decimal import Decimal

from django.db.models import Q, Sum

from .. import registry
from ..models import Account, AccountGroup, Entry, Voucher
from . import ledger
from .posting import CASH_BANK_GROUPS, in_group

ZERO = Decimal('0')


# ───────────────────── building the tree ─────────────────────

def _chain(account):
    """The groups from the top down to the one the ledger sits in."""
    out, g = [], account.group
    while g is not None:
        out.append(g)
        g = g.parent
    return list(reversed(out))


def nest(rows, keys):
    """rows: [{'account': Account | None, 'name', 'code', <keys…>, …extra}] → group nodes with totals added up.
    A row with no account (a figure made by the report itself) stays at the top level."""
    top, groups = [], {}

    def add(node, siblings):
        siblings.append(node)

    for r in rows:
        acc = r.get('account')
        leaf = {'kind': 'ledger', 'account': acc.id if acc else None, 'code': r.get('code', acc.code if acc else ''),
                'name': r.get('name', acc.name if acc else ''), 'link': r.get('link'), 'children': [],
                **{k: r.get(k, ZERO) for k in keys}}
        siblings = top
        for g in (_chain(acc) if acc else []):
            node = groups.get(g.id)
            if node is None:
                node = groups[g.id] = {'kind': 'group', 'group': g.id, 'name': g.name, 'children': [], **{k: ZERO for k in keys}}
                siblings.append(node)
            for k in keys:
                node[k] += leaf[k]
            siblings = node['children']
        siblings.append(leaf)

    def order(nodes):
        nodes.sort(key=lambda n: (n['kind'] != 'group', n['name'].lower()))
        for n in nodes:
            order(n['children'])
    order(top)
    return top


def _totals(business, date_from, date_to, upto=None):
    """{account_id: {open, dr, cr, close}} — what each ledger held before the period, moved in it, and holds after."""
    qs = Entry.objects.all()
    if business:
        qs = qs.filter(voucher__business=business)
    if upto:
        qs = qs.filter(voucher__date__lte=upto)
    elif date_to:
        qs = qs.filter(voucher__date__lte=date_to)
    out = {}
    before = Q(voucher__date__lt=date_from) if date_from else Q(pk__in=[])
    during = ~before
    rows = qs.values('account_id').annotate(
        od=Sum('debit', filter=before), oc=Sum('credit', filter=before),
        d=Sum('debit', filter=during), c=Sum('credit', filter=during))
    for r in rows:
        o = (r['od'] or ZERO) - (r['oc'] or ZERO)
        dr, cr = r['d'] or ZERO, r['c'] or ZERO
        out[r['account_id']] = {'open': o, 'dr': dr, 'cr': cr, 'close': o + dr - cr}
    return out


# ───────────────────── the reports ─────────────────────

def trial_balance(business, date_from=None, date_to=None):
    """Tally's layout: opening, debit, credit and closing per group, opening to each ledger. Closing nets to nothing."""
    figs = _totals(business, date_from, date_to)
    accounts = Account.objects.filter(id__in=figs).select_related('group')
    rows = [{'account': a, **figs[a.id]} for a in accounts if any(figs[a.id].values())]
    keys = ('open', 'dr', 'cr', 'close')
    total = {k: sum((r[k] for r in rows), ZERO) for k in keys}
    return {'business': business, 'from': date_from, 'to': date_to, 'nodes': nest(rows, keys), 'total': total,
            'balanced': total['close'] == 0 and total['dr'] == total['cr']}


def _lines_to_rows(lines, sign=1, links=None):
    codes = {l['code'] for l in lines}
    accounts = {a.code: a for a in Account.objects.filter(code__in=codes).select_related('group')}
    return [{'account': accounts.get(l['code']), 'code': l['code'], 'name': l['name'], 'amount': sign * l['amount'],
             'link': (links or {}).get(l['code'])} for l in lines]


def balance_sheet(business, upto=None):
    """Liabilities (with capital and the period's earnings) on one side, assets on the other, each by group."""
    b = ledger.balance_sheet(upto=upto, business=business)
    links = {'CLOSINGSTOCK': 'stock-summary', 'EARNINGS': 'pnl'}
    liab = nest(_lines_to_rows(b['liabilities'] + b['equity'], links=links), ('amount',))
    assets = nest(_lines_to_rows(b['assets'], links=links), ('amount',))
    return {'business': business, 'as_of': upto, 'liabilities': liab, 'assets': assets,
            'total_liabilities': b['total_liab_equity'], 'total_assets': b['total_assets'], 'balanced': b['balanced']}


def pnl(business, date_from, date_to):
    """Trading account first (sales less the cost of what was sold = gross profit), then expenses and other income
    down to net profit, the standard way (see ledger.pnl_detailed)."""
    p = ledger.pnl_detailed(date_from, date_to, business)
    keys = ('amount',)
    return {
        'business': business, 'from': date_from, 'to': date_to,
        'trading': {
            'revenue': nest(_lines_to_rows(p['revenue_lines']), keys), 'revenue_total': p['revenue'],
            'opening_stock': p['opening_stock'], 'purchases': nest(_lines_to_rows(p['purchase_lines']), keys),
            'purchases_total': p['purchases'], 'closing_stock': p['closing_stock'], 'cogs': p['cogs'],
            'gross_profit': p['gross_profit']},
        'below': {
            'expenses': nest(_lines_to_rows(p['opex_lines']), keys), 'expenses_total': p['operating_expenses'],
            'other_income': nest(_lines_to_rows(p['other_income_lines']), keys), 'other_income_total': p['other_income']},
        'net_profit': p['net_profit']}


def source(voucher):
    return registry.source_of(voucher)


def day_book(business, date_from, date_to, vtype=None, limit=1000):
    """Every voucher in the dates, oldest first, with its entries."""
    qs = Voucher.objects.filter(business=business, date__gte=date_from, date__lte=date_to).order_by('date', 'id')
    if vtype:
        qs = qs.filter(type=vtype)
    total = qs.count()
    rows = []
    for v in qs.prefetch_related('entries__account', 'entries__party')[:limit]:
        entries = [{'account': e.account_id, 'account_name': e.account.name, 'party': e.party.name if e.party else None,
                    'debit': e.debit, 'credit': e.credit} for e in v.entries.all()]
        rows.append({'id': v.id, 'date': v.date, 'type': v.type, 'narration': v.narration, 'reversed': v.is_reversed,
                     'amount': sum((e['debit'] for e in entries), ZERO), 'entries': entries})
    return {'business': business, 'from': date_from, 'to': date_to, 'rows': rows, 'shown': len(rows), 'total': total,
            'types': [{'code': c, 'name': n} for c, n in Voucher.TYPE_CHOICES]}


def cash_bank_ledgers(business):
    """Every cash or bank ledger the business can use — however many it has."""
    return [a for a in Account.objects.filter(business__in=(business, 'common'), active=True).select_related('group')
            if in_group(a, CASH_BANK_GROUPS)]


def _book(account, business, date_from, date_to):
    qs = account.entries.filter(voucher__business=business)
    before = qs.filter(voucher__date__lt=date_from).aggregate(d=Sum('debit'), c=Sum('credit')) if date_from else {}
    opening = (before.get('d') or ZERO) - (before.get('c') or ZERO)
    running, rows = opening, []
    period = qs.filter(voucher__date__lte=date_to)
    if date_from:
        period = period.filter(voucher__date__gte=date_from)
    receipts = payments = ZERO
    for e in period.select_related('voucher', 'party').order_by('voucher__date', 'id'):
        running += e.debit - e.credit
        receipts, payments = receipts + e.debit, payments + e.credit
        rows.append({'date': e.voucher.date, 'voucher': e.voucher_id, 'type': e.voucher.type,
                     'party': e.party.name if e.party else None, 'narration': e.voucher.narration,
                     'debit': e.debit, 'credit': e.credit, 'balance': running})
    return {'account': account.id, 'name': account.name, 'opening': opening, 'debit': receipts, 'credit': payments,
            'closing': running, 'rows': rows}


def ledger_book(account, business, date_from=None, date_to=None):
    """One ledger: what it held when the period began, each entry with a running balance, what it holds now."""
    from datetime import date
    return {'business': business, 'from': date_from, 'to': date_to,
            **_book(account, business, date_from, date_to or date.max)}


def bank_books(business, date_from, date_to):
    """The cash and bank books: one section per cash or bank ledger, with money in and out."""
    books = [_book(a, business, date_from, date_to) for a in cash_bank_ledgers(business)]
    return {'business': business, 'from': date_from, 'to': date_to,
            'books': [b for b in books if b['opening'] or b['rows']]}


def voucher_detail(voucher):
    """A voucher with its entries and the record it came from."""
    return {'id': voucher.id, 'date': voucher.date, 'type': voucher.type, 'narration': voucher.narration,
            'business': voucher.business, 'reversed': voucher.is_reversed, 'reverses': voucher.reverses_id,
            'source': source(voucher), 'created_at': voucher.created_at,
            'entries': [{'account': e.account_id, 'account_name': e.account.name, 'party': e.party.name if e.party else None,
                         'debit': e.debit, 'credit': e.credit, 'cost_centre': e.cost_centre.name if e.cost_centre_id else None}
                        for e in voucher.entries.select_related('account', 'party', 'cost_centre')]}


def outstandings(business, as_of=None):
    """Who owes us and whom we owe, bill by bill, by age (the receivables service)."""
    from .receivables import ageing
    return {'receivable': ageing(business, 'receivable', as_of), 'payable': ageing(business, 'payable', as_of)}


# ───────────────────── Excel ─────────────────────

def flatten(nodes, columns, depth=0):
    """Tree nodes → spreadsheet rows, indented by depth; columns are the figure keys."""
    rows = []
    for n in nodes:
        rows.append([('   ' * depth) + n['name'], *[n.get(c, '') for c in columns]])
        rows += flatten(n.get('children', []), columns, depth + 1)
    return rows
