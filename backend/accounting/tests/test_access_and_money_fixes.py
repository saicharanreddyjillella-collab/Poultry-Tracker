"""Regression tests for the reviewed access-control and money/stock bugs in the shared core.
Role tests use real JWT clients (force_authenticate would skip the gate)."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, BookLock, CostCentre, Entry, Party
from accounting.services import balance_sheet, post_voucher, pnl_detailed
from accounting.services.ledger import cost_centre_report
from core.models import AppRole, UserProfile
from inventory.models import Item, StockGroup, Unit
from invoicing.services import create_invoice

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
def manager(books):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


@pytest.fixture
def feeds_user(books):
    u = User.objects.create_user('sup', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='supervisor')
    return client_for(u)


def party(business, name='P', **kw):
    return Party.objects.create(name=name, business=business,
                                control_account=Account.objects.get(code='DEBTORS'), **kw)


# ── 1. invoicing is behind the gate ──
def test_feeds_user_cannot_use_invoicing(feeds_user, books):
    assert feeds_user.get('/api/invoicing/invoices/', {'business': 'layer'}).status_code == 403
    assert feeds_user.post('/api/invoicing/invoices/', {'business': 'layer'}, format='json').status_code == 403


# ── 2. the gate checks the body's business too ──
def test_body_business_cannot_dodge_the_gate(manager, books):
    # query names mine, body names Feeds' → refused; body alone naming another business → refused
    r = manager.post('/api/accounting/parties/?business=layer',
                     {'name': 'X', 'business': 'feeds', 'control_account': Account.objects.get(code='DEBTORS').id},
                     format='json')
    assert r.status_code == 403
    r = manager.post('/api/accounting/parties/',
                     {'name': 'X', 'business': 'feeds', 'control_account': Account.objects.get(code='DEBTORS').id},
                     format='json')
    assert r.status_code == 403
    assert not Party.objects.filter(name='X').exists()
    r = manager.post('/api/accounting/parties/',
                     {'name': 'Y', 'business': 'layer', 'control_account': Account.objects.get(code='DEBTORS').id},
                     format='json')
    assert r.status_code == 201


def test_stock_count_body_business_is_gated(manager, books):
    r = manager.post('/api/inventory/counts/?business=layer',
                     {'business': 'feeds', 'date': str(TODAY), 'counts': []}, format='json')
    assert r.status_code == 403             # never reaches the view as 'feeds'
    r = manager.post('/api/inventory/counts/', {'business': 'feeds', 'date': str(TODAY), 'counts': []}, format='json')
    assert r.status_code == 403


# ── 3. shared lists are read-only for managers ──
def test_manager_cannot_change_shared_lists(manager, owner, books):
    acc = Account.objects.get(code='CASH')
    kg = Unit.objects.get(symbol='kg')
    assert manager.get('/api/accounting/accounts/').status_code == 200
    assert manager.get('/api/inventory/units/').status_code == 200
    assert manager.patch(f'/api/accounting/accounts/{acc.id}/', {'type': 'EXPENSE'}, format='json').status_code == 403
    assert manager.patch(f'/api/inventory/units/{kg.id}/', {'factor_to_base': '9'}, format='json').status_code == 403
    assert manager.post('/api/inventory/units/', {'name': 'Zed', 'symbol': 'z'}, format='json').status_code == 403
    assert owner.patch(f'/api/inventory/units/{kg.id}/', {'active': True}, format='json').status_code == 200


# ── 4. account balances are business-scoped ──
def test_account_balance_is_scoped_to_the_business(manager, owner, books):
    for biz, amt in (('layer', 100), ('feeds', 5000)):
        post_voucher(date=TODAY, vtype='SALE', narration='x', business=biz, lines=[
            {'account': 'CASH', 'debit': amt}, {'account': 'EGGSALES', 'credit': amt}])
    acc = Account.objects.get(code='EGGSALES')
    assert acc.business == 'layer'       # (a list filtered ?business=layer still shows it)

    def bal(api, **params):
        return api.get(f'/api/accounting/accounts/{acc.id}/', params).data['balance']

    assert Decimal(str(bal(manager, business='layer'))) == Decimal('100')
    assert bal(manager) is None                                  # no business named, not the owner
    assert manager.get('/api/accounting/accounts/', {'business': 'feeds'}).status_code == 403
    assert Decimal(str(bal(owner))) == Decimal('5100')


# ── 5. party statement ──
def test_party_statement_is_gated_by_the_party_business(manager, owner, books):
    feeds_p, layer_p = party('feeds', 'F'), party('layer', 'L')
    assert manager.get(f'/api/accounting/reports/party/{feeds_p.id}/', {'business': 'layer'}).status_code == 403
    assert manager.get(f'/api/accounting/reports/party/{layer_p.id}/', {'business': 'layer'}).status_code == 200
    assert manager.get('/api/accounting/reports/party/999999/', {'business': 'layer'}).status_code == 403
    assert owner.get('/api/accounting/reports/party/999999/').status_code == 404


# ── 6 / 13. no moving records between businesses; credit and control account are owner-only ──
def test_manager_cannot_move_records_between_businesses(manager, books):
    p = party('layer')
    assert manager.patch(f'/api/accounting/parties/{p.id}/', {'business': 'feeds'}, format='json').status_code in (400, 403)
    kg = Unit.objects.get(symbol='kg')
    item = Item.objects.create(name='Vit', base_unit=kg, business='layer')
    assert manager.patch(f'/api/inventory/items/{item.id}/', {'business': 'feeds'}, format='json').status_code in (400, 403)
    grp = StockGroup.primary_for('layer')
    g = StockGroup.objects.create(name='G', business='layer', under=grp)
    assert manager.patch(f'/api/inventory/stock-groups/{g.id}/', {'business': 'feeds'}, format='json').status_code in (400, 403)
    for obj in (p, item, g):
        obj.refresh_from_db()
        assert obj.business == 'layer'


def test_owner_cannot_move_a_party_either(owner, books):
    p = party('layer')
    r = owner.patch(f'/api/accounting/parties/{p.id}/', {'business': 'feeds'}, format='json')
    assert r.status_code == 400
    p.refresh_from_db()
    assert p.business == 'layer'


def test_control_account_change_is_owner_only(manager, owner, books):
    p = party('layer')
    creditors = Account.objects.get(code='CREDITORS')
    assert manager.patch(f'/api/accounting/parties/{p.id}/', {'control_account': creditors.id}, format='json').status_code == 403
    assert owner.patch(f'/api/accounting/parties/{p.id}/', {'control_account': creditors.id}, format='json').status_code == 200


def test_credit_terms_on_create_are_owner_only(manager, owner, books):
    ctrl = Account.objects.get(code='DEBTORS').id
    body = {'name': 'T', 'business': 'layer', 'control_account': ctrl}
    assert manager.post('/api/accounting/parties/', {**body, 'credit_limit': '5000'}, format='json').status_code == 403
    assert manager.post('/api/accounting/parties/', {**body, 'credit_days': 30}, format='json').status_code == 403
    assert manager.post('/api/accounting/parties/', body, format='json').status_code == 201
    r = owner.post('/api/accounting/parties/', {**body, 'name': 'T2', 'credit_limit': '5000'}, format='json')
    assert r.status_code == 201 and Party.objects.get(name='T2').credit_limit == 5000


# ── 9. cost-centre report with a start date but no end date ──
def _stock_in_layer(qty=10, rate=100, days_ago=0):
    vendor = Party.objects.create(name='V', business='layer', party_type='SUPPLIER',
                                  control_account=Account.objects.get(code='CREDITORS'))
    item = Item.objects.get_or_create(name='Vit', base_unit=Unit.objects.get(symbol='kg'), business='layer')[0]
    create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY - days_ago * DAY,
                   lines=[{'item': item, 'qty': qty, 'rate': rate, 'account': 'MEDPUR'}])
    return item


def test_cost_centre_report_with_only_a_start_date_adds_up(books):
    _stock_in_layer(10, 100, days_ago=10)                 # 1000 bought, all still in stock
    post_voucher(date=TODAY - 2 * DAY, vtype='SALE', narration='s', business='layer', lines=[
        {'account': 'CASH', 'debit': 400}, {'account': 'EGGSALES', 'credit': 400}])
    start = TODAY - 5 * DAY
    rep = cost_centre_report('layer', start, None)
    total = rep['untagged']['profit'] + sum(r['profit'] for r in rep['rows'] if r['top_level'])
    p = pnl_detailed(start, TODAY, business='layer')
    assert total == p['net_profit'] == Decimal('400')       # opening stock 1000 = closing stock 1000


# ── 10. combined books include periodic businesses' stock ──
def test_combined_pnl_and_balance_sheet_include_stock(books):
    _stock_in_layer(10, 100)
    own = pnl_detailed(TODAY, TODAY, business='layer')
    combined = pnl_detailed(TODAY, TODAY, business=None)
    assert own['closing_stock'] == Decimal('1000') == combined['closing_stock']
    assert combined['net_profit'] == own['net_profit'] == Decimal('0')
    stock = [a for a in balance_sheet(upto=TODAY)['assets'] if a['code'] == 'CLOSINGSTOCK']
    assert stock and stock[0]['amount'] == Decimal('1000')


# ── 11. rounding to whole paise ──
def test_posting_rounds_each_line_before_balance_check(books):
    v = post_voucher(date=TODAY, vtype='JOURNAL', narration='r', business='layer', lines=[
        {'account': 'CASH', 'debit': Decimal('10.004')}, {'account': 'MISC', 'credit': Decimal('10.001')}])
    assert [e.debit + e.credit for e in v.entries.all()] == [Decimal('10.00'), Decimal('10.00')]
    with pytest.raises(ValidationError):
        post_voucher(date=TODAY, vtype='JOURNAL', narration='r', business='layer', lines=[
            {'account': 'CASH', 'debit': Decimal('10.006')}, {'account': 'MISC', 'credit': Decimal('10.001')}])


# ── 12. top-level flag on cost centre rows ──
def test_cost_centre_rows_flag_top_level(books):
    shed = CostCentre.objects.create(name='Shed', kind='SHED', business='layer')
    CostCentre.objects.create(name='Pen', kind='OTHER', business='layer', parent=shed)
    rows = {r['name']: r['top_level'] for r in cost_centre_report('layer')['rows']}
    assert rows == {'Shed': True, 'Pen': False}
