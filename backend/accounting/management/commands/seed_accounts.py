"""
Seed the built-in chart of accounts and businesses the apps registered (accounting.registry). Idempotent.
Run after migrating: python manage.py seed_accounts
"""
from django.core.management.base import BaseCommand

from accounting import registry
from accounting.group_defaults import create_groups
from accounting.models import Account, AccountGroup, Business
from accounting.services.groups import file_unfiled


class Command(BaseCommand):
    help = 'Seed default chart of accounts'

    def handle(self, *args, **opts):
        create_groups(AccountGroup)
        n = 0
        for code, name, atype, ctrl, biz in registry.ACCOUNTS:
            _, created = Account.objects.get_or_create(
                code=code,
                defaults={'name': name, 'type': atype, 'pnl_group': registry.pnl_group(code),
                          'is_party_control': ctrl, 'business': biz})
            n += 1 if created else 0
        file_unfiled()                                 # ledgers an old migration made before groups existed
        # Each business's settings row (the migration makes them; this brings back any that are missing).
        for code in registry.BUSINESS_CODES:
            Business.objects.get_or_create(code=code, defaults=registry.business_defaults(code))
        self.stdout.write(self.style.SUCCESS(
            f'Chart of accounts seeded ({n} new, {len(registry.ACCOUNTS)} total).'))
