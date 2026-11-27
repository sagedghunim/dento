from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0010_consult_only'),
    ]

    operations = [
        migrations.AddField(
            model_name='appointment',
            name='service_removed',
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
