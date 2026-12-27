import django.db.models.deletion
from django.db import migrations, models


def assign(apps, schema_editor):
    """Todo lo existente queda en la caja principal: con una sola caja nada cambia."""
    Register, Room, Order = (apps.get_model('salon', n) for n in ('Register', 'Room', 'Order'))
    main = Register.objects.create(name='Caja principal')
    Room.objects.update(register=main)
    Order.objects.update(register=main)


class Migration(migrations.Migration):

    dependencies = [('salon', '0003_sin_delivery_ni_asistencia')]

    operations = [
        migrations.CreateModel(
            name='Register',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=60, unique=True)),
                ('active', models.BooleanField(default=True)),
            ],
            options={'ordering': ('id',)},
        ),
        migrations.AddField('room', 'register', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='rooms', to='salon.register')),
        migrations.AddField('order', 'register', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='orders', to='salon.register')),
        migrations.RunPython(assign, migrations.RunPython.noop),
    ]
