"""The built-in businesses, ledgers and groups of Sai Charan's poultry businesses, handed to the accounting core
at start-up (core/apps.py). This is the data the accounting core used to hold itself; it lives here, in the
platform that every build includes, so a fresh install gets the same chart whichever apps it carries.

Plain data and small functions, no models."""
import os

NAMES = {'chicken_center': 'Sai Charan Chicken Center', 'feeds': 'Sai Ram Feeds',
         'layer': 'Sai Ram Layer Farm', 'common': 'Common / Shared'}
PREFIXES = {'layer': 'SRL', 'feeds': 'SRF', 'chicken_center': 'SCC', 'common': 'GEN'}
CODES = tuple(NAMES)
DEFAULT_BUSINESS = 'chicken_center'      # the business a voucher or party is in when its caller names none


def defaults(code):
    env = os.environ.get
    prefix = env(f'INVOICE_PREFIX_{code.upper()}') or PREFIXES.get(code, 'INV')
    periodic = env('PERIODIC_STOCK_BUSINESSES', 'layer').split(',')
    name = NAMES.get(code, code)
    signed = env(f'WHATSAPP_NAME_{code.upper()}')
    if not signed:
        chicken = env('WHATSAPP_BUSINESS_NAME') or NAMES['chicken_center']
        signed = chicken if code in ('chicken_center', 'common') else name
    return {
        'name': name,
        'invoice_prefix': prefix,
        'bill_prefix': f'{prefix}-B',
        'stock_method': 'PERIODIC' if code in [p.strip() for p in periodic] else 'PERPETUAL',
        'whatsapp_name': signed,
    }


DEFAULT_ACCOUNTS = [
    # code, name, type, is_party_control, business
    ('CASH', 'Cash', 'ASSET', False, 'common'),
    ('BANK', 'Bank', 'ASSET', False, 'common'),
    ('UPI', 'UPI', 'ASSET', False, 'common'),
    ('DEBTORS', 'Debtors (Customers)', 'ASSET', True, 'common'),
    ('STOCK', 'Stock in Hand', 'ASSET', False, 'common'),
    ('RAWSTOCK', 'Raw Material Stock', 'ASSET', False, 'feeds'),
    ('FINSTOCK', 'Finished Feed Stock', 'ASSET', False, 'feeds'),

    ('CREDITORS', 'Creditors (Suppliers)', 'LIABILITY', True, 'common'),
    ('FARMERPAY', 'Farmer Payables', 'LIABILITY', True, 'feeds'),

    ('SALES', 'Sales', 'INCOME', False, 'chicken_center'),
    ('EGGSALES', 'Egg Sales', 'INCOME', False, 'layer'),
    ('CULLSALES', 'Cull Hen Sales', 'INCOME', False, 'layer'),
    ('MANURESALES', 'Manure Sales', 'INCOME', False, 'layer'),

    # Layer flock cost accumulation (work-in-progress asset) and input purchases
    ('FLOCKWIP', 'Flock Cost (WIP)', 'ASSET', False, 'layer'),
    ('EGGSTOCK', 'Egg Stock', 'ASSET', False, 'layer'),
    ('CHICKPUR', 'Chick Purchases', 'EXPENSE', False, 'layer'),
    ('PREMIXPUR', 'Premix Purchases', 'EXPENSE', False, 'layer'),
    ('MEDPUR', 'Medicine Purchases', 'EXPENSE', False, 'layer'),
    ('VACCINEPUR', 'Vaccine Purchases', 'EXPENSE', False, 'layer'),
    # Stock a flock used, charged to it (tagged to its cost centre) against one offset line.
    ('FEEDUSED', 'Feed used by flocks', 'EXPENSE', False, 'layer'),
    ('MEDUSED', 'Medicine, vaccine and premix used by flocks', 'EXPENSE', False, 'layer'),
    ('STOCKUSED', 'Stock charged to flocks (offset)', 'EXPENSE', False, 'layer'),
    ('OTHERUSED', 'Other costs charged to flocks', 'EXPENSE', False, 'layer'),

    ('PURCHASES', 'Purchases', 'EXPENSE', False, 'chicken_center'),
    ('RAWPUR', 'Raw Material Purchases', 'EXPENSE', False, 'feeds'),
    ('TRANSPORT', 'Transport', 'EXPENSE', False, 'common'),
    ('LABOUR', 'Labour', 'EXPENSE', False, 'common'),
    ('ICE', 'Ice', 'EXPENSE', False, 'chicken_center'),
    ('FUEL', 'Fuel', 'EXPENSE', False, 'common'),
    ('WOOD', 'Wood', 'EXPENSE', False, 'common'),
    ('COVERS', 'Covers', 'EXPENSE', False, 'common'),
    ('FOOD', 'Food / Meals', 'EXPENSE', False, 'common'),
    ('STATIONERY', 'Stationery', 'EXPENSE', False, 'common'),
    ('RENT', 'Rent', 'EXPENSE', False, 'common'),
    ('ELECTRICITY', 'Electricity', 'EXPENSE', False, 'common'),
    ('MILLING', 'Milling / Production Overhead', 'EXPENSE', False, 'feeds'),
    ('SHRINKAGE', 'Shrinkage / Mortality Loss', 'EXPENSE', False, 'common'),
    ('MISC', 'Miscellaneous', 'EXPENSE', False, 'common'),

    ('CAPITAL', 'Capital', 'EQUITY', False, 'common'),
    ('OBE', 'Opening Balance Equity', 'EQUITY', False, 'common'),
]


COGS = {'PURCHASES', 'RAWPUR', 'PREMIXPUR', 'MEDPUR', 'VACCINEPUR', 'CHICKPUR'}
# Stock a flock used is charged to it against an offset, so the pair nets to nothing for the business and
# only shows in profit per flock.
NETTED = {'FEEDUSED', 'MEDUSED', 'STOCKUSED', 'OTHERUSED'}
NETTING_GROUP = ('direct_exp', 'flock_charges', 'Charged to flocks')


def pnl_group(code):
    return 'COGS' if code in COGS else 'NETS' if code in NETTED else 'OPEX'


# The built-in ledgers (seed_accounts) and where each is filed.
LEDGER_GROUP = {
    'CASH': 'cash', 'BANK': 'bank', 'UPI': 'bank',
    'STOCK': 'stock', 'RAWSTOCK': 'stock', 'FINSTOCK': 'stock', 'EGGSTOCK': 'stock', 'FLOCKWIP': 'stock',
    'DEBTORS': 'debtors', 'CREDITORS': 'creditors', 'FARMERPAY': 'creditors',
    'SALES': 'sales', 'EGGSALES': 'sales', 'CULLSALES': 'sales', 'MANURESALES': 'sales',
    'PURCHASES': 'purchases', 'RAWPUR': 'purchases', 'CHICKPUR': 'purchases', 'PREMIXPUR': 'purchases',
    'MEDPUR': 'purchases', 'VACCINEPUR': 'purchases',
    'FEEDUSED': NETTING_GROUP[1], 'MEDUSED': NETTING_GROUP[1], 'STOCKUSED': NETTING_GROUP[1], 'OTHERUSED': NETTING_GROUP[1],
    'TRANSPORT': 'indirect_exp', 'LABOUR': 'indirect_exp', 'ICE': 'indirect_exp', 'FUEL': 'indirect_exp',
    'WOOD': 'indirect_exp', 'COVERS': 'indirect_exp', 'FOOD': 'indirect_exp', 'STATIONERY': 'indirect_exp',
    'RENT': 'indirect_exp', 'ELECTRICITY': 'indirect_exp', 'SHRINKAGE': 'indirect_exp', 'MISC': 'indirect_exp',
    # Not Direct Expenses: that would move it into cost of goods sold and change gross profit.
    'MILLING': 'indirect_exp',
    'CAPITAL': 'capital', 'OBE': 'capital',
}


def register():
    from accounting import registry
    registry.register_chart(businesses=CODES, default_business=DEFAULT_BUSINESS, business_defaults=defaults,
                            accounts=DEFAULT_ACCOUNTS, ledger_groups=LEDGER_GROUP, netting_group=NETTING_GROUP,
                            pnl_group=pnl_group)
