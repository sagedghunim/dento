# The patient file's «تعديل» trail reads only audit rows with a reason (review, 2026-11-30).
# Built CONCURRENTLY: the table takes writes all day.

from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('audit', '0003_patient_history'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='auditchange',
            index=models.Index(fields=['clinic_id', 'patient_id', 'at', 'id'], condition=models.Q(('details__has_key', 'reason'), ('patient_id__isnull', False)), name='audit_change_edits'),
        ),
    ]
