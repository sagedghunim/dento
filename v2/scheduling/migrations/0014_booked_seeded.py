from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0013_out_handled_at'),
    ]

    operations = [
        # A constant default: metadata only on PostgreSQL 11+, but never queue behind a read for the table's lock.
        migrations.RunSQL("SET lock_timeout = '5s'", reverse_sql=migrations.RunSQL.noop),
        migrations.AddField(
            model_name='appointment',
            name='booked_seeded',
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.RunSQL("RESET lock_timeout", reverse_sql=migrations.RunSQL.noop),
        # Visits seeded before the column (live since b5917dd, 2026-12-02): from their audit rows.
        migrations.RunSQL("""
            UPDATE "scheduling_appointment" a SET booked_seeded = true
              FROM "audit_change" c
             WHERE c.clinic_id = a.clinic_id AND c.target_type = 'appointment' AND c.target_id = a.id
               AND c.action = 'visit.booked_seed' AND jsonb_array_length(c.details->'after'->'procedures') > 0
               AND c.at >= '2026-12-01'""", reverse_sql=migrations.RunSQL.noop),
    ]
