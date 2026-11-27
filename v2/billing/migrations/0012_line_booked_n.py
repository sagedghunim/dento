from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0011_payment_from_credit'),
    ]

    operations = [
        # Metadata-only (nullable, no default) but it takes the table's lock for a moment: never queue behind a read.
        migrations.RunSQL("SET lock_timeout = '5s'", reverse_sql=migrations.RunSQL.noop),
        migrations.AddField(
            model_name='invoiceline',
            name='booked_n',
            field=models.SmallIntegerField(blank=True, null=True),
        ),
        migrations.RunSQL("RESET lock_timeout", reverse_sql=migrations.RunSQL.noop),
    ]
