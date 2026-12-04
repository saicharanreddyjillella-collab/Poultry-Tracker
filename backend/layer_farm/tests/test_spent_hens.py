"""Spent hens and flock close-out (L14): selling a flock's birds to a trader, closing the flock
once no birds are left, and the flock's whole-life report."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from core.models import AppRole, AppSetting, UserProfile
from invoicing.services import cancel_invoice
from layer_farm.models import BirdSale, DailyEntry, LayerFarm, LayerFlock, Shed, FlockShed
from layer_farm.production import daily_rows
from layer_farm.services import close_flock, create_bird_sale, create_purchase, create_egg_sale, reopen_flock

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


@pytest.fixture
def farm(db):
    return LayerFarm.objects.create(name='Sai Ram Layers', code='L1')


@pytest.fixture
def flock(books, farm):
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, placement_date=TODAY - 10 * DAY)


@pytest.fixture
def trader(books):
    return Party.objects.create(name='Hen Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))


def sell(flock, trader, birds=100, basis='PER_BIRD', rate='100', **kw):
    return create_bird_sale(flock=flock, party=trader, date=TODAY, birds=birds, rate_basis=basis, rate=rate, **kw)


def test_amount_per_kg_and_per_bird(flock, trader):
    a = sell(flock, trader, birds=200, basis='PER_KG', rate='90', weight_kg='400')
    assert a.amount == Decimal('36000.00') and a.weight_kg == Decimal('400')
    b = sell(flock, trader, birds=50, basis='PER_BIRD', rate='125.50', weight_kg='90')
    assert b.amount == Decimal('6275.00') and b.weight_kg == Decimal('90')
    assert 'Spent hens' in str(a)


def test_invoice_is_tagged_to_the_flock(flock, trader):
    s = sell(flock, trader, birds=100, rate='150')
    assert s.invoice.number and s.voucher_id == s.invoice.voucher_id
    line = s.invoice.lines.get()
    assert line.account.code == 'CULLSALES' and line.cost_centre == flock.cost_centre()
    assert line.unit_label == 'birds' and 'Spent hens (Batch-A) — 100 birds' in line.description
    assert flock.income == Decimal('15000')
    assert [(x['code'], x['amount']) for x in flock.cost_lines()] == [('CULLSALES', Decimal('15000.00'))]
    s.invoice.refresh_from_db()
    assert s.invoice.whatsapp_status == 'no_phone'


@pytest.mark.parametrize('kw, msg', [
    ({'birds': 0}, 'at least 1'),
    ({'rate': 0}, 'Rate must be positive'),
    ({'basis': 'PER_KG'}, 'weight'),
    ({'basis': 'PER_KG', 'weight_kg': 0}, 'weight'),
    ({'birds': 1001}, 'Only 1000 birds in Batch-A'),
])
def test_bad_sales_refused(flock, trader, kw, msg):
    with pytest.raises(ValidationError, match=msg):
        sell(flock, trader, **kw)
    assert not BirdSale.objects.exists()


def test_cannot_sell_more_than_live_or_from_closed_flock(flock, trader):
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=0, mortality=100)
    sell(flock, trader, birds=850)
    with pytest.raises(ValidationError, match='Only 50 birds in Batch-A'):
        sell(flock, trader, birds=51)
    sell(flock, trader, birds=50)
    DailyEntry.objects.filter(flock=flock).update(mortality=0)
    flock.status = 'CLOSED'
    flock.save()
    with pytest.raises(ValidationError, match='closed'):
        sell(flock, trader, birds=1)


def test_live_birds_go_down_and_come_back_when_cancelled(flock, trader):
    s = sell(flock, trader, birds=300)
    assert flock.birds_sold == 300 and flock.live_birds == 700
    cancel_invoice(s.invoice)
    assert flock.birds_sold == 0 and flock.live_birds == 1000
    assert flock.income == 0


def test_shed_birds_and_shed_required(books, farm, trader):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    s1, s2 = (Shed.objects.create(farm=farm, name=n, capacity=5000) for n in ('Shed 1', 'Shed 2'))
    f = LayerFlock.objects.create(farm=farm, name='Split', bird_count=1000, placement_date=TODAY - 10 * DAY)
    FlockShed.objects.create(flock=f, shed=s1, birds=600)
    FlockShed.objects.create(flock=f, shed=s2, birds=400)
    with pytest.raises(ValidationError, match='Pick the shed'):
        sell(f, trader, birds=10)
    with pytest.raises(ValidationError, match='Only 400 birds in Split in Shed 2'):
        sell(f, trader, birds=401, shed=s2)
    other = Shed.objects.create(farm=farm, name='Elsewhere', capacity=10)
    with pytest.raises(ValidationError, match='no birds in Elsewhere'):
        sell(f, trader, birds=1, shed=other)
    sale = sell(f, trader, birds=250, shed=s1)
    assert f.shed_birds() == {s1.id: 350, s2.id: 400} and f.live_birds == 750
    assert 'Shed 1' in sale.invoice.lines.get().description
    cancel_invoice(sale.invoice)
    assert f.shed_birds() == {s1.id: 600, s2.id: 400}


def test_laying_percent_uses_the_birds_still_there(flock, trader):
    DailyEntry.objects.create(flock=flock, date=TODAY - 3 * DAY, eggs=800)
    DailyEntry.objects.create(flock=flock, date=TODAY - 2 * DAY, eggs=400)
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=400)
    create_bird_sale(flock=flock, party=trader, date=TODAY - 2 * DAY, birds=200, rate_basis='PER_BIRD', rate='100')
    rows, housed = daily_rows(flock)
    assert housed == 1000                       # a sale never counts as birds housed
    assert [(r['live_birds'], r['laying_pct']) for r in rows] == [(1000, 80.0), (800, 50.0), (800, 50.0)]
    assert rows[-1]['hen_housed_eggs'] == 1.6


def test_laying_percent_per_shed(books, farm, trader):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    s1, s2 = (Shed.objects.create(farm=farm, name=n, capacity=5000) for n in ('Shed 1', 'Shed 2'))
    f = LayerFlock.objects.create(farm=farm, name='Split', bird_count=1000, placement_date=TODAY - 10 * DAY)
    FlockShed.objects.create(flock=f, shed=s1, birds=600)
    FlockShed.objects.create(flock=f, shed=s2, birds=400)
    DailyEntry.objects.create(flock=f, shed=s1, date=TODAY - DAY, eggs=300)
    DailyEntry.objects.create(flock=f, shed=s2, date=TODAY - DAY, eggs=300)
    create_bird_sale(flock=f, party=trader, date=TODAY - DAY, birds=200, shed=s2, rate_basis='PER_BIRD', rate='100')
    r1, _ = daily_rows(f, s1.id)
    r2, h2 = daily_rows(f, s2.id)
    assert r1[0]['live_birds'] == 600 and r1[0]['laying_pct'] == 50.0
    assert r2[0]['live_birds'] == 200 and r2[0]['laying_pct'] == 150.0 and h2 == 400


# ─── closing ───

def test_close_needs_no_birds_left_and_retires_the_cost_centre(flock, trader):
    flock_centre = flock.cost_centre()
    assert flock_centre.active
    s = sell(flock, trader, birds=900)
    with pytest.raises(ValidationError, match='100 birds are still in Batch-A: record their sale'):
        close_flock(flock, TODAY)
    sell(flock, trader, birds=100)
    close_flock(flock, TODAY)
    flock.refresh_from_db()
    assert flock.status == 'CLOSED' and flock.closed_on == TODAY
    flock_centre.refresh_from_db()
    assert not flock_centre.active
    reopen_flock(flock)
    flock.refresh_from_db()
    flock_centre.refresh_from_db()
    assert flock.status == 'ACTIVE' and flock.closed_on is None and flock_centre.active
    with pytest.raises(ValidationError, match='not closed'):
        reopen_flock(flock)
    assert s.id


def test_close_date_rules(flock, trader):
    sell(flock, trader, birds=1000)
    with pytest.raises(ValidationError, match='future'):
        close_flock(flock, TODAY + DAY)
    with pytest.raises(ValidationError, match='before the last entry or sale'):
        close_flock(flock, TODAY - DAY)
    flock.refresh_from_db()
    assert flock.status == 'ACTIVE'


def test_close_by_deaths_alone(flock):
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=0, mortality=600, culls=400)
    with pytest.raises(ValidationError, match='before the last entry'):
        close_flock(flock, TODAY - 2 * DAY)
    assert close_flock(flock).closed_on == TODAY


# ─── API ───

def post_sale(api, flock, trader, **kw):
    body = {'flock': flock.id, 'party': trader.id, 'date': str(TODAY), 'birds': 100, 'rate_basis': 'PER_KG',
            'rate': '90', 'weight_kg': '200'}
    body.update(kw)
    return api.post('/api/layer/bird-sales/', body, format='json')


def test_api_sale_and_list(manager, flock, trader):
    r = post_sale(manager, flock, trader)
    assert r.status_code == 201, r.data
    assert r.data['amount'] == '18000.00' and r.data['invoice_number'] and r.data['party_name'] == 'Hen Trader'
    assert r.data['flock_name'] == 'Batch-A' and r.data['is_reversed'] is False and r.data['shed_name'] is None
    assert len(manager.get(f'/api/layer/bird-sales/?flock={flock.id}').data) == 1
    assert manager.get('/api/layer/bird-sales/?flock=99999').data == []
    bad = post_sale(manager, flock, trader, birds=5000)
    assert bad.status_code == 400 and bad.data['error'] == 'Only 900 birds in Batch-A.'
    assert post_sale(manager, flock, trader, weight_kg=None).status_code == 400
    assert manager.post('/api/layer/bird-sales/', {'flock': flock.id}, format='json').status_code == 400
    f = manager.get(f'/api/layer/flocks/{flock.id}/').data
    assert f['birds_sold'] == 100 and f['live_birds'] == 900 and f['closed_on'] is None


def test_api_credit_limit_owner_override_only(owner, manager, flock, trader):
    trader.credit_limit = Decimal('1000')
    trader.save()
    r = post_sale(manager, flock, trader, allow_over_limit=True)
    assert r.status_code == 400 and 'credit limit' in r.data['error']
    assert post_sale(owner, flock, trader).status_code == 400
    assert post_sale(owner, flock, trader, allow_over_limit=True).status_code == 201


def test_api_close_and_reopen_are_owner_only(owner, manager, flock, trader):
    post_sale(owner, flock, trader, birds=1000)
    assert manager.post(f'/api/layer/flocks/{flock.id}/close/', {}, format='json').status_code == 403
    assert manager.post(f'/api/layer/flocks/{flock.id}/reopen/', {}, format='json').status_code == 403
    r = owner.post(f'/api/layer/flocks/{flock.id}/close/', {'date': str(TODAY + DAY)}, format='json')
    assert r.status_code == 400 and 'future' in r.data['error']
    r = owner.post(f'/api/layer/flocks/{flock.id}/close/', {}, format='json')
    assert r.status_code == 200 and r.data['status'] == 'CLOSED' and r.data['closed_on'] == str(TODAY)
    assert post_sale(owner, flock, trader, birds=1).status_code == 400
    assert owner.post(f'/api/layer/flocks/{flock.id}/close/', {}, format='json').status_code == 400
    r = owner.post(f'/api/layer/flocks/{flock.id}/reopen/', format='json')
    assert r.status_code == 200 and r.data['status'] == 'ACTIVE' and r.data['closed_on'] is None
    assert owner.post('/api/layer/flocks/99999/close/', {}, format='json').status_code == 404


def test_api_close_message_while_birds_remain(owner, flock):
    r = owner.post(f'/api/layer/flocks/{flock.id}/close/', {}, format='json')
    assert r.status_code == 400 and r.data['error'].startswith('1000 birds are still in Batch-A')


def test_api_reverse_restores_the_birds(owner, manager, flock, trader):
    sale_id = post_sale(manager, flock, trader, birds=400).data['id']
    assert manager.post(f'/api/layer/reverse/bird-sale/{sale_id}/').status_code == 403
    assert owner.post(f'/api/layer/reverse/bird-sale/{sale_id}/').status_code == 200
    flock.refresh_from_db()
    assert flock.live_birds == 1000 and flock.income == 0
    assert owner.get('/api/layer/bird-sales/').data[0]['is_reversed'] is True
    assert owner.post(f'/api/layer/reverse/bird-sale/{sale_id}/').status_code == 400


# ─── the report ───

@pytest.fixture
def worked_flock(flock, trader, books):
    """1000 birds; 1700 eggs laid (10 broken) over two days with 10 deaths; chicks ₹30,000;
    10 trays of eggs sold at ₹200; 400 hens sold at 600 kg × ₹80."""
    vendor = Party.objects.create(name='Chick Co', business='layer', party_type='SUPPLIER',
                                  control_account=Account.objects.get(code='CREDITORS'))
    create_purchase(vendor=vendor, kind='CHICK', date=TODAY - 9 * DAY, qty=1000, rate=30, flock=flock)
    DailyEntry.objects.create(flock=flock, date=TODAY - 3 * DAY, eggs=800, broken=10, feed_kg=100, mortality=10)
    DailyEntry.objects.create(flock=flock, date=TODAY - 2 * DAY, eggs=900, broken=0, feed_kg=100)
    create_egg_sale(party=trader, flock=flock, date=TODAY - DAY, trays=10, rate_per_tray=200)
    sell(flock, trader, birds=400, basis='PER_KG', rate='80', weight_kg='600')
    return flock


def test_flock_report_numbers(owner, worked_flock):
    f = worked_flock
    r = owner.get(f'/api/layer/flocks/{f.id}/report/')
    assert r.status_code == 200
    d = r.json()
    assert d['flock'] | {} == {'id': f.id, 'name': 'Batch-A', 'farm_name': 'Sai Ram Layers', 'status': 'ACTIVE',
                              'placement_date': str(TODAY - 10 * DAY), 'closed_on': None,
                              'age_at_placement_weeks': 0, 'days_kept': 10}
    assert d['birds'] == {'housed': 1000, 'mortality': 10, 'culls': 0, 'sold': 400, 'live': 590,
                          'mortality_pct': 1.0, 'livability_pct': 99.0}
    e = d['eggs']
    assert (e['total_eggs'], e['broken'], e['eggs_per_hen_housed'], e['eggs_in_stock'], e['peak_laying_pct']) == \
        (1700, 10, 1.7, 1700 - 10 - 300, 90.9)
    assert e['avg_laying_pct'] == round((80.8 + 90.9) / 2, 1)
    assert d['feed'] == {'total_feed_kg': 200.0, 'feed_per_egg_g': round(200000 / 1700, 1),
                         'feed_per_dozen_kg': round(200 * 12 / 1700, 3)}
    m = d['money']
    assert m['revenue_lines'] == [
        {'name': 'Spent hens', 'code': 'CULLSALES', 'amount': 48000.0},
        {'name': 'Eggs', 'code': 'EGGSALES', 'amount': 2000.0}]
    assert m['cost_lines'] == [{'name': 'Chicks', 'code': 'CHICKPUR', 'amount': 30000.0}]
    assert (m['revenue'], m['cost'], m['profit']) == (50000.0, 30000.0, 20000.0)
    assert (m['cost_per_egg'], m['revenue_per_egg'], m['profit_per_egg'], m['profit_per_bird_housed']) == \
        (17.65, 29.41, 11.76, 20.0)


def test_report_of_a_closed_flock_and_one_without_eggs(owner, worked_flock, flock, farm):
    sell(worked_flock, Party.objects.get(name='Hen Trader'), birds=590, rate='100')
    close_flock(worked_flock, TODAY)
    d = owner.get(f'/api/layer/flocks/{worked_flock.id}/report/').json()
    assert d['flock']['status'] == 'CLOSED' and d['flock']['closed_on'] == str(TODAY)
    assert d['birds']['live'] == 0 and d['birds']['sold'] == 990
    empty = LayerFlock.objects.create(farm=farm, name='New', bird_count=100, placement_date=TODAY)
    m = owner.get(f'/api/layer/flocks/{empty.id}/report/').json()['money']
    assert m['profit_per_egg'] is None and m['cost_per_egg'] is None and m['profit_per_bird_housed'] == 0
    assert owner.get('/api/layer/flocks/99999/report/').status_code == 404


def test_a_sale_on_a_closed_flock_cant_be_undone_until_it_is_reopened(owner, flock, trader):
    """Undoing a spent-hen sale brings the birds back, and a closed flock can't have live birds."""
    from layer_farm.services import close_flock, reopen_flock
    sale = sell(flock, trader, birds=flock.live_birds)
    close_flock(flock)
    r = owner.post(f'/api/layer/reverse/bird-sale/{sale.id}/')
    assert r.status_code == 400 and 'Reopen it first' in str(r.data)
    assert owner.post(f'/api/invoicing/invoices/{sale.invoice_id}/cancel/').status_code == 400
    flock.refresh_from_db()
    reopen_flock(flock)
    assert owner.post(f'/api/layer/reverse/bird-sale/{sale.id}/').status_code == 200
    flock.refresh_from_db()
    assert flock.live_birds == sale.birds
