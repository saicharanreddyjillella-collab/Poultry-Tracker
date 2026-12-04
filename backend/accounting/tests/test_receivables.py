"""C10 receivables and payables (shared core): bill by bill, part payments set against picked
bills or the oldest first, ageing, credit limits and days, WhatsApp statements."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from accounting.services import (ageing, allocate, check_credit, open_items, post_voucher,
                                 reverse_voucher)
from core.models import AppRole, UserProfile

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)


@pytest.fixture
def trader(books):
    return Party.objects.create(name='Egg Trader', phone='9000000001', business='layer',
                                control_account=Account.objects.get(code='DEBTORS'))


@pytest.fixture
def vendor(books):
    return Party.objects.create(name='Feed Vendor', business='layer', party_type='SUPPLIER',
                                control_account=Account.objects.get(code='CREDITORS'))


def sale(party, amount, days_ago):
    return post_voucher(date=TODAY - days_ago * DAY, vtype='SALE', narration='eggs', business='layer', lines=[
        {'account': 'DEBTORS', 'party': party, 'debit': amount}, {'account': 'EGGSALES', 'credit': amount}])


def receipt(party, amount, days_ago=0):
    return post_voucher(date=TODAY - days_ago * DAY, vtype='RECEIPT', narration='cash', business='layer', lines=[
        {'account': 'CASH', 'debit': amount}, {'account': 'DEBTORS', 'party': party, 'credit': amount}])


def bill(party, amount, days_ago):
    return post_voucher(date=TODAY - days_ago * DAY, vtype='PURCHASE', narration='feed', business='layer', lines=[
        {'account': 'RAWPUR', 'debit': amount}, {'account': 'CREDITORS', 'party': party, 'credit': amount}])


def dues(o):
    return [(b['voucher_id'], b['due']) for b in o['bills']]


def test_payments_go_to_the_oldest_bill_first(trader):
    a, b, c = sale(trader, 1000, 40), sale(trader, 500, 20), sale(trader, 300, 5)
    receipt(trader, 1200)
    o = open_items(trader)
    assert dues(o) == [(b.id, Decimal('300')), (c.id, Decimal('300'))]
    assert o['bills'][0]['paid'] == Decimal('200') and o['total'] == Decimal('600') == trader.balance()


def test_a_part_payment_set_against_a_picked_bill(trader):
    a, b = sale(trader, 1000, 40), sale(trader, 500, 20)
    r = receipt(trader, 400)
    allocate(payment=r, party=trader, against=[{'bill': b.id, 'amount': 400}])
    assert dues(open_items(trader)) == [(a.id, Decimal('1000')), (b.id, Decimal('100'))]


def test_picked_amounts_are_checked(trader):
    a = sale(trader, 1000, 40)
    r = receipt(trader, 400)
    with pytest.raises(ValidationError, match='only'):
        allocate(payment=r, party=trader, against=[{'bill': a.id, 'amount': 1200}])
    b = sale(trader, 1000, 10)
    with pytest.raises(ValidationError, match='payment is'):
        allocate(payment=r, party=trader, against=[{'bill': a.id, 'amount': 300}, {'bill': b.id, 'amount': 300}])


def test_overpayment_is_an_advance(trader):
    sale(trader, 500, 3)
    receipt(trader, 800)
    o = open_items(trader)
    assert o['bills'] == [] and o['advance'] == Decimal('300') and o['total'] == Decimal('-300')


def test_reversing_a_receipt_reopens_its_bill(trader):
    a = sale(trader, 1000, 10)
    r = receipt(trader, 1000)
    allocate(payment=r, party=trader, against=[{'bill': a.id, 'amount': 1000}])
    assert open_items(trader)['bills'] == []
    reverse_voucher(r)
    assert dues(open_items(trader)) == [(a.id, Decimal('1000'))]


def test_ageing_buckets_and_overdue(trader):
    trader.credit_days = 15
    trader.save()
    sale(trader, 1000, 70), sale(trader, 500, 45), sale(trader, 300, 10)
    receipt(trader, 200)
    rep = ageing('layer', 'receivable')
    [row] = rep['rows']
    assert (row['0_30'], row['31_60'], row['61_plus']) == (Decimal('300'), Decimal('500'), Decimal('800'))
    assert row['total'] == Decimal('1600') and row['overdue'] == Decimal('1300') and row['oldest_days'] == 70
    assert rep['totals']['total'] == Decimal('1600')


def test_payables_mirror(vendor):
    b1, b2 = bill(vendor, 2000, 35), bill(vendor, 1000, 5)
    pay = post_voucher(date=TODAY, vtype='PAYMENT', narration='paid', business='layer', lines=[
        {'account': 'CREDITORS', 'party': vendor, 'debit': 1500}, {'account': 'CASH', 'credit': 1500}])
    allocate(payment=pay, party=vendor, side='payable', against=[{'bill': b2.id, 'amount': 1000}])
    o = open_items(vendor, 'payable')
    assert dues(o) == [(b1.id, Decimal('1500'))]
    assert ageing('layer', 'payable')['rows'][0]['31_60'] == Decimal('1500')


def test_credit_limit(trader):
    trader.credit_limit = Decimal('1000')
    trader.save()
    sale(trader, 800, 3)
    check_credit(trader, 200)                                      # exactly the limit: fine
    with pytest.raises(ValidationError, match='over their credit limit'):
        check_credit(trader, 201)
    assert check_credit(trader, 500, allow_over=True)               # owner let it through
    assert ageing('layer')['rows'][0]['over_limit'] is False


# ─── API ───

def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


def test_api_ageing_open_items_and_statement(owner, manager, trader):
    a = sale(trader, 1000, 40)
    receipt(trader, 250)
    r = manager.get('/api/accounting/reports/ageing/', {'business': 'layer', 'side': 'receivable'})
    assert r.status_code == 200 and r.data['rows'][0]['31_60'] == Decimal('750')
    assert manager.get('/api/accounting/reports/ageing/', {'business': 'feeds', 'side': 'receivable'}).status_code == 403
    o = manager.get(f'/api/accounting/parties/{trader.id}/open-items/').data
    assert o['bills'][0]['voucher_id'] == a.id and o['bills'][0]['due'] == Decimal('750')
    s = manager.post(f'/api/accounting/parties/{trader.id}/statement/', {'reminder': True}, format='json').data
    assert 'reminder' in s['text'] and '₹750 due (₹250 paid)' in s['text'] and 'Total due: ₹750' in s['text']
    assert s['text'].startswith('*Sai Ram Layer Farm*')


def test_only_the_owner_sets_credit_terms(owner, manager, trader):
    url = f'/api/accounting/parties/{trader.id}/'
    assert manager.patch(url, {'credit_limit': '5000'}, format='json').status_code == 403
    assert manager.patch(url, {'phone': '9000000002'}, format='json').status_code == 200
    r = owner.patch(url, {'credit_limit': '5000', 'credit_days': 15}, format='json')
    assert r.status_code == 200 and r.data['credit_limit'] == '5000.00' and r.data['credit_days'] == 15


def test_layer_egg_sale_respects_the_credit_limit(owner, manager, trader):
    from layer_farm.models import DailyEntry, LayerFarm, LayerFlock
    farm = LayerFarm.objects.create(name='L', code='L1')
    f = LayerFlock.objects.create(farm=farm, name='A', bird_count=1000, placement_date=TODAY - 150 * DAY)
    DailyEntry.objects.create(flock=f, date=TODAY - DAY, eggs=3000, feed_kg=100)
    trader.credit_limit = Decimal('2000')
    trader.save()
    body = {'party': trader.id, 'flock': f.id, 'date': str(TODAY), 'trays': 20, 'rate_per_tray': '150'}
    r = manager.post('/api/layer/egg-sales/', {**body, 'allow_over_limit': True}, format='json')
    assert r.status_code == 400 and 'credit limit' in str(r.data)                 # manager can't override
    r = owner.post('/api/layer/egg-sales/', {**body, 'allow_over_limit': True}, format='json')
    assert r.status_code == 201


def test_layer_collection_set_against_a_picked_bill(owner, trader):
    a, b = sale(trader, 1000, 40), sale(trader, 500, 20)
    r = owner.post('/api/layer/collections/', {'party': trader.id, 'date': str(TODAY), 'amount': '500',
                                                'mode': 'CASH', 'against': [{'bill': b.id, 'amount': 500}]}, format='json')
    assert r.status_code == 201, r.data
    assert dues(open_items(trader)) == [(a.id, Decimal('1000'))]
