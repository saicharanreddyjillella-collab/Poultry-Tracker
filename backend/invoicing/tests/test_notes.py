"""Credit and debit notes (B3): a sale or a purchase made smaller, with the stock coming back or going back, and
set against the bill it reduces."""
import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command

from accounting.models import Account, Entry, Party
from accounting.services import open_items, trial_balance
from accounting.services.receivables import settle_split
from inventory.models import Item, StockMovement, Unit
from inventory.services import record_movement
from inventory.services.valuation import average_cost, qty_on_hand
from invoicing.models import Invoice
from invoicing.services import cancel_invoice, create_credit_note, create_debit_note, create_invoice, paid_status

D = Decimal
TODAY = datetime.date.today()


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


@pytest.fixture
def trader(books):
    return Party.objects.create(name='Egg Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))


@pytest.fixture
def vendor(books):
    return Party.objects.create(name='Feed Co', business='layer', party_type='SUPPLIER',
                                control_account=Account.objects.get(code='CREDITORS'))


@pytest.fixture
def feed(books):
    return Item.objects.create(name='Layer mash', base_unit=Unit.objects.get(symbol='kg'), business='layer')


def sale(trader, trays=10, rate=150):
    return create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[
        {'description': 'Eggs', 'qty': trays, 'unit_label': 'trays', 'rate': rate, 'account': 'EGGSALES'}])


def bill(vendor, feed, kg=20, rate=40):
    return create_invoice(kind='BILL', business='layer', party=vendor, date=TODAY, lines=[
        {'item': feed, 'qty': kg, 'rate': rate, 'account': 'RAWPUR'}])


def back(inv, qty, **kw):
    return {'against_line': inv.lines.get().id, 'qty': qty, **kw}


def test_a_credit_note_lowers_the_sale_and_what_the_customer_owes(trader):
    inv = sale(trader)                                                       # 10 trays at 150 = 1,500
    note = create_credit_note(against=inv, date=TODAY, lines=[back(inv, 2)])
    assert note.number.startswith('SRL-CN/') and note.kind == 'CRN' and note.voucher.type == 'CREDIT_NOTE'
    assert note.total == 300 and note.against == inv
    assert Account.objects.get(code='EGGSALES').balance() == 1200 and trader.balance() == 1200
    assert open_items(trader)['bills'][0]['due'] == 1200                   # set against the bill
    assert trial_balance(business='layer')['balanced']
    assert paid_status([note])[note.id]['status'] == 'note'


def test_it_cannot_take_back_more_than_the_line_holds_across_notes(trader):
    inv = sale(trader)
    create_credit_note(against=inv, date=TODAY, lines=[back(inv, 8)])
    with pytest.raises(ValidationError, match='left to take back'):
        create_credit_note(against=inv, date=TODAY, lines=[back(inv, 3)])
    create_credit_note(against=inv, date=TODAY, lines=[back(inv, 2)])        # exactly what is left
    with pytest.raises(ValidationError, match='left to take back'):
        create_credit_note(against=inv, date=TODAY, lines=[back(inv, 1)])
    fresh = sale(trader)
    line = fresh.lines.get().id
    with pytest.raises(ValidationError, match='left to take back'):          # two lines of one note count together
        create_credit_note(against=fresh, date=TODAY, lines=[{'against_line': line, 'qty': 6}, {'against_line': line, 'qty': 6}])


def test_a_note_is_dated_no_earlier_than_the_invoice_and_not_on_a_cancelled_one(trader):
    inv = sale(trader)
    with pytest.raises(ValidationError, match="can't be dated before"):
        create_credit_note(against=inv, date=TODAY - datetime.timedelta(days=1), lines=[back(inv, 1)])
    cancel_invoice(inv)
    with pytest.raises(ValidationError, match='cancelled'):
        create_credit_note(against=inv, date=TODAY, lines=[back(inv, 1)])


def test_a_credit_note_is_a_reduction_not_a_payment(trader):
    inv = sale(trader)                                                       # 1,500
    create_credit_note(against=inv, date=TODAY, lines=[back(inv, 2)])        # 300 off
    from accounting.services import post_voucher
    post_voucher(date=TODAY, vtype='RECEIPT', narration='cash', business='layer',
                 lines=[{'account': 'CASH', 'debit': 600}, {'account': 'DEBTORS', 'party': trader, 'credit': 600}])
    bills, paid, credited = settle_split(trader)
    vid = inv.voucher_id
    assert (bills[vid]['amount'], paid[vid], credited[vid]) == (1500, 900, 300)
    assert open_items(trader)['bills'][0]['due'] == 600


def test_returned_stock_comes_back_at_what_it_cost(trader, vendor, feed):
    bill(vendor, feed, kg=20, rate=40)                                        # 20 kg at average cost 40
    inv = create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[
        {'item': feed, 'qty': 5, 'rate': 100, 'account': 'EGGSALES'}])
    assert qty_on_hand(feed, 'layer') == 15
    create_credit_note(against=inv, date=TODAY, lines=[back(inv, 2)])
    assert qty_on_hand(feed, 'layer') == 17
    sm = StockMovement.objects.get(type='SALE_RETURN')
    assert (sm.qty_in_base, sm.value) == (2, 80)
    assert average_cost(feed, 'layer') == 40                                  # the average is not moved by a return


def test_a_money_only_allowance_moves_no_stock(trader, vendor, feed):
    bill(vendor, feed)
    inv = create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[
        {'item': feed, 'qty': 5, 'rate': 100, 'account': 'EGGSALES'}])
    create_credit_note(against=inv, date=TODAY, lines=[back(inv, 1, stock=False)])
    assert qty_on_hand(feed, 'layer') == 15 and not StockMovement.objects.filter(type='SALE_RETURN').exists()


def test_a_debit_note_lowers_the_bill_and_sends_stock_back(vendor, feed):
    inv = bill(vendor, feed, kg=20, rate=40)                                  # 800
    note = create_debit_note(against=inv, date=TODAY, lines=[back(inv, 5)])
    assert note.number.startswith('SRL-B-DN/') and note.voucher.type == 'DEBIT_NOTE' and note.total == 200
    assert vendor.balance() == -600 and qty_on_hand(feed, 'layer') == 15
    assert open_items(vendor, 'payable')['bills'][0]['due'] == 600
    assert average_cost(feed, 'layer') == 40                                  # what is left costs what it did
    assert StockMovement.objects.get(type='PURCH_RETURN').value == 200


def test_stock_already_used_cannot_be_sent_back(vendor, feed):
    inv = bill(vendor, feed, kg=20, rate=40)
    record_movement(item=feed, mtype='CONSUME_OUT', qty=18, unit='kg', date=TODAY, business='layer')
    with pytest.raises(ValidationError, match='in stock to send back'):
        create_debit_note(against=inv, date=TODAY, lines=[back(inv, 5)])
    assert vendor.balance() == -800 and not StockMovement.objects.filter(type='PURCH_RETURN').exists()


def test_a_note_against_the_wrong_kind_of_invoice_is_refused(trader, vendor, feed):
    s, b = sale(trader), bill(vendor, feed)
    with pytest.raises(ValidationError, match='against a supplier bill'):
        create_debit_note(against=s, date=TODAY, lines=[back(s, 1)])
    with pytest.raises(ValidationError, match='against a sales invoice'):
        create_credit_note(against=b, date=TODAY, lines=[back(b, 1)])


def test_cancelling_a_note_puts_everything_back(trader, vendor, feed):
    bill(vendor, feed)
    inv = create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[
        {'item': feed, 'qty': 5, 'rate': 100, 'account': 'EGGSALES'}])
    note = create_credit_note(against=inv, date=TODAY, lines=[back(inv, 2)])
    with pytest.raises(ValidationError, match='Cancel that first'):
        cancel_invoice(inv)                                                   # the sale can't go while a note stands on it
    cancel_invoice(note)
    assert trader.balance() == 500 and qty_on_hand(feed, 'layer') == 15
    assert open_items(trader)['bills'][0]['due'] == 500
    cancel_invoice(inv)


def test_a_free_standing_credit_note_sits_on_the_account(trader):
    note = create_credit_note(business='layer', party=trader, date=TODAY,
                              lines=[{'description': 'Goodwill allowance', 'qty': 1, 'rate': 200, 'account': 'EGGSALES'}])
    assert note.against is None and trader.balance() == -200 and open_items(trader)['advance'] == 200


def test_a_note_cannot_reach_into_another_business(trader):
    inv = sale(trader)
    with pytest.raises(ValidationError, match='another business'):
        create_credit_note(against=inv, business='chicken_center', date=TODAY, lines=[back(inv, 1)])


def test_a_free_standing_note_needs_a_party_of_that_business(trader):
    with pytest.raises(ValidationError, match='another business'):
        create_credit_note(business='chicken_center', party=trader, date=TODAY,
                           lines=[{'description': 'x', 'qty': 1, 'rate': 5, 'account': 'EGGSALES'}])


@pytest.mark.django_db(transaction=True)
def test_two_notes_at_once_cannot_take_back_the_same_goods():
    import threading
    from django.db import connection
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    t = Party.objects.create(name='T', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    inv = sale(t)
    line, gate, results = inv.lines.get().id, threading.Barrier(2), []

    def attempt():
        try:
            gate.wait(timeout=10)
            results.append(create_credit_note(against=Invoice.objects.get(id=inv.id), date=TODAY,
                                              lines=[{'against_line': line, 'qty': 6}]))
        except ValidationError as e:
            results.append(e)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    [x.start() for x in threads]
    [x.join(timeout=30) for x in threads]
    assert sorted(type(r).__name__ for r in results) == ['Invoice', 'ValidationError']
