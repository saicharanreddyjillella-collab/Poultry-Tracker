"""GST (C9) on invoices, bills and notes: who is taxed, how it splits, where it posts, how a note reverses it."""
import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command

from accounting import gst
from accounting.models import Account, Business, Entry, Party
from accounting.services import open_items, trial_balance
from inventory.models import Item, StockMovement, Unit
from inventory.services.valuation import average_cost
from invoicing import services
from invoicing.services import (cancel_invoice, create_credit_note, create_debit_note, create_invoice)

D = Decimal
TODAY = datetime.date.today()


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    Business.objects.filter(code='layer').update(state_code='36')


def register(on=None):
    Business.objects.filter(code='layer').update(gst_registered=True, gstin='36AAPFU0939F1ZV',
                                                 gst_registered_from=on or TODAY - datetime.timedelta(days=30))


def party(name='Buyer', state='36', kind='CUSTOMER'):
    return Party.objects.create(name=name, business='layer', state_code=state, party_type=kind,
                                control_account=Account.objects.get(code='DEBTORS' if kind == 'CUSTOMER' else 'CREDITORS'))


def bal(code):
    a = Entry.objects.filter(account__code=code, voucher__business='layer', voucher__is_reversed=False,
                             voucher__reverses__isnull=True)
    return sum((e.debit - e.credit for e in a), D('0'))


def sale(p, rate=100, qty=10, gst_rate=None, **kw):
    line = {'description': 'Goods', 'qty': qty, 'rate': rate, 'account': 'EGGSALES', **({'gst_rate': gst_rate} if gst_rate is not None else {})}
    return create_invoice(kind='SALE', business='layer', party=p, date=kw.pop('date', TODAY), lines=[line] + kw.pop('more', []), **kw)


def bill(p, rate=100, qty=10, gst_rate=18, item=None, **kw):
    line = {'description': 'Goods', 'qty': qty, 'rate': rate, 'account': 'RAWPUR', 'gst_rate': gst_rate,
            **({'item': item} if item else {})}
    return create_invoice(kind='BILL', business='layer', party=p, date=kw.pop('date', TODAY), lines=[line], **kw)


def test_the_gstin_check():
    good = '36AAPFU0939F1Z' + gst.gstin_check_char('36AAPFU0939F1Z')
    assert gst.validate_gstin(good) == good and gst.validate_gstin('') == ''
    for bad, why in (('36AAPFU0939F1Z0' if good[-1] != '0' else '36AAPFU0939F1Z1', 'check character'), ('12345', '15 characters'),
                     ('99AAPFU0939F1Z' + gst.gstin_check_char('99AAPFU0939F1Z'), 'not a state')):
        with pytest.raises(ValidationError, match=why):
            gst.validate_gstin(bad)
    assert gst.state_code_of(good) == '36'


def test_tax_splits_exactly_between_central_and_state():
    assert gst.split_tax(D('100.50'), 5, True) == (D('2.52'), D('2.51'), D('0'))
    assert gst.split_tax(D('100.50'), 5, False) == (D('0'), D('0'), D('5.03'))
    c, s, i = gst.split_tax(D('0.50'), 5, True)
    assert c + s == D('0.03')
    assert gst.split_tax(D('100'), 0, True) == (D('0'),) * 3


def test_an_unregistered_business_charges_no_tax_and_prints_a_bill_of_supply(books):
    p = party()
    inv = sale(p, gst_rate=18)
    assert (inv.total, inv.tax_total, inv.supply, inv.registered) == (1000, 0, 'BILL_OF_SUPPLY', False)
    assert inv.lines.get().cgst == 0 and not Account.objects.filter(code='GSTOUT_CGST').exists()


def test_an_unregistered_purchase_carries_the_tax_in_its_cost(books):
    vendor, item = party('Vendor', kind='SUPPLIER'), Item.objects.create(name='Mix', base_unit=Unit.objects.get(symbol='kg'), business='layer')
    inv = bill(vendor, item=item)                                                  # 10 kg at 100, 18%
    line = inv.lines.get()
    assert (inv.total, inv.tax_total, line.cgst, line.sgst, line.claimed) == (1180, 180, 90, 90, False)
    assert bal('RAWPUR') == 1180 and vendor.balance() == -1180 and bal('GSTIN_CGST') == 0
    assert StockMovement.objects.get().value == 1180 and average_cost(item, 'layer') == 118     # GST is part of what it cost
    assert trial_balance(business='layer')['balanced']


def test_a_registered_sale_charges_tax_by_state(books):
    register()
    local, away = party('Local', '36'), party('Away', '29')
    a, b = sale(local, gst_rate=5), sale(away, gst_rate=5)
    assert (a.total, a.tax_total, a.supply, a.intra_state) == (1050, 50, 'TAX_INVOICE', True)
    assert (b.total, b.intra_state, b.lines.get().igst, b.lines.get().cgst) == (1050, False, 50, 0)
    assert (bal('EGGSALES'), bal('GSTOUT_CGST'), bal('GSTOUT_SGST'), bal('GSTOUT_IGST')) == (-2000, -25, -25, -50)
    assert local.balance() == 1050 and trial_balance(business='layer')['balanced']


def test_a_registered_bill_claims_the_tax(books):
    register()
    vendor = party('Vendor', '29', 'SUPPLIER')
    inv = bill(vendor)
    assert inv.lines.get().claimed and inv.total == 1180
    assert (bal('RAWPUR'), bal('GSTIN_IGST'), vendor.balance()) == (1000, 180, -1180)


def test_a_document_with_tax_is_rounded_to_the_rupee_and_the_difference_is_kept(books):
    register()
    p = party()
    inv = sale(p, rate=D('100.50'), qty=1, gst_rate=5)                            # 100.50 + 5.03 = 105.53
    assert (inv.tax_total, inv.round_off, inv.total) == (D('5.03'), D('0.47'), 106)
    assert bal('ROUNDOFF') == D('-0.47') and p.balance() == 106 and trial_balance(business='layer')['balanced']
    down = sale(p, rate=D('100.20'), qty=1, gst_rate=5)                           # 100.20 + 5.01 = 105.21
    assert (down.round_off, down.total) == (D('-0.21'), 105) and bal('ROUNDOFF') == D('-0.26')
    assert trial_balance(business='layer')['balanced']


def test_exempt_lines_and_exempt_only_documents(books):
    register()
    p = party()
    exempt = Item.objects.create(name='Birds', base_unit=Unit.objects.get(symbol='kg'), business='layer', gst_exempt=True, gst_rate=18)
    only = create_invoice(kind='SALE', business='layer', party=p, date=TODAY, lines=[
        {'item': exempt, 'qty': 2, 'rate': 100, 'account': 'EGGSALES', 'stock': False}])
    assert (only.tax_total, only.supply, only.total) == (0, 'BILL_OF_SUPPLY', 200)
    mixed = sale(p, gst_rate=12, more=[{'item': exempt, 'qty': 1, 'rate': 50, 'account': 'EGGSALES', 'stock': False}])
    assert (mixed.tax_total, mixed.supply) == (120, 'TAX_INVOICE') and mixed.lines.filter(exempt=True).count() == 1
    zero = sale(p, gst_rate=0)
    assert zero.supply == 'TAX_INVOICE' and zero.tax_total == 0 and not zero.lines.get().exempt     # 0% is not exempt


def test_only_documents_dated_from_the_switch_are_taxed(books):
    register(on=TODAY - datetime.timedelta(days=5))
    p = party()
    before = sale(p, gst_rate=18, date=TODAY - datetime.timedelta(days=6))
    after = sale(p, gst_rate=18, date=TODAY - datetime.timedelta(days=5))
    assert (before.tax_total, before.supply, before.registered) == (0, 'BILL_OF_SUPPLY', False)
    assert (after.tax_total, after.supply, after.registered) == (180, 'TAX_INVOICE', True)


def test_a_credit_note_reverses_tax_in_proportion_and_the_last_takes_the_rest(books):
    register()
    p = party()
    inv = create_invoice(kind='SALE', business='layer', party=p, date=TODAY, lines=[
        {'description': 'Goods', 'qty': 3, 'rate': D('33.33'), 'account': 'EGGSALES', 'gst_rate': 5}])   # 99.99 + 5.00
    line = inv.lines.get().id
    notes = [create_credit_note(against=inv, date=TODAY, lines=[{'against_line': line, 'qty': 1}]) for _ in range(3)]
    taxes = [n.lines.get() for n in notes]
    assert [(t.cgst, t.sgst) for t in taxes] == [(D('0.83'), D('0.83')), (D('0.83'), D('0.83')), (D('0.84'), D('0.84'))]
    assert sum(n.tax_total for n in notes) == 5 == inv.tax_total
    assert (bal('GSTOUT_CGST'), bal('GSTOUT_SGST'), bal('EGGSALES')) == (0, 0, 0)         # nothing left once all is returned
    assert trial_balance(business='layer')['balanced']
    with pytest.raises(ValidationError, match='left to take back'):
        create_credit_note(against=inv, date=TODAY, lines=[{'against_line': line, 'qty': 1}])


def test_a_part_credit_note_posts_the_tax_back(books):
    register()
    p = party()
    inv = sale(p, gst_rate=18)                                                     # 1,000 + 180
    note = create_credit_note(against=inv, date=TODAY, lines=[{'against_line': inv.lines.get().id, 'qty': 4}])
    assert (note.tax_total, note.total) == (72, 472)
    assert (bal('GSTOUT_CGST'), bal('EGGSALES'), p.balance()) == (-54, -600, 708)
    assert open_items(p)['bills'][0]['due'] == 708


def test_a_debit_note_on_an_unclaimed_bill_takes_the_tax_out_of_cost_and_stock(books):
    vendor, item = party('Vendor', kind='SUPPLIER'), Item.objects.create(name='Mix', base_unit=Unit.objects.get(symbol='kg'), business='layer')
    inv = bill(vendor, item=item)                                                  # costs 1,180 for 10 kg
    note = create_debit_note(against=inv, date=TODAY, lines=[{'against_line': inv.lines.get().id, 'qty': 5}])
    assert (note.tax_total, note.total) == (90, 590)
    assert (bal('RAWPUR'), vendor.balance()) == (590, -590)
    assert StockMovement.objects.get(type='PURCH_RETURN').value == 590 and average_cost(item, 'layer') == 118


def test_a_debit_note_on_a_claimed_bill_gives_back_the_input_tax(books):
    register()
    vendor = party('Vendor', '36', 'SUPPLIER')
    inv = bill(vendor)
    create_debit_note(against=inv, date=TODAY, lines=[{'against_line': inv.lines.get().id, 'qty': 10}])
    assert (bal('GSTIN_CGST'), bal('GSTIN_SGST'), bal('RAWPUR'), vendor.balance()) == (0, 0, 0, 0)


def test_cancelling_reverses_the_tax_too(books):
    register()
    p = party()
    inv = sale(p, rate=D('100.50'), qty=1, gst_rate=5)
    cancel_invoice(inv)
    assert all(bal(c) == 0 for c in ('EGGSALES', 'GSTOUT_CGST', 'GSTOUT_SGST', 'ROUNDOFF')) and p.balance() == 0


def test_refusals_and_hooks(books):
    p = party()
    with pytest.raises(ValidationError, match="Reverse charge"):
        sale(p, reverse_charge=True)
    with pytest.raises(ValidationError, match='GST rate'):
        sale(p, gst_rate=7)
    seen = []
    services.DOCUMENT_HOOKS.append(lambda inv, event: seen.append((inv.number, event)))
    try:
        inv = sale(p)
        cancel_invoice(inv)
    finally:
        services.DOCUMENT_HOOKS.clear()
    assert [e for _, e in seen] == ['created', 'cancelled']
    def veto(inv, event):
        if event == 'cancelled':
            raise ValidationError("The e-invoice must be cancelled first.")
    services.DOCUMENT_HOOKS.append(veto)
    try:
        inv = sale(p)
        with pytest.raises(ValidationError, match='e-invoice'):
            cancel_invoice(inv)
    finally:
        services.DOCUMENT_HOOKS.clear()


# ─── API: masters, validation, the GST-paid report ───

from django.contrib.auth import get_user_model                  # noqa: E402
from rest_framework.test import APIClient                       # noqa: E402
from rest_framework_simplejwt.tokens import RefreshToken       # noqa: E402


def owner_client():
    u = get_user_model().objects.create_superuser('boss', password='x')
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
    return c


def test_switching_gst_on_needs_a_gstin_and_state_and_asks_first(books):
    c = owner_client()
    Business.objects.filter(code='layer').update(gstin='', state_code='')
    r = c.patch('/api/accounting/businesses/layer/', {'gst_registered': True, 'confirm': True}, format='json')
    assert r.status_code == 400 and 'gstin' in r.data and 'state_code' in r.data
    good = '36AAPFU0939F1Z' + gst.gstin_check_char('36AAPFU0939F1Z')
    r = c.patch('/api/accounting/businesses/layer/', {'gst_registered': True, 'gstin': good, 'state_code': '36'}, format='json')
    assert r.status_code == 400 and 'confirm' in r.data
    r = c.patch('/api/accounting/businesses/layer/', {'gst_registered': True, 'gstin': good, 'state_code': '36', 'confirm': True}, format='json')
    assert r.status_code == 200 and r.data['gst_registered_from'] == str(TODAY)
    r = c.patch('/api/accounting/businesses/layer/', {'gstin': '123'}, format='json')
    assert r.status_code == 400 and 'gstin' in r.data


def test_a_party_takes_its_state_from_the_gstin(books):
    c = owner_client()
    good = '29AAPFU0939F1Z' + gst.gstin_check_char('29AAPFU0939F1Z')
    r = c.post('/api/accounting/parties/', {'name': 'Karnataka Co', 'business': 'layer', 'party_type': 'CUSTOMER',
                                            'control_account': Account.objects.get(code='DEBTORS').id, 'gst_number': good}, format='json')
    assert r.status_code == 201 and r.data['state_code'] == '29'
    r = c.patch(f"/api/accounting/parties/{r.data['id']}/", {'gst_number': 'bad'}, format='json')
    assert r.status_code == 400


def test_the_gst_paid_report_by_month_and_supplier(books):
    vendor = party('Vendor', kind='SUPPLIER')
    inv = bill(vendor)
    create_debit_note(against=inv, date=TODAY, lines=[{'against_line': inv.lines.get().id, 'qty': 4}])
    c = owner_client()
    r = c.get('/api/invoicing/reports/gst-purchases/?business=layer')
    assert r.status_code == 200
    (row,) = r.data['rows']
    assert (row['party_name'], row['rate'], row['in_cost'], row['claimed']) == ('Vendor', D('18.0'), D('108.00'), D('0'))
    assert (row['taxable'], row['cgst'], row['sgst']) == (600, 54, 54)
    assert c.get('/api/invoicing/reports/gst-purchases/').status_code == 400


@pytest.mark.django_db(transaction=True)
def test_old_sales_become_bills_of_supply():
    """Step the database back to before GST, write an old-style sale and a bill, migrate forward."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    def migrate(targets):
        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        ex.migrate(targets)
        return ex.loader.project_state(targets).apps

    old = migrate([('invoicing', '0005_gst'), ('accounting', '0015_gst')])
    Account, Voucher = old.get_model('accounting', 'Account'), old.get_model('accounting', 'Voucher')
    Party, Inv = old.get_model('accounting', 'Party'), old.get_model('invoicing', 'Invoice')
    acc = Account.objects.create(code='DEBTORS', name='Debtors', type='ASSET', business='layer', is_party_control=True)
    p = Party.objects.create(name='Old', business='layer', control_account=acc)
    for n, kind in (('S1', 'SALE'), ('B1', 'BILL')):
        v = Voucher.objects.create(date=TODAY, type='JOURNAL', business='layer')
        Inv.objects.create(kind=kind, number=n, business='layer', party=p, date=TODAY, subtotal=10, total=10, voucher=v)
    new = migrate([('invoicing', '0006_backfill_supply')])
    got = dict(new.get_model('invoicing', 'Invoice').objects.values_list('number', 'supply'))
    assert got == {'S1': 'BILL_OF_SUPPLY', 'B1': ''}
    migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


# ─── a bill's tax follows what the supplier charged ───

def _item(rate=18):
    return Item.objects.create(name='Premix', base_unit=Unit.objects.get(symbol='kg'), business='layer', gst_rate=rate)


def _bill_of(vendor, item, **line):
    return create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY, lines=[
        {'item': item, 'qty': 10, 'rate': 100, 'account': 'RAWPUR', **line}])


@pytest.mark.parametrize('registered', [False, True])
def test_a_supplier_without_a_gstin_charges_no_gst_by_default(books, registered):
    if registered:
        register()
    vendor = party('Plain', kind='SUPPLIER')
    inv = _bill_of(vendor, _item())
    assert (inv.tax_total, inv.total) == (0, 1000) and not inv.lines.get().claimed


@pytest.mark.parametrize('registered', [False, True])
def test_a_supplier_with_a_gstin_starts_from_the_items_rate_and_the_line_can_change_it(books, registered):
    if registered:
        register()
    vendor = party('Taxed', kind='SUPPLIER')
    vendor.gst_number = '36AAPFU0939F1ZW'
    vendor.save()
    item = _item(18)
    assert _bill_of(vendor, item).tax_total == 180
    assert _bill_of(vendor, item, gst_rate=5).tax_total == 50
    assert _bill_of(vendor, item, exempt=True).tax_total == 0
    plain = party('Plain', kind='SUPPLIER')
    assert _bill_of(plain, item, gst_rate=12).tax_total == 120          # a rate typed on the line is the owner's word


def test_an_invoices_voucher_opens_back_to_the_invoice(books):
    from accounting.services import books as core_books
    inv = sale(party())
    assert core_books.voucher_detail(inv.voucher)['source'] == {'kind': 'invoice', 'id': inv.id, 'label': inv.number}
