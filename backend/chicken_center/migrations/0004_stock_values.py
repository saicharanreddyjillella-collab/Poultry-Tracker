"""Cost of chicken bought in so far (C11): each purchase movement takes what was paid."""
from django.db import migrations


def fill(apps, schema_editor):
    SM = apps.get_model('inventory', 'StockMovement')
    Purchase = apps.get_model('chicken_center', 'Purchase')
    for p in Purchase.objects.exclude(voucher=None):
        SM.objects.filter(voucher_id=p.voucher_id, item_id=p.item_id, type='PURCHASE_IN', value=0).update(value=p.amount)


class Migration(migrations.Migration):

    dependencies = [
        ("chicken_center", "0003_alter_sale_item_alter_sale_rate_per_kg_and_more"),
        ("inventory", "0003_valuation_and_counts"),
    ]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
