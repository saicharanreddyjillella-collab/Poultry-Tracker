"""B1 businesses as settings: the rows the migration makes from the old environment settings,
numbering / stock treatment / WhatsApp names read from them, unknown codes refused, and who may
read or change them."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Business, CostCentre, Party, Voucher
from accounting.services import post_voucher, profit_and_loss
from core.models import AppRole, AuditLog, UserProfile
from inventory.models import Item, Unit
from inventory.services import record_movement
from invoicing.services import create_invoice, fy_of, invoice_text

TODAY = datetime.date.today()
URL = '/api/accounting/businesses/'


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


def client(username, role=None, app_role=None):
    u = User.objects.create_user(username=username, password='pass12345')
    if role:
        UserProfile.objects.create(user=u, role=role)
    if app_role:
        AppRole.objects.create(user=u, app=app_role, role='manager')
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
    return c


@pytest.fixture
def owner(books):
    return client('boss', role='admin')


@pytest.fixture
def manager(books):
    return client('meena', role='staff', app_role='layer')


def party(business='layer', name='Trader', code='DEBTORS'):
    return Party.objects.create(name=name, business=business, control_account=Account.objects.get(code=code))


def sale(p, business='layer'):
    return create_invoice(kind='SALE', business=business, party=p, date=TODAY, lines=[
        {'description': 'Eggs', 'qty': 10, 'rate': 150, 'account': 'EGGSALES'}])


def bill(p):
    return create_invoice(kind='BILL', business='layer', party=p, date=TODAY, lines=[
        {'description': 'Labour', 'qty': 1, 'rate': 500, 'account': 'LABOUR'}])


# ─── the migration ───

def _migrate_businesses_again():
    def migrate(targets):
        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        ex.migrate(targets)

    ex = MigrationExecutor(connection)
    latest = ex.loader.graph.leaf_nodes()
    migrate([('accounting', '0007_pnl_groups')])
    migrate(latest)
    return {b.code: b for b in Business.objects.all()}


@pytest.mark.django_db(transaction=True)
def test_migration_keeps_this_servers_environment_settings(monkeypatch):
    monkeypatch.setenv('INVOICE_PREFIX_LAYER', 'XYZ')
    monkeypatch.setenv('PERIODIC_STOCK_BUSINESSES', 'layer,chicken_center')
    monkeypatch.setenv('WHATSAPP_NAME_FEEDS', 'SR Feeds & Farms')
    rows = _migrate_businesses_again()
    assert (rows['layer'].invoice_prefix, rows['layer'].bill_prefix) == ('XYZ', 'XYZ-B')
    assert rows['layer'].stock_method == rows['chicken_center'].stock_method == 'PERIODIC'
    assert rows['feeds'].stock_method == 'PERPETUAL'
    assert rows['feeds'].whatsapp_name == 'SR Feeds & Farms'


@pytest.mark.django_db(transaction=True)
def test_migration_defaults_are_todays(monkeypatch):
    for k in ('INVOICE_PREFIX_LAYER', 'PERIODIC_STOCK_BUSINESSES', 'WHATSAPP_NAME_LAYER', 'WHATSAPP_BUSINESS_NAME'):
        monkeypatch.delenv(k, raising=False)
    rows = _migrate_businesses_again()
    assert {c: b.invoice_prefix for c, b in rows.items()} == {
        'layer': 'SRL', 'feeds': 'SRF', 'chicken_center': 'SCC', 'common': 'GEN'}
    assert [c for c, b in rows.items() if b.stock_method == 'PERIODIC'] == ['layer']
    assert rows['layer'].whatsapp_name == 'Sai Ram Layer Farm'
    assert rows['chicken_center'].whatsapp_name == 'Sai Charan Chicken Center'
    assert all(b.fy_start_month == 4 and not b.gst_registered for b in rows.values())


# ─── the settings are what the books read ───

def test_numbers_are_unchanged_and_follow_the_prefix(owner):
    t, v = party(), party(name='Vendor', code='CREDITORS')
    fy = fy_of(TODAY)
    assert sale(t).number == f'SRL/{fy}/0001'
    assert bill(v).number == f'SRL-B/{fy}/0001'
    r = owner.patch(f'{URL}layer/', {'invoice_prefix': 'EGG'}, format='json')
    assert r.status_code == 200, r.data
    assert sale(t).number == f'EGG/{fy}/0002'                 # the count carries on


def test_prefixes_cannot_collide(owner):
    sale(party())
    for body in ({'invoice_prefix': 'SRF'},                   # Feeds' invoices
                 {'invoice_prefix': 'srl-b'},                 # own bills
                 {'bill_prefix': 'SRL'},                      # own invoices
                 {'invoice_prefix': 'A/B'}):                  # would break the number's shape
        assert owner.patch(f'{URL}layer/', body, format='json').status_code == 400, body
    # SRL was left behind by Layer's sales: nobody else may take it, even once it's free
    assert owner.patch(f'{URL}layer/', {'invoice_prefix': 'EGG'}, format='json').status_code == 200
    r = owner.patch(f'{URL}feeds/', {'invoice_prefix': 'SRL'}, format='json')
    assert r.status_code == 400 and 'SRL/' in str(r.data)
    assert owner.patch(f'{URL}layer/', {'invoice_prefix': 'SRL'}, format='json').status_code == 200


def test_stock_method_comes_from_the_settings(owner):
    kg = Unit.objects.get(symbol='kg')
    bird = Item.objects.create(name='Live bird', base_unit=kg, business='chicken_center')
    record_movement(item=bird, mtype='PURCHASE_IN', qty=10, unit=kg, date=TODAY, business='chicken_center', value=1000)
    start = TODAY - datetime.timedelta(days=5)
    assert profit_and_loss(start, TODAY, business='chicken_center')['net_profit'] == 0
    body = {'stock_method': 'PERIODIC'}
    r = owner.patch(f'{URL}chicken_center/', body, format='json')
    assert r.status_code == 400 and 'confirm' in r.data       # warned first
    assert Business.objects.get(code='chicken_center').stock_method == 'PERPETUAL'
    assert owner.patch(f'{URL}chicken_center/', {**body, 'confirm': True}, format='json').status_code == 200
    assert profit_and_loss(start, TODAY, business='chicken_center')['net_profit'] == Decimal('1000')
    assert profit_and_loss(start, TODAY)['net_profit'] == Decimal('1000')      # and in the combined books


def test_whatsapp_and_letterhead_use_the_settings(owner):
    r = owner.patch(f'{URL}layer/', {'whatsapp_name': 'SR Eggs', 'address': 'Plot 4, Siddipet'}, format='json')
    assert r.status_code == 200
    inv = sale(party())
    from core.whatsapp import business_name
    assert invoice_text(inv, business_name('layer')).startswith('*SR Eggs*')
    info = owner.get(f'/api/invoicing/invoices/{inv.id}/').data['business_info']
    assert info['address'] == 'Plot 4, Siddipet' and info['gst_registered'] is False


def test_missing_row_falls_back_to_the_old_defaults(books):
    Business.objects.all().delete()
    assert sale(party()).number.startswith('SRL/')


# ─── unknown codes ───

def test_unknown_business_is_refused_by_the_services(books):
    cash, sales = 'CASH', 'EGGSALES'
    with pytest.raises(ValidationError, match='Unknown business'):
        post_voucher(date=TODAY, vtype='RECEIPT', narration='x', business='layr',
                     lines=[{'account': cash, 'debit': 1}, {'account': sales, 'credit': 1}])
    kg = Unit.objects.get(symbol='kg')
    item = Item.objects.create(name='Maize', base_unit=kg, business='layer')
    with pytest.raises(ValidationError, match='Unknown business'):
        record_movement(item=item, mtype='PURCHASE_IN', qty=1, unit=kg, date=TODAY, business='layr')
    with pytest.raises(ValidationError, match='Unknown business'):
        sale(party(), business='layr')
    with pytest.raises(ValidationError, match='Unknown business'):
        CostCentre.for_record(source_module='t', source_ref=1, name='n', kind='OTHER', business='layr')
    assert not Voucher.objects.exists()


def test_unknown_business_is_refused_by_forms(owner):
    kg = Unit.objects.get(symbol='kg')
    control = Account.objects.get(code='DEBTORS').id
    for url, body in (
            ('/api/accounting/parties/', {'name': 'P', 'control_account': control}),
            ('/api/accounting/cost-centres/', {'name': 'C', 'kind': 'OTHER'}),
            ('/api/inventory/items/', {'name': 'I', 'base_unit': kg.id}),
            ('/api/inventory/stock-groups/', {'name': 'G'}),
            ('/api/accounting/book-lock/', {'closed_through': str(TODAY)})):
        r = owner.post(url, {**body, 'business': 'layr'}, format='json')
        assert r.status_code == 400 and 'business' in r.data, (url, r.status_code, r.data)


@pytest.mark.parametrize('path', [
    'accounting/accounts/', 'accounting/parties/', 'accounting/vouchers/', 'accounting/cost-centres/',
    'accounting/reports/trial-balance/', 'accounting/reports/pnl/', 'accounting/reports/cash-book/',
    'accounting/reports/balance-sheet/', 'accounting/reports/outstanding/', 'accounting/reports/ageing/',
    'accounting/reports/cost-centres/', 'accounting/book-lock/', 'accounting/businesses/',
    'inventory/items/', 'inventory/stock-groups/', 'inventory/movements/', 'invoicing/invoices/'])
def test_unknown_business_in_the_address_is_refused(owner, path):
    r = owner.get(f'/api/{path}?business=layr')
    assert r.status_code == 400, (path, r.status_code)


# ─── who may do what ───

def test_manager_reads_only_their_own_and_changes_nothing(manager):
    r = manager.get(f'{URL}?business=layer')
    assert r.status_code == 200 and [b['code'] for b in r.data] == ['layer']
    assert manager.get(f'{URL}layer/?business=layer').status_code == 200
    assert manager.get(f'{URL}?business=feeds').status_code == 403
    assert manager.get(f'{URL}feeds/?business=layer').status_code == 404
    assert manager.patch(f'{URL}layer/?business=layer', {'name': 'Mine'}, format='json').status_code == 403
    assert Business.objects.get(code='layer').name == 'Sai Ram Layer Farm'


def test_owner_edits_are_audited_and_guarded(owner):
    assert owner.patch(f'{URL}layer/', {'phone': '9000000009'}, format='json').status_code == 200
    assert AuditLog.objects.filter(model='Business', action='update', app='layer').exists()
    assert owner.patch(f'{URL}layer/', {'gst_registered': True}, format='json').status_code == 400
    assert owner.post(URL, {'name': 'New'}, format='json').status_code == 405
    assert owner.delete(f'{URL}layer/').status_code == 405
    # the financial year is fixed once there are entries
    assert owner.patch(f'{URL}layer/', {'fy_start_month': 1}, format='json').status_code == 200
    assert owner.patch(f'{URL}layer/', {'fy_start_month': 4}, format='json').status_code == 200
    sale(party())
    assert owner.patch(f'{URL}layer/', {'fy_start_month': 1}, format='json').status_code == 400


def test_layer_receipts_are_signed_by_the_layer_farm(owner, monkeypatch):
    from core import whatsapp as wa
    from layer_farm.services import create_collection
    sent = []
    monkeypatch.setattr(wa, 'send_whatsapp', lambda to, text: sent.append(text) or {'status': 'disabled'})
    assert owner.patch(f'{URL}layer/', {'whatsapp_name': 'SR Eggs'}, format='json').status_code == 200
    t = party()
    sale(t)
    create_collection(party=t, date=TODAY, amount=500, mode='CASH')
    assert sent[-1].startswith('*SR Eggs*')
