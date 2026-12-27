import django.db.models.deletion
from django.db import migrations, models


def assign(apps, schema_editor):
    main = apps.get_model('salon', 'Register').objects.order_by('id').first()
    apps.get_model('sales', 'CashSession').objects.update(register=main)


class Migration(migrations.Migration):

    dependencies = [('sales', '0002_sin_delivery_ni_asistencia'), ('salon', '0004_cajas')]

    operations = [
        migrations.AddField('cashsession', 'register', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='sessions', to='salon.register')),
        migrations.RunPython(assign, migrations.RunPython.noop),
        migrations.AlterField('cashsession', 'register', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sessions', to='salon.register')),
        migrations.AddConstraint('cashsession', models.UniqueConstraint(condition=models.Q(('closed_at', None)), fields=('register',), name='one_open_session_per_register')),
        migrations.RemoveField('sale', 'doc'),
        migrations.RemoveField('sale', 'doc_status'),
        migrations.RemoveField('sale', 'folio'),
        migrations.RemoveField('sale', 'receiver'),
    ]
