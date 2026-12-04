"""Layer Farm sheds: off by default (one entry per flock); when the admin turns on
'Track flocks by shed', a flock is split across sheds, entered per shed, and birds move between sheds."""
import datetime

import pytest

from core.models import AppSetting
from layer_farm.models import LayerFarm, LayerFlock, Shed

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def farm(db):
    return LayerFarm.objects.create(name='Sai Ram Layers', code='L1')


@pytest.fixture
def sheds(farm):
    return [Shed.objects.create(farm=farm, name=f'Shed {i}', capacity=6000) for i in (1, 2, 3)]


@pytest.fixture
def split_on(db):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)


@pytest.fixture
def auth_supervisor(supervisor_user):
    from rest_framework.test import APIClient
    c = APIClient()
    c.force_authenticate(supervisor_user)
    return c


def place(api, farm, placements=None, birds=10000):
    body = {'farm': farm.id, 'name': 'Batch-A', 'bird_count': birds,
            'placement_date': str(TODAY - 140 * DAY)}
    if placements is not None:
        body['placements'] = [{'shed': s.id, 'birds': n} for s, n in placements]
    return api.post('/api/layer/flocks/', body, format='json')


def entry(api, flock_id, shed=None, **kw):
    data = {'flock': flock_id, 'date': str(TODAY), 'eggs': 0, 'feed_kg': '0', 'mortality': 0}
    if shed:
        data['shed'] = shed.id
    data.update(kw)
    return api.post('/api/layer/daily-entries/', data, format='json')


def test_sheds_are_off_by_default_and_flocks_work_as_one(auth_admin, farm):
    r = auth_admin.get('/api/settings/rules/?app=layer').data
    vals = {x['key']: x['value'] for x in r}
    assert vals['layer_track_by_shed'] is False and 'edit_window_days' not in vals
    flock = place(auth_admin, farm).data
    assert flock['sheds'] == []
    assert entry(auth_admin, flock['id'], eggs=8500, mortality=3).status_code == 201
    d = auth_admin.get('/api/layer/dashboard/').data
    assert d['track_by_shed'] is False
    assert d['entries_today'] == {'done': 1, 'due': 1}
    assert d['flocks'][0]['sheds'] == []


def test_feeds_settings_page_does_not_list_layer_settings(auth_admin):
    keys = [x['key'] for x in auth_admin.get('/api/settings/rules/').data]
    assert 'layer_track_by_shed' not in keys and 'edit_window_days' in keys


def test_only_admin_turns_shed_tracking_on(auth_admin, auth_supervisor):
    assert auth_supervisor.put('/api/settings/rules/', {'layer_track_by_shed': True}, format='json').status_code == 403
    assert auth_admin.put('/api/settings/rules/', {'layer_track_by_shed': 'maybe'}, format='json').status_code == 400
    r = auth_admin.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': True}, format='json')
    assert r.status_code == 200 and {x['key']: x['value'] for x in r.data}['layer_track_by_shed'] is True


def test_placement_must_add_up_and_stay_on_the_farm(auth_admin, farm, sheds, split_on):
    other = Shed.objects.create(farm=LayerFarm.objects.create(name='Other', code='O1'), name='Far shed')
    r = place(auth_admin, farm, [(sheds[0], 6000), (sheds[1], 3000)])
    assert r.status_code == 400 and 'add up to 9000' in str(r.data)
    r = place(auth_admin, farm, [(sheds[0], 6000), (other, 4000)])
    assert r.status_code == 400 and 'farm' in str(r.data)
    r = place(auth_admin, farm, [(sheds[0], 6000), (sheds[1], 4000)])
    assert r.status_code == 201, r.data
    assert [(s['name'], s['placed'], s['live_birds']) for s in r.data['sheds']] == [('Shed 1', 6000, 6000), ('Shed 2', 4000, 4000)]


def test_entries_per_shed_roll_up_to_the_flock(auth_admin, farm, sheds, split_on):
    fid = place(auth_admin, farm, [(sheds[0], 6000), (sheds[1], 4000)]).data['id']
    r = entry(auth_admin, fid, eggs=5000)
    assert r.status_code == 400 and 'Pick the shed' in str(r.data)
    assert entry(auth_admin, fid, sheds[2], eggs=10).status_code == 400            # flock not in shed 3
    assert entry(auth_admin, fid, sheds[0], eggs=6001).status_code == 400          # more eggs than birds in the shed
    assert entry(auth_admin, fid, sheds[0], eggs=5100, mortality=4, feed_kg='660').status_code == 201
    assert entry(auth_admin, fid, sheds[0], eggs=1).status_code == 400             # one per shed per day
    d = auth_admin.get('/api/layer/dashboard/').data
    row = d['flocks'][0]
    assert d['entries_today'] == {'done': 1, 'due': 2}
    assert row['entry_today'] is False and row['laying_pct_today'] is None
    assert [(s['name'], s['entry_today'], s['live_birds']) for s in row['sheds']] == [('Shed 1', True, 5996), ('Shed 2', False, 4000)]
    assert entry(auth_admin, fid, sheds[1], eggs=3500, mortality=1, feed_kg='440').status_code == 201
    d = auth_admin.get('/api/layer/dashboard/').data
    row = d['flocks'][0]
    assert d['entries_today'] == {'done': 2, 'due': 2} and row['entry_today'] is True
    assert row['eggs_today'] == 8600 and row['live_birds'] == 9995
    prod = auth_admin.get(f'/api/layer/flocks/{fid}/production/').data
    assert len(prod['rows']) == 1 and prod['rows'][0]['eggs'] == 8600 and prod['rows'][0]['feed_kg'] == 1100.0
    one = auth_admin.get(f'/api/layer/flocks/{fid}/production/?shed={sheds[1].id}').data
    assert one['rows'][0]['eggs'] == 3500 and one['rows'][0]['live_birds'] == 3999


def test_single_shed_flock_needs_no_shed_picked(auth_admin, farm, sheds, split_on):
    fid = place(auth_admin, farm, [(sheds[0], 10000)]).data['id']
    r = entry(auth_admin, fid, eggs=9000)
    assert r.status_code == 201 and r.data['shed_name'] == 'Shed 1'


def test_moving_birds_between_sheds(auth_admin, farm, sheds, split_on):
    fid = place(auth_admin, farm, [(sheds[0], 6000), (sheds[1], 4000)]).data['id']
    move = lambda a, b, n, **kw: auth_admin.post('/api/layer/shed-transfers/', {
        'flock': fid, 'from_shed': a.id, 'to_shed': b.id, 'birds': n, 'date': str(kw.get('date', TODAY))}, format='json')
    assert move(sheds[0], sheds[0], 10).status_code == 400
    assert move(sheds[1], sheds[2], 4001).status_code == 400
    assert move(sheds[1], sheds[2], 10, date=TODAY + DAY).status_code == 400
    assert move(sheds[1], sheds[2], 1500).status_code == 201
    live = {s['name']: s['live_birds'] for s in auth_admin.get(f'/api/layer/flocks/{fid}/').data['sheds']}
    assert live == {'Shed 1': 6000, 'Shed 2': 2500, 'Shed 3': 1500}
    assert entry(auth_admin, fid, sheds[2], eggs=1400).status_code == 201       # shed 3 now takes entries
    assert LayerFlock.objects.get(id=fid).live_birds == 10000


def test_turning_it_off_goes_back_to_one_entry_per_flock(auth_admin, farm, sheds, split_on):
    fid = place(auth_admin, farm, [(sheds[0], 6000), (sheds[1], 4000)]).data['id']
    assert entry(auth_admin, fid, sheds[0], eggs=5000, date=str(TODAY - DAY)).status_code == 201
    AppSetting.objects.filter(key='layer_track_by_shed').update(value=False)
    assert entry(auth_admin, fid, sheds[0], eggs=5000).status_code == 400      # sheds not in use now
    assert entry(auth_admin, fid, eggs=8500).status_code == 201
    r = entry(auth_admin, fid, eggs=8500, date=str(TODAY - DAY))                 # yesterday was entered per shed
    assert r.status_code == 400 and 'other way' in str(r.data)


def test_a_shed_with_history_cannot_be_deleted(auth_admin, farm, sheds, split_on):
    place(auth_admin, farm, [(sheds[0], 10000)])
    assert auth_admin.delete(f'/api/layer/sheds/{sheds[0].id}/').status_code == 400
    assert auth_admin.delete(f'/api/layer/sheds/{sheds[2].id}/').status_code == 204
