"""Month-end sharing of costs, on a business that exists only here: a dairy that shares by litres of milk
across two herds. Nothing in this file knows about any real app."""
import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command

from accounting.models import Account, AllocationRule, AllocationRun, BookLock, Business, CostCentre, Entry
from accounting.services import allocation, post_voucher, profit_and_loss, reverse_voucher

D = Decimal
BIZ = 'dairy'


def june(n):
    return datetime.date(2026, 6, n)


@pytest.fixture
def dairy(db, monkeypatch):
    call_command('seed_accounts', verbosity=0)
    Business.objects.create(code=BIZ, name='Test Dairy')
    a, b = (CostCentre.objects.create(name=n, business=BIZ, source_module='dairy.herd', source_ref=r)
            for n, r in (('Herd A', '1'), ('Herd B', '2')))
    state = {'on': datetime.date(2026, 5, 1), 'litres': {a: D(7500), b: D(2500)}}
    monkeypatch.setattr(allocation, '_BUSINESSES', dict(allocation._BUSINESSES))
    monkeypatch.setattr(allocation, '_BASES', dict(allocation._BASES))
    allocation.register(BIZ, enabled_from=lambda: state['on'], source_module='dairy.share', split_before='herd by herd')
    allocation.register_base(BIZ, 'MILK', 'Litres of milk', lambda first, last: dict(state['litres']))
    AllocationRule.objects.create(business=BIZ, account_code='ELECTRICITY', base='MILK')
    return {'a': a, 'b': b, 'state': state}


def bill(amount=10000, on=june(20), code='ELECTRICITY'):
    return post_voucher(date=on, vtype='EXPENSE', narration='test', business=BIZ,
                        lines=[{'account': code, 'debit': amount}, {'account': 'CASH', 'credit': amount}])


def on_centres():
    out = {}
    for e in Entry.objects.filter(voucher__business=BIZ, voucher__is_reversed=False, voucher__reverses__isnull=True,
                                  account__type='EXPENSE').select_related('cost_centre'):
        k = e.cost_centre.name if e.cost_centre else None
        out[k] = out.get(k, 0) + e.debit - e.credit
    return {k: v for k, v in out.items() if v}


def test_preview_posts_nothing(dairy):
    bill()
    p = allocation.preview(BIZ, '2026-06')
    head = p['heads'][0]
    assert (head['name'], head['waiting'], head['can_share'], p['total']) == ('Electricity', 10000, True, 10000)
    assert [(r['name'], r['base'], r['amount']) for r in head['rows']] == [('Herd A', 7500, 7500), ('Herd B', 2500, 2500)]
    assert not AllocationRun.objects.exists() and on_centres() == {None: 10000}


def test_run_moves_the_cost_and_not_the_profit(dairy):
    bill()
    before = profit_and_loss(datetime.date(2026, 1, 1), june(30), BIZ)['net_profit']
    made, skipped = allocation.run(BIZ, '2026-06')
    assert skipped == [] and [r.amount for r in made] == [10000]
    assert on_centres() == {'Herd A': 7500, 'Herd B': 2500}
    assert profit_and_loss(datetime.date(2026, 1, 1), june(30), BIZ)['net_profit'] == before
    v = made[0].voucher
    assert (v.date, v.business, v.source_module) == (june(30), BIZ, 'dairy.share')
    assert v.narration == 'Electricity for June 2026 shared by litres of milk'
    assert made[0].detail[0] == {'centre': dairy['a'].id, 'ref': '1', 'name': 'Herd A', 'base': '7500', 'amount': '7500'}


def test_running_again_shares_only_late_bills(dairy):
    bill()
    allocation.run(BIZ, '2026-06')
    assert allocation.run(BIZ, '2026-06') == ([], [])
    bill(amount=400, on=june(28))
    assert [r.amount for r in allocation.run(BIZ, '2026-06')[0]] == [400]
    assert on_centres() == {'Herd A': 7800, 'Herd B': 2600}


def test_undo_puts_the_cost_back(dairy):
    bill()
    made, _ = allocation.run(BIZ, '2026-06')
    allocation.undo(made[0])
    assert on_centres() == {None: 10000}
    made[0].refresh_from_db()
    with pytest.raises(ValidationError, match='already been undone'):
        allocation.undo(made[0])


def test_the_odd_paisa_goes_by_the_apps_record_number(dairy):
    dairy['state']['litres'] = {dairy['b']: D(1), dairy['a']: D(1)}
    bill(amount='0.01')
    head = allocation.preview(BIZ, '2026-06')['heads'][0]
    assert [(r['name'], r['amount']) for r in head['rows']] == [('Herd A', D('0.01'))]


@pytest.mark.parametrize('amount, weights', [('100.00', [1, 1, 1]), ('0.02', [5, 3, 1]), ('999.99', [7, 11, 13])])
def test_shares_add_up_to_the_paisa(amount, weights):
    assert sum(allocation.share(D(amount), {i: D(w) for i, w in enumerate(weights)}).values()) == D(amount)


def test_nothing_on_the_base_is_left_waiting_with_the_reason(dairy):
    dairy['state']['litres'] = {}
    bill()
    made, skipped = allocation.run(BIZ, '2026-06')
    assert made == [] and skipped[0]['reason'] == "No litres of milk recorded in June 2026, so it can't be shared by that."


def test_a_bill_undone_after_sharing_is_pointed_out(dairy):
    v = bill()
    allocation.run(BIZ, '2026-06')
    reverse_voucher(v)
    head = allocation.preview(BIZ, '2026-06')['heads'][0]
    assert head['waiting'] == -10000 and not head['can_share'] and "Undo June's share of Electricity" in head['reason']


def test_switched_off(dairy):
    dairy['state']['on'] = None
    bill()
    assert not allocation.waits_for_month_end(BIZ, 'ELECTRICITY', june(20))
    with pytest.raises(ValidationError, match='switched off'):
        allocation.run(BIZ, '2026-06')


def test_a_business_that_never_registered_is_off(db):
    assert allocation.sharing_from('nobody') is None and allocation.waiting_now('nobody') == []


def test_a_month_before_the_switch_is_refused_in_the_apps_words(dairy):
    dairy['state']['on'] = datetime.date(2026, 7, 10)
    with pytest.raises(ValidationError, match='June 2026 was already split herd by herd'):
        allocation.run(BIZ, '2026-06')


def test_a_month_that_is_not_over_is_refused(dairy):
    from django.utils import timezone
    with pytest.raises(ValidationError, match="isn't over yet"):
        allocation.run(BIZ, f'{timezone.localdate():%Y-%m}')


def test_closed_books_are_respected_and_nothing_is_half_done(dairy):
    AllocationRule.objects.create(business=BIZ, account_code='RENT', base='MILK')
    bill()
    bill(amount=4000, code='RENT')
    BookLock.objects.update_or_create(business=BIZ, defaults={'closed_through': june(30)})
    with pytest.raises(ValidationError, match='closed through'):
        allocation.run(BIZ, '2026-06')
    assert not AllocationRun.objects.exists() and on_centres() == {None: 14000}


def test_one_businesss_rules_do_not_touch_another(dairy):
    Business.objects.create(code='orchard', name='Test Orchard')
    AllocationRule.objects.create(business='orchard', account_code='ELECTRICITY', base='TREES')
    bill()
    post_voucher(date=june(20), vtype='EXPENSE', narration='test', business='orchard',
                 lines=[{'account': 'ELECTRICITY', 'debit': 77}, {'account': 'CASH', 'credit': 77}])
    made, _ = allocation.run(BIZ, '2026-06')
    assert [r.amount for r in made] == [10000]
    assert allocation.waiting('orchard', 'ELECTRICITY', june(1), june(30)) == 77


def test_waiting_before_and_now(dairy):
    bill()
    assert allocation.waiting_before(BIZ, datetime.date(2026, 7, 1)) == 10000
    assert allocation.waiting_before(BIZ, june(10)) == 0
    assert allocation.waiting_now(BIZ) == [('ELECTRICITY', 'Electricity', 10000)]
    assert Account.objects.filter(code='ELECTRICITY').exists()
