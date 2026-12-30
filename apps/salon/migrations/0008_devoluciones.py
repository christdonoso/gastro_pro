from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('salon', '0007_clientes_por_cuenta')]

    operations = [
        migrations.AddField('line', 'returned', models.BooleanField(db_default=False, default=False)),
        migrations.AddField('line', 'remake', models.CharField(blank=True, db_default='', default='', max_length=140)),
    ]
