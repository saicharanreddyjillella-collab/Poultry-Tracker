"""Re-book past Layer stock use the way it is booked now, so the balance sheet has no negative
stock accounts:
- feed sent to a flock: Feed used by flocks (tagged to the flock) / Stock charged to flocks;
- medicine, vaccine, premix applied: Medicine … used by flocks / Stock charged to flocks;
- a feed batch: no money lines (only stock moved).
The flock tags, dates and amounts stay; the business's profit only changes by any milling
overhead a batch used to credit back (that cost now stays in expenses, and the feed in stock
carries its share through closing stock)."""
from django.db import migrations

REMAP = {
    'layer.feedtoflock': {'FLOCKWIP': 'FEEDUSED', 'FINSTOCK': 'STOCKUSED'},
    'layer.application': {'FLOCKWIP': 'MEDUSED', 'STOCK': 'STOCKUSED'},
}


def rebook(apps, schema_editor):
    Account = apps.get_model('accounting', 'Account')
    Entry = apps.get_model('accounting', 'Entry')
    acc = {a.code: a for a in Account.objects.filter(code__in=['FEEDUSED', 'MEDUSED', 'STOCKUSED'])}
    if len(acc) < 3:
        return                                       # no chart of accounts yet: nothing booked
    for module, codes in REMAP.items():
        for old, new in codes.items():
            Entry.objects.filter(voucher__source_module=module, account__code=old).update(account=acc[new])
    Entry.objects.filter(voucher__source_module='layer.feedbatch').delete()


class Migration(migrations.Migration):

    dependencies = [
        ("layer_farm", "0007_stock_values"),
        ("accounting", "0007_pnl_groups"),
    ]

    operations = [migrations.RunPython(rebook, migrations.RunPython.noop)]
