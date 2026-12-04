"""Layer edit window (shared core): managers change daily entries dated within the Layer window
themselves; older ones need a reason and wait for the owner's approval."""
import datetime

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import AppRole, AppSetting, AuditLog, ChangeRequest, UserProfile
from layer_farm.models import DailyEntry, LayerFarm, LayerFlock

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026', first_name='Ravi')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return u


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def flock(db):
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, placement_date=TODAY - 150 * DAY)


def entry(flock, days_ago, eggs=800):
    return DailyEntry.objects.create(flock=flock, date=TODAY - days_ago * DAY, eggs=eggs, feed_kg=110)


def test_inside_the_window_the_manager_just_edits(manager, flock):
    e = entry(flock, 2)                                         # day 3 of a 3-day window
    r = client_for(manager).patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 810}, format='json')
    assert r.status_code == 200
    e.refresh_from_db()
    assert e.eggs == 810


def test_older_change_needs_a_reason_then_waits_for_the_owner(manager, owner, flock):
    e = entry(flock, 5)
    m = client_for(manager)
    r = m.patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 820}, format='json')
    assert r.status_code == 400 and r.data['code'] == 'approval_needed'
    assert '3-day edit window' in str(r.data['change_reason']) and 'the owner' in str(r.data['change_reason'])
    r = m.patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 820, 'change_reason': 'counted wrong tray'}, format='json')
    assert r.status_code == 202 and 'the owner' in r.data['message']
    e.refresh_from_db()
    assert e.eggs == 800                                         # nothing changes yet
    cr = ChangeRequest.objects.get()
    assert (cr.app, cr.model, cr.subject, cr.subject_id, cr.flock) == ('layer', 'LayerDailyEntry', 'Batch-A', flock.id, None)
    listed = m.get('/api/change-requests/', {'app': 'layer', 'status': 'pending'}).data
    assert [x['farm_name'] for x in listed] == ['Batch-A'] and listed[0]['requested_by_name'] == 'Ravi'
    assert m.post(f'/api/change-requests/{cr.id}/approve/').status_code == 403     # manager can't approve
    r = owner.post(f'/api/change-requests/{cr.id}/approve/', {'note': 'ok'}, format='json')
    assert r.status_code == 200 and r.data['status'] == 'approved'
    e.refresh_from_db()
    assert e.eggs == 820
    upd = AuditLog.objects.filter(model='DailyEntry', action='update', app='layer').latest('id')
    # the trail shows the owner who approved it; the request keeps who asked and why
    assert upd.actor_username == 'admin' and upd.changes == {'eggs': [800, 820]}


def test_adding_an_old_day_and_deleting_one_go_through_approval(manager, owner, flock):
    m = client_for(manager)
    r = m.post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY - 6 * DAY), 'eggs': 790,
                                             'change_reason': 'missed that day'}, format='json')
    assert r.status_code == 202 and not DailyEntry.objects.exists()
    r = m.post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY - 6 * DAY), 'eggs': 5000,
                                             'change_reason': 'x'}, format='json')
    assert r.status_code == 400                                   # mistakes shown now, not at approval
    add = ChangeRequest.objects.get(action='create')
    owner.post(f'/api/change-requests/{add.id}/approve/')
    made = DailyEntry.objects.get()
    assert made.eggs == 790 and made.created_by.username == 'ravi'
    r = m.delete(f'/api/layer/daily-entries/{made.id}/', {'change_reason': 'duplicate'}, format='json')
    assert r.status_code == 202
    rm = ChangeRequest.objects.get(action='delete')
    assert owner.post(f'/api/change-requests/{rm.id}/reject/', {'note': 'keep it'}, format='json').status_code == 200
    assert DailyEntry.objects.filter(id=made.id).exists()


def test_the_owner_is_never_limited_and_zero_means_no_limit(manager, owner, flock):
    e = entry(flock, 30)
    assert owner.patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 801}, format='json').status_code == 200
    AppSetting.objects.create(key='layer_edit_window_days', value=0)
    assert client_for(manager).patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 802}, format='json').status_code == 200


def test_the_feeds_window_does_not_apply_to_layer(manager, flock):
    AppSetting.objects.create(key='edit_window_days', value=30)       # Feeds: 30 days
    e = entry(flock, 5)                                                # Layer window is still 3
    assert client_for(manager).patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 1}, format='json').status_code == 400


def test_app_staff_see_no_feeds_requests(manager):
    assert client_for(manager).get('/api/change-requests/').status_code == 403
