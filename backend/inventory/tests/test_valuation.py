"""C11 stock valuation and counts (shared core): weighted-average cost, stock value in the P&L and
balance sheet for businesses that expense purchases, physical counts, reorder levels."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from accounting.services import balance_sheet, pnl_detailed, profit_and_loss
from core.models import AppRole, UserProfile
from inventory.models import Item, StockMovement, Unit
from inventory.services import average_cost, low_stock, post_count, qty_on_hand, record_movement, stock_value
from invoicing.services import cancel_invoice, create_invoice

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


@pytest.fixture
def kg(books):
    return Unit.objects.get(symbol='kg')


@pytest.fixture
def vitamin(kg):
    return Item.objects.create(name='Vitamin mix', base_unit=kg, business='layer')


@pytest.fixture
def vendor(books):
    return Party.objects.create(name='Medicine Co', business='layer', party_type='SUPPLIER',
                                control_account=Account.objects.get(code='CREDITORS'))


def buy(vendor, item, qty, rate, days_ago=0):
    return create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY - days_ago * DAY,
                          lines=[{'item': item, 'qty': qty, 'rate': rate, 'account': 'MEDPUR'}])


def test_weighted_average_cost(vendor, vitamin):
    buy(vendor, vitamin, 10, 100, days_ago=5)
    buy(vendor, vitamin, 30, 120, days_ago=2)
    assert average_cost(vitamin, 'layer') == Decimal('115')                  # (1000 + 3600) / 40
    assert average_cost(vitamin, 'layer', upto=TODAY - 3 * DAY) == Decimal('100')


def test_stock_out_is_valued_at_average_cost(vendor, vitamin, kg):
    buy(vendor, vitamin, 10, 100)
    buy(vendor, vitamin, 10, 140)
    m = record_movement(item=vitamin, mtype='SALE_OUT', qty=5, unit=kg, date=TODAY, business='layer')
    assert m.value == Decimal('600.00')
    v = stock_value('layer')
    assert v['rows'][0]['qty'] == Decimal('15') and v['total'] == Decimal('1800.00')


def test_a_cancelled_bill_drops_out_of_the_average(vendor, vitamin):
    buy(vendor, vitamin, 10, 100)
    bad = buy(vendor, vitamin, 10, 999)
    cancel_invoice(bad)
    assert average_cost(vitamin, 'layer') == Decimal('100') and qty_on_hand(vitamin, 'layer') == 10


def test_closing_stock_in_pnl_and_balance_sheet(vendor, vitamin, kg):
    buy(vendor, vitamin, 10, 100, days_ago=40)                               # before the period
    buy(vendor, vitamin, 10, 100, days_ago=5)
    record_movement(item=vitamin, mtype='SALE_OUT', qty=4, unit=kg, date=TODAY, business='layer')
    start = TODAY - 30 * DAY
    p = pnl_detailed(start, TODAY, business='layer')
    lines = {r['code']: r['amount'] for r in p['income_lines'] + p['expense_lines']}
    assert lines['OPENINGSTOCK'] == Decimal('1000.00') and lines['CLOSINGSTOCK'] == Decimal('1600.00')
    assert lines['MEDPUR'] == Decimal('1000')
    assert p['profit'] == Decimal('1600') - Decimal('1000') - Decimal('1000')   # used 400 worth in the period
    assert profit_and_loss(start, TODAY, business='layer')['profit'] == p['profit']
    bs = balance_sheet(business='layer')
    assert {r['code']: r['amount'] for r in bs['assets']}['CLOSINGSTOCK'] == Decimal('1600.00')
    assert bs['balanced']


def test_businesses_that_carry_stock_in_their_books_are_left_alone(kg):
    item = Item.objects.create(name='Broiler', base_unit=kg, business='chicken_center')
    record_movement(item=item, mtype='PURCHASE_IN', qty=100, unit=kg, date=TODAY, business='chicken_center', value=12000)
    bs = balance_sheet(business='chicken_center')
    assert 'CLOSINGSTOCK' not in {r['code'] for r in bs['assets']}


def test_count_posts_the_difference_at_average_cost(vendor, vitamin):
    buy(vendor, vitamin, 20, 100)
    sc = post_count(business='layer', date=TODAY, counts=[{'item': vitamin, 'counted': 17}])
    line = sc.lines.get()
    assert (line.book_qty, line.counted_qty, line.difference, line.value) == (20, 17, -3, Decimal('-300.00'))
    assert qty_on_hand(vitamin, 'layer') == 17
    assert StockMovement.objects.get(type='SHRINKAGE_OUT').value == Decimal('300.00')
    post_count(business='layer', date=TODAY, counts=[{'item': vitamin, 'counted': 18}])     # found one
    assert qty_on_hand(vitamin, 'layer') == 18 and average_cost(vitamin, 'layer') == Decimal('100')
    with pytest.raises(ValidationError):
        post_count(business='layer', date=TODAY, counts=[{'item': vitamin, 'counted': -1}])


def test_reorder_level(vendor, vitamin):
    vitamin.reorder_level = Decimal('5')
    vitamin.save()
    buy(vendor, vitamin, 6, 100)
    assert low_stock('layer') == []
    post_count(business='layer', date=TODAY, counts=[{'item': vitamin, 'counted': 5}])
    assert [r['name'] for r in low_stock('layer')] == ['Vitamin mix']


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


def test_api_value_count_and_today_alert(admin_user, vendor, vitamin):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    manager = client_for(u)
    buy(vendor, vitamin, 10, 100)
    v = manager.get('/api/inventory/stock-value/', {'business': 'layer'}).data
    assert v['total'] == Decimal('1000.00') and v['rows'][0]['avg_cost'] == Decimal('100')
    assert manager.get('/api/inventory/stock-value/', {'business': 'feeds'}).status_code == 403
    r = manager.post('/api/inventory/counts/', {'business': 'layer', 'date': str(TODAY),
                                                'counts': [{'item': vitamin.id, 'counted': '8'}]}, format='json')
    assert r.status_code == 201 and r.data['difference_value'] == Decimal('-200.00')
    past = manager.get('/api/inventory/counts/', {'business': 'layer'}).data
    assert past[0]['lines'][0]['difference'] == Decimal('-2')
    owner = client_for(admin_user)
    assert owner.patch(f'/api/inventory/items/{vitamin.id}/', {'reorder_level': '8'}, format='json').status_code == 200
    alerts = manager.get('/api/layer/dashboard/').data['alerts']
    assert [a['message'] for a in alerts if a['kind'] == 'stock'] == ['Vitamin mix: 8 kg left — reorder level 8 kg.']


# ── Review fixes: unit families and the book lock ──
def test_unit_must_be_in_the_items_family(books, vendor):
    from accounting.models import BookLock
    kg = Unit.objects.get(symbol='kg')
    bag = Unit.objects.create(name='Bag50', symbol='bag50', base_unit=kg, factor_to_base=Decimal('50'))
    bags = Unit.objects.create(name='Bags', symbol='bags')               # its own root, no link to kg
    bag_item = Item.objects.create(name='Maize bag', base_unit=bag, business='layer')
    with pytest.raises(ValidationError, match='bag50'):
        record_movement(item=bag_item, mtype='PURCHASE_IN', qty=100, unit=bags, date=TODAY, business='layer')
    # 100 kg into a bag item is 2 bags; 3 bags into a kg item is 150 kg
    m = record_movement(item=bag_item, mtype='PURCHASE_IN', qty=100, unit=kg, date=TODAY, business='layer')
    assert m.qty_in_base == Decimal('2')
    kg_item = Item.objects.create(name='Maize kg', base_unit=kg, business='layer')
    m = record_movement(item=kg_item, mtype='PURCHASE_IN', qty=3, unit=bag, date=TODAY, business='layer')
    assert m.qty_in_base == Decimal('150')
    other = Unit.objects.create(name='Tray', symbol='tray')
    with pytest.raises(ValidationError):
        record_movement(item=kg_item, mtype='PURCHASE_IN', qty=1, unit=other, date=TODAY, business='layer')


def test_stock_movement_respects_the_book_lock(vendor, vitamin):
    from accounting.models import BookLock
    buy(vendor, vitamin, 10, 100, days_ago=5)
    BookLock.objects.create(business='layer', closed_through=TODAY - 2 * DAY)
    with pytest.raises(ValidationError, match='closed'):
        post_count(business='layer', date=TODAY - 3 * DAY, counts=[{'item': vitamin, 'counted': 4}])
    with pytest.raises(ValidationError, match='closed'):
        record_movement(item=vitamin, mtype='ADJUST', qty=1, unit=vitamin.base_unit, date=str(TODAY - 3 * DAY),
                        business='layer')
    assert StockMovement.objects.filter(item=vitamin).count() == 1
    post_count(business='layer', date=TODAY, counts=[{'item': vitamin, 'counted': 4}])   # open days still fine
