"""Admin rules, shared by every app. Add one here and it appears on that app's Settings page.

`app` = which app's Settings page shows it ('feeds' when left out). `type` = 'int' or 'bool'.
`default` is used until the admin saves a value.
"""

SETTINGS = {
    'edit_window_days': {
        'name': 'Edit window (days)',
        'description': 'Supervisors can add, change or delete daily entries, sales and medicines dated within '
                       'this many days (today counts as day 1) on their own. Anything older is sent to an admin '
                       'for approval, with a reason. 0 = no limit.',
        'type': 'int', 'min': 0, 'max': 365, 'default': 3,
    },
    'layer_track_by_shed': {
        'app': 'layer',
        'name': 'Track flocks by shed',
        'description': 'Off: each flock is entered and reported as one. On: a flock can be split across sheds, '
                       'the daily entry is made per shed, and birds can be moved between sheds. '
                       'Flock totals stay the same either way.',
        'type': 'bool', 'default': False,
    },
}


def app_of(key):
    return SETTINGS[key].get('app', 'feeds')


def get(key):
    from .models import AppSetting
    spec = SETTINGS[key]
    row = AppSetting.objects.filter(key=key).values_list('value', flat=True).first()
    return spec['default'] if row is None else row


def all_values():
    from .models import AppSetting
    saved = dict(AppSetting.objects.filter(key__in=SETTINGS).values_list('key', 'value'))
    return {k: saved.get(k, spec['default']) for k, spec in SETTINGS.items()}


def clean(key, value):
    """Validate a value for `key`; returns the cleaned value or raises ValueError(message)."""
    spec = SETTINGS[key]
    if spec['type'] == 'bool':
        if isinstance(value, bool):
            return value
        if value in ('true', 'True', '1', 1):
            return True
        if value in ('false', 'False', '0', 0):
            return False
        raise ValueError('Choose on or off.')
    if spec['type'] == 'int':
        try:
            v = int(value)
        except (TypeError, ValueError):
            raise ValueError('Enter a whole number.')
        if not (spec['min'] <= v <= spec['max']):
            raise ValueError(f"Must be between {spec['min']} and {spec['max']}.")
        return v
    return value
