"""The P&L the standard way — Revenue − Cost of goods sold (opening stock + purchases − closing
stock) = Gross profit − Operating expenses = Net profit — and a Layer balance sheet with no
negative stock accounts."""
import datetime
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps as django_apps
from django.core.management import call_command

from accounting.models import Account, Party
from accounting.services import balance_sheet, pnl_detailed, post_voucher, profit_and_loss
from accounting.services.ledger import cost_centre_report

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def farm(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    from inventory.models import Item, Unit
    from layer_farm.models import DailyEntry, LayerFarm, LayerFlock
    kg = Unit.objects.get(symbol='kg')
    f = LayerFarm.objects.create(name='L', code='L1')
    flock = LayerFlock.objects.create(farm=f, name='Batch-A', bird_count=1000, placement_date=TODAY - 200 * DAY)
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=900, feed_kg=110)
    return {
        'flock': flock,
        'maize': Item.objects.create(name='Maize', base_unit=kg, business='layer', kind='RAW'),
        'feed': Item.objects.create(name='Layer feed', base_unit=kg, business='layer', kind='FINISHED'),
        'vit': Item.objects.create(name='Vitamin mix', base_unit=kg, business='layer', kind='RAW'),
        'vendor': Party.objects.create(name='Supplier', business='layer', party_type='SUPPLIER',
                                       control_account=Account.objects.get(code='CREDITORS')),
        'trader': Party.objects.create(name='Trader', business='layer', control_account=Account.objects.get(code='DEBTORS')),
    }


def run_month(farm):
    """Buy maize 1000 kg @ 20 and vitamins 10 kg @ 100; make 800 kg feed from 800 kg maize; feed
    500 kg and 4 kg vitamins to the flock; sell 20 trays @ 150; pay labour 2000."""
    from layer_farm.services import (apply_to_flock, create_egg_sale, create_expense, create_feed_batch,
                                     create_purchase, send_feed_to_flock)
    d = TODAY - 2 * DAY
    create_purchase(vendor=farm['vendor'], kind='RAW', item=farm['maize'], date=d, qty=1000, rate=20)
    create_purchase(vendor=farm['vendor'], kind='MEDICINE', item=farm['vit'], date=d, qty=10, rate=100)
    create_feed_batch(date=d, feed_item=farm['feed'], output_kg=800, inputs=[{'item': farm['maize'], 'qty_kg': 800, 'cost': 16000}])
    send_feed_to_flock(flock=farm['flock'], feed_item=farm['feed'], date=TODAY - DAY, qty_kg=500)
    apply_to_flock(flock=farm['flock'], kind='MEDICINE', date=TODAY - DAY, amount=400, item=farm['vit'], qty=4)
    create_egg_sale(party=farm['trader'], flock=farm['flock'], date=TODAY, trays=20, rate_per_tray=150)
    create_expense(date=TODAY, account_code='LABOUR', amount=2000, flock=farm['flock'])


def test_pnl_is_revenue_less_cogs_less_opex(farm):
    run_month(farm)
    p = pnl_detailed(TODAY - 30 * DAY, TODAY, business='layer')
    # stock left: maize 200 × 20 = 4000, feed 300 × 20 = 6000, vitamins 6 × 100 = 600
    assert p['revenue'] == Decimal('3000')
    assert (p['opening_stock'], p['purchases'], p['closing_stock']) == (Decimal('0'), Decimal('21000'), Decimal('10600.00'))
    assert p['cogs'] == Decimal('10400.00')                              # what was used: feed 10000 + vitamins 400
    assert p['gross_profit'] == Decimal('-7400.00')
    assert p['operating_expenses'] == Decimal('2000') and p['net_profit'] == Decimal('-9400.00')
    assert {x['code'] for x in p['purchase_lines']} == {'RAWPUR', 'MEDPUR'}
    assert 'FEEDUSED' not in {x['code'] for x in p['expense_lines'] + p['opex_lines']}   # flock charges net out
    s = profit_and_loss(TODAY - 30 * DAY, TODAY, business='layer')
    assert s['net_profit'] == s['profit'] == p['net_profit']


def test_balance_sheet_has_no_negative_stock_and_balances(farm):
    run_month(farm)
    bs = balance_sheet(business='layer')
    assets = {r['code']: r['amount'] for r in bs['assets']}
    assert not any(code in assets for code in ('FLOCKWIP', 'RAWSTOCK', 'FINSTOCK', 'STOCK'))
    assert assets['CLOSINGSTOCK'] == Decimal('10600.00')                  # cash is negative: none put in
    assert bs['balanced']


def test_flock_profit_uses_the_same_formula_and_everything_adds_up(farm):
    run_month(farm)
    rep = cost_centre_report('layer', TODAY - 30 * DAY, TODAY)
    [a] = [r for r in rep['rows'] if r['name'] == 'Batch-A']
    assert (a['income'], a['cost']) == (Decimal('3000'), Decimal('10000') + Decimal('400') + Decimal('2000'))
    assert farm['flock'].total_cost == a['cost']
    total = sum((r['profit'] for r in rep['rows']), Decimal('0')) + rep['untagged']['profit']
    assert total == pnl_detailed(TODAY - 30 * DAY, TODAY, business='layer')['net_profit']


def test_past_entries_are_rebooked(farm):
    """Entries booked the old way (Flock Cost WIP / feed stock) are moved to the flock charge pair,
    and feed batches lose their money lines."""
    old = [
        ('layer.feedtoflock', [{'account': 'FLOCKWIP', 'debit': 500}, {'account': 'FINSTOCK', 'credit': 500}]),
        ('layer.application', [{'account': 'FLOCKWIP', 'debit': 80}, {'account': 'STOCK', 'credit': 80}]),
        ('layer.feedbatch', [{'account': 'FINSTOCK', 'debit': 900}, {'account': 'RAWSTOCK', 'credit': 800},
                             {'account': 'MILLING', 'credit': 100}]),
    ]
    vs = [post_voucher(date=TODAY, vtype='JOURNAL', narration=m, business='layer', source_module=m, lines=l) for m, l in old]
    import_module('layer_farm.migrations.0008_rebook_stock_use').rebook(django_apps, None)
    assert sorted(e.account.code for e in vs[0].entries.all()) == ['FEEDUSED', 'STOCKUSED']
    assert sorted(e.account.code for e in vs[1].entries.all()) == ['MEDUSED', 'STOCKUSED']
    assert vs[2].entries.count() == 0
    assets = {r['code'] for r in balance_sheet(business='layer')['assets']}
    assert not assets & {'FLOCKWIP', 'RAWSTOCK', 'FINSTOCK', 'STOCK'}
