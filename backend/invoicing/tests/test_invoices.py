"""C8 invoices and bills (shared core): numbered per business and financial year, lines with
qty, rate and discount, money and stock posted together, paid status from C10, WhatsApp text,
cancelling reverses both."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from accounting.services import post_voucher
from core.models import AppRole, UserProfile
from inventory.models import Item, Unit
from invoicing.models import Invoice
from invoicing.services import cancel_invoice, create_invoice, fy_of, invoice_text, paid_status

TODAY = datetime.date.today()


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


@pytest.fixture
def trader(books):
    return Party.objects.create(name='Egg Trader', phone='9000000001', business='layer', credit_days=10,
                                control_account=Account.objects.get(code='DEBTORS'))


@pytest.fixture
def vendor(books):
    return Party.objects.create(name='Medicine Co', business='layer', party_type='SUPPLIER',
                                control_account=Account.objects.get(code='CREDITORS'))


@pytest.fixture
def medicine(books):
    return Item.objects.create(name='Vitamin mix', base_unit=Unit.objects.get(symbol='kg'), business='layer')


def egg_invoice(party, trays=10, rate=150, discount=0, **kw):
    return create_invoice(kind='SALE', business='layer', party=party, date=kw.pop('date', TODAY), lines=[
        {'description': 'Eggs', 'qty': trays, 'unit_label': 'trays', 'rate': rate, 'discount': discount,
         'account': 'EGGSALES'}], **kw)


def test_financial_year():
    assert fy_of(datetime.date(2026, 4, 1)) == '26-27' and fy_of(datetime.date(2027, 3, 31)) == '26-27'
    assert fy_of(datetime.date(2026, 3, 31)) == '25-26'


def test_numbers_run_per_business_kind_and_year(trader, vendor, medicine):
    a, b = egg_invoice(trader), egg_invoice(trader)
    fy = fy_of(TODAY)
    assert (a.number, b.number) == (f'SRL/{fy}/0001', f'SRL/{fy}/0002')
    bill = create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY, ref_no='MC-778',
                          lines=[{'item': medicine, 'qty': 5, 'rate': 400, 'account': 'MEDPUR'}])
    assert bill.number == f'SRL-B/{fy}/0001' and bill.ref_no == 'MC-778'


def test_sale_posts_money_with_discount_and_due_date(trader):
    inv = egg_invoice(trader, trays=10, rate=150, discount=50)
    assert (inv.subtotal, inv.discount, inv.total) == (Decimal('1500'), Decimal('50'), Decimal('1450'))
    assert inv.due_date == TODAY + datetime.timedelta(days=10)
    assert trader.balance() == Decimal('1450')
    assert Account.objects.get(code='EGGSALES').balance() == Decimal('1450')
    assert inv.voucher.type == 'SALE' and inv.lines.get().unit_label == 'trays'


def test_bill_brings_stock_in(vendor, medicine):
    create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY,
                   lines=[{'item': medicine, 'qty': 5, 'rate': 400, 'account': 'MEDPUR'}])
    assert medicine.stock_on_hand() == Decimal('5') and vendor.balance() == Decimal('-2000')


def test_bad_lines_are_refused(trader):
    for line in ({'qty': 0, 'rate': 10}, {'qty': 1, 'rate': -1}, {'qty': 1, 'rate': 10, 'discount': 20}):
        with pytest.raises(ValidationError):
            create_invoice(kind='SALE', business='layer', party=trader, date=TODAY,
                           lines=[{'description': 'x', 'account': 'EGGSALES', **line}])
    with pytest.raises(ValidationError):
        create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[])
    assert Invoice.objects.count() == 0 and trader.balance() == 0


def test_paid_status_follows_payments(trader):
    a, b = egg_invoice(trader), egg_invoice(trader)
    post_voucher(date=TODAY, vtype='RECEIPT', narration='cash', business='layer', lines=[
        {'account': 'CASH', 'debit': 2000}, {'account': 'DEBTORS', 'party': trader, 'credit': 2000}])
    st = paid_status([a, b])
    assert st[a.id] == {'due': Decimal('0'), 'status': 'paid'}
    assert st[b.id] == {'due': Decimal('1000'), 'status': 'part'}


def test_cancel_reverses_money_and_stock(vendor, medicine):
    bill = create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY,
                          lines=[{'item': medicine, 'qty': 5, 'rate': 400, 'account': 'MEDPUR'}])
    cancel_invoice(bill)
    bill.voucher.refresh_from_db()
    assert bill.cancelled and medicine.stock_on_hand() == 0 and vendor.balance() == 0
    assert paid_status([bill])[bill.id]['status'] == 'cancelled'
    with pytest.raises(ValidationError, match='already cancelled'):
        cancel_invoice(bill)


def test_whatsapp_text(trader):
    inv = egg_invoice(trader, trays=10, rate=150, discount=50)
    t = invoice_text(inv, 'Sai Ram Layer Farm')
    assert t.startswith('*Sai Ram Layer Farm*') and f'Invoice {inv.number}' in t
    assert '• Eggs: 10 trays × ₹150 − ₹50 = ₹1,450' in t and 'Total: ₹1,450' in t and 'Total balance with us: ₹1,450' in t


def test_credit_limit_applies_to_invoices(trader):
    trader.credit_limit = Decimal('1000')
    trader.save()
    with pytest.raises(ValidationError, match='credit limit'):
        egg_invoice(trader)
    assert egg_invoice(trader, allow_over_limit=True).total == Decimal('1500')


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


def test_api_create_list_send_cancel(owner, manager, trader):
    body = {'kind': 'SALE', 'business': 'layer', 'party': trader.id, 'date': str(TODAY),
            'lines': [{'description': 'Manure', 'qty': 2, 'unit_label': 'loads', 'rate': '800', 'account': 'MANURESALES'}]}
    r = manager.post('/api/invoicing/invoices/', body, format='json')
    assert r.status_code == 201, r.data
    inv = r.data
    assert inv['total'] == '1600.00' and inv['status'] == 'unpaid' and inv['party_name'] == 'Egg Trader'
    assert manager.post('/api/invoicing/invoices/', {**body, 'business': 'feeds'}, format='json').status_code == 403
    rows = manager.get('/api/invoicing/invoices/', {'business': 'layer', 'kind': 'SALE'}).data
    assert [x['number'] for x in rows] == [inv['number']]
    assert manager.get('/api/invoicing/invoices/', {'business': 'layer', 'status': 'paid'}).data == []
    s = manager.post(f"/api/invoicing/invoices/{inv['id']}/send/").data
    assert 'Manure: 2 loads × ₹800 = ₹1,600' in s['text']
    assert manager.post(f"/api/invoicing/invoices/{inv['id']}/cancel/").status_code == 403
    r = owner.post(f"/api/invoicing/invoices/{inv['id']}/cancel/")
    assert r.status_code == 200 and r.data['cancelled'] is True and r.data['status'] == 'cancelled'


def test_layer_egg_sale_and_purchase_are_invoices(owner, trader, vendor, medicine):
    from layer_farm.models import DailyEntry, EggSale, LayerFarm, LayerFlock
    farm = LayerFarm.objects.create(name='L', code='L1')
    f = LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000,
                                  placement_date=TODAY - datetime.timedelta(days=150))
    DailyEntry.objects.create(flock=f, date=TODAY, eggs=900, feed_kg=100)
    r = owner.post('/api/layer/egg-sales/', {'party': trader.id, 'flock': f.id, 'date': str(TODAY),
                                             'trays': 10, 'rate_per_tray': '150'}, format='json')
    assert r.status_code == 201 and r.data['invoice_number'].startswith('SRL/')
    inv = Invoice.objects.get(id=r.data['invoice'])
    assert inv.lines.get().description == 'Eggs (Batch-A)' and inv.voucher_id == EggSale.objects.get().voucher_id
    r = owner.post('/api/layer/purchases/', {'vendor': vendor.id, 'kind': 'MEDICINE', 'item': medicine.id,
                                             'date': str(TODAY), 'qty': '5', 'rate': '400', 'bill_no': 'MC-1'}, format='json')
    assert r.status_code == 201, r.data
    bill = Invoice.objects.get(id=r.data['invoice'])
    assert bill.kind == 'BILL' and bill.ref_no == 'MC-1' and medicine.stock_on_hand() == Decimal('5')
    # cancelling the egg-sale invoice undoes the egg sale too (Layer's own records)
    assert owner.post(f'/api/invoicing/invoices/{inv.id}/cancel/').status_code == 200
    assert f.eggs_sold == 0


def test_invoice_discount_and_amount_are_whole_paise(trader):
    inv = egg_invoice(trader, trays=3, rate=150, discount=Decimal('10.005'))
    ln = inv.lines.get()
    assert ln.discount == Decimal('10.01') and ln.amount == Decimal('439.99')
    assert inv.discount == Decimal('10.01') and inv.total == Decimal('439.99')
    assert inv.voucher.total_debit == inv.voucher.total_credit == Decimal('439.99')
