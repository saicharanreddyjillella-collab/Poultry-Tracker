"""The flock report: one flock (or a farm) on any date, to date and for a period. The figures are
worked out by hand from the small story in `story`."""
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party
from accounting.services.ledger import cost_centre_report
from core.models import AppRole, AppSetting, UserProfile
from inventory.models import Item, Unit
from invoicing.models import Invoice
from invoicing.services import create_credit_note, create_invoice
from layer_farm.models import (DailyEntry, DailyEntryGrade, EggGrade, FlockShed, LayerFarm, LayerFlock, Shed,
                               ShedTransfer)
from layer_farm.services.core import flock_centre
from layer_farm.services import (apply_to_flock, create_bird_sale, create_collection, create_egg_sale,
                                 create_expense, create_feed_batch, create_purchase,
                                 reverse_transaction, send_feed_to_flock)

TODAY = timezone.localdate()
DAY = timezone.timedelta(days=1)


def ago(n):
    return TODAY - n * DAY


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def owner(admin_user):
    return client_for(admin_user)


def make_user(name, app=None):
    u = User.objects.create_user(name, password='Pass-word-2026')
    UserProfile.objects.create(user=u, role='staff')
    if app:
        AppRole.objects.create(user=u, app=app, role='manager')
    return client_for(u)


def party(name, kind='CUSTOMER'):
    return Party.objects.create(name=name, business='layer', party_type=kind,
                                control_account=Account.objects.get(code='DEBTORS' if kind == 'CUSTOMER' else 'CREDITORS'))


@pytest.fixture
def story(db):
    """Batch-A (1000 birds) and Batch-B (500), both placed 40 days ago."""
    call_command('seed_accounts', verbosity=0)
    call_command('seed_units', verbosity=0)
    farm = LayerFarm.objects.create(name='Sai Ram Layers', code='L1')
    a = LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, placement_date=ago(40))
    b = LayerFlock.objects.create(farm=farm, name='Batch-B', bird_count=500, placement_date=ago(40))
    vendor, t1, t2 = party('Supplier', 'SUPPLIER'), party('Trader One'), party('Trader Two')

    # costs: chicks 30,000 · feed 4,000 + 2,000 · medicine 500 · labour 1,000 · transport 300 ·
    # electricity 1,500 shared 1000:500 while both flocks are full
    create_purchase(vendor=vendor, kind='CHICK', date=ago(39), qty=1000, rate=30, flock=a)
    kg = Unit.objects.get(symbol='kg')
    maize = Item.objects.create(name='Maize', business='layer', kind='RAW', base_unit=kg)
    mash = Item.objects.create(name='Layer mash', business='layer', kind='FINISHED', base_unit=kg)
    create_purchase(vendor=vendor, kind='RAW', date=ago(20), qty=1000, rate=20, item=maize)
    create_feed_batch(date=ago(15), feed_item=mash, output_kg=1000,
                      inputs=[{'item': maize, 'qty_kg': 1000, 'cost': 20000}])
    send_feed_to_flock(flock=a, feed_item=mash, date=ago(10), qty_kg=200)
    send_feed_to_flock(flock=a, feed_item=mash, date=ago(3), qty_kg=100)
    apply_to_flock(flock=a, kind='VACCINE', date=ago(9), amount=500)
    create_expense(date=ago(8), account_code='LABOUR', amount=1000, flock=a)
    create_expense(date=ago(8), account_code='TRANSPORT', amount=300, flock=a)
    create_expense(date=ago(7), account_code='ELECTRICITY', amount=1500)

    # production: a rearing day, then two laying days; 10 die and 5 are culled
    DailyEntry.objects.create(flock=a, date=ago(12), eggs=0, feed_kg=50)
    DailyEntry.objects.create(flock=a, date=ago(5), eggs=800, broken=10, feed_kg=100, mortality=10)
    DailyEntry.objects.create(flock=a, date=ago(2), eggs=900, feed_kg=100, culls=5)
    DailyEntry.objects.create(flock=b, date=ago(2), eggs=100)

    # sales: Trader One 10 trays at 200 (pays 1,500), Trader Two 20 trays at 180, 100 spent hens at
    # 100 to Trader One, 700 of manure to Trader Two, and a sale that is then undone
    create_egg_sale(party=t1, flock=a, date=ago(4), trays=10, rate_per_tray=200)
    create_egg_sale(party=t2, flock=a, date=ago(1), trays=20, rate_per_tray=180)
    create_collection(party=t1, date=ago(1), amount=1500)
    create_bird_sale(flock=a, party=t1, date=TODAY, birds=100, rate_basis='PER_BIRD', rate=100)
    create_invoice(kind='SALE', business='layer', party=t2, date=ago(1),
                   lines=[{'description': 'Manure', 'qty': 1, 'rate': 700, 'account': 'MANURESALES',
                           'cost_centre': flock_centre(a)}])
    undone = create_egg_sale(party=t2, flock=a, date=ago(1), trays=5, rate_per_tray=200)
    reverse_transaction(undone.voucher)
    return {'farm': farm, 'a': a, 'b': b, 't1': t1, 't2': t2}


def get(client, flock, query=''):
    r = client.get(f'/api/layer/flocks/{flock.id}/report/{query}')
    assert r.status_code == 200, r.content
    return r.json()


def test_to_date_figures(owner, story):
    d = get(owner, story['a'])
    c = d['to_date']
    assert d['flock']['phase'] == 'Laying' and (d['flock']['age_weeks'], d['flock']['age_days_over']) == (5, 5)
    assert c['birds'] == {'placed': 1000, 'died': 10, 'culled': 5, 'sold': 100, 'alive': 885, 'mortality_pct': 1.0}
    e = c['eggs']
    assert (e['laid'], e['broken'], e['sold'], e['in_stock'], e['per_hen_housed']) == (1700, 10, 900, 790, 1.7)
    assert e['hen_day_pct'] == round(1700 / (990 + 985) * 100, 1)          # from the day laying began
    assert c['feed'] == {'kg': 250.0, 'per_bird_day_g': round(250000 / (1000 + 990 + 985), 1),
                         'per_dozen_kg': round(250 * 12 / 1700, 3)}
    totals = {k: v['total'] for k, v in c['costs'].items()}
    assert totals == {'chicks': 30000, 'feed': 6000, 'medicine': 500, 'labour': 1000, 'shed_share': 1000,
                      'other': 300, 'total': 38800}
    assert c['costs']['chicks'] == {'total': 30000, 'per_bird': 30, 'per_egg': 17.65}
    i = c['income']
    assert (i['eggs'], i['hens'], i['manure'], i['billed']) == (5600, 10000, 700, 16300)
    assert (i['egg_rate_per_tray'], i['egg_rate_per_egg']) == (186.67, 6.2222)
    # 790 eggs in stock: cost 22.82 an egg, but they sold at 5,600 ÷ 900 = 6.22 in the last four weeks → 4,915.56
    assert (i['stock_value'], i['earned'], i['received']) == (4915.56, 21215.56, 1500)
    s = c['standing']
    assert (s['profit'], s['profit_with_stock'], s['tied_up']) == (-22500, -17584.44, 37300)
    assert (s['cost_per_egg'], s['sale_rate_per_egg']) == (22.8235, 6.2222)
    assert (s['break_even_per_egg'], s['break_even_per_tray']) == (16.5294, 495.88)


def test_profit_is_the_flocks_row_in_the_books(owner, story):
    rows = {r['name']: r for r in cost_centre_report('layer')['rows']}
    for name, flock in (('Batch-A', story['a']), ('Batch-B', story['b'])):
        assert Decimal(str(get(owner, flock)['to_date']['standing']['profit'])) == rows[name]['profit']


def test_who_still_owes_and_payback(owner, story):
    d = get(owner, story['a'])
    assert [(r['name'], r['total'], r['0_30'], r['61_plus']) for r in d['due']] == \
        [('Trader One', 10500, 10500, 0), ('Trader Two', 4300, 4300, 0)]
    assert d['due_total'] == 14800 and d['to_date']['income']['billed'] - d['to_date']['income']['received'] == 14800
    # short by 22,500; the last four weeks took in 7,500 more than they cost → 12 more weeks
    assert d['payback'] == {'status': 'weeks', 'weeks': 12}
    create_bird_sale(flock=story['a'], party=story['t1'], date=TODAY, birds=700, rate_basis='PER_BIRD', rate=100)
    assert get(owner, story['a'])['payback'] == {'status': 'paid', 'date': str(TODAY), 'week': 5}


def test_period_column(owner, story):
    d = get(owner, story['a'], f'?from={ago(4)}')
    assert d['period_dates'] == {'from': str(ago(4)), 'to': str(TODAY)}
    c = d['period']
    # one daily entry (900 eggs, 5 culls), the second feed transfer, all the sales
    assert c['birds'] == {'placed': 1000, 'died': 0, 'culled': 5, 'sold': 100, 'alive': 885, 'mortality_pct': 0.0}
    assert (c['eggs']['laid'], c['eggs']['sold'], c['eggs']['in_stock']) == (900, 900, 790)
    assert {k: v['total'] for k, v in c['costs'].items() if v['total']} == {'feed': 2000, 'total': 2000}
    assert (c['income']['billed'], c['income']['received'], c['standing']['profit']) == (16300, 1500, 14300)
    assert c['income']['stock_value'] is None and c['income']['earned'] is None
    assert c['standing']['profit_with_stock'] is None and c['standing']['tied_up'] is None


def test_an_earlier_report_date_leaves_later_things_out(owner, story):
    d = get(owner, story['a'], f'?as_of={ago(5)}')
    c = d['to_date']
    assert c['birds']['alive'] == 990 and c['birds']['sold'] == 0 and c['eggs']['laid'] == 800
    assert c['income']['billed'] == 0 and d['due'] == []
    assert c['costs']['feed']['total'] == 4000
    # no sales in the last four weeks yet, so the 790 eggs in stock are valued at cost: 36,800 × 790 ÷ 800
    assert (c['eggs']['in_stock'], c['income']['stock_value']) == (790, 36340)
    assert d['payback'] == {'status': 'not'}
    # before the first egg the flock is still rearing
    assert get(owner, story['a'], f'?as_of={ago(11)}')['flock']['phase'] == 'Rearing'


def test_a_line_opens_to_its_entries(owner, story):
    a = story['a']
    for line, amounts in (('feed', [4000, 2000]), ('shed_share', [1000]), ('labour', [1000]),
                          ('eggs', [2000, 3600])):
        r = owner.get(f'/api/layer/flocks/{a.id}/report/entries/?line={line}')
        assert r.status_code == 200 and sorted(x['amount'] for x in r.json()) == sorted(amounts), line
    period = owner.get(f'/api/layer/flocks/{a.id}/report/entries/?line=feed&from={ago(4)}').json()
    assert [x['amount'] for x in period] == [2000]
    assert owner.get(f'/api/layer/flocks/{a.id}/report/entries/?line=bogus').status_code == 400


def test_farm_report_adds_up_its_flocks(owner, story):
    r = owner.get('/api/layer/report/farm/')
    assert r.status_code == 200
    d = r.json()
    c = d['to_date']
    assert (c['birds']['placed'], c['eggs']['laid'], c['costs']['total']['total']) == (1500, 1800, 39300)
    assert c['birds']['mortality_pct'] == round(10 / 1500 * 100, 2)        # from the sums, not an average
    assert c['eggs']['per_hen_housed'] == 1.2
    assert [(f['name'], f['cost'], f['profit']) for f in d['flocks']] == \
        [('Batch-A', 38800, -22500), ('Batch-B', 500, -500)]
    assert c['standing']['profit'] == -23000 and d['due_total'] == 14800
    one = owner.get(f'/api/layer/report/farm/?farm={story["farm"].id}').json()
    assert one['farm']['name'] == 'Sai Ram Layers' and one['to_date'] == c
    shed = owner.get('/api/layer/report/farm/entries/?line=shed_share').json()
    assert sorted((x['flock'], x['amount']) for x in shed) == [('Batch-A', 1000), ('Batch-B', 500)]
    empty = LayerFarm.objects.create(name='New farm', code='L2')
    e = owner.get(f'/api/layer/report/farm/?farm={empty.id}&from={ago(4)}').json()
    assert e['flocks'] == [] and e['to_date']['costs']['total']['total'] == 0 and e['payback'] == {'status': 'none'}
    assert owner.get('/api/layer/report/farm/?farm=abc').status_code == 404


def test_sheds_and_grades(owner, story):
    """With both switches on: birds, eggs and feed by shed (moves and deaths counted), eggs by grade."""
    for key in ('layer_track_by_shed', 'layer_egg_grading'):
        AppSetting.objects.update_or_create(key=key, defaults={'value': True})
    c = LayerFlock.objects.create(farm=story['farm'], name='Batch-C', bird_count=300, placement_date=ago(20))
    one, two = (Shed.objects.create(farm=story['farm'], name=n) for n in ('Shed 1', 'Shed 2'))
    FlockShed.objects.create(flock=c, shed=one, birds=200)
    FlockShed.objects.create(flock=c, shed=two, birds=100)
    ShedTransfer.objects.create(flock=c, from_shed=one, to_shed=two, date=ago(6), birds=50)
    large, small = (EggGrade.objects.get_or_create(name=n, defaults={'sort_order': i})[0]
                    for i, n in ((1, 'Large'), (3, 'Small')))
    for day, shed, eggs, died in ((5, one, 120, 0), (5, two, 135, 0), (2, one, 130, 10), (2, two, 140, 0)):
        e = DailyEntry.objects.create(flock=c, shed=shed, date=ago(day), eggs=eggs, feed_kg=15, mortality=died)
        DailyEntryGrade.objects.create(entry=e, grade=large, eggs=eggs - 20)
        DailyEntryGrade.objects.create(entry=e, grade=small, eggs=20)

    d = get(owner, c, f'?from={ago(3)}')
    assert d['flock']['sheds'] == ['Shed 1', 'Shed 2']
    assert [(g['name'], g['eggs']) for g in d['to_date']['eggs']['by_grade']] == [('Large', 445), ('Small', 80)]
    assert [(g['name'], g['eggs']) for g in d['period']['eggs']['by_grade']] == [('Large', 230), ('Small', 40)]
    first, second = d['sheds']
    assert (first['alive'], first['to_date']['eggs'], first['period']['eggs']) == (140, 250, 130)
    assert (second['alive'], second['to_date']['eggs'], second['to_date']['feed_kg']) == (150, 275, 30.0)
    assert first['to_date']['hen_day_pct'] == round(250 / (150 + 140) * 100, 1)
    # a day entered without a split keeps the grade rows adding up to the good eggs laid
    DailyEntry.objects.create(flock=c, shed=one, date=ago(1), eggs=110, broken=10)
    rows = get(owner, c)['to_date']['eggs']['by_grade']
    assert [(g['name'], g['eggs']) for g in rows] == [('Large', 445), ('Small', 80), ('Not graded', 100)]
    # before the move the birds were still in the first shed
    early = get(owner, c, f'?as_of={ago(7)}')
    assert [s['alive'] for s in early['sheds']] == [200, 100]


def test_birds_not_yet_placed_are_not_alive(owner, story):
    LayerFlock.objects.create(farm=story['farm'], name='Batch-New', bird_count=200, placement_date=ago(1))
    d = owner.get(f'/api/layer/report/farm/?from={ago(20)}&to={ago(10)}').json()
    assert (d['period']['birds']['placed'], d['period']['birds']['alive']) == (1500, 1500)
    assert d['to_date']['birds']['placed'] == 1700


def test_payback_on_a_date_before_the_flock_closed(owner, story):
    a = story['a']
    create_invoice(kind='SALE', business='layer', party=story['t2'], date=ago(1),
                   lines=[{'description': 'Manure', 'qty': 1, 'rate': 5000, 'account': 'MANURESALES',
                           'cost_centre': flock_centre(a)}])
    a.status, a.closed_on = 'CLOSED', TODAY
    a.save()
    assert get(owner, a)['payback'] == {'status': 'not'}                  # closed and still short
    earlier = get(owner, a, f'?as_of={ago(1)}')
    assert earlier['flock']['status'] == 'ACTIVE'
    # yesterday: 27,500 short; the last four weeks took in 2,500 more than they cost → 44 weeks
    assert earlier['payback'] == {'status': 'weeks', 'weeks': 44}


@pytest.mark.parametrize('query, words', [
    (f'?as_of={TODAY + DAY}', 'future'),
    ('?as_of=12-12-2026', 'YYYY-MM-DD'),
    (f'?as_of={TODAY - 50 * DAY}', 'was placed on'),
    (f'?from={TODAY}&to={TODAY - DAY}', 'start on or before'),
    (f'?as_of={TODAY - DAY}&from={TODAY - 3 * DAY}&to={TODAY}', 'end on or before'),
])
def test_bad_dates_are_refused_in_plain_words(owner, story, query, words):
    r = owner.get(f'/api/layer/flocks/{story["a"].id}/report/{query}')
    assert r.status_code == 400 and words in str(r.json())


def test_who_may_read_it(story):
    a = story['a']
    manager, outsider = make_user('meena', 'layer'), make_user('other', 'chicken')
    for url in (f'/api/layer/flocks/{a.id}/report/', f'/api/layer/flocks/{a.id}/report/entries/?line=feed',
                '/api/layer/report/farm/', '/api/layer/report/farm/entries/?line=feed'):
        assert manager.get(url).status_code == 200
        assert outsider.get(url).status_code == 403
        assert APIClient().get(url).status_code == 401


def test_a_credit_note_lowers_income_and_what_is_due_but_not_money_received(owner, story):
    before = get(owner, story['a'])
    inv = Invoice.objects.get(party=story['t2'], total=3600)                  # Trader Two's 20 trays at 180
    create_credit_note(against=inv, date=TODAY, lines=[{'against_line': inv.lines.get().id, 'qty': 5}])   # 5 trays back
    after = get(owner, story['a'])
    b, a = before['to_date']['income'], after['to_date']['income']
    assert (a['billed'], a['received']) == (b['billed'] - 900, b['received'])
    assert a['eggs'] == b['eggs'] - 900 and a['earned'] == b['earned'] - 900
    assert after['due_total'] == before['due_total'] - 900
    assert after['to_date']['standing']['profit'] == before['to_date']['standing']['profit'] - 900
