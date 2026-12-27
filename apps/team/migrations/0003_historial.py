from django.db import migrations, models


def copy_items(apps, schema_editor):
    """Guarda en cada firma los controles de su lista. Si la lista cambió de largo, no se adivina."""
    for run in apps.get_model('team', 'ChecklistRun').objects.select_related('checklist'):
        if len(run.checklist.items) == len(run.answers):
            run.items = run.checklist.items
            run.save(update_fields=['items'])


class Migration(migrations.Migration):

    dependencies = [('team', '0002_sin_delivery_ni_asistencia')]

    operations = [
        migrations.AddField('checklistrun', 'items', models.JSONField(default=list)),
        migrations.RunPython(copy_items, migrations.RunPython.noop),
    ]
