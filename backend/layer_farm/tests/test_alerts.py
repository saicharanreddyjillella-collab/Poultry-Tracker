"""Drop alerts on Today: laying drop (and two days running), deaths, feed intake drop — each
against the flock's own last 7 days, with the margins from Layer Settings (0 = off)."""
import datetime

import pytest

from core.models import AppSetting
from layer_farm.models import DailyEntry, FlockShed, LayerFarm, LayerFlock, Shed

TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def flock(db):
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, placement_date=TODAY - 200 * DAY)


def steady(flock, days=7, eggs=850, feed=110, start=1, **kw):
    """A steady week ending `start` days back."""
    for back in range(start + days - 1, start - 1, -1):
        DailyEntry.objects.create(flock=flock, date=TODAY - back * DAY, eggs=eggs, feed_kg=feed, **kw)


def alerts(api):
    return api.get('/api/layer/dashboard/').data['alerts']


def test_steady_flock_has_no_alerts(auth_admin, flock):
    steady(flock, start=0, days=8)
    assert alerts(auth_admin) == []


def test_laying_drop_today(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=780, feed_kg=110)      # ~7 points down
    [a] = alerts(auth_admin)
    assert (a['kind'], a['level'], a['flock_name']) == ('laying', 'warn', 'Batch-A')
    assert 'laying 78.0% today' in a['message'] and 'points below the last 7 days (85.0%)' in a['message']


def test_small_dip_is_not_an_alert(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=820, feed_kg=110)      # 3 points: under 5
    assert alerts(auth_admin) == []


def test_two_days_running_is_urgent(auth_admin, flock):
    steady(flock, start=2)
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=780, feed_kg=110)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=770, feed_kg=110)
    [a] = alerts(auth_admin)
    assert a['level'] == 'danger' and '2 days running' in a['message']


def test_yesterday_counts_when_today_is_not_entered(auth_admin, flock):
    steady(flock, start=2)
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=760, feed_kg=110)
    [a] = alerts(auth_admin)
    assert 'yesterday' in a['message']


def test_old_dip_is_not_news(auth_admin, flock):
    steady(flock, start=3)
    DailyEntry.objects.create(flock=flock, date=TODAY - 2 * DAY, eggs=600, feed_kg=110)
    assert alerts(auth_admin) == []


def test_deaths_above_the_margin(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=850, feed_kg=110, mortality=3)   # 0.3% > 0.1%
    [a] = alerts(auth_admin)
    assert (a['kind'], a['level']) == ('deaths', 'danger') and '3 birds died today' in a['message']


def test_feed_intake_drop(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=850, feed_kg=95)        # ~14% less a bird
    [a] = alerts(auth_admin)
    assert a['kind'] == 'feed' and '% below the last 7 days' in a['message']


def test_margins_come_from_settings_and_zero_turns_off(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=780, feed_kg=95, mortality=3)
    assert {a['kind'] for a in alerts(auth_admin)} == {'laying', 'deaths', 'feed'}
    for k in ('layer_alert_laying_drop', 'layer_alert_mortality_pct', 'layer_alert_feed_drop_pct'):
        AppSetting.objects.update_or_create(key=k, defaults={'value': 0})
    assert alerts(auth_admin) == []
    AppSetting.objects.update_or_create(key='layer_alert_laying_drop', defaults={'value': 8})
    assert alerts(auth_admin) == []                                                     # 7 points < 8


def test_too_little_history_says_nothing(auth_admin, flock):
    steady(flock, days=2)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=600, feed_kg=110)
    assert alerts(auth_admin) == []


def test_closed_flocks_are_left_out(auth_admin, flock):
    steady(flock)
    DailyEntry.objects.create(flock=flock, date=TODAY, eggs=600, feed_kg=110)
    flock.status = 'CLOSED'
    flock.save()
    assert alerts(auth_admin) == []


def test_per_shed_when_tracked_by_shed(auth_admin, flock):
    AppSetting.objects.update_or_create(key='layer_track_by_shed', defaults={'value': True})
    s1 = Shed.objects.create(farm=flock.farm, name='Shed 1')
    s2 = Shed.objects.create(farm=flock.farm, name='Shed 2')
    FlockShed.objects.create(flock=flock, shed=s1, birds=500)
    FlockShed.objects.create(flock=flock, shed=s2, birds=500)
    for sh in (s1, s2):
        for back in range(7, 0, -1):
            DailyEntry.objects.create(flock=flock, shed=sh, date=TODAY - back * DAY, eggs=425, feed_kg=55)
    DailyEntry.objects.create(flock=flock, shed=s1, date=TODAY, eggs=425, feed_kg=55)
    DailyEntry.objects.create(flock=flock, shed=s2, date=TODAY, eggs=380, feed_kg=55)   # 9 points down in Shed 2
    [a] = alerts(auth_admin)
    assert a['name'] == 'Batch-A · Shed 2' and a['shed'] == s2.id
