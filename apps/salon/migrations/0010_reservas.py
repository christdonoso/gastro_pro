import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def leave_queue(apps, schema_editor):
    """La fila de espera deja de existir: quien seguía anotado queda cancelado y con su origen."""
    rows = apps.get_model('salon', 'Booking').objects.filter(queue=True)
    rows.filter(status='booked').update(status='cancelled', reason='Fila de espera eliminada')
    rows.update(source='local')


class Migration(migrations.Migration):
    dependencies = [('salon', '0009_arreglos'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField('booking', 'source', models.CharField(blank=True, choices=[('whatsapp', 'WhatsApp'), ('instagram', 'Instagram'), ('phone', 'Teléfono'), ('local', 'En el local'), ('other', 'Otro')], default='', max_length=10)),
        migrations.AddField('booking', 'arrived', models.PositiveSmallIntegerField(default=0)),
        migrations.AddField('booking', 'arrived_at', models.DateTimeField(null=True)),
        migrations.AddField('booking', 'seated_at', models.DateTimeField(null=True)),
        migrations.AddField('booking', 'order', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='bookings', to='salon.order')),
        migrations.AddField('booking', 'reason', models.CharField(blank=True, max_length=140, default=''), preserve_default=False),
        migrations.AddField('booking', 'by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
        migrations.AddField('booking', 'created', models.DateTimeField(auto_now_add=True, null=True)),
        migrations.RunPython(leave_queue, migrations.RunPython.noop),
        migrations.RemoveField('booking', 'queue'),
        migrations.RemoveField('booking', 'token'),
        migrations.RemoveField('booking', 'called_at'),
        migrations.RemoveField('booking', 'minutes'),
        migrations.AlterField('booking', 'status', models.CharField(choices=[('booked', 'Por llegar'), ('seated', 'En mesa'), ('noshow', 'No llegó'), ('cancelled', 'Cancelada'), ('done', 'Terminada')], default='booked', max_length=9)),
    ]
