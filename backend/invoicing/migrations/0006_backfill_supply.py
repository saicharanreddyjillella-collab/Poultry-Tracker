from django.db import migrations


def mark_old_sales(apps, schema_editor):
    """Sales made before GST existed were all by unregistered businesses: they read as Bills of Supply."""
    apps.get_model('invoicing', 'Invoice').objects.filter(kind='SALE', supply='').update(supply='BILL_OF_SUPPLY')


class Migration(migrations.Migration):
    dependencies = [('invoicing', '0005_gst')]
    operations = [migrations.RunPython(mark_old_sales, migrations.RunPython.noop)]
