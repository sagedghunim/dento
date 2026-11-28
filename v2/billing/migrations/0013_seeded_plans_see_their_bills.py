from django.db import migrations

# Demo plans were written back-dated (seed_extras, before 2026-11-28) while their bills carry the day they were seeded,
# so the plan saw no bill of its own: every payment toward it was refused as "more than what is owed" (Saged,
# 2026-11-28). Only a running plan that sees nothing owed and was never paid on moves its date to its latest open bill.
FIX = """
UPDATE "billing_installment_plan" pl SET created_at = x.last
  FROM (SELECT p.clinic_id, p.id,
               (SELECT max(i.created_at) FROM "billing_invoice" i WHERE i.clinic_id = p.clinic_id
                   AND i.patient_id = p.patient_id AND i.status = 'open' AND i.paid < i.total) AS last,
               (SELECT coalesce(sum(i.total - i.paid), 0) FROM "billing_invoice" i WHERE i.clinic_id = p.clinic_id
                   AND i.patient_id = p.patient_id AND i.status = 'open' AND i.created_at <= p.created_at) AS mine
          FROM "billing_installment_plan" p WHERE p.status = 'active') x
 WHERE pl.clinic_id = x.clinic_id AND pl.id = x.id AND x.mine = 0 AND x.last > pl.created_at
   AND NOT EXISTS (SELECT 1 FROM "billing_invoice" i JOIN "billing_payment" y ON y.clinic_id = i.clinic_id
                     AND y.invoice_id = i.id AND y.received_at >= pl.created_at
                    WHERE i.clinic_id = pl.clinic_id AND i.patient_id = pl.patient_id AND i.created_at <= pl.created_at)
"""


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0012_line_booked_n'),
    ]

    operations = [migrations.RunSQL(FIX, reverse_sql=migrations.RunSQL.noop)]
