from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [('salon', '0008_devoluciones')]

    operations = [migrations.AddField('line', 'fix', models.BooleanField(db_default=False, default=False))]
