"""Fill in the cost of Layer stock already moved (C11), from the record that moved it: purchases
and supplier bills (what was paid), feed batches (made at batch cost, materials at their cost),
feed sent to flocks and medicine applied (the amount charged). Reversals mirror the original."""
import re

from django.db import migrations


def fill(apps, schema_editor):
    SM = apps.get_model('inventory', 'StockMovement')
    Purchase = apps.get_model('layer_farm', 'Purchase')
    FeedBatch = apps.get_model('layer_farm', 'FeedBatch')
    FeedBatchInput = apps.get_model('layer_farm', 'FeedBatchInput')
    FeedToFlock = apps.get_model('layer_farm', 'FeedToFlock')
    Application = apps.get_model('layer_farm', 'Application')
    InvoiceLine = apps.get_model('invoicing', 'InvoiceLine')

    def setv(qs, value):
        qs.filter(value=0).update(value=value)

    for p in Purchase.objects.exclude(voucher=None).exclude(item=None):
        setv(SM.objects.filter(voucher_id=p.voucher_id, item_id=p.item_id, type='PURCHASE_IN'), p.amount)
    for ln in InvoiceLine.objects.exclude(item=None).filter(invoice__kind='BILL'):
        setv(SM.objects.filter(voucher_id=ln.invoice.voucher_id, item_id=ln.item_id, type='PURCHASE_IN'), ln.amount)
    for b in FeedBatch.objects.exclude(voucher=None):
        setv(SM.objects.filter(voucher_id=b.voucher_id, item_id=b.feed_item_id, type='PRODUCE_IN'), b.total_cost)
        for i in FeedBatchInput.objects.filter(batch=b):
            setv(SM.objects.filter(voucher_id=b.voucher_id, item_id=i.item_id, type='CONSUME_OUT'), i.cost)
    for f in FeedToFlock.objects.exclude(voucher=None):
        setv(SM.objects.filter(voucher_id=f.voucher_id, item_id=f.feed_item_id, type='SALE_OUT'), f.amount)
    for a in Application.objects.exclude(voucher=None).exclude(item=None):
        setv(SM.objects.filter(voucher_id=a.voucher_id, item_id=a.item_id, type='SALE_OUT'), a.amount)
    for rev in SM.objects.filter(type='ADJUST', value=0, note__startswith='Reversal of movement #'):
        m = re.match(r'Reversal of movement #(\d+)', rev.note)
        orig = SM.objects.filter(id=int(m.group(1))).first() if m else None
        if orig and orig.value:
            SM.objects.filter(id=rev.id).update(value=orig.value)


class Migration(migrations.Migration):

    dependencies = [
        ("layer_farm", "0006_flock_cost_centres"),
        ("inventory", "0003_valuation_and_counts"),
        ("invoicing", "0002_line_cost_centre"),
    ]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
