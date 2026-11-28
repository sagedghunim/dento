# One plan per treatment (Saged, 2026-11-28). Until now every follow-up joined the patient's latest plan in the
# section, so one plan held several treatments. This splits each plan into its chains: items added in the same
# visit, joined with the items added in a visit that was itself booked for one of them. Items with no visit behind
# them (added from the chart) stay in the plan they were in. Positions stay unique: they keep their old numbers.
# Data only, no schema change; it runs on every shard (migrate --database). It cannot be undone (the reverse does
# nothing), and running it again changes nothing.

from django.db import migrations


def split_groups(items):
    """items: [(id, position, visit_id, appointment_id, done_appointment_id, tooth)] of one plan. Returns the chains,
    each a list of item ids, ordered by their first position. Items with no visit_id are left out.

    As followups.add does now (chains.plan_for_visit): items added in one visit for one tooth are one chain, and items
    with no tooth join that visit's first chain. Items added in a visit booked for item i join i's chain when they are
    for i's tooth, or either has no tooth."""
    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    chained = sorted((i for i in items if i[2] is not None), key=lambda i: i[1])
    for i in chained:
        parent[i[0]] = i[0]
    by_visit = {}
    for i in chained:
        by_visit.setdefault(i[2], []).append(i)
    for added in by_visit.values():
        first_of = {}
        for i in added:
            if i[5] is not None:
                if i[5] in first_of:
                    union(i[0], first_of[i[5]])
                else:
                    first_of[i[5]] = i[0]
        anchor = next(iter(first_of.values()), added[0][0])
        for i in added:
            if i[5] is None:
                union(i[0], anchor)
    for i in chained:  # a visit booked for item i that added items: those for its tooth join i's chain
        for visit in (i[3], i[4]):
            for other in by_visit.get(visit, []) if visit is not None else []:
                if i[5] is None or other[5] is None or other[5] == i[5]:
                    union(i[0], other[0])
    groups = {}
    for i in chained:
        groups.setdefault(find(i[0]), []).append(i[0])
    return list(groups.values())


def split(apps, schema_editor):
    """Row-level security is forced on these tables, so it runs one clinic at a time with app.clinic_id set
    (as 0006 does); without that the reads see no rows and nothing would move."""
    from core.routing import set_clinic_setting

    alias = schema_editor.connection.alias
    with schema_editor.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE "clinics_clinic" NO FORCE ROW LEVEL SECURITY')
        cursor.execute("SELECT id FROM clinics_clinic ORDER BY id")
        clinics = [row[0] for row in cursor.fetchall()]
        cursor.execute('ALTER TABLE "clinics_clinic" FORCE ROW LEVEL SECURITY')
    for clinic_id in clinics:
        set_clinic_setting(alias, clinic_id)
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("""
                SELECT p.id, p.patient_id, p.section_id, p.created_at, p.created_by_id,
                       i.id, i.position, i.visit_id, i.appointment_id, i.done_appointment_id, i.tooth
                  FROM clinical_plan p JOIN clinical_plan_item i ON i.clinic_id = p.clinic_id AND i.plan_id = p.id
                 WHERE p.clinic_id = %s
                 ORDER BY p.id, i.position""", [clinic_id])
            plans = {}
            for row in cursor.fetchall():
                plans.setdefault(row[:5], []).append(row[5:])
            for (plan_id, patient_id, section_id, created_at, created_by_id), items in plans.items():
                groups = split_groups(items)
                keep_first = all(i[2] is not None for i in items)  # no chart items: the first chain keeps the plan
                for group in groups[1:] if keep_first else groups:
                    cursor.execute("INSERT INTO clinical_plan (clinic_id, patient_id, section_id, title, created_at, "
                                   "created_by_id) VALUES (%s, %s, %s, '', %s, %s) RETURNING id",
                                   [clinic_id, patient_id, section_id, created_at, created_by_id])
                    new_id = cursor.fetchone()[0]
                    cursor.execute("UPDATE clinical_plan_item SET plan_id = %s WHERE clinic_id = %s AND id = ANY(%s)",
                                   [new_id, clinic_id, group])
    set_clinic_setting(alias, None)


class Migration(migrations.Migration):

    dependencies = [
        ('clinical', '0010_visit_procedure_stock_taken'),
    ]

    operations = [
        migrations.RunPython(split, migrations.RunPython.noop),
    ]
