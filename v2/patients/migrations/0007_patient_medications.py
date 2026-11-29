# The medicines the patient takes, written beside the chronic conditions: the one box splits in two halves,
# chronic conditions first, then medicines (Saged, 2026-11-29). A constant default changes the catalog only;
# the lock guard keeps the ALTER from queueing behind a long read and blocking every patient query behind it.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("patients", "0006_default_tags")]

    operations = [
        migrations.RunSQL("SET lock_timeout = '5s'", reverse_sql=migrations.RunSQL.noop),
        migrations.AddField("patient", "medications", models.CharField(max_length=1000, blank=True, db_default="")),
        migrations.RunSQL("RESET lock_timeout", reverse_sql=migrations.RunSQL.noop),
    ]
