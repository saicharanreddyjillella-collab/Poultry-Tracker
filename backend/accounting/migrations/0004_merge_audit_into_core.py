"""One audit trail: copy the accounting app's own log into the shared core AuditLog, then drop it.
Reversible: going back recreates the table empty (the rows stay in the core trail)."""
from django.db import migrations

ACTION = {'CREATE': 'create', 'EDIT': 'update', 'DELETE': 'delete', 'REVERSE': 'reverse'}
APP = {'layer': 'layer', 'chicken_center': 'chicken', 'feeds': 'feeds'}


def copy_rows(apps, schema_editor):
    Old = apps.get_model('accounting', 'AuditLog')
    New = apps.get_model('core', 'AuditLog')
    Voucher = apps.get_model('accounting', 'Voucher')
    biz = dict(Voucher.objects.values_list('id', 'business'))
    for row in Old.objects.all().iterator():
        if row.object_type == 'Voucher':
            business = biz.get(int(row.object_id)) if row.object_id.isdigit() else None
        elif row.object_type == 'BookLock':
            business = row.object_id                       # the lock's id is its business
        else:
            business = None
        new = New.objects.create(
            actor_id=row.user_id, actor_username=row.user.username if row.user_id else '',
            action=ACTION.get(row.action, 'update'), app=APP.get(business, 'books'),
            model=row.object_type, object_id=row.object_id, object_repr=f'{row.object_type} #{row.object_id}',
            changes=row.detail or {})
        New.objects.filter(id=new.id).update(timestamp=row.timestamp)      # keep when it happened


class Migration(migrations.Migration):
    dependencies = [
        ('accounting', '0003_party_email_party_gst_number_party_pan_party_state_and_more'),
        ('core', '0043_audit_app'),
    ]
    operations = [
        migrations.RunPython(copy_rows, migrations.RunPython.noop),
        migrations.DeleteModel(name='AuditLog'),
    ]
