"""Layer settings (shared settings): the values the edit window, grading and alerts read."""
import pytest

from core import app_settings


def test_layer_page_lists_its_settings_in_groups(auth_admin):
    rows = auth_admin.get('/api/settings/rules/', {'app': 'layer'}).data
    got = {r['key']: (r['value'], r['group']) for r in rows}
    assert got == {
        'layer_track_by_shed': (False, 'How the farm is kept'),
        'layer_egg_grading': (False, 'How the farm is kept'),
        'layer_fixed_assets': (False, 'How the farm is kept'),
        'layer_overhead_rules': (False, 'How the farm is kept'),
        'layer_edit_window_days': (3, 'Edits'),
        'layer_alert_laying_drop': (5, 'Alerts'),
        'layer_alert_mortality_pct': (0.1, 'Alerts'),
        'layer_alert_feed_drop_pct': (10, 'Alerts'),
    }


def test_decimals_are_saved_and_checked(auth_admin):
    r = auth_admin.put('/api/settings/rules/?app=layer', {'layer_alert_mortality_pct': '0.25', 'layer_alert_laying_drop': 4}, format='json')
    assert r.status_code == 200
    assert app_settings.get('layer_alert_mortality_pct') == 0.25
    assert app_settings.get('layer_alert_laying_drop') == 4
    for bad in ('-1', 'lots', 'nan', 11):
        r = auth_admin.put('/api/settings/rules/', {'layer_alert_mortality_pct': bad}, format='json')
        assert r.status_code == 400, bad
    assert app_settings.get('layer_alert_mortality_pct') == 0.25


@pytest.mark.parametrize('key, value', [('layer_edit_window_days', 400), ('layer_edit_window_days', 'x'),
                                        ('layer_egg_grading', 'maybe')])
def test_bad_values_are_refused(auth_admin, key, value):
    assert auth_admin.put('/api/settings/rules/', {key: value}, format='json').status_code == 400


def test_feeds_and_layer_edit_windows_are_separate(auth_admin):
    auth_admin.put('/api/settings/rules/', {'edit_window_days': 7, 'layer_edit_window_days': 2}, format='json')
    assert app_settings.get('edit_window_days') == 7 and app_settings.get('layer_edit_window_days') == 2
