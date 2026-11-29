# The index of name_sound (0008), built concurrently so bookings keep writing while it builds (backend review).

from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False

    dependencies = [("patients", "0008_name_sound")]

    operations = [
        AddIndexConcurrently(
            model_name="patient",
            index=models.Index(fields=["clinic", "name_sound"], include=("id", "full_name", "phone", "file_no"),
                               name="patient_sound_search"),
        ),
    ]
