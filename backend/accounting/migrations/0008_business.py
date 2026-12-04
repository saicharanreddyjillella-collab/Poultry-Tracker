import django.core.validators
from django.db import migrations, models

import accounting.validators
from accounting.business_defaults import CODES, defaults

BUSINESS_CHOICES_FIELDS = [('account', 'common'), ('party', 'chicken_center'), ('voucher', 'chicken_center')]


def create_businesses(apps, schema_editor):
    """The built-in businesses, with whatever this server's environment says today — so invoice
    numbers, stock treatment and WhatsApp names don't change on deploy."""
    Business = apps.get_model('accounting', 'Business')
    for code in CODES:
        Business.objects.get_or_create(code=code, defaults=defaults(code))


class Migration(migrations.Migration):

    dependencies = [('accounting', '0007_pnl_groups')]

    operations = [
        migrations.CreateModel(
            name='Business',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=20, unique=True)),
                ('name', models.CharField(max_length=120)),
                ('legal_name', models.CharField(blank=True, max_length=160)),
                ('address', models.TextField(blank=True)),
                ('state', models.CharField(blank=True, max_length=60)),
                ('state_code', models.CharField(blank=True, help_text='GST state code, e.g. 36', max_length=2)),
                ('phone', models.CharField(blank=True, max_length=20)),
                ('pan', models.CharField(blank=True, max_length=10)),
                ('gst_registered', models.BooleanField(default=False)),
                ('gstin', models.CharField(blank=True, max_length=15)),
                ('invoice_prefix', models.CharField(max_length=16, validators=[django.core.validators.RegexValidator('^[A-Za-z0-9-]+$', 'Use letters, numbers and dashes only.')])),
                ('bill_prefix', models.CharField(max_length=18, validators=[django.core.validators.RegexValidator('^[A-Za-z0-9-]+$', 'Use letters, numbers and dashes only.')])),
                ('stock_method', models.CharField(choices=[('PERPETUAL', 'Stock is booked as it moves'), ('PERIODIC', 'Purchases are expensed; stock on hand is counted back as closing stock')], default='PERPETUAL', max_length=9)),
                ('fy_start_month', models.PositiveSmallIntegerField(default=4, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(12)])),
                ('whatsapp_name', models.CharField(blank=True, max_length=120)),
                ('active', models.BooleanField(default=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'verbose_name_plural': 'businesses', 'ordering': ['code']},
        ),
        migrations.RunPython(create_businesses, migrations.RunPython.noop),
    ]
