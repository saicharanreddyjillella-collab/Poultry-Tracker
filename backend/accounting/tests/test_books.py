"""The core reports with drill-down (B6): trial balance, balance sheet, P&L, day book, cash and bank books, ledgers —
on a made-up dairy, figures worked by hand."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting import registry
from accounting.models import Account, AccountGroup, Business
from accounting.services import books, ledger, post_contra, post_voucher

D = Decimal
D1, D2, D3 = datetime.date(2026, 3, 5), datetime.date(2026, 4, 10), datetime.date(2026, 4, 20)


def code_bal(tree, name):
    for n in tree:
        if n['name'] == name:
            return n
        hit = code_bal(n['children'], name)
        if hit:
            return hit


@pytest.fixture
def dairy(db):
    call_command('seed_accounts', verbosity=0)
    Business.objects.create(code='dairy', name='Test Dairy')
    A = Account.objects.get
    post_voucher(date=D1, vtype='RECEIPT', narration='Capital', business='dairy',
                 lines=[{'account': A(code='CASH'), 'debit': 10000}, {'account': A(code='CAPITAL'), 'credit': 10000}])
    post_voucher(date=D2, vtype='SALE', narration='Milk sold', business='dairy', source_module='shop', source_ref='7',
                 lines=[{'account': A(code='CASH'), 'debit': 1000}, {'account': A(code='EGGSALES'), 'credit': 1000}])
    post_voucher(date=D2, vtype='PURCHASE', narration='Fodder', business='dairy',
                 lines=[{'account': A(code='RAWPUR'), 'debit': 400}, {'account': A(code='CASH'), 'credit': 400}])
    post_voucher(date=D3, vtype='EXPENSE', narration='Wages', business='dairy',
                 lines=[{'account': A(code='LABOUR'), 'debit': 100}, {'account': A(code='CASH'), 'credit': 100}])
    post_contra(date=D3, from_account='CASH', to_account='BANK', amount=3000, business='dairy')


def test_trial_balance_adds_up_by_group_and_to_the_ledgers(dairy):
    r = books.trial_balance('dairy', D2, D3)
    assert r['balanced'] and r['total']['dr'] == r['total']['cr']
    cash = code_bal(r['nodes'], 'Cash')
    assert (cash['open'], cash['dr'], cash['cr'], cash['close']) == (10000, 1000, 3500, 7500)

    def check(nodes):                     # every group's figure is the sum of what is under it
        for n in nodes:
            if n['children']:
                for k in ('open', 'dr', 'cr', 'close'):
                    assert n[k] == sum(c[k] for c in n['children'])
                check(n['children'])
    check(r['nodes'])
    assert r['nodes'][0]['kind'] == 'group'


def test_a_ledger_opens_to_the_same_figure_and_its_entries(dairy):
    cash = Account.objects.get(code='CASH')
    book = books.ledger_book(cash, 'dairy', D2, D3)
    assert book['opening'] == 10000 and book['closing'] == 7500
    assert [r['balance'] for r in book['rows']] == [11000, 10600, 10500, 7500]
    assert book['rows'][0]['voucher'] and book['rows'][1]['type'] == 'PURCHASE'
    whole = books.ledger_book(cash, 'dairy')
    assert whole['opening'] == 0 and whole['closing'] == 7500


def test_balance_sheet_balances_and_its_ledgers_match_the_books(dairy):
    r = books.balance_sheet('dairy', D3)
    assert r['balanced'] and r['total_assets'] == r['total_liabilities'] == 10500
    cash, bank = code_bal(r['assets'], 'Cash'), code_bal(r['assets'], 'Bank')
    assert (cash['amount'], bank['amount']) == (7500, 3000)
    earnings = code_bal(r['liabilities'], 'Current Period Earnings')
    assert earnings['amount'] == 500 and earnings['link'] == 'pnl'
    flat = ledger.balance_sheet(upto=D3, business='dairy')
    assert r['total_assets'] == flat['total_assets']


def test_pnl_is_gross_then_net_and_matches_the_older_report(dairy):
    r = books.pnl('dairy', D1, D3)
    t = r['trading']
    assert (t['revenue_total'], t['purchases_total'], t['gross_profit']) == (1000, 400, 600)
    assert r['below']['expenses_total'] == 100 and r['net_profit'] == 500
    old = ledger.pnl_detailed(D1, D3, 'dairy')
    assert (r['net_profit'], t['gross_profit']) == (old['net_profit'], old['gross_profit'])
    assert code_bal(t['revenue'], 'Egg Sales')['amount'] == 1000


def test_day_book_lists_vouchers_with_entries_and_can_filter_by_type(dairy):
    r = books.day_book('dairy', D2, D3)
    assert [v['type'] for v in r['rows']] == ['SALE', 'PURCHASE', 'EXPENSE', 'CONTRA'] and r['total'] == 4
    assert r['rows'][0]['amount'] == 1000 and len(r['rows'][0]['entries']) == 2
    assert [v['narration'] for v in books.day_book('dairy', D1, D3, 'PURCHASE')['rows']] == ['Fodder']
    assert books.day_book('dairy', D1, D3, limit=2)['shown'] == 2


def test_cash_and_bank_books_cover_every_cash_or_bank_ledger(dairy):
    Account.objects.create(code='SBI', name='SBI account', group=AccountGroup.objects.get(code='bank'), business='common')
    post_contra(date=D3, from_account='BANK', to_account='SBI', amount=500, business='dairy')
    r = books.bank_books('dairy', D3, D3)
    got = {b['name']: b for b in r['books']}
    assert {'Cash', 'Bank', 'SBI account'} <= set(got)
    assert (got['Cash']['opening'], got['Cash']['closing']) == (10600, 7500)
    assert got['SBI account']['closing'] == 500 and got['Bank']['closing'] == 2500


def test_a_voucher_names_the_record_it_came_from(dairy):
    from accounting.models import Voucher
    v = Voucher.objects.get(narration='Milk sold')
    d = books.voucher_detail(v)
    assert d['source'] == {'kind': '', 'id': None, 'label': 'shop 7'} and len(d['entries']) == 2
    registry.SOURCE_LINKS.append(lambda voucher: {'kind': 'shop', 'id': 7, 'label': 'Sale 7'} if voucher.source_module == 'shop' else None)
    try:
        assert books.voucher_detail(v)['source']['kind'] == 'shop'
    finally:
        registry.SOURCE_LINKS.pop()


def _client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


def test_api_returns_every_report_and_excel_and_keeps_businesses_apart(dairy):
    owner = _client(get_user_model().objects.create_superuser('boss', password='x'))
    q = 'business=dairy&from=2026-03-01&to=2026-04-30&as_of=2026-04-30'
    for name in ('trial-balance', 'balance-sheet', 'pnl', 'day-book', 'bank-books', 'outstandings'):
        assert owner.get(f'/api/accounting/books/{name}/?{q}').status_code == 200, name
        x = owner.get(f'/api/accounting/books/{name}/?{q}&download=xlsx')
        assert x.status_code == 200 and x.content[:2] == b'PK', name
    cash = Account.objects.get(code='CASH')
    assert owner.get(f'/api/accounting/books/ledger/{cash.id}/?{q}').data['closing'] == D('7500')
    vid = owner.get(f'/api/accounting/books/day-book/?{q}').data['rows'][0]['id']
    assert owner.get(f'/api/accounting/books/voucher/{vid}/?business=dairy').status_code == 200
    assert owner.get(f'/api/accounting/books/voucher/{vid}/?business=layer').status_code == 404       # not that business's voucher
    assert owner.get('/api/accounting/books/pnl/').status_code == 400
