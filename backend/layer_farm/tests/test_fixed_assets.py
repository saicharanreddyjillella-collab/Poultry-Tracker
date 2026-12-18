"""Fixed assets on the Layer farm: all of it is the accounting core's register. These tests show the farm needs
no code of its own: a shed's depreciation is shared across the flocks by the ordinary overhead rules."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, AccountGroup, AllocationRule, DepreciationRun, FixedAsset
from accounting.services import assets, profit_and_loss
from accounting.services.ledger import cost_centre_report
from core.models import AppRole
from layer_farm.services import overheads
from layer_farm.tests.test_overheads import flocks, rows  # noqa: F401  (fixtures: two flocks, June 2026)

D = Decimal


def shed_asset(**kw):
    Account.objects.get_or_create(code='SHEDS', defaults={'name': 'Sheds', 'business': 'layer',
                                                          'group': AccountGroup.objects.get(code='fixed_assets')})
    args = dict(business='layer', name='Shed 1', asset_account='SHEDS', cost=365000, in_use_from=datetime.date(2026, 6, 1),
                method='SL', rate=10, paid_from={'account': 'CASH'})
    args.update(kw)
    return assets.create_asset(**args)


def test_a_sheds_depreciation_reaches_the_flocks_through_the_sharing_rules(flocks):  # noqa: F811
    shed_asset()                                                   # 36,500 a year: June is 3,000.00
    AllocationRule.objects.create(business='layer', account_code=assets.DEPRECIATION, base='BIRD_DAYS')
    assets.run('layer', '2026-06')
    assert rows() == ({'A': 0, 'B': 0}, 3000)                      # waiting, on neither flock
    overheads.run('2026-06')
    assert rows() == ({'A': D('2537.04'), 'B': D('462.96')}, 0)    # 27,400 : 5,000 bird-days
    p = profit_and_loss(datetime.date(2026, 1, 1), datetime.date(2026, 12, 31), 'layer')
    r = cost_centre_report('layer')
    assert sum(x['profit'] for x in r['rows']) + r['untagged']['profit'] == p['net_profit']


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('meena', password='x')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


BODY = {'business': 'layer', 'name': 'Shed 2', 'asset_account': 'SHEDS', 'cost': 73000, 'in_use_from': '2026-06-01',
        'method': 'SL', 'rate': 10, 'paid_from': {'kind': 'account', 'account': 'CASH'}}


def test_the_owner_adds_posts_sells_and_undoes_through_the_api(flocks, owner):  # noqa: F811
    shed_asset(name='Seed', cost=1)                                # makes the SHEDS ledger
    FixedAsset.objects.all().delete()
    r = owner.post('/api/accounting/fixed-assets/', BODY, format='json')
    assert r.status_code == 201, r.content
    aid = r.json()['id']
    assert owner.get('/api/accounting/fixed-assets/?business=layer').json()['assets'][0]['name'] == 'Shed 2'
    p = owner.get('/api/accounting/depreciation/preview/?business=layer&month=2026-06').json()
    assert p['total'] == 600 and p['rows'][0]['days'] == 30 and not p['blocked']      # 7,300 x 30/365
    assert DepreciationRun.objects.count() == 0                                          # a preview posts nothing
    run = owner.post('/api/accounting/depreciation/run/', {'business': 'layer', 'month': '2026-06'}, format='json')
    assert run.status_code == 201 and run.json()['amount'] == 600
    assert owner.post('/api/accounting/depreciation/run/', {'business': 'layer', 'month': '2026-06'},
                      format='json').status_code == 400
    undo = owner.post(f"/api/accounting/depreciation/runs/{run.json()['id']}/undo/")
    assert undo.status_code == 200 and undo.json()['undone'] is True
    s = owner.post(f'/api/accounting/fixed-assets/{aid}/sell-preview/', {'date': '2026-06-30', 'price': 60000}, format='json')
    assert s.status_code == 200 and s.json()['part_month'] == 600 and s.json()['result'] == D('60000') - D('72400')
    sold = owner.post(f'/api/accounting/fixed-assets/{aid}/sell/',
                      {'date': '2026-06-30', 'price': 60000, 'received_in': 'CASH'}, format='json')
    assert sold.status_code == 201
    assert owner.post(f'/api/accounting/fixed-assets/{aid}/undo-sale/').status_code == 200
    assert owner.delete(f'/api/accounting/fixed-assets/{aid}/').status_code == 204


def test_a_manager_may_look_but_not_change(flocks, owner, manager):  # noqa: F811
    shed_asset()
    assert manager.get('/api/accounting/fixed-assets/?business=layer').status_code == 200
    assert manager.post('/api/accounting/fixed-assets/', BODY, format='json').status_code == 403
    assert manager.post('/api/accounting/depreciation/run/', {'business': 'layer', 'month': '2026-06'},
                        format='json').status_code == 403
    aid = FixedAsset.objects.get().id
    assert manager.post(f'/api/accounting/fixed-assets/{aid}/sell/', {'date': '2026-06-30', 'price': 1},
                        format='json').status_code == 403
    assert manager.patch(f'/api/accounting/fixed-assets/{aid}/', {'name': 'x'}, format='json').status_code == 403


def test_the_owner_names_the_business_in_the_query(flocks, owner):  # noqa: F811
    assert owner.get('/api/accounting/fixed-assets/').status_code == 400
