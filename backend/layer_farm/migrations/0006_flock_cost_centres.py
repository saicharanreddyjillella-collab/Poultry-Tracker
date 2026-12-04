"""Every flock becomes a cost centre (C12), and the money already booked for a flock is tagged to it:
egg sales (income), chicks, feed, medicine and expenses (from the flock's cost lines). An expense
that was split across flocks is split into one line per flock — same voucher, same total."""
from collections import defaultdict
from decimal import Decimal

from django.db import migrations


def tag_history(apps, schema_editor):
    CostCentre = apps.get_model('accounting', 'CostCentre')
    Entry = apps.get_model('accounting', 'Entry')
    LayerFlock = apps.get_model('layer_farm', 'LayerFlock')
    FlockCost = apps.get_model('layer_farm', 'FlockCost')
    EggSale = apps.get_model('layer_farm', 'EggSale')

    centre = {}
    for f in LayerFlock.objects.all():
        c, _ = CostCentre.objects.get_or_create(
            source_module='layer.flock', source_ref=str(f.id),
            defaults={'name': f.name, 'kind': 'FLOCK', 'business': 'layer', 'active': f.status == 'ACTIVE'})
        centre[f.id] = c

    for s in EggSale.objects.exclude(voucher=None):
        Entry.objects.filter(voucher_id=s.voucher_id, account__code='EGGSALES', cost_centre=None) \
            .update(cost_centre=centre[s.flock_id])

    by_voucher = defaultdict(list)
    for fc in FlockCost.objects.exclude(voucher=None):
        by_voucher[fc.voucher_id].append(fc)
    for vid, costs in by_voucher.items():
        # the cost side: a debit on Flock Cost (WIP) or on an expense account
        lines = list(Entry.objects.filter(voucher_id=vid, debit__gt=0, cost_centre=None)
                     .filter(account__type__in=['EXPENSE', 'ASSET'])
                     .exclude(account__code__in=['CASH', 'BANK', 'UPI', 'DEBTORS']))
        if len(lines) != 1:
            continue                                    # nothing clear to tag; leave it untagged
        line = lines[0]
        total = sum((c.amount for c in costs), Decimal('0'))
        if len(costs) == 1 or total != line.debit:
            if len(costs) == 1:
                line.cost_centre = centre[costs[0].flock_id]
                line.save(update_fields=['cost_centre'])
            continue
        # split expense: one entry per flock, amounts from the flock cost lines
        per_flock = defaultdict(Decimal)
        for c in costs:
            per_flock[c.flock_id] += c.amount
        first = True
        for fid, amt in per_flock.items():
            if first:
                line.debit, line.cost_centre = amt, centre[fid]
                line.save(update_fields=['debit', 'cost_centre'])
                first = False
            else:
                Entry.objects.create(voucher_id=vid, account_id=line.account_id, party_id=line.party_id,
                                     debit=amt, credit=Decimal('0'), cost_centre=centre[fid])


class Migration(migrations.Migration):

    dependencies = [
        ("layer_farm", "0005_eggsale_invoice_purchase_invoice"),
        ("accounting", "0006_cost_centres"),
    ]

    operations = [migrations.RunPython(tag_history, migrations.RunPython.noop)]
