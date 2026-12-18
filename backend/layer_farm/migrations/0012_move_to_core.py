"""The flock report's lines and the overhead rules and runs move into the accounting core.

Report lines: the ten the report has always had, with the built-in ledgers on them. The report used to put
any other expense ledger with "labour", "salary", "wage" or "supervision" in its name on the Labour line;
those ledgers are assigned to it here, once, so no figure moves. A fresh database has no ledgers yet and
gets its lines when they are first needed (accounting.services.statement.ensure_lines).

Rules and runs keep their ids and their journals. A run's detail used to name flocks by id; it now names
the flock's cost centre, with the flock id kept as `ref`."""
from django.core.management.color import no_style
from django.db import migrations

LINES = [
    ('chicks', 'Chicks', 'COST', ''), ('feed', 'Feed (at batch cost)', 'COST', ''),
    ('medicine', 'Medicine and vaccines', 'COST', ''), ('labour', 'Labour and supervision', 'COST', ''),
    ('shed_share', 'Shed share', 'COST', 'shared'), ('other', 'Other costs', 'COST', 'other'),
    ('eggs', 'Egg sales billed', 'INCOME', 'main'), ('hens', 'Cull and spent-hen sales', 'INCOME', ''),
    ('manure', 'Manure', 'INCOME', ''), ('other_income', 'Other income', 'INCOME', 'other'),
]
LEDGERS = {
    'CHICKPUR': 'chicks', 'FEEDUSED': 'feed', 'RAWPUR': 'feed', 'PREMIXPUR': 'feed',
    'MEDUSED': 'medicine', 'MEDPUR': 'medicine', 'VACCINEPUR': 'medicine', 'LABOUR': 'labour',
    'EGGSALES': 'eggs', 'CULLSALES': 'hens', 'MANURESALES': 'manure',
}
LABOUR_WORDS = ('labour', 'salar', 'wage', 'supervis')
INCOME_KEYS = {'eggs', 'hens', 'manure'}


def _reset_ids(schema_editor, models):
    # Rows were copied with their ids, so Postgres must count on from the highest one.
    with schema_editor.connection.cursor() as cursor:
        for sql in schema_editor.connection.ops.sequence_reset_sql(no_style(), models):
            cursor.execute(sql)


def forwards(apps, schema_editor):
    get = lambda name: apps.get_model('accounting', name)
    Account, Line, Assignment = get('Account'), get('ReportLine'), get('ReportLineAssignment')
    Rule, Run, Centre = get('AllocationRule'), get('AllocationRun'), get('CostCentre')

    if Account.objects.exists():
        by_key = {}
        for sort, (key, name, side, role) in enumerate(LINES):
            by_key[key] = Line.objects.get_or_create(business='layer', key=key,
                                                     defaults={'name': name, 'side': side, 'role': role, 'sort': sort})[0]
        for acc in Account.objects.all():
            key = LEDGERS.get(acc.code)
            if acc.type == 'EXPENSE' and (key is None or key in INCOME_KEYS):
                if any(w in acc.name.lower() for w in LABOUR_WORDS):
                    key = 'labour'
            if key:
                Assignment.objects.get_or_create(business='layer', account=acc, defaults={'line': by_key[key]})

    centres = dict(Centre.objects.filter(source_module='layer.flock').values_list('source_ref', 'id'))
    for old in apps.get_model('layer_farm', 'OverheadRule').objects.all():
        Rule.objects.create(id=old.id, business='layer', account_code=old.account_code, base=old.method,
                            created_by_id=old.created_by_id)
        Rule.objects.filter(id=old.id).update(created_at=old.created_at)
    for old in apps.get_model('layer_farm', 'OverheadRun').objects.all():
        detail = [{'centre': centres.get(str(d['flock'])), 'ref': str(d['flock']), 'name': d['name'],
                   'base': d['base'], 'amount': d['amount']} for d in old.detail]
        Run.objects.create(id=old.id, business='layer', month=old.month, account_code=old.account_code, base=old.method,
                           amount=old.amount, detail=detail, voucher_id=old.voucher_id, created_by_id=old.created_by_id)
        Run.objects.filter(id=old.id).update(created_at=old.created_at)
    _reset_ids(schema_editor, [Rule, Run])


def backwards(apps, schema_editor):
    get = lambda name: apps.get_model('accounting', name)
    OldRule, OldRun = apps.get_model('layer_farm', 'OverheadRule'), apps.get_model('layer_farm', 'OverheadRun')
    for r in get('AllocationRule').objects.filter(business='layer'):
        OldRule.objects.create(id=r.id, account_code=r.account_code, method=r.base, created_by_id=r.created_by_id)
        OldRule.objects.filter(id=r.id).update(created_at=r.created_at)
    for r in get('AllocationRun').objects.filter(business='layer'):
        detail = [{'flock': int(d['ref']), 'name': d['name'], 'base': d['base'], 'amount': d['amount']} for d in r.detail]
        OldRun.objects.create(id=r.id, month=r.month, account_code=r.account_code, method=r.base, amount=r.amount,
                              detail=detail, voucher_id=r.voucher_id, created_by_id=r.created_by_id)
        OldRun.objects.filter(id=r.id).update(created_at=r.created_at)
    for name in ('AllocationRule', 'AllocationRun', 'ReportLineAssignment', 'ReportLine'):
        get(name).objects.filter(business='layer').delete()
    _reset_ids(schema_editor, [OldRule, OldRun])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0011_report_lines_allocation'),
        ('layer_farm', '0011_overhead_sharing'),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
