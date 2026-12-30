from django.db import migrations, models
from django.utils import timezone


def fill(apps, schema_editor):
    CashSession = apps.get_model('sales', 'CashSession')
    for row in CashSession.objects.all():
        CashSession.objects.filter(pk=row.pk).update(day=timezone.localdate(row.opened_at))


class Migration(migrations.Migration):
    dependencies = [('sales', '0004_devoluciones')]
    operations = [
        migrations.AddField('cashsession', 'day', models.DateField(null=True, editable=False)),
        migrations.RunPython(fill, migrations.RunPython.noop),
        migrations.AlterField('cashsession', 'day', models.DateField(db_index=True, editable=False)),
    ]
