"""Egg grading (Layer setting, off by default): good eggs are split by grade on the daily entry,
stock is kept per grade, and a sale is checked against the stock of its grade."""
import datetime

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from core.models import AppRole, AppSetting, UserProfile
from layer_farm.models import DailyEntry, DailyEntryGrade, EggGrade, LayerFarm, LayerFlock

TODAY = datetime.date.today()


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


@pytest.fixture
def flock(db):
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000,
                                     placement_date=TODAY - datetime.timedelta(days=150))


@pytest.fixture
def grading(db):
    AppSetting.objects.update_or_create(key='layer_egg_grading', defaults={'value': True})
    return {g.name: g for g in EggGrade.objects.all()}


def post_entry(api, flock, **kw):
    data = {'flock': flock.id, 'date': str(TODAY), 'broken': 10, 'feed_kg': '115', 'mortality': 0, 'culls': 0}
    data.update(kw)
    return api.post('/api/layer/daily-entries/', data, format='json')


def test_default_grades_are_there(db):
    assert list(EggGrade.objects.order_by('sort_order').values_list('name', flat=True)) == \
        ['Large', 'Medium', 'Small', 'Double yolk', 'Dirty']


def test_grading_off_entries_work_as_before(owner, flock):
    r = post_entry(owner, flock, eggs=860)
    assert r.status_code == 201, r.data
    assert r.data['grades'] == {}
    assert flock.egg_stock_by_grade() == {None: 850}


def test_grading_on_asks_for_the_split(owner, flock, grading):
    r = post_entry(owner, flock, eggs=860)
    assert r.status_code == 400 and 'grades' in r.data


def test_graded_entry_fills_eggs_and_keeps_lines(owner, flock, grading):
    L, M = grading['Large'], grading['Medium']
    r = post_entry(owner, flock, grades={str(L.id): 500, str(M.id): 350})
    assert r.status_code == 201, r.data
    assert r.data['eggs'] == 860                          # 850 graded + 10 broken
    assert r.data['grades'] == {str(L.id): 500, str(M.id): 350}
    assert flock.egg_stock_by_grade() == {L.id: 500, M.id: 350}


def test_eggs_must_match_the_grades(owner, flock, grading):
    L = grading['Large']
    r = post_entry(owner, flock, eggs=900, grades={str(L.id): 500})
    assert r.status_code == 400 and 'eggs' in r.data


def test_retired_or_unknown_grade_is_refused(owner, flock, grading):
    d = grading['Dirty']
    d.active = False
    d.save()
    assert post_entry(owner, flock, grades={str(d.id): 10}).status_code == 400
    assert post_entry(owner, flock, grades={'99999': 10}).status_code == 400


def test_editing_replaces_the_grade_lines(owner, flock, grading):
    L, S = grading['Large'], grading['Small']
    eid = post_entry(owner, flock, grades={str(L.id): 500}).data['id']
    r = owner.patch(f'/api/layer/daily-entries/{eid}/', {'grades': {str(S.id): 300}}, format='json')
    assert r.status_code == 200, r.data
    assert r.data['eggs'] == 310 and r.data['grades'] == {str(S.id): 300}
    assert DailyEntryGrade.objects.filter(entry_id=eid).count() == 1


def test_editing_other_fields_keeps_the_grades(owner, flock, grading):
    L = grading['Large']
    eid = post_entry(owner, flock, grades={str(L.id): 500}).data['id']
    r = owner.patch(f'/api/layer/daily-entries/{eid}/', {'feed_kg': '120'}, format='json')
    assert r.status_code == 200 and r.data['grades'] == {str(L.id): 500}


def test_sale_is_checked_against_its_grade(owner, flock, grading):
    call_command('seed_accounts', verbosity=0)
    trader = Party.objects.create(name='Egg Trader', control_account=Account.objects.get(code='DEBTORS'),
                                  business='layer')
    L, M = grading['Large'], grading['Medium']
    post_entry(owner, flock, grades={str(L.id): 600, str(M.id): 90})
    sell = lambda grade, trays: owner.post('/api/layer/egg-sales/', {
        'party': trader.id, 'flock': flock.id, 'grade': grade, 'date': str(TODAY),
        'trays': trays, 'rate_per_tray': '150'}, format='json')
    r = sell(M.id, 4)                                    # 120 Medium, only 90 on hand
    assert r.status_code == 400 and 'Medium' in str(r.data)
    r = sell(L.id, 20)                                   # exactly the Large on hand
    assert r.status_code == 201, r.data
    assert r.data['grade_name'] == 'Large'
    assert flock.egg_stock_by_grade() == {L.id: 0, M.id: 90}
    assert sell(L.id, 1).status_code == 400
    dash = owner.get('/api/layer/dashboard/').data
    assert dash['egg_grading'] is True
    assert dash['egg_stock_by_grade'] == [{'grade': M.id, 'name': 'Medium', 'eggs': 90}]


def test_grades_are_set_up_by_the_owner_only(owner, manager, flock):
    assert manager.get('/api/layer/egg-grades/').status_code == 200
    assert manager.post('/api/layer/egg-grades/', {'name': 'Jumbo'}, format='json').status_code == 403
    r = owner.post('/api/layer/egg-grades/', {'name': 'Jumbo', 'sort_order': 0}, format='json')
    assert r.status_code == 201
    assert owner.delete(f"/api/layer/egg-grades/{r.data['id']}/").status_code == 204


def test_used_grade_cannot_be_deleted(owner, flock, grading):
    L = grading['Large']
    post_entry(owner, flock, grades={str(L.id): 100})
    r = owner.delete(f'/api/layer/egg-grades/{L.id}/')
    assert r.status_code == 400
    assert owner.patch(f'/api/layer/egg-grades/{L.id}/', {'active': False}, format='json').status_code == 200


def test_grading_starts_the_day_it_is_switched_on(owner, flock):
    """Off is normal (just the egg count). Switched on: entries from that day are graded; a late
    entry for a day before it is still a plain egg count."""
    from django.utils import timezone
    r = owner.put('/api/settings/rules/?app=layer', {'layer_egg_grading': True}, format='json')
    assert r.status_code == 200
    AppSetting.objects.filter(key='layer_egg_grading').update(updated_at=timezone.now() - datetime.timedelta(days=2))
    since = str(TODAY - datetime.timedelta(days=2))
    row = next(x for x in owner.get('/api/settings/rules/', {'app': 'layer'}).data if x['key'] == 'layer_egg_grading')
    assert row['since'] == since
    before = post_entry(owner, flock, date=str(TODAY - datetime.timedelta(days=3)), eggs=860)
    assert before.status_code == 201 and before.data['grades'] == {}
    on_day = post_entry(owner, flock, date=since, eggs=860)
    assert on_day.status_code == 400 and 'grades' in on_day.data
    # saving the page again (same value) doesn't move the start day
    owner.put('/api/settings/rules/?app=layer', {'layer_egg_grading': True, 'layer_edit_window_days': 3}, format='json')
    row = next(x for x in owner.get('/api/settings/rules/', {'app': 'layer'}).data if x['key'] == 'layer_egg_grading')
    assert row['since'] == since


def test_deaths_alert_margin_is_the_admins(owner, manager):
    assert owner.put('/api/settings/rules/?app=layer', {'layer_alert_mortality_pct': '0.5'}, format='json').status_code == 200
    assert manager.put('/api/settings/rules/?app=layer', {'layer_alert_mortality_pct': '0.2'}, format='json').status_code == 403
