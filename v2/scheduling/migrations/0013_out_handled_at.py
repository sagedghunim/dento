from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0012_booking_extras'),
    ]

    operations = [
        # A nullable column with no default: metadata only, but never queue behind a read for the table's lock.
        migrations.RunSQL("SET lock_timeout = '5s'", reverse_sql=migrations.RunSQL.noop),
        migrations.AddField(
            model_name='appointment',
            name='out_handled_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunSQL("RESET lock_timeout", reverse_sql=migrations.RunSQL.noop),
    ]
