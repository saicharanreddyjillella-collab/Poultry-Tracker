"""Admin rules, shared by every app. Add one here and it appears on that app's Settings page.

`app` = which app's Settings page shows it ('feeds' when left out). `type` = 'int', 'decimal' or 'bool'.
`group` = the heading it sits under on that page.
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
        'type': 'bool', 'default': False, 'group': 'How the farm is kept',
    },
    'layer_egg_grading': {
        'app': 'layer',
        'name': 'Grade eggs',
        'description': 'Off (normal): the daily entry takes just the number of eggs. On: from the day it is '
                       'switched on, good eggs are entered by grade (the grades are set below), egg stock is kept by '
                       'grade and each grade is sold on its own. Days before that stay as plain egg counts.',
        'type': 'bool', 'default': False, 'group': 'How the farm is kept', 'dated': True,
    },
    'layer_overhead_rules': {
        'app': 'layer',
        'name': 'Share overheads at month end',
        'description': 'Off: a shared expense (electricity, rent…) is split across the flocks by live birds the day '
                       'it is entered. On: heads you give a rule (by bird-days, eggs or feed) wait, and at month end '
                       'Share overheads splits what is waiting across the flocks. Only expenses from the day it is '
                       'switched on are included; past months do not change.',
        'type': 'bool', 'default': False, 'group': 'How the farm is kept', 'dated': True,
    },
    'layer_fixed_assets': {
        'app': 'layer',
        'name': 'Fixed asset register',
        'description': 'Off: no Fixed assets page. On: keep sheds, cages and equipment in a register, post their '
                       'depreciation each month, and work out the gain or loss when one is sold. Nothing in your '
                       'books changes until you add an asset.',
        'type': 'bool', 'default': False, 'group': 'How the farm is kept',
    },
    'layer_edit_window_days': {
        'app': 'layer',
        'name': 'Edit window (days)',
        'description': 'Managers can add, change or delete daily entries dated within this many days (today counts '
                       'as day 1) on their own. Anything older is sent to the owner for approval, with a reason. '
                       '0 = no limit.',
        'type': 'int', 'min': 0, 'max': 365, 'default': 3, 'group': 'Edits',
    },
    'layer_alert_laying_drop': {
        'app': 'layer',
        'name': 'Laying drop alert (points)',
        'description': "Alert when a flock's laying % today is this many points below its own average of the "
                       'previous 7 days (e.g. 88% → 83% is a 5-point drop). 0 = off.',
        'type': 'decimal', 'min': 0, 'max': 50, 'default': 5, 'group': 'Alerts',
    },
    'layer_alert_mortality_pct': {
        'app': 'layer',
        'name': 'Deaths alert (% of birds a day)',
        'description': 'Alert when deaths + culls in a day are more than this share of the live birds '
                       '(0.1% = 10 birds in 10,000). 0 = off.',
        'type': 'decimal', 'min': 0, 'max': 10, 'default': 0.1, 'group': 'Alerts',
    },
    'layer_alert_feed_drop_pct': {
        'app': 'layer',
        'name': 'Feed intake drop alert (%)',
        'description': "Alert when feed eaten per bird today is this much lower than the flock's average of the "
                       'previous 7 days — often the first sign of illness or a water problem. 0 = off.',
        'type': 'decimal', 'min': 0, 'max': 100, 'default': 10, 'group': 'Alerts',
    },
}


# Apps can refuse a change that would leave their records inconsistent: {key: [fn(old, new) -> message or None]}.
# Registered at start-up (e.g. layer_farm/apps.py: "track by shed" can't go off while a flock is split).
GUARDS = {}


def guard_problem(key, old, new):
    for fn in GUARDS.get(key, ()):
        msg = fn(old, new)
        if msg:
            return msg
    return None


def app_of(key):
    return SETTINGS[key].get('app', 'feeds')


def get(key):
    from .models import AppSetting
    spec = SETTINGS[key]
    row = AppSetting.objects.filter(key=key).values_list('value', flat=True).first()
    return spec['default'] if row is None else row


def changed_on(key):
    """Local date the setting last took its current value (None while it is at its default).
    Saving the same value again doesn't touch the row, so this is when it was switched."""
    from django.utils import timezone
    from .models import AppSetting
    at = AppSetting.objects.filter(key=key).values_list('updated_at', flat=True).first()
    return timezone.localdate(at) if at else None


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
    if spec['type'] == 'decimal':
        try:
            v = round(float(value), 3)
        except (TypeError, ValueError):
            raise ValueError('Enter a number.')
        if v != v or not (spec['min'] <= v <= spec['max']):          # v != v: not a number
            raise ValueError(f"Must be between {spec['min']} and {spec['max']}.")
        return v
    return value
