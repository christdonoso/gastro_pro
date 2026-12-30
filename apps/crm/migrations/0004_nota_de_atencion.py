from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('crm', '0003_clientes_por_cuenta')]
    operations = [migrations.AddField('survey', 'service', models.PositiveSmallIntegerField(null=True))]
