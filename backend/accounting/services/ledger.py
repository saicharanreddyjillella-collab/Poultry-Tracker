"""
Read-side accounting services — everything derived from entries, never stored.
Party statements, account ledgers, trial balance, P&L.
"""
from datetime import timedelta
from decimal import Decimal
from django.db.models import Sum
from ..models import Account, Party, Voucher, Entry
from .businesses import is_periodic, periodic_codes


# Closing stock (C11). Businesses whose purchases are booked as expenses carry their stock on hand
# at average cost into the P&L (closing − opening stock) and the balance sheet, like Tally does.
# Inventory fills STOCK_VALUER at start-up (fn(business, upto) -> value); accounting never imports it.
STOCK_VALUER = None


def closing_stock(business, upto):
    """Stock value at a date. business=None (the owner's combined books) adds up every business
    that carries stock — otherwise the combined P&L would count their purchases but not their stock."""
    if STOCK_VALUER is None:
        return Decimal('0')
    if not business:
        return sum((Decimal(STOCK_VALUER(b, upto)) for b in periodic_codes()), Decimal('0'))
    if not is_periodic(business):
        return Decimal('0')
    return Decimal(STOCK_VALUER(business, upto))


def _stock_change(business, date_from, date_to):
    """(opening, closing) stock value for a period (all stock-carrying businesses when none is named)."""
    if STOCK_VALUER is None:
        return Decimal('0'), Decimal('0')
    return closing_stock(business, date_from - timedelta(days=1)), closing_stock(business, date_to)


def party_ledger(party, date_from=None, date_to=None):
    """Passbook for a party: chronological entries with a running balance."""
    qs = Entry.objects.filter(party=party).select_related('voucher').order_by('voucher__date', 'id')
    if date_from:
        qs = qs.filter(voucher__date__gte=date_from)
    if date_to:
        qs = qs.filter(voucher__date__lte=date_to)

    running = Decimal('0')
    rows = []
    for e in qs:
        running += (e.debit - e.credit)
        rows.append({
            'date': e.voucher.date,
            'voucher_id': e.voucher_id,
            'type': e.voucher.type,
            'narration': e.voucher.narration,
            'debit': e.debit,
            'credit': e.credit,
            'balance': running,
        })
    return {'party': party.name, 'rows': rows, 'closing_balance': running}


def account_ledger(account, date_from=None, date_to=None, business=None):
    """All entries hitting an account with a running balance."""
    qs = account.entries.select_related('voucher', 'party').order_by('voucher__date', 'id')
    if date_from:
        qs = qs.filter(voucher__date__gte=date_from)
    if date_to:
        qs = qs.filter(voucher__date__lte=date_to)
    if business:
        qs = qs.filter(voucher__business=business)

    running = Decimal('0')
    sign = 1 if account.is_debit_normal else -1
    rows = []
    for e in qs:
        running += sign * (e.debit - e.credit)
        rows.append({
            'date': e.voucher.date,
            'voucher_id': e.voucher_id,
            'type': e.voucher.type,
            'party': e.party.name if e.party else None,
            'narration': e.voucher.narration,
            'debit': e.debit,
            'credit': e.credit,
            'balance': running,
        })
    return {'account': account.name, 'rows': rows, 'closing_balance': running}


def trial_balance(upto=None, business=None):
    """Every account's net debit/credit. Total debits must equal total credits."""
    accounts = Account.objects.filter(active=True).select_related('group')
    rows = []
    total_dr = Decimal('0')
    total_cr = Decimal('0')
    for acc in accounts:
        qs = acc.entries.all()
        if upto:
            qs = qs.filter(voucher__date__lte=upto)
        if business:
            qs = qs.filter(voucher__business=business)
        agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
        d = agg['d'] or Decimal('0')
        c = agg['c'] or Decimal('0')
        net = d - c
        if net == 0:
            continue
        dr = net if net > 0 else Decimal('0')
        cr = -net if net < 0 else Decimal('0')
        total_dr += dr
        total_cr += cr
        rows.append({'code': acc.code, 'name': acc.name, 'type': acc.type,
                     'group': acc.group.name if acc.group_id else None, 'debit': dr, 'credit': cr})
    return {'rows': rows, 'total_debit': total_dr, 'total_credit': total_cr,
            'balanced': total_dr == total_cr}


def profit_and_loss(date_from, date_to, business=None):
    """Revenue, cost of goods sold, gross and net profit for a period (see pnl_detailed)."""
    p = pnl_detailed(date_from, date_to, business)
    return {k: p[k] for k in ('date_from', 'date_to', 'revenue', 'opening_stock', 'other_income', 'purchases', 'closing_stock',
                              'cogs', 'gross_profit', 'operating_expenses', 'net_profit',
                              'income', 'expense', 'profit')}


def pnl_detailed(date_from, date_to, business=None):
    """The P&L the standard way:

        Revenue
      − Cost of goods sold   (opening stock + purchases − closing stock)
      = Gross profit
      − Operating expenses
      = Net profit

    Stock is valued at average cost (businesses that book purchases as expenses, see
    the business's stock method). Charges of stock to flocks (pnl_group FLOCK) net to nothing for the business
    and are left out here; they show in profit per flock. The older keys (income_lines,
    expense_lines, income, expense, profit) are kept for existing screens and exports."""
    qs = Entry.objects.filter(account__type__in=('INCOME', 'EXPENSE'),
                              voucher__date__gte=date_from, voucher__date__lte=date_to)
    if business:
        qs = qs.filter(voucher__business=business)
    by_acc = {}
    for r in qs.values('account__code', 'account__name', 'account__type', 'account__pnl_group',
                       'account__group__affects_gross_profit').annotate(d=Sum('debit'), c=Sum('credit')):
        d, c = r['d'] or Decimal('0'), r['c'] or Decimal('0')
        amt = (c - d) if r['account__type'] == 'INCOME' else (d - c)
        if amt:
            if r['account__type'] == 'INCOME':
                # Income in a group that doesn't affect gross profit (Indirect Incomes) is added below it.
                above_line = r['account__group__affects_gross_profit'] is not False
                group = 'REV' if above_line else 'OTHERINC'
            else:
                group = r['account__pnl_group']
            by_acc.setdefault(group, []).append({'code': r['account__code'], 'name': r['account__name'], 'amount': amt})
    for rows in by_acc.values():
        rows.sort(key=lambda x: -x['amount'])
    revenue_lines = by_acc.get('REV', [])
    purchase_lines = by_acc.get('COGS', [])
    opex_lines = by_acc.get('OPEX', [])
    other_income_lines = by_acc.get('OTHERINC', [])
    flock_net = sum((x['amount'] for x in by_acc.get('FLOCK', [])), Decimal('0'))
    if flock_net:                                   # should never happen: each charge has its offset
        opex_lines.append({'code': 'FLOCKCHARGES', 'name': 'Flock charges not offset', 'amount': flock_net})

    opening, closing = _stock_change(business, _as_date(date_from), _as_date(date_to))
    revenue = sum((x['amount'] for x in revenue_lines), Decimal('0'))
    purchases = sum((x['amount'] for x in purchase_lines), Decimal('0'))
    cogs = opening + purchases - closing
    gross = revenue - cogs
    opex = sum((x['amount'] for x in opex_lines), Decimal('0'))
    other_income = sum((x['amount'] for x in other_income_lines), Decimal('0'))
    net = gross - opex + other_income

    income_lines = revenue_lines + other_income_lines
    if closing:
        income_lines.append({'code': 'CLOSINGSTOCK', 'name': 'Closing stock (at average cost)', 'amount': closing})
    expense_lines = ([{'code': 'OPENINGSTOCK', 'name': 'Opening stock (at average cost)', 'amount': opening}] if opening else []) \
        + purchase_lines + opex_lines
    return {
        'date_from': date_from, 'date_to': date_to,
        'revenue_lines': revenue_lines, 'revenue': revenue,
        'opening_stock': opening, 'purchase_lines': purchase_lines, 'purchases': purchases,
        'closing_stock': closing, 'cogs': cogs, 'gross_profit': gross,
        'opex_lines': opex_lines, 'operating_expenses': opex, 'net_profit': net,
        'income_lines': income_lines, 'expense_lines': expense_lines,
        'other_income_lines': other_income_lines, 'other_income': other_income,
        'income': revenue + other_income + closing, 'expense': opening + purchases + opex, 'profit': net,
    }


def cash_book(date_from, date_to, accounts=('CASH', 'UPI', 'BANK'), business=None):
    """Money movement through cash/bank accounts over a period, with opening
    and closing balances. Each row is one entry hitting a cash account."""
    result = {}
    for code in accounts:
        try:
            acc = Account.objects.get(code=code)
        except Account.DoesNotExist:
            continue

        # Opening = balance strictly before date_from
        opening_qs = acc.entries.filter(voucher__date__lt=date_from)
        if business:
            opening_qs = opening_qs.filter(voucher__business=business)
        oa = opening_qs.aggregate(d=Sum('debit'), c=Sum('credit'))
        opening = (oa['d'] or Decimal('0')) - (oa['c'] or Decimal('0'))  # asset: debit-normal

        period_qs = acc.entries.filter(
            voucher__date__gte=date_from, voucher__date__lte=date_to,
        ).select_related('voucher', 'party').order_by('voucher__date', 'id')
        if business:
            period_qs = period_qs.filter(voucher__business=business)

        running = opening
        rows = []
        receipts = Decimal('0')
        payments = Decimal('0')
        for e in period_qs:
            running += (e.debit - e.credit)
            receipts += e.debit
            payments += e.credit
            rows.append({
                'date': e.voucher.date,
                'type': e.voucher.type,
                'party': e.party.name if e.party else None,
                'narration': e.voucher.narration,
                'in': e.debit,
                'out': e.credit,
                'balance': running,
            })
        result[code] = {
            'account': acc.name,
            'opening': opening,
            'receipts': receipts,
            'payments': payments,
            'closing': running,
            'rows': rows,
        }
    return result


def _gname(acc):
    return acc.group.name if acc.group_id else None


def balance_sheet(upto=None, business=None):
    """Assets vs Liabilities + Equity as of a date. Profit for the period
    (Income − Expense) rolls into equity as 'Current Period Earnings' so the
    sheet balances."""
    from .ledger import trial_balance  # local import to reuse net balances
    accounts = Account.objects.filter(active=True).select_related('group')

    def net(acc):
        qs = acc.entries.all()
        if upto:
            qs = qs.filter(voucher__date__lte=upto)
        if business:
            qs = qs.filter(voucher__business=business)
        agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
        d = agg['d'] or Decimal('0')
        c = agg['c'] or Decimal('0')
        return d - c  # raw debit-minus-credit

    assets, liabilities, equity = [], [], []
    total_assets = total_liab = total_equity = Decimal('0')
    income_total = expense_total = Decimal('0')

    for acc in accounts:
        n = net(acc)
        if acc.type == 'ASSET':
            if n != 0:
                assets.append({'code': acc.code, 'name': acc.name, 'group': _gname(acc), 'amount': n})
                total_assets += n
        elif acc.type == 'LIABILITY':
            if -n != 0:
                liabilities.append({'code': acc.code, 'name': acc.name, 'group': _gname(acc), 'amount': -n})
                total_liab += -n
        elif acc.type == 'EQUITY':
            if -n != 0:
                equity.append({'code': acc.code, 'name': acc.name, 'group': _gname(acc), 'amount': -n})
                total_equity += -n
        elif acc.type == 'INCOME':
            income_total += -n  # credit-normal
        elif acc.type == 'EXPENSE':
            expense_total += n   # debit-normal

    # Stock on hand (businesses that expense their purchases): an asset, and it lowers the cost of
    # what was used, so it adds to earnings.
    stock = closing_stock(business, upto)
    if stock:
        assets.append({'code': 'CLOSINGSTOCK', 'name': 'Stock on hand (at average cost)', 'amount': stock})
        total_assets += stock
        income_total += stock

    # Net profit for the period folds into equity.
    current_earnings = income_total - expense_total
    if current_earnings != 0:
        equity.append({'code': 'EARNINGS', 'name': 'Current Period Earnings',
                       'amount': current_earnings})
        total_equity += current_earnings

    return {
        'assets': assets, 'liabilities': liabilities, 'equity': equity,
        'total_assets': total_assets,
        'total_liabilities': total_liab,
        'total_equity': total_equity,
        'total_liab_equity': total_liab + total_equity,
        'balanced': total_assets == (total_liab + total_equity),
    }


def cost_centre_report(business, date_from=None, date_to=None):
    """Profit per cost centre (C12): revenue less costs tagged to it (a flock: its egg sales less
    chicks, feed and medicine it used, and its share of expenses). A centre's figures include its
    children's. What isn't tagged — shared costs, stock bought but not yet used, stock differences —
    is one 'shared' row; all rows add up to the P&L's net profit.

    Nested centres: a parent's row already includes its children's, so don't add every row. Each row
    says 'top_level' (no parent); the business total = the top-level rows + the untagged row."""
    from ..models import CostCentre
    qs = Entry.objects.filter(voucher__business=business, voucher__is_reversed=False,
                              voucher__reverses__isnull=True)
    if date_from:
        qs = qs.filter(voucher__date__gte=date_from)
    if date_to:
        qs = qs.filter(voucher__date__lte=date_to)
    sums = {}
    for r in qs.values('cost_centre_id', 'account__type').annotate(d=Sum('debit'), c=Sum('credit')):
        inc, cost = sums.setdefault(r['cost_centre_id'], [Decimal('0'), Decimal('0')])
        d, c = r['d'] or Decimal('0'), r['c'] or Decimal('0')
        if r['account__type'] == 'INCOME':
            sums[r['cost_centre_id']][0] += c - d
        elif r['account__type'] == 'EXPENSE':
            sums[r['cost_centre_id']][1] += d - c
    centres = list(CostCentre.objects.filter(business=business))
    kids = {}
    for c in centres:
        kids.setdefault(c.parent_id, []).append(c)

    def total(c):
        inc, cost = sums.get(c.id, [Decimal('0'), Decimal('0')])
        for k in kids.get(c.id, []):
            ki, kc = total(k)
            inc, cost = inc + ki, cost + kc
        return inc, cost

    rows = []
    for c in centres:
        inc, cost = total(c)
        if inc or cost or c.active:
            rows.append({'id': c.id, 'name': c.name, 'kind': c.kind, 'parent': c.parent_id, 'top_level': c.parent_id is None, 'active': c.active,
                         'source_module': c.source_module, 'source_ref': c.source_ref,
                         'income': inc, 'cost': cost, 'profit': inc - cost})
    inc, cost = sums.get(None, [Decimal('0'), Decimal('0')])
    # Stock bought but not yet charged to a flock sits in stock, not in anyone's cost: take the
    # period's stock change off the shared row so all rows add up to the P&L's net profit.
    # Whenever a start date is given, opening stock is what was on hand the day before it and closing
    # is at the end date (today if none); with no start the period begins at the first entry, opening 0.
    if date_from:
        from django.utils import timezone
        opening = closing_stock(business, _as_date(date_from) - timedelta(days=1))
        closing = closing_stock(business, _as_date(date_to) if date_to else timezone.localdate())
    else:
        opening, closing = Decimal('0'), closing_stock(business, _as_date(date_to) if date_to else None)
    cost -= closing - opening
    untagged = {'income': inc, 'cost': cost, 'profit': inc - cost}
    rows.sort(key=lambda r: (not r['active'], r['name']))
    return {'rows': rows, 'untagged': untagged}


def _as_date(d):
    from datetime import date
    return date.fromisoformat(d) if isinstance(d, str) else d


def centre_lines(centre, date_from=None, date_to=None):
    """One cost centre's money by account (C12): [{'code', 'name', 'type', 'amount'}] — income as
    credits less debits, costs as debits less credits. Reversed vouchers and their reversals out."""
    qs = Entry.objects.filter(cost_centre=centre, voucher__is_reversed=False, voucher__reverses__isnull=True,
                              account__type__in=('INCOME', 'EXPENSE'))
    if date_from:
        qs = qs.filter(voucher__date__gte=date_from)
    if date_to:
        qs = qs.filter(voucher__date__lte=date_to)
    out = []
    for r in qs.values('account__code', 'account__name', 'account__type').annotate(d=Sum('debit'), c=Sum('credit')):
        d, c = r['d'] or Decimal('0'), r['c'] or Decimal('0')
        amt = (c - d) if r['account__type'] == 'INCOME' else (d - c)
        if amt:
            out.append({'code': r['account__code'], 'name': r['account__name'], 'type': r['account__type'], 'amount': amt})
    return sorted(out, key=lambda x: -x['amount'])
