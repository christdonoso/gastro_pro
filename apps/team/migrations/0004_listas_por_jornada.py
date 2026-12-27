from django.db import migrations


def require_all(apps, schema_editor):
    """Las listas diarias pasan a ser condición para abrir y cerrar el local."""
    apps.get_model('team', 'Checklist').objects.update(required=True)


class Migration(migrations.Migration):

    dependencies = [('team', '0003_historial')]

    operations = [
        migrations.AlterUniqueTogether('checklistrun', set()),
        migrations.RunPython(require_all, migrations.RunPython.noop),
    ]
