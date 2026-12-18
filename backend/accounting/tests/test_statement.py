"""The cost-centre statement, on a business that exists only here: a dairy, whose cost centres are herds,
whose output is litres of milk sold by the 20-litre can. Nothing in this file knows about any real app."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db.models import Sum
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import (Account, AccountGroup, CostCentre, Party, ReportLine, ReportLineAssignment)
from accounting.services import post_voucher, reverse_voucher
from accounting.services import statement
from core.models import UserProfile

D = Decimal
BIZ = 'dairy'


def day(n):
    return datetime.date(2026, 3, n)


# herd ref → cows, [(day, litres produced)], [(day, litres sold, amount)]
HERDS = {
    '1': {'cows': 10, 'milk': [(day(5), 1000), (day(20), 1000)], 'sold': [(day(10), 600, D('30000'))]},
    '2': {'cows': 4, 'milk': [(day(8), 500)], 'sold': []},
}


class Herd(statement.Production):
    def __init__(self, ref, as_of):
        self.data = HERDS[ref]
        self.closed_on = self.data.get('closed_on')

    def week_on(self, d):
        return d.day // 7

    def window(self, start, end):
        inside = lambda d: d <= end and (start is None or d >= start)
        milk = sum(n for d, n in self.data['milk'] if inside(d))
        sold = [(q, a) for d, q, a in self.data['sold'] if inside(d)]
        return {'units': {'cow': self.data['cows'], 'litre': milk}, 'produced': milk,
                'in_stock': (sum(n for d, n in self.data['milk'] if d <= end)
                             - sum(q for d, q, _ in self.data['sold'] if d <= end)),
                'sold_qty': sum(q for q, _ in sold), 'sold_amount': sum((a for _, a in sold), D(0)),
                'extra': {'cows': self.data['cows']}}


class Dairy(statement.Provider):
    units = ('cow', 'litre')
    pack_size = 20
    default_lines = (
        ('fodder', 'Fodder', 'COST', ''), ('vet', 'Vet', 'COST', ''),
        ('herd_share', 'Share of dairy costs', 'COST', 'shared'), ('other', 'Other costs', 'COST', 'other'),
        ('milk', 'Milk', 'INCOME', 'main'), ('other_income', 'Other income', 'INCOME', 'other'),
    )
    default_ledgers = {'FODDER': 'fodder', 'MILKSALES': 'milk'}
    shared = set()

    def open(self, centre, as_of):
        return Herd(centre.source_ref, as_of)

    def empty_extra(self):
        return {'cows': 0}

    def shared_vouchers(self, voucher_ids):
        return self.shared & set(voucher_ids)


@pytest.fixture
def dairy(db, monkeypatch):
    call_command('seed_accounts', verbosity=0)
    from accounting.models import Business
    Business.objects.create(code=BIZ, name='Test Dairy')
    monkeypatch.setitem(statement.PROVIDERS, BIZ, Dairy())
    monkeypatch.setattr(Dairy, 'shared', set())
    for code, name, kind in (('FODDER', 'Fodder', 'EXPENSE'), ('VETFEES', 'Vet fees', 'EXPENSE'),
                             ('COWSALARY', 'Cowherd salary', 'EXPENSE'),
                             ('MILKSALES', 'Milk sales', 'INCOME'), ('DUNG', 'Dung sales', 'INCOME')):
        Account.objects.create(code=code, name=name, type=kind, business=BIZ)
    herds = [CostCentre.objects.create(name=f'Herd {r}', business=BIZ, source_module='dairy.herd', source_ref=r)
             for r in ('1', '2')]
    buyer = Party.objects.create(name='Milk Union', business=BIZ, control_account=Account.objects.get(code='DEBTORS'))
    return {'a': herds[0], 'b': herds[1], 'buyer': buyer}


def cost(code, amount, centre, on):
    return post_voucher(date=on, vtype='EXPENSE', narration='test', business=BIZ, lines=[
        {'account': code, 'debit': amount, 'cost_centre': centre}, {'account': 'CASH', 'credit': amount}])


def sale(code, amount, centre, on, party=None):
    return post_voucher(date=on, vtype='SALE', narration='test', business=BIZ, lines=[
        {'account': 'DEBTORS' if party else 'CASH', 'debit': amount, 'party': party},
        {'account': code, 'credit': amount, 'cost_centre': centre}])


def report(centres, as_of=day(31), period=None, single=False):
    return statement.centre_statement(BIZ, centres, as_of, period, single=single)


def by_line(st):
    return {k: v['total'] for k, v in st['to_date']['costs'].items()}


def test_a_ledger_goes_on_its_own_line_and_the_rest_on_other(dairy):
    a = dairy['a']
    cost('FODDER', 12000, a, day(3))
    cost('VETFEES', 800, a, day(4))
    cost('COWSALARY', 5000, a, day(4))                   # no name matching: a salary is not special
    sale('DUNG', 400, a, day(6))
    st = report([a])
    assert by_line(st) == {'fodder': 12000, 'vet': 0, 'herd_share': 0, 'other': 5800, 'total': 17800}
    assert st['to_date']['income'] == {'milk': 0, 'other_income': 400}


def test_a_group_puts_the_ledgers_under_it_on_a_line(dairy):
    a = dairy['a']
    cost('VETFEES', 800, a, day(4))
    statement.ensure_lines(BIZ)
    vet = ReportLine.objects.get(business=BIZ, key='vet')
    top = Account.objects.get(code='VETFEES').group.root()      # a group above the ledger's own
    ReportLineAssignment.objects.create(business=BIZ, line=vet, group=top)
    assert by_line(report([a]))['vet'] == 800
    # the ledger's own assignment wins over its group's
    ReportLineAssignment.objects.create(business=BIZ, account=Account.objects.get(code='VETFEES'),
                                        line=ReportLine.objects.get(business=BIZ, key='fodder'))
    assert (by_line(report([a]))['vet'], by_line(report([a]))['fodder']) == (0, 800)


def test_a_line_on_the_wrong_side_is_ignored(dairy):
    a = dairy['a']
    sale('DUNG', 400, a, day(6))
    statement.ensure_lines(BIZ)
    ReportLineAssignment.objects.create(business=BIZ, account=Account.objects.get(code='DUNG'),
                                        line=ReportLine.objects.get(business=BIZ, key='vet'))
    assert report([a])['to_date']['income']['other_income'] == 400


def test_shared_costs_go_on_the_shared_line_unless_the_ledger_has_a_line(dairy):
    a = dairy['a']
    one = cost('VETFEES', 800, a, day(4))
    two = cost('FODDER', 300, a, day(4))
    Dairy.shared = {one.id, two.id}
    assert by_line(report([a])) == {'fodder': 300, 'vet': 0, 'herd_share': 800, 'other': 0, 'total': 1100}


def test_units_rates_and_break_even(dairy):
    a = dairy['a']
    cost('FODDER', 40000, a, day(3))
    sale('MILKSALES', 30000, a, day(10))
    sale('DUNG', 4000, a, day(10))
    c = report([a])['to_date']
    assert c['costs']['fodder'] == {'total': 40000, 'per_cow': 4000, 'per_litre': 20}
    assert (c['rate_per_unit'], c['rate_per_pack']) == (50, 1000)
    assert (c['cost_per_unit'], c['break_even_per_unit'], c['break_even_per_pack']) == (20, 18, 360)
    assert (c['billed'], c['profit']) == (34000, -6000)


def test_stock_is_at_cost_when_that_is_lower(dairy):
    a = dairy['a']
    cost('FODDER', 40000, a, day(3))
    c = report([a])['to_date']                            # 1,400 litres on hand: cost 20, lately sold at 50
    assert (c['stock_value'], c['earned'], c['profit_with_stock']) == (28000, 28000, -12000)


def test_stock_is_at_the_sale_rate_when_that_is_lower(dairy):
    a = dairy['a']
    cost('FODDER', 160000, a, day(3))                     # cost 80 a litre, sold at 50
    assert report([a])['to_date']['stock_value'] == 70000


def test_stock_is_at_cost_when_nothing_has_sold_lately(dairy):
    b = dairy['b']
    cost('FODDER', 45000, b, day(3))
    assert report([b])['to_date']['stock_value'] == 45000


def test_received_and_due_by_age(dairy):
    a, buyer = dairy['a'], dairy['buyer']
    sale('MILKSALES', 30000, a, day(10), buyer)
    post_voucher(date=day(15), vtype='RECEIPT', narration='test', business=BIZ, lines=[
        {'account': 'CASH', 'debit': 12000}, {'account': 'DEBTORS', 'credit': 12000, 'party': buyer}])
    st = report([a], as_of=datetime.date(2026, 4, 15))    # the bill is 36 days old
    assert st['to_date']['received'] == 12000 and st['due_total'] == 18000
    assert [(r['name'], r['0_30'], r['31_60'], r['total']) for r in st['due']] == [('Milk Union', 0, 18000, 18000)]
    before = report([a], as_of=day(12))
    assert before['to_date']['received'] == 0 and before['due_total'] == 30000


def test_period_column(dairy):
    a = dairy['a']
    cost('FODDER', 12000, a, day(3))
    cost('FODDER', 9000, a, day(18))
    st = report([a], period=(day(15), day(31)))
    p = st['period']
    assert p['costs']['fodder'] == {'total': 9000, 'per_cow': 900, 'per_litre': 9}
    assert p['raw']['produced'] == 1000 and p['billed'] == 0
    assert p['stock_value'] is None and p['earned'] is None and p['tied_up'] is None


def test_reversed_entries_and_later_dates_are_left_out(dairy):
    a = dairy['a']
    cost('FODDER', 12000, a, day(3))
    reverse_voucher(cost('FODDER', 999, a, day(3)))
    cost('FODDER', 7000, a, day(25))
    assert by_line(report([a], as_of=day(20)))['fodder'] == 12000


def test_several_centres_are_added_up_before_the_ratios(dairy):
    a, b = dairy['a'], dairy['b']
    cost('FODDER', 40000, a, day(3))
    cost('FODDER', 5000, b, day(3))
    st = report([a, b])
    c = st['to_date']
    assert c['raw']['extra']['cows'] == 14 and c['raw']['produced'] == 2500
    assert c['costs']['fodder']['per_litre'] == 18                      # 45,000 ÷ 2,500, not the mean of 20 and 10
    assert [(r['centre'].name, r['cost']) for r in st['by_centre']] == [('Herd 1', 40000), ('Herd 2', 5000)]


def test_no_centres_at_all(dairy):
    st = report([], period=(day(1), day(31)))
    assert st['to_date']['costs']['total'] == {'total': 0, 'per_cow': None, 'per_litre': None}
    assert st['payback'] == {'status': 'none'} and st['due'] == []


def test_payback(dairy, monkeypatch):
    a = dairy['a']
    cost('FODDER', 40000, a, day(1))
    sale('MILKSALES', 10000, a, day(20))
    # short by 30,000; the last four weeks (from 4 March) took in 10,000 → 12 more weeks
    assert report([a], single=True)['payback'] == {'status': 'weeks', 'weeks': 12}
    monkeypatch.setitem(HERDS['1'], 'closed_on', day(30))
    assert report([a], single=True)['payback'] == {'status': 'not'}
    sale('MILKSALES', 30000, a, day(22))
    assert report([a], single=True)['payback'] == {'status': 'paid', 'date': str(day(22)), 'week': 3}
    assert report([a])['payback'] == {'status': 'paid', 'date': str(day(22)), 'week': None}


def test_the_entries_behind_a_line(dairy):
    a, b = dairy['a'], dairy['b']
    cost('FODDER', 40000, a, day(3))
    cost('FODDER', 5000, b, day(2))
    cost('VETFEES', 800, a, day(4))
    rows = statement.line_entries(BIZ, [a, b], 'fodder', day(31))
    assert [(r['centre'].name, r['account'], r['amount']) for r in rows] == \
        [('Herd 2', 'Fodder', 5000), ('Herd 1', 'Fodder', 40000)]


def test_the_figures_are_the_centres_row_in_the_books(dairy):
    a = dairy['a']
    cost('FODDER', 40000, a, day(3))
    sale('MILKSALES', 30000, a, day(10))
    booked = a.entries.filter(account__type__in=('INCOME', 'EXPENSE')).aggregate(d=Sum('debit'), c=Sum('credit'))
    assert report([a])['to_date']['profit'] == booked['c'] - booked['d']


def test_a_built_in_ledger_made_after_the_lines_still_gets_its_line(dairy):
    a = dairy['a']
    Account.objects.filter(code='FODDER').delete()          # the lines are made while it doesn't exist yet
    assert by_line(report([a]))['fodder'] == 0
    Account.objects.create(code='FODDER', name='Fodder', type='EXPENSE', business=BIZ)
    cost('FODDER', 12000, a, day(3))
    assert by_line(report([a]))['fodder'] == 12000


def test_a_line_added_before_the_first_report_does_not_lose_the_defaults(dairy):
    owner = client('admin')
    r = owner.post(LINES_URL, {'business': BIZ, 'key': 'wages', 'name': 'Wages', 'side': 'COST', 'sort': 9}, format='json')
    assert r.status_code == 201
    assert by_line(report([dairy['a']]))['other'] == 0                 # no KeyError, the catch-all exists
    assert [k for k, _ in statement.Lines(BIZ).costs] == ['fodder', 'vet', 'herd_share', 'other', 'wages']


# ─── the lines are data the owner can change ───

LINES_URL = '/api/accounting/report-lines/'


def client(role):
    u = User.objects.create_user(f'u-{role}', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role=role)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(u).access_token}')
    return c


PUT_URL = '/api/accounting/report-line-assignments/'


def test_the_owner_moves_a_ledger_to_another_line(dairy):
    a, owner = dairy['a'], client('admin')
    cost('COWSALARY', 5000, a, day(4))
    statement.ensure_lines(BIZ)
    r = owner.post(LINES_URL, {'business': BIZ, 'key': 'wages', 'name': 'Wages', 'side': 'COST', 'sort': 2}, format='json')
    assert r.status_code == 201, r.content
    acc = Account.objects.get(code='COWSALARY')
    r2 = owner.post(PUT_URL, {'line': r.json()['id'], 'account': acc.id}, format='json')
    assert r2.status_code == 201, r2.content
    assert by_line(report([a]))['wages'] == 5000
    vet = ReportLine.objects.get(business=BIZ, key='vet')
    again = owner.post(PUT_URL, {'line': vet.id, 'account': acc.id}, format='json')
    assert again.status_code == 400 and 'already on Wages' in str(again.json())
    assert owner.patch(f'{PUT_URL}{r2.json()["id"]}/', {'line': vet.id}, format='json').status_code == 200
    assert by_line(report([a]))['vet'] == 5000


def test_the_owner_renames_a_line_but_cannot_remove_one_the_statement_needs(dairy):
    owner = client('admin')
    statement.ensure_lines(BIZ)
    other = ReportLine.objects.get(business=BIZ, key='other')
    assert owner.patch(f'{LINES_URL}{other.id}/', {'name': 'Sundries'}, format='json').status_code == 200
    assert statement.Lines(BIZ).costs[-1] == ('other', 'Sundries')
    assert owner.delete(f'{LINES_URL}{other.id}/').status_code == 400
    assert owner.patch(f'{LINES_URL}{other.id}/', {'side': 'INCOME'}, format='json').status_code == 400


def test_assignments_are_checked(dairy):
    owner = client('admin')
    statement.ensure_lines(BIZ)
    vet = ReportLine.objects.get(business=BIZ, key='vet')
    dung = Account.objects.get(code='DUNG')
    foreign = Account.objects.exclude(business__in=[BIZ, 'common']).filter(type='EXPENSE').first()
    for body, words in (({'line': vet.id}, 'Pick a ledger or a group'),
                        ({'line': vet.id, 'account': dung.id}, 'does not go on a cost line'),
                        ({'line': vet.id, 'account': foreign.id}, 'another business'),
                        ({'line': vet.id, 'group': AccountGroup.objects.filter(nature='ASSET').first().id}, 'does not go on')):
        r = owner.post(PUT_URL, body, format='json')
        assert r.status_code == 400 and words in str(r.json()), (body, r.content)


def test_only_the_owner_sees_or_changes_them(dairy):
    staff = client('staff')
    for url in (LINES_URL, PUT_URL):
        assert staff.get(f'{url}?business=layer').status_code == 403
        assert staff.post(url, {}, format='json').status_code == 403
        assert APIClient().get(url).status_code == 401
