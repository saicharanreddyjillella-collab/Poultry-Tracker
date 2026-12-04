"""C12 cost centres (shared core): any voucher line can carry one; profit per centre; a Layer flock
is a centre and its sales, chicks, feed, medicine and expenses are tagged to it."""
import datetime
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, CostCentre, Entry, Party
from accounting.services import post_voucher, reverse_voucher
from accounting.services.ledger import cost_centre_report
from core.models import AppRole, UserProfile

TODAY = datetime.date.today()


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


def row(rep, name):
    return next(r for r in rep['rows'] if r['name'] == name)


def test_profit_per_centre_with_children_and_untagged(books):
    truck = CostCentre.objects.create(name='Truck', kind='VEHICLE', business='layer')
    shed = CostCentre.objects.create(name='Shed 1', kind='SHED', business='layer')
    pen = CostCentre.objects.create(name='Pen A', kind='OTHER', business='layer', parent=shed)
    post_voucher(date=TODAY, vtype='EXPENSE', narration='diesel', business='layer', lines=[
        {'account': 'FUEL', 'debit': 500, 'cost_centre': truck}, {'account': 'CASH', 'credit': 500}])
    post_voucher(date=TODAY, vtype='SALE', narration='manure', business='layer', lines=[
        {'account': 'CASH', 'debit': 800}, {'account': 'MANURESALES', 'credit': 800, 'cost_centre': pen}])
    post_voucher(date=TODAY, vtype='JOURNAL', narration='to shed', business='layer', lines=[
        {'account': 'FEEDUSED', 'debit': 300, 'cost_centre': shed}, {'account': 'STOCKUSED', 'credit': 300}])
    post_voucher(date=TODAY, vtype='EXPENSE', narration='misc', business='layer', lines=[
        {'account': 'MISC', 'debit': 50}, {'account': 'CASH', 'credit': 50}])
    v = post_voucher(date=TODAY, vtype='EXPENSE', narration='oops', business='layer', lines=[
        {'account': 'FUEL', 'debit': 999, 'cost_centre': truck}, {'account': 'CASH', 'credit': 999}])
    reverse_voucher(v)
    rep = cost_centre_report('layer')
    assert (row(rep, 'Truck')['cost'], row(rep, 'Truck')['profit']) == (Decimal('500'), Decimal('-500'))
    assert row(rep, 'Pen A')['income'] == Decimal('800')
    assert (row(rep, 'Shed 1')['income'], row(rep, 'Shed 1')['cost']) == (Decimal('800'), Decimal('300'))   # its pen too
    # shared row: misc 50 less the 300 offset of stock charged to the shed
    assert rep['untagged'] == {'income': Decimal('0'), 'cost': Decimal('-250'), 'profit': Decimal('250')}


def test_reversal_keeps_the_tag(books):
    truck = CostCentre.objects.create(name='Truck', kind='VEHICLE', business='layer')
    v = post_voucher(date=TODAY, vtype='EXPENSE', narration='x', business='layer', lines=[
        {'account': 'FUEL', 'debit': 100, 'cost_centre': truck}, {'account': 'CASH', 'credit': 100}])
    rev = reverse_voucher(v)
    assert rev.entries.get(account__code='FUEL').cost_centre == truck


@pytest.fixture
def layer(books, admin_user):
    from inventory.models import Item, Unit
    from layer_farm.models import DailyEntry, LayerFarm, LayerFlock
    farm = LayerFarm.objects.create(name='L', code='L1')
    a = LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=3000, placement_date=TODAY - datetime.timedelta(days=150))
    b = LayerFlock.objects.create(farm=farm, name='Batch-B', bird_count=1000, placement_date=TODAY - datetime.timedelta(days=90))
    DailyEntry.objects.create(flock=a, date=TODAY, eggs=2700, feed_kg=330)
    trader = Party.objects.create(name='Egg Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    vendor = Party.objects.create(name='Hatchery', business='layer', party_type='SUPPLIER',
                                  control_account=Account.objects.get(code='CREDITORS'))
    feed = Item.objects.create(name='Layer feed', base_unit=Unit.objects.get(symbol='kg'), business='layer', kind='FINISHED')
    return {'a': a, 'b': b, 'trader': trader, 'vendor': vendor, 'feed': feed}


def test_flocks_are_centres_and_close_with_them(layer):
    a = layer['a']
    c = CostCentre.objects.get(source_module='layer.flock', source_ref=str(a.id))
    assert (c.name, c.kind, c.active) == ('Batch-A', 'FLOCK', True)
    a.name, a.status = 'Batch-A 2026', 'CLOSED'
    a.save()
    c.refresh_from_db()
    assert (c.name, c.active) == ('Batch-A 2026', False)


def test_layer_money_is_tagged_to_its_flock(layer):
    from layer_farm.models import FeedBatch
    from layer_farm.services import (apply_to_flock, create_egg_sale, create_expense, create_purchase,
                                     send_feed_to_flock)
    a, b = layer['a'], layer['b']
    create_egg_sale(party=layer['trader'], flock=a, date=TODAY, trays=10, rate_per_tray=150)
    create_purchase(vendor=layer['vendor'], kind='CHICK', date=TODAY, qty=1000, rate=40, flock=b)
    FeedBatch.objects.create(date=TODAY, feed_item=layer['feed'], output_kg=1000, materials_cost=30000,
                             total_cost=30000, cost_per_kg=30)
    send_feed_to_flock(flock=a, feed_item=layer['feed'], date=TODAY, qty_kg=100)
    apply_to_flock(flock=a, kind='MEDICINE', date=TODAY, amount=700)
    create_expense(date=TODAY, account_code='LABOUR', amount=4000, split_across_flocks=True)   # 3000 : 1000 birds
    rep = cost_centre_report('layer')
    ra, rb = row(rep, 'Batch-A'), row(rep, 'Batch-B')
    assert ra['income'] == Decimal('1500')
    assert ra['cost'] == Decimal('3000') + Decimal('700') + Decimal('3000')      # feed + medicine + 3/4 of labour
    assert rb['cost'] == Decimal('40000') + Decimal('1000')                      # chicks + 1/4 of labour
    # the flock's own cost lines agree with its centre
    assert a.total_cost == ra['cost'] and b.total_cost == rb['cost']


def test_history_is_tagged_by_the_migration(layer):
    from layer_farm.models import FlockCost
    a, b = layer['a'], layer['b']
    v = post_voucher(date=TODAY, vtype='EXPENSE', narration='old labour', business='layer', lines=[
        {'account': 'LABOUR', 'debit': 400}, {'account': 'CASH', 'credit': 400}])
    FlockCost.objects.create(flock=a, date=TODAY, category='LABOUR', amount=300, voucher=v)
    FlockCost.objects.create(flock=b, date=TODAY, category='LABOUR', amount=100, voucher=v)
    w = post_voucher(date=TODAY, vtype='JOURNAL', narration='old feed', business='layer', lines=[
        {'account': 'FLOCKWIP', 'debit': 250}, {'account': 'FINSTOCK', 'credit': 250}], source_module='layer.feedtoflock')
    FlockCost.objects.create(flock=b, date=TODAY, category='FEED', amount=250, voucher=w)
    import_module('layer_farm.migrations.0006_flock_cost_centres').tag_history(django_apps, None)
    assert sorted((e.debit, e.cost_centre.name) for e in Entry.objects.filter(voucher=v, debit__gt=0)) == \
        [(Decimal('100'), 'Batch-B'), (Decimal('300'), 'Batch-A')]
    assert w.entries.get(account__code='FLOCKWIP').cost_centre.name == 'Batch-B'
    assert sum(e.debit for e in v.entries.all()) == sum(e.credit for e in v.entries.all())


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


def test_api(layer, admin_user):
    owner = client_for(admin_user)
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    manager = client_for(u)
    body = {'name': 'Tractor', 'kind': 'VEHICLE', 'business': 'layer'}
    assert manager.post('/api/accounting/cost-centres/', body, format='json').status_code == 403
    assert owner.post('/api/accounting/cost-centres/', body, format='json').status_code == 201
    names = {c['name'] for c in manager.get('/api/accounting/cost-centres/', {'business': 'layer'}).data}
    assert names == {'Batch-A', 'Batch-B', 'Tractor'}
    rep = manager.get('/api/accounting/reports/cost-centres/', {'business': 'layer'}).data
    assert {r['name'] for r in rep['rows']} == names
    flock_c = CostCentre.objects.get(name='Batch-A')
    assert owner.delete(f'/api/accounting/cost-centres/{flock_c.id}/').status_code == 400
