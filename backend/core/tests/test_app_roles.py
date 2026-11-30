"""Roles per app (shared core): the admin owns every app; others get an app through an AppRole.
A Layer manager works the layer farm — daily entries, sales, money — but cannot undo posted
transactions, set opening balances, set up sheds, change settings, close the books or manage
users, and cannot see Feeds or another business's books."""
import datetime

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient

from core.models import AppRole, UserProfile

pytestmark = pytest.mark.skipif(not apps.is_installed('layer_farm'), reason='needs the Layer Farm app')
TODAY = datetime.date.today()


def client_for(user):
    """A client signed in with a real token, so the access checks in the sign-in layer run
    (force_authenticate would skip them)."""
    from rest_framework_simplejwt.tokens import RefreshToken
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026', first_name='Ravi')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return u


@pytest.fixture
def flock(db):
    from layer_farm.models import LayerFarm, LayerFlock
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000,
                                     placement_date=TODAY - datetime.timedelta(days=150))


def test_manager_works_the_layer_farm(manager, flock, books):
    m = client_for(manager)
    assert m.get('/api/layer/dashboard/').status_code == 200
    r = m.post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY), 'eggs': 800, 'feed_kg': '110'}, format='json')
    assert r.status_code == 201 and r.data['entered_by'] == 'Ravi'
    # money is visible to the manager (decided 30 Nov 2026)
    assert m.get('/api/accounting/reports/pnl/', {'business': 'layer', 'date_from': str(TODAY), 'date_to': str(TODAY)}).status_code == 200
    assert m.get('/api/accounting/parties/', {'business': 'layer'}).status_code == 200
    assert m.get('/api/inventory/items/', {'business': 'layer'}).status_code == 200
    assert m.get('/api/inventory/units/').status_code == 200
    assert m.get('/api/layer/sheds/').status_code == 200                       # can read sheds
    assert m.get('/api/settings/rules/', {'app': 'layer'}).status_code == 200
    me = m.get('/api/auth/me/').data
    assert me['role'] == 'staff' and me['app_roles'] == {'layer': 'manager'}


@pytest.mark.parametrize('method, path, body', [
    ('post', '/api/layer/reverse/daily/1/', {}),
    ('post', '/api/layer/opening/cash/', {'amount': 100}),
    ('post', '/api/layer/sheds/', {'farm': 1, 'name': 'Shed 9'}),
    ('put', '/api/settings/rules/', {'layer_track_by_shed': True}),
    ('post', '/api/accounting/book-lock/', {'business': 'layer', 'closed_through': '2026-01-01'}),
    ('get', '/api/auth/users/', None),
])
def test_owner_only_actions(manager, flock, method, path, body):
    r = getattr(client_for(manager), method)(path, body, format='json') if body is not None else client_for(manager).get(path)
    assert r.status_code == 403


@pytest.mark.parametrize('path, params', [
    ('/api/accounting/reports/pnl/', {'business': 'chicken_center'}),
    ('/api/accounting/reports/trial-balance/', {}),                 # no business named → refused
    ('/api/inventory/items/', {'business': 'feeds'}),
    ('/api/chicken/dashboard/', {}),                                 # (404 on builds without Chicken Center)
    ('/api/farms/', {}),                                             # Feeds
    ('/api/dashboard/', {}),
])
def test_manager_sees_no_other_business(manager, path, params):
    assert client_for(manager).get(path, params).status_code in (403, 404) if 'chicken' in path else \
        client_for(manager).get(path, params).status_code == 403


def test_another_business_party_cannot_be_read_or_changed(manager, books):
    from accounting.models import Account, Party
    chicken = Party.objects.create(name='Shop', business='chicken_center', control_account=Account.objects.get(code='DEBTORS'))
    mine = Party.objects.create(name='Egg Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    m = client_for(manager)
    assert m.put(f'/api/accounting/parties/{chicken.id}/', {'name': 'X', 'business': 'layer'}, format='json').status_code == 403
    assert m.get(f'/api/accounting/parties/{mine.id}/').status_code == 200


def test_owner_still_does_everything(admin_user, flock):
    auth_admin = client_for(admin_user)
    assert auth_admin.get('/api/layer/sheds/').status_code == 200
    assert auth_admin.post('/api/layer/sheds/', {'farm': flock.farm_id, 'name': 'Shed 1'}, format='json').status_code == 201
    assert auth_admin.get('/api/auth/me/').data['app_roles'] == {'layer': 'admin', 'chicken': 'admin'}


def test_admin_gives_and_takes_away_layer_access(auth_admin, flock):
    r = auth_admin.post('/api/auth/users/', {'username': 'meena', 'password': 'Strong-pass-2026', 'first_name': 'Meena',
                                             'role': 'staff', 'app_roles': {'layer': 'manager'}}, format='json')
    assert r.status_code == 201, r.data
    meena = User.objects.get(username='meena')
    meena.profile.must_change_password = False
    meena.profile.save()
    row = next(u for u in auth_admin.get('/api/auth/users/').data if u['username'] == 'meena')
    assert row['app_roles'] == {'layer': 'manager'}
    assert client_for(meena).get('/api/layer/dashboard/').status_code == 200
    assert auth_admin.put(f'/api/auth/users/{meena.id}/', {'app_roles': {'layer': ''}}, format='json').status_code == 200
    assert client_for(meena).get('/api/layer/dashboard/').status_code == 403


@pytest.mark.parametrize('body, msg', [
    ({'role': 'boss'}, 'Unknown role'),
    ({'app_roles': {'hatchery': 'manager'}}, 'Unknown app'),
    ({'app_roles': {'layer': 'owner'}}, 'Unknown role'),
])
def test_bad_roles_are_refused(auth_admin, body, msg):
    r = auth_admin.post('/api/auth/users/', {'username': 'x1', 'password': 'Strong-pass-2026', **body}, format='json')
    assert r.status_code == 400 and msg in r.data['error']
    assert not User.objects.filter(username='x1').exists()


def test_supervisor_without_a_layer_role_is_kept_out(supervisor_user, flock):
    s = client_for(supervisor_user)
    assert s.get('/api/layer/dashboard/').status_code == 403
    assert s.get('/api/accounting/parties/', {'business': 'layer'}).status_code == 403
