"""The data migrations that moved Layer's own records into the shared books: run them on
old-style data and check nothing is lost — flock costs (tagged to cost centres, split expenses
split, untagged ones charged to the flock) and how collections were matched to egg-sale bills."""
import datetime
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

TODAY = datetime.date.today()
BEFORE = [('layer_farm', '0005_eggsale_invoice_purchase_invoice'), ('accounting', '0007_pnl_groups'),
          ('invoicing', '0002_line_cost_centre'), ('inventory', '0003_valuation_and_counts')]
LATEST = [('layer_farm', '0010_bird_sales_flock_closed_on')]


def migrate(targets):
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate(targets)
    return ex.loader.project_state(targets).apps


@pytest.mark.django_db(transaction=True)
def test_old_layer_records_carry_into_the_books():
    old = migrate(BEFORE)
    Account = old.get_model('accounting', 'Account')
    for code, t in (('CASH', 'ASSET'), ('DEBTORS', 'ASSET'), ('EGGSALES', 'INCOME'), ('LABOUR', 'EXPENSE'),
                    ('FLOCKWIP', 'ASSET'), ('FINSTOCK', 'ASSET'), ('MISC', 'EXPENSE'),
                    ('FEEDUSED', 'EXPENSE'), ('MEDUSED', 'EXPENSE'), ('STOCKUSED', 'EXPENSE')):
        Account.objects.create(code=code, name=code, type=t, business='layer',
                               is_party_control=code == 'DEBTORS')
    A = {a.code: a for a in Account.objects.all()}
    Voucher, Entry = old.get_model('accounting', 'Voucher'), old.get_model('accounting', 'Entry')
    Party = old.get_model('accounting', 'Party')
    Farm, Flock = old.get_model('layer_farm', 'LayerFarm'), old.get_model('layer_farm', 'LayerFlock')
    FlockCost, EggSale = old.get_model('layer_farm', 'FlockCost'), old.get_model('layer_farm', 'EggSale')
    Collection, Allocation = old.get_model('layer_farm', 'Collection'), old.get_model('layer_farm', 'Allocation')

    def voucher(module, lines):
        v = Voucher.objects.create(date=TODAY, type='JOURNAL', business='layer', source_module=module)
        for code, d, c in lines:
            Entry.objects.create(voucher=v, account=A[code], debit=d, credit=c,
                                 party=trader if code == 'DEBTORS' else None)
        return v

    farm = Farm.objects.create(name='L', code='L1')
    a = Flock.objects.create(farm=farm, name='Batch-A', bird_count=3000, placement_date=TODAY)
    b = Flock.objects.create(farm=farm, name='Batch-B', bird_count=1000, placement_date=TODAY)
    trader = Party.objects.create(name='Trader', business='layer', control_account=A['DEBTORS'])
    split = voucher('layer.expense', [('LABOUR', 400, 0), ('CASH', 0, 400)])
    FlockCost.objects.create(flock=a, date=TODAY, category='LABOUR', amount=300, voucher=split)
    FlockCost.objects.create(flock=b, date=TODAY, category='LABOUR', amount=100, voucher=split)
    feed = voucher('layer.feedtoflock', [('FLOCKWIP', 250, 0), ('FINSTOCK', 0, 250)])
    FlockCost.objects.create(flock=b, date=TODAY, category='FEED', amount=250, voucher=feed)
    odd = voucher('layer.expense', [('LABOUR', 60, 0), ('MISC', 40, 0), ('CASH', 0, 100)])   # two cost lines: not taggable
    FlockCost.objects.create(flock=a, date=TODAY, category='OVERHEAD', amount=100, voucher=odd)
    med = voucher('layer.expense', [('LABOUR', 30, 0), ('MISC', 20, 0), ('CASH', 0, 50)])
    FlockCost.objects.create(flock=b, date=TODAY, category='MEDICINE', amount=50, voucher=med)
    s1 = voucher('layer.eggsale', [('DEBTORS', 1000, 0), ('EGGSALES', 0, 1000)])
    s2 = voucher('layer.eggsale', [('DEBTORS', 500, 0), ('EGGSALES', 0, 500)])
    e1 = EggSale.objects.create(party=trader, flock=a, date=TODAY, trays=10, rate_per_tray=100, amount=1000, voucher=s1)
    e2 = EggSale.objects.create(party=trader, flock=a, date=TODAY, trays=5, rate_per_tray=100, amount=500, voucher=s2)
    r = voucher('layer.collection', [('CASH', 500, 0), ('DEBTORS', 0, 500)])
    c = Collection.objects.create(party=trader, date=TODAY, amount=500, voucher=r)
    Allocation.objects.create(collection=c, egg_sale=e2, amount=500)        # paid the newer bill

    migrate(LATEST)
    call_command('migrate', verbosity=0)       # the books' own later steps (groups) too: the checks below use today's models

    from accounting.models import Party as P
    from accounting.services import open_items
    from layer_farm.models import LayerFlock
    fa, fb = LayerFlock.objects.get(name='Batch-A'), LayerFlock.objects.get(name='Batch-B')
    assert fb.total_cost == Decimal('400')                     # 100 labour share + 250 feed + 50 medicine
    assert fa.total_cost == Decimal('400')                     # 300 labour share + the untaggable 100
    assert fa.income == Decimal('1500')
    # Untagged costs land on the right account: chicks/labour/overhead are NOT labelled as medicine.
    from accounting.models import Entry
    used = lambda v: set(Entry.objects.filter(voucher_id=v.id, cost_centre__isnull=False, account__type='EXPENSE',
                                              account__code__in=['FEEDUSED', 'MEDUSED', 'OTHERUSED'])
                         .values_list('account__code', flat=True))
    assert used(odd) == {'OTHERUSED'}
    assert used(med) == {'MEDUSED'}
    from accounting.models import Account as Acc
    other = Acc.objects.get(code='OTHERUSED')
    assert (other.type, other.business, other.pnl_group) == ('EXPENSE', 'layer', 'FLOCK')
    o = open_items(P.objects.get(name='Trader'))
    assert [(b['voucher_id'], b['due']) for b in o['bills']] == [(s1.id, Decimal('1000'))]   # matching kept
