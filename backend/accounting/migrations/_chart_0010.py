"""A frozen copy of the built-in group tree as it was when migration 0010 filed every ledger. Migrations use this,
not the live data, so an old database upgrades the way it always did.

Tally's group tree, and which group each built-in ledger sits in (B2).

Pure data and small functions — no models — so the migration, the seed command and the models can
all use it. Each entry: (code, name, nature, affects_gross_profit, children). A sub-group takes its
parent's nature and flags; "Charged to flocks" is ours: stock a flock used is charged to it against
an offset, so the pair nets to nothing for the business and only shows in profit per flock."""

ASSET, LIABILITY, INCOME, EXPENSE = 'ASSET', 'LIABILITY', 'INCOME', 'EXPENSE'
FLOCK_GROUP = 'flock_charges'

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
    ('direct_exp', 'Direct Expenses', EXPENSE, True, [(FLOCK_GROUP, 'Charged to flocks')]),
    ('indirect_exp', 'Indirect Expenses', EXPENSE, False, []),
]

# The built-in ledgers (seed_accounts) and where each is filed.
LEDGER_GROUP = {
    'CASH': 'cash', 'BANK': 'bank', 'UPI': 'bank',
    'STOCK': 'stock', 'RAWSTOCK': 'stock', 'FINSTOCK': 'stock', 'EGGSTOCK': 'stock', 'FLOCKWIP': 'stock',
    'DEBTORS': 'debtors', 'CREDITORS': 'creditors', 'FARMERPAY': 'creditors',
    'SALES': 'sales', 'EGGSALES': 'sales', 'CULLSALES': 'sales', 'MANURESALES': 'sales',
    'PURCHASES': 'purchases', 'RAWPUR': 'purchases', 'CHICKPUR': 'purchases', 'PREMIXPUR': 'purchases',
    'MEDPUR': 'purchases', 'VACCINEPUR': 'purchases',
    'FEEDUSED': FLOCK_GROUP, 'MEDUSED': FLOCK_GROUP, 'STOCKUSED': FLOCK_GROUP, 'OTHERUSED': FLOCK_GROUP,
    'TRANSPORT': 'indirect_exp', 'LABOUR': 'indirect_exp', 'ICE': 'indirect_exp', 'FUEL': 'indirect_exp',
    'WOOD': 'indirect_exp', 'COVERS': 'indirect_exp', 'FOOD': 'indirect_exp', 'STATIONERY': 'indirect_exp',
    'RENT': 'indirect_exp', 'ELECTRICITY': 'indirect_exp', 'SHRINKAGE': 'indirect_exp', 'MISC': 'indirect_exp',
    # Not Direct Expenses: that would move it into cost of goods sold and change gross profit.
    'MILLING': 'indirect_exp',
    'CAPITAL': 'capital', 'OBE': 'capital',
}


def flat():
    """[(code, name, parent_code or None, nature, affects_gross_profit, nets_to_zero)], parents first."""
    out = []
    for code, name, nature, gross, kids in TREE:
        out.append((code, name, None, nature, gross, False))
        for kid in kids:
            kcode, kname = kid[0], kid[1]
            out.append((kcode, kname, code, nature, gross, kcode == FLOCK_GROUP))
    return out


_INFO = {c: (parent, nature, gross, nets) for c, _n, parent, nature, gross, nets in flat()}


def root_of(code):
    while _INFO[code][0]:
        code = _INFO[code][0]
    return code


def derived(code):
    """(ledger type, P&L group) a ledger gets from a built-in group."""
    _p, nature, gross, nets = _INFO[code]
    ledger_type = 'EQUITY' if root_of(code) == 'capital' else nature
    pnl = 'FLOCK' if nets else 'COGS' if nature == EXPENSE and gross else 'OPEX'
    return ledger_type, pnl


def group_for(code, ledger_type, pnl_group):
    """The built-in group an existing ledger goes in. The ledger's own code decides only when that gives it
    the type and P&L group it already has, so filing a ledger can never move a figure in any report."""
    mapped = LEDGER_GROUP.get(code)
    if mapped:
        t, p = derived(mapped)
        if t == ledger_type and (ledger_type != EXPENSE or p == pnl_group):
            return mapped
    if ledger_type == EXPENSE:
        return {'FLOCK': FLOCK_GROUP, 'COGS': 'purchases'}.get(pnl_group, 'indirect_exp')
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
