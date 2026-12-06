"""
Seed the default chart of accounts. Idempotent.
Run after migrating: python manage.py seed_accounts
"""
from accounting.business_defaults import CODES, defaults
from django.core.management.base import BaseCommand
from accounting.group_defaults import create_groups
from accounting.models import Account, AccountGroup, Business
from accounting.services.groups import file_unfiled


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
FLOCK_CHARGES = {'FEEDUSED', 'MEDUSED', 'STOCKUSED', 'OTHERUSED'}


def pnl_group(code):
    return 'COGS' if code in COGS else 'FLOCK' if code in FLOCK_CHARGES else 'OPEX'


class Command(BaseCommand):
    help = 'Seed default chart of accounts'

    def handle(self, *args, **opts):
        create_groups(AccountGroup)
        n = 0
        for code, name, atype, ctrl, biz in DEFAULT_ACCOUNTS:
            _, created = Account.objects.get_or_create(
                code=code,
                defaults={'name': name, 'type': atype, 'pnl_group': pnl_group(code),
                          'is_party_control': ctrl, 'business': biz})
            n += 1 if created else 0
        file_unfiled()                                 # ledgers an old migration made before groups existed
        # Each business's settings row (the migration makes them; this brings back any that are missing).
        for code in CODES:
            Business.objects.get_or_create(code=code, defaults=defaults(code))
        self.stdout.write(self.style.SUCCESS(
            f'Chart of accounts seeded ({n} new, {len(DEFAULT_ACCOUNTS)} total).'))
