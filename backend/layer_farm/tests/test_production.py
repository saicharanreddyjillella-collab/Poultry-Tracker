"""Production tracking: a row per week of age with laying %, hen-housed eggs, feed per bird, per egg
and per dozen, egg weight and losses; point-of-lay flocks count the age they came in at."""
import datetime

import pytest

from layer_farm.models import DailyEntry, LayerFarm, LayerFlock

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def farm(db):
    return LayerFarm.objects.create(name='Sai Ram Layers', code='L1')


def test_point_of_lay_flock_counts_its_age(auth_admin, farm):
    r = auth_admin.post('/api/layer/flocks/', {'farm': farm.id, 'name': 'POL-1', 'bird_count': 5000,
                                               'placement_date': str(TODAY - 10 * DAY),
                                               'age_at_placement_weeks': 17}, format='json')
    assert r.status_code == 201, r.data
    assert r.data['age_days'] == 17 * 7 + 10
    bad = auth_admin.post('/api/layer/flocks/', {'farm': farm.id, 'name': 'X', 'bird_count': 10,
                                                 'placement_date': str(TODAY), 'age_at_placement_weeks': 120}, format='json')
    assert bad.status_code == 400


def test_weekly_figures(auth_admin, farm):
    # Placed at 20 weeks, 14 days ago: days 0-6 → week 20, days 7-13 → week 21.
    f = LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, age_at_placement_weeks=20,
                                  placement_date=TODAY - 14 * DAY)
    for i in range(14):
        DailyEntry.objects.create(flock=f, date=f.placement_date + i * DAY, eggs=800 if i < 7 else 900,
                                  feed_kg=110, mortality=1 if i == 0 else 0,
                                  egg_weight_g=55 if i in (2, 4) else (58 if i == 9 else None))
    d = auth_admin.get(f'/api/layer/flocks/{f.id}/production/').data
    w20, w21 = d['weeks']
    assert (w20['week'], w20['days'], w20['eggs'], w21['week'], w21['eggs']) == (20, 7, 5600, 21, 6300)
    assert w20['laying_pct'] == round(5600 / (999 * 7) * 100, 1)
    assert w20['feed_per_bird_g'] == round(770 * 1000 / (999 * 7), 1)
    assert w20['feed_per_egg_g'] == round(770000 / 5600, 1)
    assert w20['feed_per_dozen_kg'] == round(770 * 12 / 5600, 3)
    assert w20['egg_weight_g'] == 55.0 and w21['egg_weight_g'] == 58.0
    assert w20['egg_mass_g'] == round(w20['laying_pct'] / 100 * 55, 1)
    assert w20['mortality_pct'] == 0.1 and w21['mortality_pct'] == 0
    assert w21['hen_housed_eggs'] == round(11900 / 1000, 1) == d['hen_housed_eggs']
    assert d['rows'][0]['day'] == 140 and d['rows'][0]['week'] == 20
    assert d['peak_week'] == 21 and d['avg_egg_weight_g'] == round((55 + 55 + 58) / 3, 1)
    assert d['feed_per_dozen_kg'] == round(1540 * 12 / 11900, 3)


def test_egg_weight_is_optional_and_checked(auth_admin, farm):
    f = LayerFlock.objects.create(farm=farm, name='B', bird_count=100, placement_date=TODAY - 150 * DAY)
    base = {'flock': f.id, 'eggs': 80, 'feed_kg': '11'}
    assert auth_admin.post('/api/layer/daily-entries/', {**base, 'date': str(TODAY - DAY)}, format='json').status_code == 201
    r = auth_admin.post('/api/layer/daily-entries/', {**base, 'date': str(TODAY), 'egg_weight_g': '150'}, format='json')
    assert r.status_code == 400 and 'egg_weight_g' in r.data
    r = auth_admin.post('/api/layer/daily-entries/', {**base, 'date': str(TODAY), 'egg_weight_g': '56.5'}, format='json')
    assert r.status_code == 201 and r.data['egg_weight_g'] == '56.5'


def test_no_entries_means_no_weeks(auth_admin, farm):
    f = LayerFlock.objects.create(farm=farm, name='New', bird_count=100, placement_date=TODAY)
    d = auth_admin.get(f'/api/layer/flocks/{f.id}/production/').data
    assert d['weeks'] == [] and d['peak_week'] is None and d['hen_housed_eggs'] == 0
