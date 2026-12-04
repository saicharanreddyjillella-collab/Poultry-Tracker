"""Layer Farm: daily entries, today's dashboard, egg sales against stock, and who may use it."""
import datetime
from decimal import Decimal
from unittest import mock

import pytest
from django.core.management import call_command
from django.utils import timezone

from accounting.models import Account, Party
from layer_farm.models import DailyEntry, LayerFarm, LayerFlock

TODAY = datetime.date.today()


@pytest.fixture
def accounts(db):
    call_command('seed_accounts', verbosity=0)


@pytest.fixture
def flock(db, admin_user):
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000,
                                     placement_date=TODAY - datetime.timedelta(days=150))


def entry(api, flock, **kw):
    data = {'flock': flock.id, 'date': str(TODAY), 'eggs': 850, 'broken': 10, 'feed_kg': '115',
            'mortality': 2, 'culls': 0}
    data.update(kw)
    return api.post('/api/layer/daily-entries/', data, format='json')


def test_daily_entry_saves_and_records_who(auth_admin, flock, admin_user):
    admin_user.first_name = 'Sai'
    admin_user.save()
    r = entry(auth_admin, flock)
    assert r.status_code == 201, r.data
    assert r.data['entered_by'] == 'Sai'
    flock.refresh_from_db()
    assert flock.live_birds == 998
    assert flock.egg_stock == 840


@pytest.mark.parametrize('kw, field', [
    ({'broken': 900}, 'broken'),
    ({'eggs': 1200, 'broken': 0}, 'eggs'),
    ({'date': str(TODAY + datetime.timedelta(days=1))}, 'date'),
    ({'date': str(TODAY - datetime.timedelta(days=400))}, 'date'),
    ({'mortality': 1001}, 'mortality'),
])
def test_daily_entry_rejects_impossible_figures(auth_admin, flock, kw, field):
    r = entry(auth_admin, flock, **kw)
    assert r.status_code == 400
    assert field in r.data


def test_one_entry_per_flock_per_day(auth_admin, flock):
    assert entry(auth_admin, flock).status_code == 201
    assert entry(auth_admin, flock).status_code == 400


def test_closed_flock_takes_no_new_entries(auth_admin, flock):
    flock.status = 'CLOSED'
    flock.save()
    r = entry(auth_admin, flock)
    assert r.status_code == 400 and 'flock' in r.data


def test_dashboard_shows_today(auth_admin, flock):
    other = LayerFlock.objects.create(farm=flock.farm, name='Batch-B', bird_count=500,
                                      placement_date=TODAY - datetime.timedelta(days=100))
    entry(auth_admin, flock, date=str(TODAY - datetime.timedelta(days=1)), eggs=800)
    entry(auth_admin, flock)
    d = auth_admin.get('/api/layer/dashboard/').data
    assert d['entries_today'] == {'done': 1, 'due': 2}
    assert d['eggs_today'] == 850
    rows = {r['flock_name']: r for r in d['flocks']}
    assert rows['Batch-A']['entry_today'] is True
    assert rows['Batch-A']['laying_pct_today'] == round(850 / 996 * 100, 1)   # two days of 2 deaths
    assert rows['Batch-A']['age_weeks'] == 150 // 7
    assert rows['Batch-B']['entry_today'] is False and rows['Batch-B']['last_entry'] is None
    assert d['trend_eggs'][-2:] == [800, 850]
    assert len(d['trend_eggs']) == 14
    assert other.id in [r['flock_id'] for r in d['flocks']]


def test_day_follows_india_not_server_clock(flock):
    """BUG-032: at 01:30 IST the server's UTC clock still says yesterday."""
    late_utc = timezone.make_aware(datetime.datetime.combine(TODAY, datetime.time(20, 0)), datetime.timezone.utc)
    with mock.patch('django.utils.timezone.now', return_value=late_utc):
        assert flock.age_days == 151


def test_egg_sale_only_from_stock(auth_admin, flock, accounts):
    trader = Party.objects.create(name='Egg Trader', control_account=Account.objects.get(code='DEBTORS'),
                                  business='layer')
    entry(auth_admin, flock, eggs=600, broken=0)          # 20 trays in stock
    sell = lambda trays: auth_admin.post('/api/layer/egg-sales/', {
        'party': trader.id, 'flock': flock.id, 'date': str(TODAY), 'trays': trays, 'rate_per_tray': '150'}, format='json')
    assert sell(25).status_code == 400
    r = sell(20)
    assert r.status_code == 201, r.data
    assert Decimal(r.data['amount']) == Decimal('3000.00')
    flock.refresh_from_db()
    assert flock.egg_stock == 0


def test_layer_is_admin_only(api, supervisor_user, flock):
    r = api.post('/api/auth/login/', {'username': 'sup', 'password': 'pass12345'}, format='json')
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    assert api.get('/api/layer/dashboard/').status_code == 403
    assert api.post('/api/layer/daily-entries/', {'flock': flock.id}, format='json').status_code == 403
    assert DailyEntry.objects.count() == 0


def test_paid_status_and_flock_money_come_from_the_books(auth_admin, accounts, flock):
    """Egg-sale paid status is the core's receivables; the flock's earnings and costs are its cost
    centre — Layer keeps no copies."""
    trader = Party.objects.create(name='Egg Trader', control_account=Account.objects.get(code='DEBTORS'),
                                  business='layer')
    entry(auth_admin, flock, eggs=900, broken=0)
    for trays in (10, 5):
        assert auth_admin.post('/api/layer/egg-sales/', {'party': trader.id, 'flock': flock.id, 'date': str(TODAY),
                                                         'trays': trays, 'rate_per_tray': '100'}, format='json').status_code == 201
    auth_admin.post('/api/layer/collections/', {'party': trader.id, 'date': str(TODAY), 'amount': '1200'}, format='json')
    rows = sorted(auth_admin.get('/api/layer/egg-sales/').data, key=lambda r: r['id'])
    assert [(r['status'], r['amount_due']) for r in rows] == [('PAID', Decimal('0')), ('PARTLY', Decimal('300'))]
    auth_admin.post('/api/layer/expenses/', {'date': str(TODAY), 'account_code': 'LABOUR', 'amount': '400',
                                             'mode': 'CASH', 'split_across_flocks': False, 'flock': flock.id}, format='json')
    s = auth_admin.get(f'/api/layer/flocks/{flock.id}/summary/').data
    assert (s['income'], s['total_cost'], s['net_position']) == (Decimal('1500'), Decimal('400'), Decimal('1100'))
    assert s['cost_lines'] == [{'category': 'Labour', 'code': 'LABOUR', 'amount': Decimal('400')}]
    costs = auth_admin.get(f'/api/layer/flocks/{flock.id}/costs/').data
    assert [(c['category'], c['amount']) for c in costs] == [('Labour', Decimal('400'))]
