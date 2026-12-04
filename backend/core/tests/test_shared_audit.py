"""One audit trail for every app (shared core): each row says which app it belongs to, who did it,
and the before/after values. The accounting app's old log was merged into it."""
import datetime

import pytest
from django.apps import apps
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import AppRole, AuditLog, UserProfile

pytestmark = pytest.mark.skipif(not apps.is_installed('layer_farm'), reason='needs the Layer Farm app')
TODAY = datetime.date.today()


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026', first_name='Ravi')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return u


@pytest.fixture
def flock(db):
    call_command('seed_accounts', verbosity=0)
    from layer_farm.models import LayerFarm, LayerFlock
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000,
                                     placement_date=TODAY - datetime.timedelta(days=150))


def test_a_manager_entry_is_recorded_with_who_and_app(manager, flock):
    m = client_for(manager)
    r = m.post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY), 'eggs': 800, 'feed_kg': '110'}, format='json')
    row = AuditLog.objects.get(model='DailyEntry', object_id=str(r.data['id']))
    assert (row.app, row.action, row.actor_username) == ('layer', 'create', 'ravi')
    assert row.changes['eggs'] == 800
    m.patch(f"/api/layer/daily-entries/{r.data['id']}/", {'eggs': 820}, format='json')
    upd = AuditLog.objects.filter(model='DailyEntry', action='update').get()
    assert upd.changes == {'eggs': [800, 820]}


def test_owner_reads_the_layer_trail_in_plain_words(owner, manager, flock):
    client_for(manager).post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY), 'eggs': 800}, format='json')
    rows = owner.get('/api/audit-log/', {'app': 'layer', 'date': str(TODAY)}).data
    entry = next(r for r in rows if r['model'] == 'DailyEntry')
    assert entry['label'] == 'Daily entry' and entry['actor_name'] == 'Ravi'
    assert entry['field_labels']['eggs'] == 'Eggs'
    assert all(r['app'] == 'layer' for r in rows)
    assert owner.get('/api/audit-log/', {'app': 'feeds'}).data == [] or \
        all(r['app'] == 'feeds' for r in owner.get('/api/audit-log/', {'app': 'feeds'}).data)
    yesterday = str(TODAY - datetime.timedelta(days=1))
    assert not [r for r in owner.get('/api/audit-log/', {'app': 'layer', 'date': yesterday}).data if r['model'] == 'DailyEntry']
    assert owner.get('/api/audit-log/', {'date': 'not-a-date'}).status_code == 400


def test_only_the_owner_reads_the_trail(manager, supervisor_user):
    assert client_for(manager).get('/api/audit-log/').status_code == 403
    assert client_for(supervisor_user).get('/api/audit-log/').status_code == 403


def test_sale_and_its_reversal_are_one_row_each(owner, flock):
    from accounting.models import Account, Party, Voucher
    trader = Party.objects.create(name='Egg Trader', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    owner.post('/api/layer/daily-entries/', {'flock': flock.id, 'date': str(TODAY), 'eggs': 600}, format='json')
    sale = owner.post('/api/layer/egg-sales/', {'party': trader.id, 'flock': flock.id, 'date': str(TODAY),
                                                'trays': 10, 'rate_per_tray': '150'}, format='json')
    assert sale.status_code == 201, sale.data
    v = Voucher.objects.filter(business='layer').latest('id')
    assert AuditLog.objects.filter(model='Voucher', object_id=str(v.id), action='create', app='layer').count() == 1
    assert AuditLog.objects.filter(model='EggSale', action='create', app='layer').count() == 1
    r = owner.post(f"/api/layer/reverse/egg-sale/{sale.data['id']}/")
    assert r.status_code in (200, 201), r.data
    rows = AuditLog.objects.filter(model='Voucher', object_id=str(v.id))
    assert sorted(rows.values_list('action', flat=True)) == ['create', 'reverse']     # no extra 'update' row


def test_day_close_is_recorded(owner):
    owner.post('/api/accounting/book-lock/', {'business': 'layer', 'closed_through': str(TODAY - datetime.timedelta(days=1))}, format='json')
    row = AuditLog.objects.filter(model='BookLock').latest('id')
    assert row.app == 'layer' and row.actor_username == 'admin'


def test_feeds_rows_still_say_feeds(owner):
    from core.models import Farm
    Farm.objects.create(farm_code='Z9', name='Z', owner_name='o', region='R', capacity=10)
    assert AuditLog.objects.get(model='Farm').app == 'feeds'


def test_old_accounting_log_is_merged_in(transactional_db):
    """Roll the accounting app back before the merge, write an old-style row, merge, check it moved."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    before, after = [('accounting', '0003_party_email_party_gst_number_party_pan_party_state_and_more')], \
        [('accounting', '0004_merge_audit_into_core')]
    ex = MigrationExecutor(connection)
    ex.migrate(before)
    old = ex.loader.project_state(before).apps
    U = old.get_model('auth', 'User')
    u = U.objects.create(username='olduser')
    Voucher = old.get_model('accounting', 'Voucher')
    v = Voucher.objects.create(date=TODAY, type='SALE', narration='old sale', business='layer')
    Old = old.get_model('accounting', 'AuditLog')
    Old.objects.create(user=u, action='REVERSE', object_type='Voucher', object_id=str(v.id), detail={'reversal_id': 9})
    Old.objects.create(user=u, action='EDIT', object_type='BookLock', object_id='chicken_center', detail={'to': '2026-01-01'})
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate(after)
    new = ex.loader.project_state(after).apps.get_model('core', 'AuditLog')
    got = {(r.model, r.action, r.app, r.actor_username) for r in new.objects.filter(actor_username='olduser')}
    assert got == {('Voucher', 'reverse', 'layer', 'olduser'), ('BookLock', 'update', 'chicken', 'olduser')}
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate(ex.loader.graph.leaf_nodes())


def test_a_layer_setting_shows_in_the_layer_trail(owner):
    owner.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': True}, format='json')
    row = AuditLog.objects.filter(model='AppSetting').latest('id')
    assert row.app == 'layer' and row.object_repr


def test_saving_the_rules_page_logs_only_what_changed(auth_admin):
    from core.models import AuditLog
    before = AuditLog.objects.count()
    r = auth_admin.put('/api/settings/rules/?app=layer', {
        'layer_track_by_shed': True, 'layer_egg_grading': False, 'layer_edit_window_days': 3,
        'layer_alert_laying_drop': 5, 'layer_alert_mortality_pct': 0.1, 'layer_alert_feed_drop_pct': 10}, format='json')
    assert r.status_code == 200
    rows = list(AuditLog.objects.order_by('-id')[:AuditLog.objects.count() - before])
    assert [x.app for x in rows] == ['layer'] and 'Track flocks by shed' in str(rows[0].__dict__)
    # saving the same values again writes nothing
    auth_admin.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': True, 'layer_edit_window_days': 3}, format='json')
    assert AuditLog.objects.count() == before + 1
