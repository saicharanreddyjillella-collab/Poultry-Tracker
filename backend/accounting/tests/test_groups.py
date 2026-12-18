"""B2 account groups: Tally's tree, every ledger filed in it without moving a figure, type and P&L group
worked out from the group, income below the gross-profit line, and what may be moved where."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting import registry
from accounting.models import Account, AccountGroup, Party
from accounting.services import balance_sheet, post_voucher, profit_and_loss, trial_balance
from core.models import AppRole, AuditLog, UserProfile

TODAY = datetime.date.today()
GROUPS, ACCOUNTS = '/api/accounting/groups/', '/api/accounting/accounts/'


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)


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


def g(code):
    return AccountGroup.objects.get(code=code)


def book(lines, business='layer', vtype='JOURNAL'):
    return post_voucher(date=TODAY, vtype=vtype, narration='t', business=business, lines=[
        {'account': c, 'debit': d, 'credit': cr} for c, d, cr in lines])


# ─── the tree and the built-in ledgers ───

def test_tally_tree_is_seeded(books):
    primary = AccountGroup.objects.filter(parent=None)
    assert primary.count() == 14 and all(p.reserved for p in primary)
    assert g('creditors').name == 'Sundry Creditors' and g('creditors').parent.code == 'current_liab'
    assert {c.name for c in g('current_assets').children.all()} == {
        'Bank Accounts', 'Cash-in-Hand', 'Deposits (Asset)', 'Loans & Advances (Asset)', 'Stock-in-Hand',
        'Sundry Debtors'}
    flock = g('flock_charges')
    assert flock.parent.code == 'direct_exp' and flock.nets_to_zero and flock.reserved
    assert not g('indirect_inc').affects_gross_profit and g('sales').affects_gross_profit
    count = AccountGroup.objects.count()
    call_command('seed_accounts', verbosity=0)                 # safe to repeat
    assert AccountGroup.objects.count() == count


def test_every_builtin_ledger_keeps_its_type_and_pnl_group(books):
    for code, _name, atype, _ctrl, _biz in registry.ACCOUNTS:
        a = Account.objects.get(code=code)
        assert a.group_id, code
        assert (a.type, a.pnl_group if atype == 'EXPENSE' else 'OPEX') == (
            atype, registry.pnl_group(code) if atype == 'EXPENSE' else 'OPEX'), code
    placed = {c: Account.objects.get(code=c).group.code for c in (
        'CASH', 'BANK', 'UPI', 'FINSTOCK', 'DEBTORS', 'FARMERPAY', 'EGGSALES', 'CHICKPUR', 'FEEDUSED',
        'LABOUR', 'MILLING', 'CAPITAL')}
    assert placed == {'CASH': 'cash', 'BANK': 'bank', 'UPI': 'bank', 'FINSTOCK': 'stock', 'DEBTORS': 'debtors',
                      'FARMERPAY': 'creditors', 'EGGSALES': 'sales', 'CHICKPUR': 'purchases',
                      'FEEDUSED': 'flock_charges', 'LABOUR': 'indirect_exp', 'MILLING': 'indirect_exp',
                      'CAPITAL': 'capital'}


def test_type_and_pnl_group_follow_the_group(books):
    def make(code, group=None, **kw):
        return Account.objects.create(code=code, name=code, group=g(group) if group else None, **kw)
    assert make('A1', 'direct_exp', type='INCOME').type == 'EXPENSE'          # the group decides, not the caller
    assert make('A2', 'direct_exp', type='EXPENSE').pnl_group == 'COGS'
    assert make('A3', 'indirect_exp', type='EXPENSE').pnl_group == 'OPEX'
    assert make('A4', 'reserves', type='ASSET').type == 'EQUITY'              # capital is equity
    assert make('A5', 'loans', type='ASSET').type == 'LIABILITY'
    assert make('A6', 'indirect_inc', type='ASSET').type == 'INCOME'
    # no group given: filed from what the ledger already says it is
    assert make('B1', type='EXPENSE', pnl_group='COGS').group.code == 'purchases'
    assert make('B2', type='EXPENSE', pnl_group='NETS').group.code == 'flock_charges'
    assert make('B3', type='EXPENSE').group.code == 'indirect_exp'
    assert make('B4', type='INCOME').group.code == 'sales'
    assert make('B5', type='EQUITY').group.code == 'capital'
    assert make('B6', type='LIABILITY').group.code == 'current_liab'
    a = Account.objects.get(code='A2')
    a.save(update_fields=['name'])                                            # a narrow save keeps them in line
    assert (a.type, a.pnl_group) == ('EXPENSE', 'COGS')


# ─── nothing moves on upgrade ───

def _migrate(targets):
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate(targets)
    return ex.loader.project_state(targets).apps


@pytest.mark.django_db(transaction=True)
def test_filing_ledgers_changes_no_figure():
    old = _migrate([('accounting', '0009_business_codes')])
    A, V, E = (old.get_model('accounting', m) for m in ('Account', 'Voucher', 'Entry'))
    spec = [  # code, type, pnl_group
        ('CASH', 'ASSET', 'OPEX'), ('DEBTORS', 'ASSET', 'OPEX'), ('EGGSALES', 'INCOME', 'OPEX'),
        ('LABOUR', 'EXPENSE', 'OPEX'), ('MILLING', 'EXPENSE', 'OPEX'), ('MEDPUR', 'EXPENSE', 'COGS'),
        ('FEEDUSED', 'EXPENSE', 'FLOCK'), ('STOCKUSED', 'EXPENSE', 'FLOCK'), ('CAPITAL', 'EQUITY', 'OPEX'),
        ('TRANSPORT', 'EXPENSE', 'COGS'),      # the owner had made this one a cost of goods: keep it so
        ('GRANTS', 'INCOME', 'OPEX'), ('PETTY', 'ASSET', 'OPEX'), ('LOANX', 'LIABILITY', 'OPEX')]
    acc = {c: A.objects.create(code=c, name=c, type=t, pnl_group=p, business='layer') for c, t, p in spec}
    before = {c: (t, 'NETS' if p == 'FLOCK' else p) for c, t, p in spec}      # the old value is renamed on the way

    def v(lines):
        voucher = V.objects.create(date=TODAY, type='JOURNAL', narration='t', business='layer')
        for code, d, c in lines:
            E.objects.create(voucher=voucher, account=acc[code], debit=d, credit=c)
    v([('CASH', 1000, 0), ('EGGSALES', 0, 1000)])
    v([('LABOUR', 200, 0), ('CASH', 0, 200)])
    v([('MILLING', 50, 0), ('CASH', 0, 50)])
    v([('MEDPUR', 300, 0), ('CASH', 0, 300)])
    v([('TRANSPORT', 40, 0), ('CASH', 0, 40)])
    v([('FEEDUSED', 120, 0), ('STOCKUSED', 0, 120)])
    v([('CASH', 70, 0), ('GRANTS', 0, 70)])
    v([('PETTY', 25, 0), ('CASH', 0, 25)])

    call_command('migrate', verbosity=0)

    got = {a.code: (a.type, a.pnl_group) for a in Account.objects.all()}
    assert got == before
    placed = {a.code: a.group.code for a in Account.objects.select_related('group')}
    assert placed == {'CASH': 'cash', 'DEBTORS': 'debtors', 'EGGSALES': 'sales', 'LABOUR': 'indirect_exp',
                      'MILLING': 'indirect_exp', 'MEDPUR': 'purchases', 'FEEDUSED': 'flock_charges',
                      'STOCKUSED': 'flock_charges', 'CAPITAL': 'capital', 'TRANSPORT': 'purchases',
                      'GRANTS': 'sales', 'PETTY': 'current_assets', 'LOANX': 'current_liab'}
    p = profit_and_loss(TODAY, TODAY, business='layer')
    assert (p['revenue'], p['purchases'], p['gross_profit'], p['operating_expenses'], p['net_profit']) == (
        Decimal('1070'), Decimal('340'), Decimal('730'), Decimal('250'), Decimal('480'))
    tb = trial_balance(business='layer')
    assert tb['balanced'] and tb['total_debit'] == Decimal('1190')
    assert balance_sheet(business='layer')['balanced']


# ─── income below the gross-profit line ───

def test_indirect_income_adds_below_gross_profit(books):
    Account.objects.create(code='INTEREST', name='Interest received', group=g('indirect_inc'), business='common')
    book([('CASH', 1000, 0), ('EGGSALES', 0, 1000)])
    book([('CASH', 80, 0), ('INTEREST', 0, 80)])
    book([('LABOUR', 100, 0), ('CASH', 0, 100)])
    p = profit_and_loss(TODAY, TODAY, business='layer')
    assert (p['revenue'], p['gross_profit'], p['other_income'], p['net_profit']) == (
        Decimal('1000'), Decimal('1000'), Decimal('80'), Decimal('980'))
    assert p['income'] == Decimal('1080') and p['profit'] == Decimal('980')
    assert balance_sheet(business='layer')['balanced']
    assert {r['code']: r['group'] for r in trial_balance(business='layer')['rows']}['INTEREST'] == 'Indirect Incomes'


# ─── the API ───

def test_owner_builds_groups_and_ledgers(owner):
    r = owner.post(GROUPS, {'name': 'Farm Loans', 'parent': g('loans').id}, format='json')
    assert r.status_code == 201, r.data
    farm_loans = r.data
    assert (farm_loans['nature'], farm_loans['reserved'], farm_loans['path']) == (
        'LIABILITY', False, 'Loans (Liability) › Farm Loans')
    r = owner.post(ACCOUNTS, {'code': 'KCC', 'name': 'Crop loan', 'group': farm_loans['id'], 'business': 'layer'},
                   format='json')
    assert r.status_code == 201 and r.data['type'] == 'LIABILITY' and r.data['group_name'] == 'Farm Loans'
    assert owner.post(ACCOUNTS, {'code': 'NOGRP', 'name': 'x'}, format='json').status_code == 400
    assert owner.post(GROUPS, {'name': 'farm loans', 'parent': g('loans').id}, format='json').status_code == 400
    assert owner.post(GROUPS, {'name': 'Orphan'}, format='json').status_code == 400
    assert owner.post(GROUPS, {'name': 'X', 'parent': g('flock_charges').id}, format='json').status_code == 400
    assert owner.post(ACCOUNTS, {'code': 'F2', 'name': 'x', 'group': g('flock_charges').id}, format='json').status_code == 400
    assert owner.post(GROUPS, {'name': 'Layer only', 'parent': g('sales').id, 'business': 'layr'},
                      format='json').status_code == 400
    assert AuditLog.objects.filter(model='AccountGroup', action='create').exists()


def test_a_move_that_changes_type_asks_first(owner):
    grp = Account.objects.get(code='LABOUR')
    to = g('direct_exp')
    r = owner.patch(f'{ACCOUNTS}{grp.id}/', {'group': to.id}, format='json')    # into cost of goods sold: asks
    assert r.status_code == 400 and 'cost of goods sold' in str(r.data['confirm'])
    assert Account.objects.get(code='LABOUR').pnl_group == 'OPEX'
    assert owner.patch(f'{ACCOUNTS}{grp.id}/', {'group': to.id, 'confirm': True}, format='json').status_code == 200
    assert Account.objects.get(code='LABOUR').pnl_group == 'COGS'
    assert owner.patch(f'{ACCOUNTS}{grp.id}/', {'group': g('indirect_exp').id}, format='json').status_code == 400
    r = owner.post(ACCOUNTS, {'code': 'ADV', 'name': 'Advance', 'group': g('indirect_exp').id}, format='json')
    adv = r.data['id']
    r = owner.patch(f'{ACCOUNTS}{adv}/', {'group': g('loans_advances').id}, format='json')
    assert r.status_code == 400 and 'confirm' in r.data and Account.objects.get(id=adv).type == 'EXPENSE'
    r = owner.patch(f'{ACCOUNTS}{adv}/', {'group': g('loans_advances').id, 'confirm': True}, format='json')
    assert r.status_code == 200 and r.data['type'] == 'ASSET'


def test_ledgers_the_app_relies_on_stay_put(owner):
    cash, eggs, feed = (Account.objects.get(code=c) for c in ('CASH', 'EGGSALES', 'FEEDUSED'))
    for acc, group in ((cash, 'indirect_exp'), (eggs, 'indirect_exp'), (feed, 'indirect_exp'),
                       (Account.objects.get(code='LABOUR'), 'flock_charges')):
        r = owner.patch(f'{ACCOUNTS}{acc.id}/', {'group': g(group).id, 'confirm': True}, format='json')
        assert r.status_code == 400, (acc.code, r.data)
    assert owner.patch(f'{ACCOUNTS}{cash.id}/', {'group': g('bank').id}, format='json').status_code == 200   # same type
    assert owner.delete(f'{ACCOUNTS}{cash.id}/').status_code == 400
    # a ledger with entries can't change its code or business; one with none can go
    book([('CASH', 5, 0), ('EGGSALES', 0, 5)])
    assert owner.patch(f'{ACCOUNTS}{cash.id}/', {'code': 'CASH2'}, format='json').status_code == 400
    made = owner.post(ACCOUNTS, {'code': 'TMP', 'name': 'Temp', 'group': g('indirect_exp').id}, format='json').data['id']
    assert owner.delete(f'{ACCOUNTS}{made}/').status_code == 204
    # shared ledger can't go under one business's group
    mine = owner.post(GROUPS, {'name': 'Layer costs', 'parent': g('indirect_exp').id, 'business': 'layer'},
                      format='json').data
    labour = Account.objects.get(code='LABOUR')
    assert owner.patch(f'{ACCOUNTS}{labour.id}/', {'group': mine['id']}, format='json').status_code == 400


def test_groups_move_rename_and_delete_by_the_rules(owner):
    a = owner.post(GROUPS, {'name': 'Admin costs', 'parent': g('indirect_exp').id}, format='json').data
    b = owner.post(GROUPS, {'name': 'Office', 'parent': a['id']}, format='json').data
    owner.post(ACCOUNTS, {'code': 'PAPER', 'name': 'Paper', 'group': b['id']}, format='json')
    assert owner.patch(f'{GROUPS}{b["id"]}/', {'name': 'Office costs'}, format='json').status_code == 200
    assert owner.patch(f'{GROUPS}{a["id"]}/', {'parent': b['id']}, format='json').status_code == 400   # inside itself
    for reserved in (g('sales'), g('flock_charges')):
        assert owner.patch(f'{GROUPS}{reserved.id}/', {'name': 'x'}, format='json').status_code == 400
        assert owner.delete(f'{GROUPS}{reserved.id}/').status_code == 400
    assert owner.delete(f'{GROUPS}{a["id"]}/').status_code == 400                       # not empty
    # moving a whole branch to another nature changes its ledgers: ask, then follow
    r = owner.patch(f'{GROUPS}{a["id"]}/', {'parent': g('indirect_inc').id}, format='json')
    assert r.status_code == 400 and 'confirm' in r.data
    r = owner.patch(f'{GROUPS}{a["id"]}/', {'parent': g('direct_exp').id}, format='json')       # same nature, but
    assert r.status_code == 400 and 'cost of goods sold' in str(r.data['confirm'])                   # into cost of goods
    r = owner.patch(f'{GROUPS}{a["id"]}/', {'parent': g('direct_exp').id, 'confirm': True}, format='json')
    assert r.status_code == 200 and Account.objects.get(code='PAPER').pnl_group == 'COGS'
    r = owner.patch(f'{GROUPS}{a["id"]}/', {'parent': g('indirect_inc').id, 'confirm': True}, format='json')
    assert r.status_code == 200
    assert Account.objects.get(code='PAPER').type == 'INCOME' and AccountGroup.objects.get(id=b['id']).nature == 'INCOME'
    # empty groups can go
    assert owner.delete(f'{GROUPS}{b["id"]}/').status_code == 400                       # PAPER is still in it
    Account.objects.filter(code='PAPER').update(group=g('indirect_inc'))
    assert owner.delete(f'{GROUPS}{b["id"]}/').status_code == 204


def test_manager_reads_but_changes_nothing(manager):
    r = manager.get(f'{GROUPS}?business=layer')
    assert r.status_code == 200 and len(r.data) == 28
    assert manager.get(f'{GROUPS}?business=feeds').status_code == 403
    assert manager.post(GROUPS, {'name': 'X', 'parent': g('loans').id, 'business': 'layer'}, format='json').status_code == 403
    acc = Account.objects.get(code='LABOUR')
    assert manager.patch(f'{ACCOUNTS}{acc.id}/?business=layer', {'group': g('direct_exp').id}, format='json').status_code == 403
    assert manager.get(f'{ACCOUNTS}?business=layer').data[0]['group_name']
    codes = {a['code'] for a in manager.get(f'{ACCOUNTS}?business=layer&include_shared=1').data}
    assert {'CASH', 'EGGSALES'} <= codes and 'SALES' not in codes
    assert manager.get(f'{GROUPS}?business=layr').status_code in (400, 403)


def test_without_a_business_a_manager_sees_only_their_own_groups(owner, manager):
    mine = owner.post(GROUPS, {'name': 'Layer costs', 'parent': g('indirect_exp').id, 'business': 'layer'},
                      format='json').data
    theirs = owner.post(GROUPS, {'name': 'Chicken costs', 'parent': g('indirect_exp').id,
                                 'business': 'chicken_center'}, format='json').data
    names = {x['name'] for x in manager.get(GROUPS).data}
    assert 'Layer costs' in names and 'Indirect Expenses' in names and 'Chicken costs' not in names
    assert manager.get(f'{GROUPS}{mine["id"]}/').status_code == 200
    assert manager.get(f'{GROUPS}{theirs["id"]}/').status_code == 404
    assert {'Layer costs', 'Chicken costs'} <= {x['name'] for x in owner.get(GROUPS).data}


def test_a_group_stays_in_its_business(owner):
    layer = owner.post(GROUPS, {'name': 'Layer costs', 'parent': g('indirect_exp').id, 'business': 'layer'}, format='json').data
    chicken = owner.post(GROUPS, {'name': 'Chicken costs', 'parent': g('indirect_exp').id, 'business': 'chicken_center'},
                         format='json').data
    mine = owner.post(GROUPS, {'name': 'Wages', 'parent': layer['id']}, format='json')
    assert mine.status_code == 201 and mine.data['business'] == 'layer'          # takes its parent's business
    assert owner.patch(f'{GROUPS}{mine.data["id"]}/', {'parent': chicken['id']}, format='json').status_code == 400
    assert owner.patch(f'{GROUPS}{mine.data["id"]}/', {'parent': g('indirect_exp').id}, format='json').status_code == 200
