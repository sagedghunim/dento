from django.db import migrations

# No-shows marked before 2026-11-29 kept what they paid beyond the deposit charged on their bill (the 2026-11-27 rule).
# Now that money is his credit (Saged, 2026-11-29: "يفضلوا ويتحسبوله في الكشف اللي بعده"), and a refund is capped by
# the credit he holds, so an old bill's extra could neither go back nor pay a visit. This settles each open bill of a
# no-show whose visit line still charges something, with today's rule (billing.settle_no_show). The deposit stays
# held as it was: the owner's switch is not applied backwards. Data only; runs on every shard; running it again
# changes nothing (the lines are already 0); the reverse does nothing.
OLD = """
    SELECT a.clinic_id, a.id, a.service_id FROM "scheduling_appointment" a
      JOIN "billing_invoice" i ON i.clinic_id = a.clinic_id AND i.appointment_id = a.id AND i.status = 'open'
     WHERE a.status = 'no_show' AND EXISTS (
           SELECT 1 FROM "billing_invoice_line" l WHERE l.clinic_id = i.clinic_id AND l.invoice_id = i.id
              AND l.kind = 'service' AND l.service_id = a.service_id AND l.amount > 0)
     ORDER BY a.clinic_id, a.id"""


def settle(apps, schema_editor):
    alias = schema_editor.connection.alias
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(OLD)
        rows = cursor.fetchall()
    if not rows:
        return
    from billing.services import settle_no_show
    from clinics.models import Clinic
    from core import sql
    from core.routing import clinic_transaction
    from scheduling.jobs import system_ctx

    for clinic_id, appointment_id, service_id in rows:
        with clinic_transaction(clinic_id, alias):
            ctx = system_ctx(Clinic.objects.get(id=clinic_id), alias)
            sql.row(ctx, 'SELECT 1 FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                    [clinic_id, appointment_id])
            settle_no_show(ctx, appointment_id, service_id, "no_show_credit", keep_deposit=True)


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0013_seeded_plans_see_their_bills'),
        ('scheduling', '0013_out_handled_at'),
    ]

    operations = [migrations.RunPython(settle, migrations.RunPython.noop)]
