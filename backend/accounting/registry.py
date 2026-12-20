"""What the apps tell the accounting core about themselves, filled in once at start-up (core/apps.py), the way
inventory fills `ledger.STOCK_VALUER`. The core never names a business, a ledger or an app's group: it reads them
from here. Nothing is stored; the Business, AccountGroup and Account rows are made from it by the migrations and
by `seed_accounts`."""

BUSINESS_CODES = ()          # the built-in businesses: always valid, and their settings rows are made for them
DEFAULT_BUSINESS = 'common'  # the business a voucher or party is in when its caller names none
ACCOUNTS = []                # built-in ledgers: (code, name, type, is_party_control, business)
LEDGER_GROUP = {}            # built-in ledger code -> the code of the group it is filed in
NETTING_GROUP = None         # (parent code, code, name): a built-in group whose ledgers net to nothing for the business
_business_defaults = None
_pnl_group = None


def register_chart(*, businesses, default_business, business_defaults, accounts, ledger_groups, netting_group, pnl_group):
    """`business_defaults(code)` gives a business's settings row as it starts; `pnl_group(code)` gives a built-in
    ledger's P&L group (COGS, OPEX or NETS)."""
    global BUSINESS_CODES, DEFAULT_BUSINESS, ACCOUNTS, LEDGER_GROUP, NETTING_GROUP, _business_defaults, _pnl_group
    BUSINESS_CODES, DEFAULT_BUSINESS = tuple(businesses), default_business
    ACCOUNTS, LEDGER_GROUP, NETTING_GROUP = list(accounts), dict(ledger_groups), netting_group
    _business_defaults, _pnl_group = business_defaults, pnl_group


def default_business():
    """For a field's `default=`: a callable, so what the apps registered is read when a row is made."""
    return DEFAULT_BUSINESS


def business_defaults(code):
    if _business_defaults:
        return _business_defaults(code)
    return {'name': code, 'invoice_prefix': 'INV', 'bill_prefix': 'INV-B', 'stock_method': 'PERPETUAL',
            'whatsapp_name': code}


def pnl_group(code):
    return _pnl_group(code) if _pnl_group else 'OPEX'


def netting_group_code():
    return NETTING_GROUP[1] if NETTING_GROUP else None


# How a voucher points back at the record it came from, so a report can open it. Each app adds a function that takes a
# voucher and returns {'kind', 'id', 'label'} or None; the core never names the apps' records.
SOURCE_LINKS = []


def source_of(voucher):
    for link in SOURCE_LINKS:
        found = link(voucher)
        if found:
            return found
    label = ' '.join(x for x in (voucher.source_module, voucher.source_ref) if x)
    return {'kind': '', 'id': None, 'label': label} if label else None
