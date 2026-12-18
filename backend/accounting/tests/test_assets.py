"""Fixed assets and monthly depreciation, on a business that exists only here: a dairy with a milking machine
and a cold room. Nothing in this file knows about any real app."""
import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db.models import Sum

from accounting.models import (Account, AccountGroup, AllocationRule, AllocationRun, BookLock, Business, CostCentre,
                               DepreciationRun, Entry, FixedAsset, Party)
from accounting.services import allocation, assets, post_voucher, trial_balance
from accounting.services.assets import ACCUMULATED, DEPRECIATION, GAIN, LOSS

D = Decimal
BIZ = 'dairy'


def d(y, m, day=1):
    return datetime.date(y, m, day)


@pytest.fixture
def dairy(db):
    call_command('seed_accounts', verbosity=0)
    Business.objects.create(code=BIZ, name='Test Dairy')
    Account.objects.create(code='MILKER', name='Milking machines', group=AccountGroup.objects.get(code='fixed_assets'),
                           business=BIZ)
    herd = CostCentre.objects.create(name='Herd A', business=BIZ, source_module='dairy.herd', source_ref='1')
    return {'herd': herd}


def buy(cost=120000, on=d(2025, 4, 1), method='SL', rate=10, **kw):
    return assets.create_asset(business=BIZ, name=kw.pop('name', 'Milking machine'), asset_account='MILKER', cost=cost,
                               in_use_from=on, method=method, rate=rate, paid_from=kw.pop('paid_from', {'account': 'CASH'}),
                               **kw)


def run_months(first, last):
    """Post every month from `first` to `last` (both first-of-month dates)."""
    day = first
    while day <= last:
        assets.run(BIZ, day)
        day = (day.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)


def balance(code, **filters):
    a = Entry.objects.filter(account__code=code, voucher__business=BIZ, voucher__is_reversed=False,
                             voucher__reverses__isnull=True, **filters).aggregate(d=Sum('debit'), c=Sum('credit'))
    return (a['d'] or 0) - (a['c'] or 0)


def test_purchase_for_cash_posts_cost_to_the_asset_ledger(dairy):
    a = buy()
    assert balance('MILKER') == 120000 and balance('CASH') == -120000
    assert a.purchase_voucher.business == BIZ


def test_straight_line_month_figures_add_up_to_the_year_exactly(dairy):
    a = buy()                                          # 120,000 at 10% = 12,000 a year
    assets.run(BIZ, '2025-04')
    assert DepreciationRun.objects.get().lines.get().amount == D('986.30')      # 12000 x 30/365
    run_months(d(2025, 5), d(2026, 3))
    assert assets.depreciation_to(a) == D('12000.00')
    assert assets.book_value(a) == D('108000.00')


def test_reducing_balance_takes_the_year_start_book_value(dairy):
    a = buy(cost=100000, on=d(2024, 4, 1), method='WDV', rate=20)
    run_months(d(2024, 4), d(2025, 3))
    assert assets.depreciation_to(a) == D('20000.00')          # 20% of 100,000
    assets.run(BIZ, '2025-04')
    assert DepreciationRun.objects.first().lines.get().amount == D('1315.07')   # 20% of 80,000 x 30/365


def test_the_first_month_counts_only_the_days_in_use(dairy):
    buy(on=d(2025, 4, 16))
    assets.run(BIZ, '2025-04')
    assert DepreciationRun.objects.get().lines.get().amount == D('493.15')      # 12000 x 15/365


def test_charging_stops_at_the_value_left(dairy):
    a = buy(cost=1000, method='WDV', rate=100, residual=300)
    run_months(d(2025, 4), d(2026, 3))
    assert assets.book_value(a) == D('300.00')
    assert a.lines.filter(voucher__is_reversed=False).order_by('-month').first().amount == 0


def test_a_run_charges_the_asset_centre_or_the_business(dairy):
    buy(cost=36500, rate=10, cost_centre=dairy['herd'])
    buy(cost=36500, rate=10, name='Cold room')
    assets.run(BIZ, '2025-04')
    assert balance(DEPRECIATION, cost_centre=dairy['herd']) == D('300.00') == balance(DEPRECIATION, cost_centre=None)
    assert balance(ACCUMULATED) == D('-600.00')


def test_books_still_balance_and_book_value_shows_on_the_balance_sheet(dairy):
    buy()
    run_months(d(2025, 4), d(2025, 6))
    tb = trial_balance(upto='2025-12-31', business=BIZ)
    assert tb['total_debit'] == tb['total_credit']
    assets_total = balance('MILKER') + balance(ACCUMULATED)
    assert assets_total == assets.book_value(FixedAsset.objects.get())


def test_months_go_in_order_and_only_when_over(dairy):
    buy()
    with pytest.raises(ValidationError, match='Post March 2025 first|Post'):
        assets.run(BIZ, '2025-06')
    assets.run(BIZ, '2025-04')
    with pytest.raises(ValidationError, match='No asset needs'):
        assets.run(BIZ, '2025-04')
    with pytest.raises(ValidationError, match="isn't over yet"):
        assets.run(BIZ, datetime.date.today())


def test_only_the_latest_month_can_be_undone(dairy):
    buy()
    run_months(d(2025, 4), d(2025, 5))
    first, second = DepreciationRun.objects.order_by('month')
    with pytest.raises(ValidationError, match='later months'):
        assets.undo(first)
    assets.undo(second)
    assert assets.depreciation_to(FixedAsset.objects.get()) == D('986.30')
    assets.run(BIZ, '2025-05')                      # and the month can be posted again
    with pytest.raises(ValidationError, match='already been undone'):
        assets.undo(second)


def test_closed_books_refuse_the_month(dairy):
    buy()
    BookLock.objects.create(business=BIZ, closed_through=d(2025, 4, 30))
    with pytest.raises(ValidationError, match='closed'):
        assets.run(BIZ, '2025-04')


def test_an_asset_owned_before_the_books_starts_with_its_depreciation(dairy):
    a = buy(cost=100000, on=d(2022, 4, 1), charge_from=d(2025, 4, 1), method='WDV', rate=10, opening_depreciation=27100,
            paid_from={'opening': True})
    assert balance('OBE') == D('-72900.00') and balance(ACCUMULATED) == D('-27100.00')
    assets.run(BIZ, '2025-04')
    assert DepreciationRun.objects.get().lines.get().amount == D('599.18')      # 10% of 72,900 x 30/365
    assert assets.book_value(a) == D('72300.82')


def test_bought_on_credit_it_is_owed_to_the_supplier(dairy):
    party = Party.objects.create(name='Dairy Equip', business=BIZ, control_account=Account.objects.get(code='CREDITORS'))
    buy(paid_from={'party': party})
    assert balance('CREDITORS') == -120000


def test_an_asset_must_sit_in_the_fixed_assets_group(dairy):
    with pytest.raises(ValidationError, match='Fixed Assets'):
        assets.create_asset(business=BIZ, name='x', asset_account='CASH', cost=10, in_use_from=d(2025, 4, 1),
                            method='SL', rate=10, paid_from={'existing': True})


def test_depreciation_already_taken_needs_an_old_asset(dairy):
    with pytest.raises(ValidationError, match='before the books'):
        buy(opening_depreciation=100)


# ───────────────────── selling ─────────────────────

def test_sale_above_book_value_is_a_gain(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))                  # 986.30 + 1019.18 written off
    v, p = assets.sell_asset(a, on=d(2025, 6, 15), price=118000, received_in='CASH')
    assert p['part_month'] == D('493.15')
    assert balance('MILKER') == 0 and balance(ACCUMULATED) == 0
    assert p['result'] == D('118000') - D('117501.37') and balance(GAIN) == -p['result']
    assert a.sold_on == d(2025, 6, 15) and assets.register(BIZ, d(2025, 7, 1))['rows'][0]['sold']
    tb = trial_balance(upto='2025-12-31', business=BIZ)
    assert tb['total_debit'] == tb['total_credit']


def test_sale_below_book_value_is_a_loss_and_scrap_writes_it_all_off(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))
    v, p = assets.sell_asset(a, on=d(2025, 6, 30), price=0)
    assert p['result'] < 0 and balance(LOSS) == -p['result']
    assert balance('MILKER') == 0 and balance(ACCUMULATED) == 0 and balance('CASH') == -120000


def test_a_sale_needs_the_earlier_months_posted_and_blocks_the_month_run(dairy):
    a = buy()
    with pytest.raises(ValidationError, match='Post'):
        assets.sell_asset(a, on=d(2025, 6, 15), price=1, received_in='CASH')
    run_months(d(2025, 4), d(2025, 5))
    assets.sell_asset(a, on=d(2025, 6, 15), price=100000, received_in='CASH')
    with pytest.raises(ValidationError, match='No asset needs'):
        assets.run(BIZ, '2025-06')                      # the sale carried June's part-month
    with pytest.raises(ValidationError, match='already sold'):
        assets.sell_asset(a, on=d(2025, 6, 20), price=1, received_in='CASH')


def test_a_sale_to_a_customer_is_owed_to_us(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))
    buyer = Party.objects.create(name='Neighbour', business=BIZ, control_account=Account.objects.get(code='DEBTORS'))
    assets.sell_asset(a, on=d(2025, 6, 15), price=50000, party=buyer)
    assert balance('DEBTORS') == 50000


def test_undoing_a_sale_brings_the_asset_back(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))
    assets.sell_asset(a, on=d(2025, 6, 15), price=100000, received_in='CASH')
    assets.undo_sale(a)
    a.refresh_from_db()
    assert a.sold_on is None and balance('MILKER') == 120000 and balance(GAIN) == 0 == balance(LOSS)
    assert assets.depreciation_to(a) == D('2005.48')
    assets.run(BIZ, '2025-06')


def test_a_sale_cannot_be_undone_once_later_months_were_posted(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))
    buy(name='Second', on=d(2025, 6, 1))
    assets.sell_asset(a, on=d(2025, 6, 15), price=100000, received_in='CASH')
    assets.run(BIZ, '2025-06')
    with pytest.raises(ValidationError, match='since the sale'):
        assets.undo_sale(a)


def test_the_register_gives_cost_written_off_and_this_years_charge(dairy):
    buy()
    run_months(d(2025, 4), d(2025, 5))
    r = assets.register(BIZ, d(2025, 6, 30))
    row = r['rows'][0]
    assert (row['cost'], row['written_off'], row['book_value'], row['this_year']) == (
        D('120000'), D('2005.48'), D('117994.52'), D('2005.48'))
    assert r['totals']['book_value'] == D('117994.52')


def test_removing_an_asset_takes_its_purchase_back_only_before_any_charge(dairy):
    a = buy()
    assets.run(BIZ, '2025-04')
    with pytest.raises(ValidationError, match='Undo those months'):
        assets.remove_asset(a)
    assets.undo(DepreciationRun.objects.get())
    assets.remove_asset(a)
    assert not FixedAsset.objects.exists() and balance('MILKER') == 0


# ───────────────────── reaching cost centres through the sharing rules ─────────────────────

@pytest.fixture
def sharing(dairy, monkeypatch):
    a, b = (CostCentre.objects.create(name=n, business=BIZ, source_module='dairy.herd', source_ref=r)
            for n, r in (('Herd X', '2'), ('Herd Y', '3')))
    monkeypatch.setattr(allocation, '_BUSINESSES', dict(allocation._BUSINESSES))
    monkeypatch.setattr(allocation, '_BASES', dict(allocation._BASES))
    allocation.register(BIZ, enabled_from=lambda: d(2025, 1, 1), source_module='dairy.share')
    allocation.register_base(BIZ, 'MILK', 'Litres', lambda first, last: {a: D(3), b: D(1)})
    AllocationRule.objects.create(business=BIZ, account_code=DEPRECIATION, base='MILK')
    return a, b


def test_untagged_depreciation_is_shared_by_the_ordinary_rules(sharing):
    buy(cost=36500, rate=10)                            # 300.00 for April
    with pytest.raises(ValidationError, match='before sharing'):
        allocation.run(BIZ, '2025-04')                  # depreciation first
    assets.run(BIZ, '2025-04')
    allocation.run(BIZ, '2025-04')
    a, b = sharing
    assert balance(DEPRECIATION, cost_centre=a) == D('225.00') and balance(DEPRECIATION, cost_centre=b) == D('75.00')
    assert balance(DEPRECIATION, cost_centre=None) == 0


def test_depreciation_cannot_be_undone_or_redone_under_a_share(sharing):
    buy(cost=36500, rate=10)
    run_months(d(2025, 4), d(2025, 4))
    allocation.run(BIZ, '2025-04')
    with pytest.raises(ValidationError, match='share'):
        assets.undo(DepreciationRun.objects.get())
    buy(name='Late', cost=1000)
    with pytest.raises(ValidationError, match='already shared'):
        assets.run(BIZ, '2025-04')


# ───────────────────── changes of rate, and two requests at once ─────────────────────

def test_a_rate_change_applies_from_the_next_unposted_month_only(dairy):
    a = buy()                                           # 10% straight line: 986.30, then 1,019.18
    run_months(d(2025, 4), d(2025, 5))
    posted = list(a.lines.order_by('month').values_list('month', 'amount'))
    assets.update_asset(a, rate=20)
    assets.run(BIZ, '2025-06')
    assert list(a.lines.order_by('month').values_list('month', 'amount'))[:2] == posted     # April and May untouched
    assert a.lines.get(month=d(2025, 6)).amount == D('1972.60')       # 20% of 120,000 for June's 30 days
    assets.update_asset(a, method='WDV', residual=100000)
    assets.run(BIZ, '2025-07')                                         # WDV: 20% of 120,000 for 31 days, then stops at 100,000
    assert a.lines.get(month=d(2025, 7)).amount == D('2038.36')
    assert a.lines.filter(month__lt=d(2025, 6)).count() == 2


def test_a_change_does_not_move_a_sale_either(dairy):
    a = buy()
    run_months(d(2025, 4), d(2025, 5))
    assets.update_asset(a, rate=20)
    assert assets.sale_preview(a, d(2025, 6, 15), 0)['part_month'] == D('986.30')      # 15 days at 20%


@pytest.mark.django_db(transaction=True)
def test_two_requests_for_the_same_month_post_it_once():
    import threading
    from django.db import connection
    call_command('seed_accounts', verbosity=0)
    Business.objects.create(code=BIZ, name='Test Dairy')
    Account.objects.create(code='MILKER', name='Milking machines', group=AccountGroup.objects.get(code='fixed_assets'),
                           business=BIZ)
    buy()
    gate, results = threading.Barrier(2), []

    def attempt():
        try:
            gate.wait(timeout=10)
            results.append(assets.run(BIZ, '2025-04'))
        except ValidationError as e:
            results.append(e)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    [t.start() for t in threads]
    [t.join(timeout=30) for t in threads]
    assert sorted(type(r).__name__ for r in results) == ['DepreciationRun', 'ValidationError']
    assert DepreciationRun.objects.count() == 1 and balance(ACCUMULATED) == D('-986.30')
