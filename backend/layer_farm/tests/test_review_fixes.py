"""Regression tests for the reviewed Layer bugs: owner-only flocks and farms, corrections to daily
entries, stale grade lines, shed / flock counts, Layer-only parties and items, reversed feed batches,
sales and costs on closed flocks or future dates, bad numbers, stocked purchases without an item,
the carried-over flock cost accounts, alerts and the serializers' is_reversed."""
import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from core.models import AppRole, AppSetting, ChangeRequest, UserProfile
from inventory.models import Item, Unit
from layer_farm.models import (BirdSale, DailyEntry, DailyEntryGrade, EggGrade, EggSale, FeedBatch, LayerFarm,
                               LayerFlock, Shed, ShedTransfer)
from layer_farm.services import (apply_to_flock, create_bird_sale, create_egg_sale, create_expense, create_feed_batch,
                                 create_purchase, feed_batch_cost, reverse_transaction, send_feed_to_flock)

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


@pytest.fixture
def manager_user(db):
    u = User.objects.create_user('ravi', password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return u


@pytest.fixture
def manager(manager_user):
    return client_for(manager_user)


@pytest.fixture
def farm(db):
    return LayerFarm.objects.create(name='Sai Ram Layers', code='L1')


@pytest.fixture
def flock(books, farm):
    return LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, placement_date=TODAY - 30 * DAY)


@pytest.fixture
def trader(books):
    return Party.objects.create(name='Egg Trader', business='layer',
                                control_account=Account.objects.get(code='DEBTORS'))


@pytest.fixture
def vendor(books):
    return Party.objects.create(name='Feed Co', business='layer', party_type='SUPPLIER',
                                control_account=Account.objects.get(code='CREDITORS'))


def item(name, kind='RAW', business='layer'):
    return Item.objects.create(name=name, kind=kind, business=business, base_unit=Unit.objects.get(symbol='kg'))


def entry(flock, days_ago=1, **kw):
    kw = {'eggs': 800, 'feed_kg': 100} | kw
    return DailyEntry.objects.create(flock=flock, date=TODAY - days_ago * DAY, **kw)


# ─── 1. flocks and farms are the owner's ───

def test_manager_cannot_place_edit_or_delete_flocks_or_farms(manager, owner, flock, farm):
    body = {'farm': farm.id, 'name': 'Batch-B', 'bird_count': 500, 'placement_date': str(TODAY)}
    assert manager.post('/api/layer/flocks/', body, format='json').status_code == 403
    assert manager.patch(f'/api/layer/flocks/{flock.id}/', {'name': 'x'}, format='json').status_code == 403
    assert manager.put(f'/api/layer/flocks/{flock.id}/', body, format='json').status_code == 403
    r = manager.delete(f'/api/layer/flocks/{flock.id}/')
    assert r.status_code == 403 and r.data['detail'] == 'Only the owner can do this.'
    assert manager.post('/api/layer/farms/', {'name': 'F2', 'code': 'L2'}, format='json').status_code == 403
    assert manager.patch(f'/api/layer/farms/{farm.id}/', {'name': 'x'}, format='json').status_code == 403
    assert manager.delete(f'/api/layer/farms/{farm.id}/').status_code == 403
    assert manager.get('/api/layer/flocks/').status_code == 200 and manager.get('/api/layer/farms/').status_code == 200
    assert owner.post('/api/layer/flocks/', body, format='json').status_code == 201
    assert owner.post('/api/layer/farms/', {'name': 'F2', 'code': 'L2'}, format='json').status_code == 201


def test_flock_status_is_not_writable_and_birds_lock_after_entries(owner, flock):
    r = owner.patch(f'/api/layer/flocks/{flock.id}/', {'status': 'CLOSED'}, format='json')
    flock.refresh_from_db()
    assert flock.status == 'ACTIVE' and flock.closed_on is None           # ignored; closing goes through /close/
    assert owner.patch(f'/api/layer/flocks/{flock.id}/', {'bird_count': 900}, format='json').status_code == 200
    entry(flock)
    r = owner.patch(f'/api/layer/flocks/{flock.id}/', {'bird_count': 800}, format='json')
    assert r.status_code == 400 and 'correct with deaths or culls' in str(r.data['bird_count'])
    assert owner.patch(f'/api/layer/flocks/{flock.id}/', {'bird_count': 900, 'name': 'Batch-A2'},
                       format='json').status_code == 200                  # same number is fine


def test_birds_lock_after_a_sale_or_shed_placement(owner, flock, farm, trader):
    create_bird_sale(flock=flock, party=trader, date=TODAY, birds=10, rate_basis='PER_BIRD', rate=100)
    assert owner.patch(f'/api/layer/flocks/{flock.id}/', {'bird_count': 800}, format='json').status_code == 400
    s = Shed.objects.create(farm=farm, name='S1')
    from layer_farm.models import FlockShed
    other = LayerFlock.objects.create(farm=farm, name='Batch-C', bird_count=100, placement_date=TODAY - DAY)
    FlockShed.objects.create(flock=other, shed=s, birds=100)
    assert owner.patch(f'/api/layer/flocks/{other.id}/', {'bird_count': 90}, format='json').status_code == 400


def test_flock_with_history_cannot_be_deleted(owner, flock, trader):
    empty = LayerFlock.objects.create(farm=flock.farm, name='Oops', bird_count=10, placement_date=TODAY)
    assert owner.delete(f'/api/layer/flocks/{empty.id}/').status_code == 204
    entry(flock)
    r = owner.delete(f'/api/layer/flocks/{flock.id}/')
    assert r.status_code == 400 and "can't be deleted" in str(r.data)
    DailyEntry.objects.all().delete()
    create_bird_sale(flock=flock, party=trader, date=TODAY, birds=10, rate_basis='PER_BIRD', rate=100)
    assert owner.delete(f'/api/layer/flocks/{flock.id}/').status_code == 400
    assert LayerFlock.objects.filter(id=flock.id).exists()


def test_flock_with_money_tagged_cannot_be_deleted(owner, flock, vendor):
    create_purchase(vendor=vendor, kind='CHICK', date=TODAY, qty=100, rate=30, flock=flock)
    assert owner.delete(f'/api/layer/flocks/{flock.id}/').status_code == 400


def test_farm_with_flocks_is_not_deleted(owner, flock):
    assert owner.delete(f'/api/layer/farms/{flock.farm_id}/').status_code == 400


# ─── 2. correcting a daily entry is checked like a new one ───

def patch(api, e, **kw):
    return api.patch(f'/api/layer/daily-entries/{e.id}/', kw, format='json')


def test_editing_an_entry_on_a_closed_flock_is_refused(owner, flock):
    e = entry(flock, mortality=0)
    LayerFlock.objects.filter(id=flock.id).update(status='CLOSED')
    r = patch(owner, e, eggs=700)
    assert r.status_code == 400 and 'closed' in str(r.data['flock'])


def test_editing_an_entry_checks_live_birds_with_its_own_losses_added_back(owner, flock):
    e = entry(flock, 2, eggs=500, mortality=10, culls=5)        # live now 985; 1000 with this entry's 15 added back
    assert patch(owner, e, eggs=1001).status_code == 400         # more eggs than birds
    assert patch(owner, e, eggs=1000).status_code == 200
    assert patch(owner, e, mortality=1000).status_code == 400    # 1000 + 5 culls > 1000 birds
    r = patch(owner, e, mortality=996)                           # 996 + 5 = 1001 > 1000
    assert r.status_code == 400 and 'cannot exceed live birds (1000)' in str(r.data['mortality'])
    assert patch(owner, e, mortality=995).status_code == 200     # 995 + 5 = all 1000 (own old 15 added back)


def test_editing_checks_per_shed(owner, farm, books):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    s1, s2 = Shed.objects.create(farm=farm, name='S1'), Shed.objects.create(farm=farm, name='S2')
    r = owner.post('/api/layer/flocks/', {'farm': farm.id, 'name': 'Split', 'bird_count': 100, 'placement_date': str(TODAY - 5 * DAY),
                                          'placements': [{'shed': s1.id, 'birds': 60}, {'shed': s2.id, 'birds': 40}]}, format='json')
    f = LayerFlock.objects.get(id=r.data['id'])
    e = DailyEntry.objects.create(flock=f, shed=s2, date=TODAY - DAY, eggs=30, mortality=5)
    assert patch(owner, e, eggs=41).status_code == 400            # shed 2 holds 40 hens (35 now + 5 added back)
    assert patch(owner, e, eggs=40).status_code == 200


def test_approved_change_request_goes_through_the_same_checks(owner, manager_user, flock):
    e = entry(flock, 5, eggs=500)                                  # outside the 3-day window
    m = client_for(manager_user)
    r = m.patch(f'/api/layer/daily-entries/{e.id}/', {'eggs': 5000, 'change_reason': 'typo'}, format='json')
    assert r.status_code == 400                                    # shown at once, not queued
    cr = ChangeRequest.objects.create(app='layer', model='LayerDailyEntry', action='update', object_id=e.id,
                                      record_date=e.date, payload={'eggs': 5000}, subject='Batch-A', subject_id=flock.id,
                                      before={}, reason='typo', requested_by=manager_user)
    r = owner.post(f'/api/change-requests/{cr.id}/approve/', {'note': ''}, format='json')
    assert r.status_code == 400                                    # applying it fails the live-birds check
    e.refresh_from_db()
    assert e.eggs == 500
    LayerFlock.objects.filter(id=flock.id).update(status='CLOSED')
    cr2 = ChangeRequest.objects.create(app='layer', model='LayerDailyEntry', action='update', object_id=e.id,
                                       record_date=e.date, payload={'eggs': 510}, subject='Batch-A', subject_id=flock.id,
                                       before={}, reason='typo', requested_by=manager_user)
    assert owner.post(f'/api/change-requests/{cr2.id}/approve/', {'note': ''}, format='json').status_code == 400
    e.refresh_from_db()
    assert e.eggs == 500


# ─── 3. grades ───

@pytest.fixture
def grading(db):
    AppSetting.objects.update_or_create(key='layer_egg_grading', defaults={'value': True})
    return {g.name: g for g in EggGrade.objects.all()}


def graded_entry(owner, flock, grades, **kw):
    data = {'flock': flock.id, 'date': str(TODAY), 'broken': 10, 'feed_kg': '100', 'grades': grades} | kw
    r = owner.post('/api/layer/daily-entries/', data, format='json')
    assert r.status_code == 201, r.data
    return DailyEntry.objects.get(id=r.data['id'])


def test_graded_day_refuses_eggs_or_broken_without_grades(owner, flock, grading):
    L = grading['Large']
    e = graded_entry(owner, flock, {str(L.id): 500})
    for kw in ({'eggs': 600}, {'broken': 20}):
        r = patch(owner, e, **kw)
        assert r.status_code == 400 and 'This day is graded' in str(r.data['grades'])
    assert patch(owner, e, eggs=510, broken=10).status_code == 200      # unchanged values are fine
    assert patch(owner, e, feed_kg='101').status_code == 200
    assert patch(owner, e, broken=20, grades={str(L.id): 500}).status_code == 200
    e.refresh_from_db()
    assert e.eggs == 520 and flock.egg_stock_by_grade() == {L.id: 500}


def test_retired_grade_stays_valid_on_its_own_entry(owner, flock, grading):
    L, M = grading['Large'], grading['Medium']
    e = graded_entry(owner, flock, {str(L.id): 500})
    EggGrade.objects.filter(id=L.id).update(active=False)
    r = patch(owner, e, grades={str(L.id): 480})
    assert r.status_code == 200, r.data
    r = patch(owner, e, grades={str(L.id): 480, str(M.id): 10})
    assert r.status_code == 200
    EggGrade.objects.filter(id=M.id).update(active=False)
    other = graded_entry(owner, flock, {str(grading['Small'].id): 50}, date=str(TODAY - DAY))
    r = patch(owner, other, grades={str(M.id): 50})                      # a NEW retired grade is still refused
    assert r.status_code == 400 and 'retired' in str(r.data['grades'])


# ─── 4. shed and flock counts ───

def test_bird_sale_is_checked_against_the_flocks_own_count(flock, trader, farm):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    s = Shed.objects.create(farm=farm, name='S1')
    from layer_farm.models import FlockShed
    FlockShed.objects.create(flock=flock, shed=s, birds=1000)
    # the shed says 1000, but deaths entered without a shed leave the flock lower
    DailyEntry.objects.create(flock=flock, date=TODAY - DAY, eggs=0, mortality=300)
    assert flock.live_birds == 700 and flock.shed_birds()[s.id] == 1000
    with pytest.raises(ValidationError, match='Only 700 birds'):
        create_bird_sale(flock=flock, party=trader, date=TODAY, birds=800, rate_basis='PER_BIRD', rate=100, shed=s)
    assert not BirdSale.objects.exists()


def test_single_shed_flock_sale_uses_that_shed(flock, trader, farm):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    s = Shed.objects.create(farm=farm, name='S1')
    from layer_farm.models import FlockShed
    FlockShed.objects.create(flock=flock, shed=s, birds=1000)
    sale = create_bird_sale(flock=flock, party=trader, date=TODAY, birds=50, rate_basis='PER_BIRD', rate=100)
    assert sale.shed_id == s.id


def test_shed_transfer_cannot_be_deleted_if_it_leaves_a_shed_negative(owner, flock, farm):
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    a, b = Shed.objects.create(farm=farm, name='A'), Shed.objects.create(farm=farm, name='B')
    from layer_farm.models import FlockShed
    FlockShed.objects.create(flock=flock, shed=a, birds=1000)
    t = ShedTransfer.objects.create(flock=flock, from_shed=a, to_shed=b, date=TODAY - 5 * DAY, birds=100)
    DailyEntry.objects.create(flock=flock, shed=b, date=TODAY - DAY, eggs=0, mortality=60)     # B now holds 40
    r = owner.delete(f'/api/layer/shed-transfers/{t.id}/')
    assert r.status_code == 400 and ShedTransfer.objects.filter(id=t.id).exists()
    DailyEntry.objects.all().delete()
    assert owner.delete(f'/api/layer/shed-transfers/{t.id}/').status_code == 204


def test_shed_with_transfers_out_or_sales_is_not_deleted(owner, flock, farm, trader):
    a, b = Shed.objects.create(farm=farm, name='A'), Shed.objects.create(farm=farm, name='B')
    ShedTransfer.objects.create(flock=flock, from_shed=a, to_shed=b, date=TODAY - DAY, birds=10)
    assert owner.delete(f'/api/layer/sheds/{a.id}/').status_code == 400
    c = Shed.objects.create(farm=farm, name='C')
    AppSetting.objects.create(key='layer_track_by_shed', value=True)
    from layer_farm.models import FlockShed
    FlockShed.objects.create(flock=flock, shed=c, birds=1000)
    create_bird_sale(flock=flock, party=trader, date=TODAY, birds=5, rate_basis='PER_BIRD', rate=10, shed=c)
    FlockShed.objects.filter(shed=c).delete()
    assert owner.delete(f'/api/layer/sheds/{c.id}/').status_code == 400


# ─── 5. Layer parties and items only ───

def test_layer_sale_cannot_go_to_a_chicken_center_customer(owner, flock, books):
    cc = Party.objects.create(name='Shop', business='chicken_center', control_account=Account.objects.get(code='DEBTORS'))
    entry(flock)
    r = owner.post('/api/layer/egg-sales/', {'party': cc.id, 'flock': flock.id, 'date': str(TODAY), 'trays': 1,
                                              'rate_per_tray': '150'}, format='json')
    assert r.status_code == 400 and 'Not a Layer party' in r.data['error']
    assert not EggSale.objects.exists()


def test_layer_purchase_needs_a_layer_item(owner, vendor):
    foreign = item('Maize', business='chicken_center')
    r = owner.post('/api/layer/purchases/', {'vendor': vendor.id, 'kind': 'RAW', 'item': foreign.id, 'date': str(TODAY),
                                              'qty': 10, 'rate': 20}, format='json')
    assert r.status_code == 400 and 'Not a Layer item' in r.data['error']


# ─── 6 & 7. feed batches ───

def make_batch(vendor, kg=100, cost=1000, day=TODAY):
    raw, feed = item('Maize'), item('Layer mash', 'FINISHED')
    create_purchase(vendor=vendor, kind='RAW', date=day, qty=kg, rate=cost / kg, item=raw)
    return create_feed_batch(date=day, feed_item=feed, output_kg=kg, inputs=[{'item': raw, 'qty_kg': kg, 'cost': cost}]), feed


def test_feed_cost_ignores_reversed_batches(vendor):
    b, feed = make_batch(vendor, 100, 1000)                       # 10 / kg
    raw = b.inputs.get().item
    create_purchase(vendor=vendor, kind='RAW', date=TODAY, qty=100, rate=50, item=raw)
    b2 = create_feed_batch(date=TODAY, feed_item=feed, output_kg=100, inputs=[{'item': raw, 'qty_kg': 100, 'cost': 5000}])
    assert feed_batch_cost(feed) == Decimal('30.0000')
    reverse_transaction(b2.voucher)
    assert feed_batch_cost(feed) == Decimal('10.0000')


def test_cannot_reverse_a_feed_batch_whose_feed_went_to_flocks(owner, vendor, flock):
    b, feed = make_batch(vendor, 100, 1000)
    send_feed_to_flock(flock=flock, feed_item=feed, date=TODAY, qty_kg=30)
    r = owner.post(f'/api/layer/reverse/feed-batch/{b.id}/')
    assert r.status_code == 400 and '30 kg of this batch has gone to flocks' in r.data['error']
    b.refresh_from_db()
    assert not b.voucher.is_reversed
    ftf = flock.feed_transfers.get()
    assert owner.post(f'/api/layer/reverse/feed-to-flock/{ftf.id}/').status_code == 200
    assert owner.post(f'/api/layer/reverse/feed-batch/{b.id}/').status_code == 200


# ─── 8. sales and costs on closed flocks and wrong dates ───

def test_costs_refused_on_closed_flocks_and_wrong_dates(flock, vendor, trader):
    b, feed = make_batch(vendor, 100, 1000)
    med = item('Tonic')
    create_purchase(vendor=vendor, kind='MEDICINE', date=TODAY, qty=5, rate=10, item=med)
    LayerFlock.objects.filter(id=flock.id).update(status='CLOSED')
    flock.refresh_from_db()
    with pytest.raises(ValidationError, match='closed'):
        send_feed_to_flock(flock=flock, feed_item=feed, date=TODAY, qty_kg=10)
    with pytest.raises(ValidationError, match='closed'):
        apply_to_flock(flock=flock, kind='MEDICINE', date=TODAY, amount=50, item=med, qty=1)
    with pytest.raises(ValidationError, match='closed'):
        create_expense(date=TODAY, account_code='LABOUR', amount=100, flock=flock)
    LayerFlock.objects.filter(id=flock.id).update(status='ACTIVE')
    flock.refresh_from_db()
    for fn in (lambda d: send_feed_to_flock(flock=flock, feed_item=feed, date=d, qty_kg=10),
               lambda d: apply_to_flock(flock=flock, kind='MEDICINE', date=d, amount=50),
               lambda d: create_expense(date=d, account_code='LABOUR', amount=100, flock=flock),
               lambda d: create_expense(date=d, account_code='LABOUR', amount=100)):
        with pytest.raises(ValidationError, match='future'):
            fn(TODAY + DAY)
    with pytest.raises(ValidationError, match='before the flock was placed'):
        send_feed_to_flock(flock=flock, feed_item=feed, date=flock.placement_date - DAY, qty_kg=10)


def test_split_expense_only_charges_active_flocks_already_placed(flock, farm):
    closed = LayerFlock.objects.create(farm=farm, name='Old', bird_count=1000, placement_date=TODAY - 60 * DAY, status='CLOSED')
    later = LayerFlock.objects.create(farm=farm, name='New', bird_count=1000, placement_date=TODAY - DAY)
    create_expense(date=TODAY - 5 * DAY, account_code='LABOUR', amount=100)
    assert flock.total_cost == Decimal('100') and closed.total_cost == 0 and later.total_cost == 0


def test_egg_sale_dates_and_closed_flock_leftover_eggs(flock, trader):
    entry(flock, 3, eggs=900, broken=0)
    with pytest.raises(ValidationError, match='future'):
        create_egg_sale(party=trader, flock=flock, date=TODAY + DAY, trays=1, rate_per_tray=150)
    with pytest.raises(ValidationError, match='before the flock was placed'):
        create_egg_sale(party=trader, flock=flock, date=flock.placement_date - DAY, trays=1, rate_per_tray=150)
    LayerFlock.objects.filter(id=flock.id).update(status='CLOSED')
    flock.refresh_from_db()
    s = create_egg_sale(party=trader, flock=flock, date=TODAY, trays=2, rate_per_tray=150)    # eggs can be sold after close
    assert s.amount == Decimal('300.00')
    with pytest.raises(ValidationError, match='Only'):
        create_egg_sale(party=trader, flock=flock, date=TODAY, trays=30, rate_per_tray=150)


# ─── 9. bad numbers are a 400, never a 500 ───

@pytest.mark.parametrize('url, body', [
    ('purchases', {'kind': 'CHICK', 'qty': '1,000', 'rate': 30}),
    ('egg-sales', {'trays': '1,000', 'rate_per_tray': '150'}),
    ('bird-sales', {'birds': '1,000', 'rate_basis': 'PER_BIRD', 'rate': 100}),
    ('collections', {'amount': '1,000'}),
    ('payments', {'amount': 'abc'}),
    ('expenses', {'account_code': 'LABOUR', 'amount': '1,000'}),
    ('feed-to-flock', {'qty_kg': '1,0', 'feed_item': 0}),
    ('applications', {'kind': 'MEDICINE', 'amount': '1,000'}),
    ('feed-batches', {'output_kg': '1,000', 'inputs': [], 'feed_item': 0}),
    ('opening/party', {'amount': '1,000'}),
    ('opening/cash', {'account_code': 'CASH', 'amount': '1,000'}),
])
def test_bad_numbers_are_a_400(owner, flock, trader, vendor, url, body):
    feed = item('Mash', 'FINISHED')
    body = {'party': trader.id, 'vendor': vendor.id, 'flock': flock.id, 'date': str(TODAY)} | body
    if body.get('feed_item') == 0:
        body['feed_item'] = feed.id
    if url == 'payments':
        body['party'] = vendor.id
    r = owner.post(f'/api/layer/{url}/', body, format='json')
    assert r.status_code == 400, (url, r.status_code, r.content[:200])
    assert r.data['error'] == 'Check the numbers entered.'


# ─── 10. stocked purchases need an item ───

@pytest.mark.parametrize('kind', ['RAW', 'PREMIX', 'MEDICINE', 'VACCINE'])
def test_stocked_purchase_without_item_refused(owner, vendor, kind):
    r = owner.post('/api/layer/purchases/', {'vendor': vendor.id, 'kind': kind, 'date': str(TODAY), 'qty': 10, 'rate': 20}, format='json')
    assert r.status_code == 400 and "Pick the item" in r.data['error']


# ─── 12. alerts, shed delete ───

def test_deaths_alert_counts_culls_too(flock):
    from layer_farm.alerts import alerts_for
    for i in range(5, 1, -1):
        entry(flock, i, eggs=850)
    entry(flock, 1, eggs=850, mortality=0, culls=3)             # 3 culled of 1000 = 0.3%  > default 0.1%
    out = [a for a in alerts_for(flock, TODAY) if a['kind'] == 'deaths']
    assert len(out) == 1 and '3 birds lost' in out[0]['message'] and '0 died + 3 culled' in out[0]['message']


# ─── 13. is_reversed on every list ───

def test_lists_say_when_a_record_is_reversed(owner, flock, vendor, trader):
    b, feed = make_batch(vendor, 100, 1000)
    send_feed_to_flock(flock=flock, feed_item=feed, date=TODAY, qty_kg=10)
    apply_to_flock(flock=flock, kind='MEDICINE', date=TODAY, amount=50)
    from layer_farm.services import create_collection, create_payment
    create_collection(party=trader, date=TODAY, amount=100)
    create_payment(party=vendor, date=TODAY, amount=100)
    create_expense(date=TODAY, account_code='LABOUR', amount=100)
    for kind, url in (('feed-to-flock', 'feed-to-flock'), ('application', 'applications'), ('collection', 'collections'),
                      ('payment', 'payments'), ('expense', 'expenses')):
        rows = owner.get(f'/api/layer/{url}/').data
        assert rows and all(r['is_reversed'] is False for r in rows), url
        assert owner.post(f'/api/layer/reverse/{kind}/{rows[0]["id"]}/').status_code == 200, kind
        assert owner.get(f'/api/layer/{url}/').data[0]['is_reversed'] is True, url


def test_track_by_shed_cant_go_off_while_a_flock_is_split(db, admin_user):
    """Review fix 4c: with a flock split across sheds, turning the switch off is refused."""
    from rest_framework.test import APIClient
    from rest_framework_simplejwt.tokens import RefreshToken
    from core.models import AppSetting
    from layer_farm.models import FlockShed, LayerFarm, LayerFlock, Shed
    owner = APIClient()
    owner.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(admin_user).access_token}')
    assert owner.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': True}, format='json').status_code == 200
    farm = LayerFarm.objects.create(name='L', code='LX')
    f = LayerFlock.objects.create(farm=farm, name='Split', bird_count=1000, placement_date='2026-01-01')
    for name in ('S1', 'S2'):
        FlockShed.objects.create(flock=f, shed=Shed.objects.create(farm=farm, name=name), birds=500)
    r = owner.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': False}, format='json')
    assert r.status_code == 400 and 'Split is split across sheds' in r.data['layer_track_by_shed']
    assert AppSetting.objects.get(key='layer_track_by_shed').value is True
    f.status = 'CLOSED'
    f.save()
    assert owner.put('/api/settings/rules/?app=layer', {'layer_track_by_shed': False}, format='json').status_code == 200
