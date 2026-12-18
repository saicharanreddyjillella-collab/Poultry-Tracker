"""Tally's group tree (B2). Which group each built-in ledger sits in, and any group an app adds that nets to
nothing for the business, come from `accounting.registry`.

Pure data and small functions — no models. Each entry: (code, name, nature, affects_gross_profit, children).
A sub-group takes its parent's nature and flags."""
from . import registry

ASSET, LIABILITY, INCOME, EXPENSE = 'ASSET', 'LIABILITY', 'INCOME', 'EXPENSE'

TREE = [
    ('capital', 'Capital Account', LIABILITY, False, [('reserves', 'Reserves & Surplus')]),
    ('loans', 'Loans (Liability)', LIABILITY, False, [
        ('bank_od', 'Bank OD A/c'), ('secured_loans', 'Secured Loans'), ('unsecured_loans', 'Unsecured Loans')]),
    ('current_liab', 'Current Liabilities', LIABILITY, False, [
        ('duties_taxes', 'Duties & Taxes'), ('provisions', 'Provisions'), ('creditors', 'Sundry Creditors')]),
    ('suspense', 'Suspense A/c', LIABILITY, False, []),
    ('fixed_assets', 'Fixed Assets', ASSET, False, []),
    ('investments', 'Investments', ASSET, False, []),
    ('current_assets', 'Current Assets', ASSET, False, [
        ('bank', 'Bank Accounts'), ('cash', 'Cash-in-Hand'), ('deposits', 'Deposits (Asset)'),
        ('loans_advances', 'Loans & Advances (Asset)'), ('stock', 'Stock-in-Hand'), ('debtors', 'Sundry Debtors')]),
    ('misc_assets', 'Misc. Expenses (ASSET)', ASSET, False, []),
    ('sales', 'Sales Accounts', INCOME, True, []),
    ('direct_inc', 'Direct Incomes', INCOME, True, []),
    ('indirect_inc', 'Indirect Incomes', INCOME, False, []),
    ('purchases', 'Purchase Accounts', EXPENSE, True, []),
    ('direct_exp', 'Direct Expenses', EXPENSE, True, []),
    ('indirect_exp', 'Indirect Expenses', EXPENSE, False, []),
]

def flat():
    """[(code, name, parent_code or None, nature, affects_gross_profit, nets_to_zero)], parents first."""
    out, extra = [], registry.NETTING_GROUP
    for code, name, nature, gross, kids in TREE:
        out.append((code, name, None, nature, gross, False))
        for kcode, kname in kids:
            out.append((kcode, kname, code, nature, gross, False))
        if extra and extra[0] == code:
            out.append((extra[1], extra[2], code, nature, gross, True))
    return out


def _info():
    return {c: (parent, nature, gross, nets) for c, _n, parent, nature, gross, nets in flat()}


def root_of(code):
    info = _info()
    while info[code][0]:
        code = info[code][0]
    return code


def derived(code):
    """(ledger type, P&L group) a ledger gets from a built-in group."""
    _p, nature, gross, nets = _info()[code]
    ledger_type = 'EQUITY' if root_of(code) == 'capital' else nature
    pnl = 'NETS' if nets else 'COGS' if nature == EXPENSE and gross else 'OPEX'
    return ledger_type, pnl


def group_for(code, ledger_type, pnl_group):
    """The built-in group an existing ledger goes in. The ledger's own code decides only when that gives it
    the type and P&L group it already has, so filing a ledger can never move a figure in any report."""
    mapped = registry.LEDGER_GROUP.get(code)
    if mapped:
        t, p = derived(mapped)
        if t == ledger_type and (ledger_type != EXPENSE or p == pnl_group):
            return mapped
    if ledger_type == EXPENSE:
        return {'NETS': registry.netting_group_code(), 'COGS': 'purchases'}.get(pnl_group, 'indirect_exp')
    return {'LIABILITY': 'current_liab', 'EQUITY': 'capital', 'INCOME': 'sales'}.get(ledger_type, 'current_assets')


def create_groups(Group):
    """Make any missing built-in groups (safe to repeat). `Group` is the model, real or historical."""
    made = {}
    for code, name, parent, nature, gross, nets in flat():
        obj, _ = Group.objects.get_or_create(code=code, defaults={
            'name': name, 'parent': made.get(parent), 'nature': nature, 'affects_gross_profit': gross,
            'nets_to_zero': nets, 'business': '', 'reserved': True})
        made[code] = obj
    return made
