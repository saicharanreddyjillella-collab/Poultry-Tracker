"""Fixed dataset for the browser (end-to-end) test suite.

    DEBUG=True E2E_SEED=1 python manage.py seed_e2e

WIPES the database first, so it refuses to run unless DEBUG is on AND
E2E_SEED=1 is set — it can never run against a real deployment.

Everyone's password is E2E_PASSWORD below, except `newbie` (a supervisor whose
admin-set password must be changed at first login).
"""
import datetime
import os
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

E2E_PASSWORD = 'E2e-pass-2026!'
NEWBIE_PASSWORD = 'Temp-pass-2026'


class Command(BaseCommand):
    help = 'Wipe the database and load the fixed browser-test dataset (DEBUG + E2E_SEED=1 only).'

    def handle(self, *args, **options):
        if not settings.DEBUG or os.environ.get('E2E_SEED') != '1':
            raise CommandError('Refusing: seed_e2e wipes the database. Needs DEBUG=True and E2E_SEED=1.')

        call_command('flush', '--noinput', verbosity=0)

        from core.billing import generate_bill
        from core.models import (BillConfig, DailyEntry, Farm, FeedOrder, FeedRate, Flock,
                                 Hatchery, Medication, RegionLocation, Sale, UserProfile)

        def user(username, role, regions=(), first='', must_change=False, password=E2E_PASSWORD):
            make = User.objects.create_superuser if role == 'admin' else User.objects.create_user
            u = make(username=username, password=password, first_name=first)
            p = UserProfile.objects.create(user=u, role=role, assigned_regions=list(regions),
                                           must_change_password=must_change)
            return u, p

        today = datetime.date.today()
        BillConfig.get_active()
        from core.feedtypes import ensure_defaults
        ensure_defaults()
        for ft, rate in (('BPSC', '48'), ('BSC', '46'), ('BFP', '44')):
            FeedRate.objects.create(week_start_date=today - datetime.timedelta(days=today.weekday()),
                                    feed_type=ft, rate_per_kg=Decimal(rate))

        A1 = Farm.objects.create(farm_code='A1', name='Lakshmi Farm', owner_name='Ramesh', region='Zone-A',
                                 capacity=10000, pan='ABCPR1234A')
        A2 = Farm.objects.create(farm_code='A2', name='Ganga Farm', owner_name='Suresh', region='Zone-A',
                                 capacity=10000)
        A3 = Farm.objects.create(farm_code='A3', name='Krishna Farm', owner_name='Mahesh', region='Zone-A',
                                 capacity=10000)
        B1 = Farm.objects.create(farm_code='B1', name='Venkat Farm', owner_name='Venkat', region='Zone-B',
                                 capacity=10000)

        # Weather point for Zone-A only (Zone-B: the admin sets it in the heat-stress test).
        RegionLocation.objects.create(region='Zone-A', latitude=Decimal('17.38500'), longitude=Decimal('78.48670'))

        admin, _ = user('admin', 'admin', first='Sai')
        _, pa = user('sup_a', 'supervisor', ['Zone-A'], first='Ravi')
        _, pb = user('sup_b', 'supervisor', ['Zone-B'], first='Kiran')
        user('mill', 'plant', first='Mill')
        _, pn = user('newbie', 'supervisor', ['Zone-A'], first='Naveen', must_change=True,
                     password=NEWBIE_PASSWORD)
        for p in (pa, pb, pn):
            p.sync_farms_from_regions()

        def flock(farm, days_ago, chicks, status='active'):
            return Flock.objects.create(farm=farm, placement_date=today - datetime.timedelta(days=days_ago),
                                        chick_count=chicks, status=status)

        def delivered(farm, fl, bags, feed_type='BFP'):
            FeedOrder.objects.create(farm=farm, flock=fl, feed_type=feed_type, quantity_bags=bags, status='delivered')

        # A1: active flock with feed in stock (daily entries need stock).
        fa1 = flock(A1, 20, 5000)
        delivered(A1, fa1, 200)
        delivered(A1, fa1, 100, 'BSC')
        for d in range(1, 4):
            DailyEntry.objects.create(flock=fa1, date=fa1.placement_date + datetime.timedelta(days=d),
                                      mortality_count=3, feed_bags={'BFP': 5})
        Medication.objects.create(flock=fa1, name='Vitamin C', date=fa1.placement_date, cost=Decimal('800'))
        FeedOrder.objects.create(farm=A1, flock=fa1, feed_type='BFP', quantity_bags=40)       # pending

        # A2: closed and billed (settlement locked).
        fa2 = flock(A2, 70, 4000, status='closed')
        delivered(A2, fa2, 160)
        for d in range(1, 6):
            DailyEntry.objects.create(flock=fa2, date=fa2.placement_date + datetime.timedelta(days=d),
                                      mortality_count=4, feed_bags={'BFP': 30})
        Sale.objects.create(flock=fa2, date=fa2.placement_date + datetime.timedelta(days=40), bird_count=3980,
                            total_weight_kg=Decimal('8200'), rate_per_kg=Decimal('105'), trader_name='Balaji Traders')
        generate_bill(fa2, admin)

        # A3: active, all birds sold — ready to close and bill.
        fa3 = flock(A3, 42, 3000)
        delivered(A3, fa3, 120)
        for d in range(1, 6):
            DailyEntry.objects.create(flock=fa3, date=fa3.placement_date + datetime.timedelta(days=d),
                                      mortality_count=2, feed_bags={'BFP': 20})
        Sale.objects.create(flock=fa3, date=today - datetime.timedelta(days=1), bird_count=2990,
                            total_weight_kg=Decimal('6100'), rate_per_kg=Decimal('102'), trader_name='Sri Traders')

        # Hatcheries (chick quality): A1, A2 from Sri Venkateswara, A3 from Balaji, B1 not recorded.
        # QuerySet.update: A2 is already billed (locked), this is seed data, not an edit.
        sv = Hatchery.objects.create(name='Sri Venkateswara')
        bc = Hatchery.objects.create(name='Balaji Chicks')
        Flock.objects.filter(pk__in=[fa1.pk, fa2.pk]).update(hatchery=sv, doa_count=12, chick_weight_g=Decimal('41'))
        Flock.objects.filter(pk=fa3.pk).update(hatchery=bc, doa_count=30, chick_weight_g=Decimal('37'))

        # B1: another region's active flock + pending order.
        fb1 = flock(B1, 15, 6000)
        delivered(B1, fb1, 150)
        DailyEntry.objects.create(flock=fb1, date=fb1.placement_date + datetime.timedelta(days=1),
                                  mortality_count=5, feed_bags={'BFP': 6})
        FeedOrder.objects.create(farm=B1, flock=fb1, feed_type='BSC', quantity_bags=25)        # pending

        if self._seed_layer(admin, today):
            meena, _ = user('meena', 'staff', first='Meena')          # Layer Farm manager, no Feeds
            from core.models import AppRole
            AppRole.objects.create(user=meena, app='layer', role='manager')

        self.stdout.write(self.style.SUCCESS(
            f'E2E data loaded: farms A1 A2(billed) A3(ready to bill) B1; users admin sup_a sup_b mill newbie; '
            f'flocks A1={fa1.id} A2={fa2.id} A3={fa3.id} B1={fb1.id}'))

    def _seed_layer(self, admin, today):
        """Layer Farm (when installed): two laying flocks — Batch-A entered up to yesterday,
        Batch-B never entered — a closed flock, and an egg trader."""
        from django.apps import apps
        if not apps.is_installed('layer_farm'):
            return False
        call_command('seed_accounts', verbosity=0)
        # flush wiped the grades the migration made
        from layer_farm.models import EggGrade
        for i, name in enumerate(['Large', 'Medium', 'Small', 'Double yolk', 'Dirty'], start=1):
            EggGrade.objects.get_or_create(name=name, defaults={'sort_order': i})
        from accounting.models import Account, Party
        from layer_farm.models import DailyEntry as LayerEntry, LayerFarm, LayerFlock
        farm = LayerFarm.objects.create(name='Sai Ram Layers', code='SRL')
        a = LayerFlock.objects.create(farm=farm, name='Batch-A', bird_count=1000, created_by=admin,
                                      placement_date=today - datetime.timedelta(days=150))
        LayerFlock.objects.create(farm=farm, name='Batch-B', bird_count=500, created_by=admin,
                                  placement_date=today - datetime.timedelta(days=100))
        LayerFlock.objects.create(farm=farm, name='Batch-2025', bird_count=800, status='CLOSED', created_by=admin,
                                  placement_date=today - datetime.timedelta(days=600))
        for back in range(5, 0, -1):
            LayerEntry.objects.create(flock=a, date=today - datetime.timedelta(days=back), eggs=840 + back,
                                      broken=5, feed_kg=Decimal('112'), mortality=1, created_by=admin)
        Party.objects.create(name='Egg Trader', phone='', business='layer',
                             control_account=Account.objects.get(code='DEBTORS'))
        return True
