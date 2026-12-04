"""One audit trail for every app (shared core): who created, changed, deleted, reversed or
locked what, with before and after values.

Wired via signals in CoreConfig.ready(). Records create/update/delete with the acting user
(resolved from the current request — DRF sets request.user during the view, before the save
signals fire) and a field-level diff. Each row carries the app it belongs to ('feeds',
'layer', 'chicken', or 'books' for shared books not tied to one business), so each app's
owner sees their own activity. Code that does something a save can't express (reversing a
voucher) calls record() directly and marks the instance `_audit_skip` for that save.
"""
from decimal import Decimal
import datetime
import uuid

from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver

from .middleware import get_current_request

# Feeds (app label 'core'): models whose changes are audited. Keep this to records that affect
# money or settlement inputs; high-volume telemetry is deliberately excluded.
AUDITED_MODELS = (
    'Farm', 'Flock', 'Sale', 'DailyEntry', 'Medication',
    'FeedOrder', 'FeedTransfer', 'Bill', 'BillConfig', 'Document',
    'BillVersion', 'FeedStockCount', 'FeatureSetting', 'AppSetting', 'ChangeRequest', 'BillPayment',
    'FeedType', 'DailyEntryFeed',
)

# Other apps: every model is audited except line items that only make sense inside their parent
# (the parent's own row records the change).
APP_OF_LABEL = {'core': 'feeds', 'layer_farm': 'layer', 'chicken_center': 'chicken',
                'accounting': None, 'inventory': None, 'invoicing': None}          # None → from the record's business
NOT_AUDITED = {('accounting', 'Entry'), ('invoicing', 'InvoiceLine'), ('invoicing', 'InvoiceCounter'), ('accounting', 'AuditLog'), ('inventory', 'StockMovement'),
               ('inventory', 'Unit'), ('layer_farm', 'FeedBatchInput'), ('layer_farm', 'Allocation'),
               ('layer_farm', 'DailyEntryGrade')}
BUSINESS_APP = {'layer': 'layer', 'chicken_center': 'chicken', 'feeds': 'feeds'}

# Fields never worth diffing.
SKIP_FIELDS = {'created_at', 'updated_at', 'generated_at', 'uploaded_at'}


def _jsonable(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if hasattr(v, 'pk'):          # FK instance
        return v.pk
    if hasattr(v, 'name') and hasattr(v, 'url'):  # FileField
        return v.name
    return v


def snapshot(instance):
    """Plain dict of the instance's concrete fields (FKs as ids)."""
    data = {}
    for f in instance._meta.concrete_fields:
        if f.name in SKIP_FIELDS:
            continue
        data[f.name] = _jsonable(getattr(instance, f.attname if f.is_relation else f.name))
    return data


def _actor():
    req = get_current_request()
    user = getattr(req, 'user', None) if req is not None else None
    if user is not None and getattr(user, 'is_authenticated', False):
        return user
    return None


def app_of(instance):
    if instance.__class__.__name__ == 'AppSetting':            # each setting belongs to one app's Settings page
        from .app_settings import SETTINGS, app_of as setting_app
        return setting_app(instance.key) if instance.key in SETTINGS else 'feeds'
    label = instance._meta.app_label
    app = APP_OF_LABEL.get(label, label)
    if app is None:
        app = BUSINESS_APP.get(getattr(instance, 'business', None), 'books')
    return app


def record(action, instance, changes, user=None):
    """Write one audit row. Called by the signals below, and directly for actions a save
    can't describe (e.g. 'reverse')."""
    from .models import AuditLog
    user = user or _actor()
    name = str(instance)[:200]
    if instance.__class__.__name__ == 'AppSetting':             # "Track flocks by shed: on", not the key
        from .app_settings import SETTINGS
        spec = SETTINGS.get(instance.key)
        if spec:
            v = instance.value
            name = f"{spec['name']}: {('on' if v else 'off') if isinstance(v, bool) else v}"
    AuditLog.objects.create(
        actor=user,
        actor_username=getattr(user, 'username', '') or '',
        action=action,
        app=app_of(instance),
        model=instance.__class__.__name__,
        object_id=str(instance.pk),
        object_repr=name,
        changes=changes,
    )


_record = record


def _is_audited(sender):
    if sender.__module__ == '__fake__':          # migrations' historical models: not user activity
        return False
    label = sender._meta.app_label
    if label == 'core':
        return sender.__name__ in AUDITED_MODELS
    return label in APP_OF_LABEL and (label, sender.__name__) not in NOT_AUDITED


@receiver(pre_save)
def _capture_before(sender, instance, **kwargs):
    if not _is_audited(sender) or not instance.pk:
        return
    try:
        before = sender._base_manager.get(pk=instance.pk)   # sees soft-deleted rows too
        instance._audit_before = snapshot(before)
    except sender.DoesNotExist:
        instance._audit_before = None


@receiver(post_save)
def _on_save(sender, instance, created, **kwargs):
    if not _is_audited(sender) or getattr(instance, '_audit_skip', False):
        return
    after = snapshot(instance)
    if created:
        _record('create', instance, after)
        return
    before = getattr(instance, '_audit_before', None)
    if before is None:
        return
    diff = {k: [before.get(k), after.get(k)] for k in after if before.get(k) != after.get(k)}
    if not diff:
        return
    if 'deleted_at' in diff:                       # E14 soft delete / restore
        if after.get('deleted_at'):
            _record('delete', instance, {**after, '_soft': True})
        else:
            _record('restore', instance, diff)
        return
    _record('update', instance, diff)


@receiver(post_delete)
def _on_delete(sender, instance, **kwargs):
    if not _is_audited(sender):
        return
    _record('delete', instance, snapshot(instance))
