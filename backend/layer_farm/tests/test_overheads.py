"""Overhead sharing (G3): shared expenses wait, and a month-end run splits them across the flocks by
bird-days, eggs or feed. All figures are worked out by hand for June 2026 (30 days)."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, AllocationRule, AllocationRun, BookLock, Party
from accounting.services import profit_and_loss
from accounting.services.ledger import cost_centre_report
from core.models import AppRole, AppSetting, UserProfile
from layer_farm.models import DailyEntry, LayerFarm, LayerFlock
from layer_farm.services import create_bird_sale, create_expense, reverse_transaction
from layer_farm.services import overheads

D = Decimal


def june(day):
    return datetime.date(2026, 6, day)


def switch_on(day=datetime.date(2026, 5, 1)):
    AppSetting.objects.update_or_create(key='layer_overhead_rules', defaults={'value': True})
    at = timezone.make_aware(datetime.datetime.combine(day, datetime.time(12)))
    AppSetting.objects.filter(key='layer_overhead_rules').update(updated_at=at)


@pytest.fixture
def flocks(db):
    """A: 1,000 birds, 100 die on 5 June → 27,400 bird-days; 6,000 eggs; 600 kg feed.
    B: 500 birds placed 11 June, all sold on 21 June → 5,000 bird-days; 2,000 eggs; 400 kg feed."""
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    a = LayerFlock.objects.create(farm=farm, name='A', bird_count=1000, placement_date=datetime.date(2026, 4, 1))
    b = LayerFlock.objects.create(farm=farm, name='B', bird_count=500, placement_date=june(11))
    DailyEntry.objects.create(flock=a, date=june(5), eggs=6000, feed_kg=600, mortality=100)
    DailyEntry.objects.create(flock=b, date=june(15), eggs=2000, feed_kg=400)
    trader = Party.objects.create(name='Hen Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    create_bird_sale(flock=b, party=trader, date=june(21), birds=500, rate_basis='PER_BIRD', rate='100')
    switch_on()
    AllocationRule.objects.create(business='layer', account_code='ELECTRICITY', base='BIRD_DAYS')
    return a, b


def bill(amount=10000, day=20, head='ELECTRICITY'):
    return create_expense(date=june(day), account_code=head, amount=amount)


def rows():
    r = cost_centre_report('layer')
    return {x['name']: x['cost'] for x in r['rows']}, r['untagged']['cost']


@pytest.mark.parametrize('method, a_share, b_share', [
    ('BIRD_DAYS', '8456.79', '1543.21'),      # 27,400 : 5,000
    ('EGGS', '7500.00', '2500.00'),           # 6,000 : 2,000
    ('FEED_KG', '6000.00', '4000.00'),        # 600 : 400
])
def test_a_month_is_shared_by_its_rule(flocks, method, a_share, b_share):
    AllocationRule.objects.update(base=method)
    bill()
    assert rows() == ({'A': 0, 'B': 0}, 10000)               # waiting, on neither flock
    made, skipped = overheads.run('2026-06')
    assert skipped == [] and len(made) == 1 and made[0].amount == 10000
    assert rows() == ({'A': D(a_share), 'B': D(b_share)}, 0)
    assert made[0].voucher.date == june(30) and made[0].voucher.source_module == 'layer.overhead'


def test_profit_does_not_move(flocks):
    bill()
    before = profit_and_loss(datetime.date(2026, 1, 1), timezone.localdate(), 'layer')
    overheads.run('2026-06')
    after = profit_and_loss(datetime.date(2026, 1, 1), timezone.localdate(), 'layer')
    assert after['net_profit'] == before['net_profit']
    r = cost_centre_report('layer')
    assert sum(x['profit'] for x in r['rows']) + r['untagged']['profit'] == after['net_profit']


@pytest.mark.parametrize('amount, weights', [('100.00', [1, 1, 1]), ('0.02', [5, 3, 1]), ('999.99', [7, 11, 13])])
def test_shares_add_up_to_the_paisa(amount, weights):
    parts = overheads.share(D(amount), {i: D(w) for i, w in enumerate(weights)})
    assert sum(parts.values()) == D(amount)


def test_running_again_shares_only_what_came_in_since(flocks):
    bill()
    overheads.run('2026-06')
    assert overheads.run('2026-06') == ([], [])
    bill(amount=3240, day=28)                                # a late bill for June
    made, _ = overheads.run('2026-06')
    assert [r.amount for r in made] == [3240]
    assert rows() == ({'A': D('8456.79') + D('2740.00'), 'B': D('1543.21') + D('500.00')}, 0)


def test_undoing_a_run_puts_the_cost_back(flocks):
    bill()
    made, _ = overheads.run('2026-06')
    reverse_transaction(made[0].voucher)
    assert rows() == ({'A': 0, 'B': 0}, 10000)
    assert len(overheads.run('2026-06')[0]) == 1


def test_an_undone_bill_is_not_shared(flocks):
    e = bill()
    reverse_transaction(e.voucher)
    assert overheads.run('2026-06') == ([], [])


def test_nothing_on_the_base_is_left_waiting_with_the_reason(flocks):
    AllocationRule.objects.update(base='EGGS')
    DailyEntry.objects.update(eggs=0)
    bill()
    made, skipped = overheads.run('2026-06')
    assert made == [] and skipped[0]['name'] == 'Electricity' and 'No eggs laid recorded in June 2026' in skipped[0]['reason']
    assert rows()[1] == 10000


def test_switch_off_keeps_the_split_on_entry(flocks):
    AppSetting.objects.filter(key='layer_overhead_rules').update(value=False)
    bill()
    assert rows()[1] == 0
    with pytest.raises(ValidationError, match='switched off'):
        overheads.run('2026-06')


def test_a_head_without_a_rule_keeps_the_split_on_entry(flocks):
    bill(head='RENT')
    assert rows()[1] == 0


def test_only_expenses_from_the_day_it_was_switched_on(flocks):
    # An untagged cost from before the switch stays where it was.
    create_expense(date=june(10), account_code='ELECTRICITY', amount=700, split_across_flocks=False)
    switch_on(june(15))
    bill(amount=8000, day=20)
    made, _ = overheads.run('2026-06')
    assert [r.amount for r in made] == [8000]
    assert rows()[1] == 700


def test_a_month_before_the_switch_is_refused(flocks):
    switch_on(datetime.date(2026, 7, 10))
    with pytest.raises(ValidationError, match='Sharing starts from 10 Jul 2026'):
        overheads.run('2026-06')


def test_a_month_that_is_not_over_is_refused(flocks):
    today = timezone.localdate()
    with pytest.raises(ValidationError, match="isn't over yet"):
        overheads.run(f'{today:%Y-%m}')


def test_closed_books_are_respected_and_nothing_is_half_done(flocks):
    AllocationRule.objects.create(business='layer', account_code='RENT', base='EGGS')
    bill()
    bill(amount=4000, head='RENT')
    BookLock.objects.update_or_create(business='layer', defaults={'closed_through': june(30)})
    with pytest.raises(ValidationError, match='closed through'):
        overheads.run('2026-06')
    assert not AllocationRun.objects.exists() and rows()[1] == 14000


def test_a_bill_undone_after_sharing_is_pointed_out(flocks):
    e = bill()
    overheads.run('2026-06')
    reverse_transaction(e.voucher)
    head = overheads.preview('2026-06')['heads'][0]
    assert head['waiting'] == -10000 and not head['can_share'] and "Undo June's share of Electricity" in head['reason']
    reverse_transaction(AllocationRun.objects.get().voucher)
    assert rows() == ({'A': 0, 'B': 0}, 0)


def test_bird_days_stop_on_the_day_a_flock_closed(flocks):
    a, _ = flocks
    LayerFlock.objects.filter(id=a.id).update(status='CLOSED', closed_on=june(10))
    base = {f.name: v for f, v in overheads.bases('BIRD_DAYS', june(1), june(30)).items()}
    assert base == {'A': 4 * 1000 + 6 * 900, 'B': 5000}


# ─── through the API ───

def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


def test_owner_previews_shares_and_undoes(owner, flocks):
    bill()
    p = owner.get('/api/layer/overhead/preview/?month=2026-06')
    assert p.status_code == 200
    head = p.json()['heads'][0]
    assert (head['name'], head['waiting'], head['can_share']) == ('Electricity', 10000, True)
    assert [(r['name'], r['base'], r['amount']) for r in head['rows']] == [('A', 27400, 8456.79), ('B', 5000, 1543.21)]
    assert not AllocationRun.objects.exists()                  # a preview posts nothing
    r = owner.post('/api/layer/overhead/run/', {'month': '2026-06'}, format='json')
    assert r.status_code == 201
    run_id = r.json()['runs'][0]['id']
    assert owner.get('/api/layer/overhead/runs/').json()[0]['undone'] is False
    assert owner.post(f'/api/layer/reverse/overhead-run/{run_id}/').status_code == 200
    assert owner.get('/api/layer/overhead/runs/').json()[0]['undone'] is True
    bad = owner.get('/api/layer/overhead/preview/?month=June')
    assert bad.status_code == 400 and 'YYYY-MM' in bad.json()['error']


def test_owner_sets_rules_for_running_costs_only(owner, flocks):
    url = '/api/layer/overhead-rules/'
    assert {'LABOUR', 'RENT'} <= {h['code'] for h in owner.get('/api/layer/overhead/heads/').json()}
    r = owner.post(url, {'account_code': 'RENT', 'method': 'FEED_KG'}, format='json')
    assert r.status_code == 201 and r.json()['account_name'] == 'Rent'
    assert owner.post(url, {'account_code': 'RENT', 'method': 'EGGS'}, format='json').status_code == 400
    for code in ('CHICKPUR', 'FEEDUSED', 'EGGSALES', 'NOPE'):
        assert owner.post(url, {'account_code': code, 'method': 'EGGS'}, format='json').status_code == 400, code
    assert owner.patch(f'{url}{r.json()["id"]}/', {'method': 'EGGS'}, format='json').status_code == 200
    assert owner.delete(f'{url}{r.json()["id"]}/').status_code == 204


def test_a_rule_with_bills_waiting_cannot_be_removed(owner, flocks):
    bill()
    url = f'/api/layer/overhead-rules/{AllocationRule.objects.get().id}/'
    r = owner.delete(url)
    assert r.status_code == 400 and 'waiting to be shared' in str(r.json())
    overheads.run('2026-06')
    assert owner.delete(url).status_code == 204


def test_it_cannot_be_switched_off_with_bills_waiting(owner, flocks):
    bill()
    url = '/api/settings/rules/?app=layer'
    r = owner.put(url, {'layer_overhead_rules': False}, format='json')
    assert r.status_code == 400 and 'Electricity ₹10,000.00' in str(r.json())
    overheads.run('2026-06')
    assert owner.put(url, {'layer_overhead_rules': False}, format='json').status_code == 200


def test_managers_may_not_touch_it(flocks):
    u = User.objects.create_user('meena', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    c = client_for(u)
    for method, url in (('get', 'overhead-rules/'), ('post', 'overhead-rules/'), ('get', 'overhead/heads/'),
                        ('get', 'overhead/preview/?month=2026-06'), ('post', 'overhead/run/'), ('get', 'overhead/runs/')):
        assert getattr(c, method)(f'/api/layer/{url}').status_code == 403, url


def test_the_flock_report_shows_the_share_and_what_is_waiting(owner, flocks):
    a, _ = flocks
    bill()
    url = f'/api/layer/flocks/{a.id}/report/'
    d = owner.get(url).json()
    assert d['unshared'] == 10000 and d['to_date']['costs']['shed_share']['total'] == 0
    overheads.run('2026-06')
    d = owner.get(url).json()
    assert d['unshared'] == 0 and d['to_date']['costs']['shed_share']['total'] == 8456.79


def test_shared_labour_stays_on_the_labour_line(owner, flocks):
    a, _ = flocks
    AllocationRule.objects.create(business='layer', account_code='LABOUR', base='EGGS')
    bill(amount=4000, head='LABOUR')
    overheads.run('2026-06')
    c = owner.get(f'/api/layer/flocks/{a.id}/report/').json()['to_date']['costs']
    assert (c['labour']['total'], c['shed_share']['total']) == (3000, 0)


# ─── the migration that moved rules and runs into the accounting core ───

@pytest.mark.django_db(transaction=True)
def test_rules_and_runs_move_to_the_core_with_their_journals():
    def migrate(targets):
        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        ex.migrate(targets)
        ex.loader.build_graph()
        return ex.loader.project_state(list(ex.loader.applied_migrations)).apps
    try:
        old = migrate([('layer_farm', '0011_overhead_sharing')])
        get = lambda name: old.get_model('accounting', name)
        acc = lambda code, name, kind='EXPENSE': get('Account').objects.create(code=code, name=name, type=kind)
        acc('LABOUR', 'Labour'), acc('EGGSALES', 'Egg Sales', 'INCOME'), acc('FEEDUSED', 'Feed used')
        acc('SUPSAL', 'Supervisor salary'), acc('RENT', 'Rent')
        centre = get('CostCentre').objects.create(name='A', kind='FLOCK', business='layer',
                                                  source_module='layer.flock', source_ref='7')
        v = get('Voucher').objects.create(date=june(30), type='JOURNAL', business='layer', source_module='layer.overhead')
        rule = old.get_model('layer_farm', 'OverheadRule').objects.create(account_code='RENT', method='EGGS')
        run = old.get_model('layer_farm', 'OverheadRun').objects.create(
            month=june(1), account_code='RENT', method='EGGS', amount=D('900'), voucher=v,
            detail=[{'flock': 7, 'name': 'A', 'base': '6000', 'amount': '900.00'}])

        new = migrate([('layer_farm', '0013_drop_overhead_tables')])
        get = lambda name: new.get_model('accounting', name)
        assert 'layer_farm_overheadrule' not in connection.introspection.table_names()
        r = get('AllocationRule').objects.get()
        assert (r.id, r.business, r.account_code, r.base, r.created_at) == (rule.id, 'layer', 'RENT', 'EGGS', rule.created_at)
        moved = get('AllocationRun').objects.get()
        assert (moved.id, moved.voucher_id, moved.amount, moved.created_at) == (run.id, v.id, 900, run.created_at)
        assert moved.detail == [{'centre': centre.id, 'ref': '7', 'name': 'A', 'base': '6000', 'amount': '900.00'}]
        # the report lines, with every ledger where the old code would have put it
        lines = {a.account.code: a.line.key for a in get('ReportLineAssignment').objects.all()}
        assert lines == {'LABOUR': 'labour', 'EGGSALES': 'eggs', 'FEEDUSED': 'feed', 'SUPSAL': 'labour'}
        assert get('ReportLine').objects.filter(business='layer').count() == 10
        # new rows count on from the copied ids
        assert get('AllocationRule').objects.create(business='layer', account_code='FUEL', base='EGGS').id > rule.id

        back = migrate([('layer_farm', '0011_overhead_sharing')])
        returned = back.get_model('layer_farm', 'OverheadRun').objects.get()
        assert returned.detail == [{'flock': 7, 'name': 'A', 'base': '6000', 'amount': '900.00'}]
        assert back.get_model('accounting', 'ReportLine').objects.count() == 0
    finally:
        call_command('migrate', verbosity=0)
