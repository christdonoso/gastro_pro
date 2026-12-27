from django.db import migrations, models


def seen(apps, schema_editor):
    """Lo anulado antes de este cambio no debe avisar ahora en los monitores."""
    apps.get_model('salon', 'Line').objects.filter(status='void').update(void_seen=True)


class Migration(migrations.Migration):

    dependencies = [('salon', '0005_anulado_por')]

    operations = [
        migrations.AddField('line', 'void_seen', models.BooleanField(db_default=False, default=False)),
        migrations.RunPython(seen, migrations.RunPython.noop),
    ]
