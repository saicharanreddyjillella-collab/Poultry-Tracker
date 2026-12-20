"""GSTR-1 and GSTR-3B summaries, the month-end set-off, and paying GST (C9, B4 part 2). A made-up registered business
in Telangana ('36'): figures are worked by hand."""
import datetime
import threading
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection

from accounting import gst
from accounting.models import Account, Business, Entry, GstSetOff, Party
from accounting.services import gst_setoff, trial_balance
from invoicing.gst_reports import gstr1, gstr3b
from invoicing.services import cancel_invoice, create_credit_note, create_debit_note, create_invoice

D = Decimal
TODAY = datetime.date.today()
DAY = TODAY.replace(day=1) - datetime.timedelta(days=1)          # last day of last month: a month that is over
MONTH = DAY.replace(day=1)
GOOD = '36AAPFU0939F1ZW'


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    Business.objects.filter(code='layer').update(state_code='36', gst_registered=True, gstin=GOOD,
                                                 gst_registered_from=DAY - datetime.timedelta(days=60))


def party(name, state='36', kind='CUSTOMER', gstin=''):
    return Party.objects.create(name=name, business='layer', state_code=state, gst_number=gstin, party_type=kind,
                                control_account=Account.objects.get(code='DEBTORS' if kind == 'CUSTOMER' else 'CREDITORS'))


def sale(p, rate, qty=1, gst_rate=18, day=DAY, **line):
    return create_invoice(kind='SALE', business='layer', party=p, date=day, lines=[
        {'description': 'Goods', 'qty': qty, 'rate': rate, 'account': 'EGGSALES', 'gst_rate': gst_rate, **line}])


def bill(p, rate, gst_rate=18, day=DAY):
    return create_invoice(kind='BILL', business='layer', party=p, date=day, lines=[
        {'description': 'Feed', 'qty': 1, 'rate': rate, 'account': 'RAWPUR', 'gst_rate': gst_rate}])


def bal(code):
    qs = Entry.objects.filter(account__code=code, voucher__business='layer', voucher__is_reversed=False, voucher__reverses__isnull=True)
    return sum((e.debit - e.credit for e in qs), D('0'))


# ─── the set-off order, on its own ───

def test_set_off_follows_the_order_of_the_law():
    owed = {'igst': D(100), 'cgst': D(50), 'sgst': D(50)}
    moves, left, credit = gst_setoff.plan(owed, {'igst': D(130), 'cgst': D(40), 'sgst': D(10)})
    # IGST credit pays IGST 100, then CGST 30; CGST credit pays CGST 20 (the rest of it), nothing else owed on IGST
    assert moves == [('igst', 'igst', 100), ('igst', 'cgst', 30), ('cgst', 'cgst', 20), ('sgst', 'sgst', 10)]
    assert left == {'igst': 0, 'cgst': 0, 'sgst': 40} and credit == {'igst': 0, 'cgst': 20, 'sgst': 0}


def test_cgst_credit_may_pay_igst_but_never_sgst():
    moves, left, credit = gst_setoff.plan({'igst': D(30), 'cgst': D(0), 'sgst': D(40)}, {'igst': D(0), 'cgst': D(100), 'sgst': D(0)})
    assert moves == [('cgst', 'igst', 30)] and left['sgst'] == 40 and credit['cgst'] == 70


# ─── the returns tie to the books ───

def test_gstr1_sections_and_totals_tie_to_the_books(books):
    trader = party('Trader', '36', gstin=GOOD)                                   # B2B, same state
    far = party('Far', '29')                                                     # B2C, other state
    walk = party('Walk-in', '36')                                                # B2C small
    a = sale(trader, 1000)                                                       # 1000 + 90 + 90
    sale(far, 100, qty=3, gst_rate=5)                                            # 300 + IGST 15
    big = sale(far, 300000, gst_rate=5)                                          # inter-state, over 2.5 lakh: B2C large
    sale(walk, 200, gst_rate=0)                                                  # nil rated
    sale(walk, 50, gst_rate=18, exempt=True)                                     # exempt
    create_credit_note(against=a, date=DAY, lines=[{'against_line': a.lines.get().id, 'qty': 1}])
    r = gstr1('layer', MONTH, DAY)
    assert [(x['number'] == a.number, x['gstin'], x['taxable'], x['cgst']) for x in r['b2b']] == [(True, GOOD, 1000, 90)]
    assert [x['number'] for x in r['b2c_large']] == [big.number]
    assert {(x['place_of_supply'], x['rate']): x['igst'] for x in r['b2c_small']}[('29', D('5'))] == 15
    assert (r['exempt']['taxable'], r['nil_rated']['taxable']) == (50, 200)
    assert len(r['credit_notes']) == 1 and r['credit_notes'][0]['against'] == a.number
    assert r['missing_state'] == []
    # output tax in the return = output tax in the books (the credit note took the first sale back)
    t = r['totals']
    assert (t['cgst'], t['sgst'], t['igst']) == (-bal('GSTOUT_CGST'), -bal('GSTOUT_SGST'), -bal('GSTOUT_IGST'))
    hsn = {(x['hsn'], x['rate']): x for x in r['hsn']}
    assert hsn[('', D('18'))]['taxable'] == 0 and hsn[('', D('0'))]['taxable'] == 250 and hsn[('', D('5'))]['qty'] == 4


def test_gstr1_flags_parties_with_no_state_and_skips_cancelled_and_unregistered_documents(books):
    nostate = party('Nowhere', '')
    inv = sale(nostate, 100)
    gone = sale(nostate, 500)
    cancel_invoice(gone)
    early = sale(nostate, 700, day=DAY - datetime.timedelta(days=90))            # before GST was switched on: no tax, not in a return
    r = gstr1('layer', None, DAY)
    assert r['missing_state'] == sorted({inv.number}) and early.tax_total == 0
    assert r['totals']['taxable'] == 100


def test_gstr3b_adds_the_period_to_what_was_carried_in(books):
    trader, vendor = party('Trader', '36'), party('Vendor', '36', 'SUPPLIER', GOOD)
    sale(trader, 1000)                                                           # owes CGST 90, SGST 90
    bill(vendor, 400)                                                            # input CGST 36, SGST 36
    sale(party('Far', '29'), 100, gst_rate=5)                                    # owes IGST 5
    r = gstr3b('layer', MONTH, DAY)
    assert (r['outward_taxable']['taxable'], r['outward_taxable']['igst'], r['itc']['cgst']) == (1100, 5, 36)
    assert r['tax_payable'] == {'cgst': 54, 'sgst': 54, 'igst': 5} and r['credit_carried_forward'] == {'cgst': 0, 'sgst': 0, 'igst': 0}
    # next month: the carried tax owed and credit are the opening figures
    nxt = gstr3b('layer', MONTH + datetime.timedelta(days=32), None)
    assert nxt['opening_owed']['cgst'] == 90


# ─── month-end set-off and payment ───

def test_a_set_off_moves_input_against_output_and_what_is_left_is_paid(books):
    sale(party('Trader'), 1000)
    bill(party('Vendor', '36', 'SUPPLIER', GOOD), 400)
    p = gst_setoff.preview('layer', MONTH)
    assert not p['blocked'] and p['to_pay'] == {'cgst': 54, 'sgst': 54, 'igst': 0}
    made = gst_setoff.run('layer', MONTH)
    assert (bal('GSTOUT_CGST'), bal('GSTIN_CGST')) == (-54, 0) and made.voucher.date == DAY
    assert made.figures['to_pay']['cgst'] == '54.00' and trial_balance(business='layer')['balanced']
    with pytest.raises(ValidationError, match='already'):
        gst_setoff.run('layer', MONTH)
    cash = Account.objects.get(code='CASH')
    gst_setoff.pay('layer', paid_from=cash, on=TODAY)
    assert (bal('GSTOUT_CGST'), bal('GSTOUT_SGST'), bal('CASH')) == (0, 0, -108)
    with pytest.raises(ValidationError, match='no GST to pay'):
        gst_setoff.pay('layer', paid_from=cash, on=TODAY)


def test_a_part_payment_cannot_exceed_what_is_owed(books):
    sale(party('Trader'), 1000)
    cash = Account.objects.get(code='CASH')
    gst_setoff.pay('layer', paid_from=cash, on=TODAY, amounts={'cgst': 50})
    assert bal('GSTOUT_CGST') == -40
    with pytest.raises(ValidationError, match="can't pay"):
        gst_setoff.pay('layer', paid_from=cash, on=TODAY, amounts={'cgst': 41})
    with pytest.raises(ValidationError, match='cash or bank'):
        gst_setoff.pay('layer', paid_from=Account.objects.get(code='EGGSALES'), on=TODAY)


def test_set_off_waits_for_month_end_stays_in_order_and_undoes_from_the_latest(books):
    assert 'isn\'t over' in str(pytest.raises(ValidationError, gst_setoff.preview, 'layer', TODAY).value)
    sale(party('Trader'), 1000)
    bill(party('Vendor', '36', 'SUPPLIER', GOOD), 400)
    first = gst_setoff.run('layer', MONTH)
    gst_setoff.undo(first)
    assert (bal('GSTOUT_CGST'), bal('GSTIN_CGST')) == (-90, 36)
    with pytest.raises(ValidationError, match='already been undone'):
        gst_setoff.undo(first)
    gst_setoff.run('layer', MONTH)                                               # and it can be done again


@pytest.mark.django_db(transaction=True)
def test_two_set_off_requests_together_post_once():
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    Business.objects.filter(code='layer').update(state_code='36', gst_registered=True, gstin=GOOD,
                                                 gst_registered_from=DAY - datetime.timedelta(days=60))
    sale(party('Trader'), 1000)
    bill(party('Vendor', '36', 'SUPPLIER', GOOD), 400)
    results = []

    def go():
        try:
            gst_setoff.run('layer', MONTH)
            results.append('ok')
        except ValidationError:
            results.append('refused')
        finally:
            connection.close()
    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ['ok', 'refused'] and GstSetOff.objects.count() == 1


def test_a_debit_note_takes_input_credit_back_out_of_the_return(books):
    vendor = party('Vendor', '36', 'SUPPLIER', GOOD)
    b = bill(vendor, 1000)
    create_debit_note(against=b, date=DAY, lines=[{'against_line': b.lines.get().id, 'qty': D('0.5')}])
    assert gstr3b('layer', MONTH, DAY)['itc']['cgst'] == 45


# ─── API ───

from django.contrib.auth import get_user_model                  # noqa: E402
from rest_framework.test import APIClient                       # noqa: E402
from rest_framework_simplejwt.tokens import RefreshToken       # noqa: E402


def client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


def test_the_api_returns_and_downloads_and_only_the_owner_acts(books):
    from core.models import AppRole
    sale(party('Trader'), 1000)
    owner = client(get_user_model().objects.create_superuser('boss', password='x'))
    mgr_user = get_user_model().objects.create_user('meena', password='x')
    AppRole.objects.create(user=mgr_user, app='layer', role='manager')
    mgr = client(mgr_user)
    q = f'?business=layer&from={MONTH}&to={DAY}'
    for c in (owner, mgr):
        assert c.get('/api/invoicing/reports/gstr1/' + q).status_code == 200
        assert c.get('/api/invoicing/reports/gstr3b/' + q).data['tax_payable']['cgst'] == 90
        assert c.get(f'/api/accounting/gst/setoff/preview/?business=layer&month={MONTH:%Y-%m}').status_code in (200, 400)
        assert c.get('/api/accounting/gst/payable/?business=layer').data['owed']['cgst'] == '90.00'
    x = owner.get('/api/invoicing/reports/gstr1/' + q + '&download=xlsx')
    assert x.status_code == 200 and x['Content-Type'].startswith('application/vnd.openxmlformats') and x.content[:2] == b'PK'
    assert owner.get('/api/invoicing/reports/gstr3b/' + q + '&download=xlsx').status_code == 200
    cash = Account.objects.get(code='CASH').id
    assert mgr.post('/api/accounting/gst/pay/', {'business': 'layer', 'paid_from': cash}, format='json').status_code == 403
    assert mgr.post('/api/accounting/gst/setoff/run/', {'business': 'layer', 'month': f'{MONTH:%Y-%m}'}, format='json').status_code == 403
    bill(party('Vendor', '36', 'SUPPLIER', GOOD), 400)
    r = owner.post('/api/accounting/gst/setoff/run/', {'business': 'layer', 'month': f'{MONTH:%Y-%m}'}, format='json')
    assert r.status_code == 201, r.data
    assert owner.get('/api/accounting/gst/setoffs/?business=layer').data[0]['month'] == MONTH
    assert owner.post(f"/api/accounting/gst/setoffs/{r.data['id']}/undo/").status_code == 200
    r = owner.post('/api/accounting/gst/pay/', {'business': 'layer', 'paid_from': cash, 'amounts': {'cgst': 'x'}}, format='json')
    assert r.status_code == 400
    r = owner.post('/api/accounting/gst/pay/', {'business': 'layer', 'paid_from': cash}, format='json')
    assert r.status_code == 201 and bal('GSTOUT_CGST') == 0


def test_the_b2c_large_limit_is_one_lakh_from_1_aug_2024_and_two_and_a_half_before(books):
    assert gst.b2c_large_limit(datetime.date(2024, 7, 31)) == 250000 and gst.b2c_large_limit(datetime.date(2024, 8, 1)) == 100000
    Business.objects.filter(code='layer').update(gst_registered_from=datetime.date(2024, 1, 1))
    far = party('Far', '29')
    after = sale(far, 150000, gst_rate=5, day=datetime.date(2024, 8, 5))          # ₹1.5 lakh inter-state
    before = sale(far, 150000, gst_rate=5, day=datetime.date(2024, 7, 5))
    over = gstr1('layer', datetime.date(2024, 8, 1), datetime.date(2024, 8, 31))
    assert [x['number'] for x in over['b2c_large']] == [after.number] and over['b2c_small'] == []
    old = gstr1('layer', datetime.date(2024, 7, 1), datetime.date(2024, 7, 31))
    assert old['b2c_large'] == [] and [x['place_of_supply'] for x in old['b2c_small']] == ['29'] and before.registered
    same = sale(party('Near', '36'), 150000, gst_rate=5, day=datetime.date(2024, 8, 6))   # same state is never B2C large
    assert same.number not in [x['number'] for x in gstr1('layer', datetime.date(2024, 8, 1), datetime.date(2024, 8, 31))['b2c_large']]
