"""Plans as chains (Saged, 2026-11-28): one plan is one treatment of different procedures in a row, such as root
canal -> post and core -> crown. It is not one procedure repeated.

A plan's sessions are the visit that started it (where the doctor added the follow-ups), then its items in order.
A visit carries the plan's name and its place: "خطة ضرس 6 · 2 من 3". A plan is open while one of its sessions is
not done; a plan at 3 of 3 is done, unless the doctor added sessions in the last one (they join the same plan).

The patient's visits stay in date order; the patient file tags each visit with its plan. Booking and walk-in offer
the next session of each open plan, and say nothing when there is none.
"""

from django.utils.translation import gettext as _

from core import sql
from core.i18n import pick

LIMIT = 60  # a patient's newest plans read at once (whole plans, never half of one)
COLOURS = 6


def _rows(ctx, patient_id, where="", params=()):
    return sql.dicts(ctx, f"""
        SELECT p.id AS plan_id, p.title, p.created_at, i.id, i.position, i.procedure_id, i.label, i.tooth, i.status,
               i.due_on, i.visit_id, i.done_appointment_id, c.name_ar, c.name_en,
               CASE WHEN b.status NOT IN ('cancelled', 'no_show') THEN b.id END AS booked_id,
               CASE WHEN b.status NOT IN ('cancelled', 'no_show') THEN b.status END AS booked_status,
               s.name AS origin_name, s.name_en AS origin_name_en,
               (SELECT min(sv.id) FROM "clinics_service" sv WHERE sv.clinic_id = i.clinic_id
                   AND sv.procedure_id = i.procedure_id AND sv.is_active) AS service_id
          FROM "clinical_plan" p
          JOIN "clinical_plan_item" i ON i.clinic_id = p.clinic_id AND i.plan_id = p.id
          LEFT JOIN "clinical_procedure" c ON c.clinic_id = i.clinic_id AND c.id = i.procedure_id
          LEFT JOIN "scheduling_appointment" b ON b.clinic_id = i.clinic_id AND b.id = i.appointment_id
          LEFT JOIN "scheduling_appointment" a ON a.clinic_id = i.clinic_id AND a.id = i.visit_id
          LEFT JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id
         WHERE p.clinic_id = %s AND p.patient_id = %s AND i.status <> 'dropped'
           AND p.id IN (SELECT n.id FROM "clinical_plan" n WHERE n.clinic_id = %s AND n.patient_id = %s
                         ORDER BY n.id DESC LIMIT %s){where}
         ORDER BY p.created_at, p.id, i.position""", [ctx.clinic_id, patient_id, ctx.clinic_id, patient_id, LIMIT, *params])


def default_name(tooth, first):
    """"خطة <tooth>" when a session names a tooth, else "خطة <the first procedure>"."""
    if tooth:
        from web.tooth_names import medical

        return _("Plan: %(what)s") % {"what": medical(tooth)}
    return _("Plan: %(what)s") % {"what": first} if first else _("Plan")


def _build(rows):
    grouped = {}
    for r in rows:
        grouped.setdefault(r["plan_id"], []).append(r)
    plans = []
    for plan_id, items in grouped.items():
        origin = next((i for i in items if i["visit_id"]), None)
        if origin is None:
            continue  # a chart plan with no visit behind it: not a chain of sessions
        first = pick(origin["origin_name"] or "", origin["origin_name_en"] or "")
        sessions = [{"n": 1, "name": first, "visit": origin["visit_id"], "done": True, "item": None}]
        for i in items:
            if not i["visit_id"]:
                continue  # added from the chart: not a session of this chain
            sessions.append({
                "n": len(sessions) + 1, "item": i["id"], "name": pick(i["name_ar"] or "", i["name_en"] or "") or i["label"],
                "visit": i["booked_id"] or i["done_appointment_id"],
                "done": i["status"] == "done" or i["booked_status"] == "done",
                "booked": i["booked_id"] is not None, "bookable": i["status"] == "planned" and i["due_on"] is not None,
                "due_on": i["due_on"].isoformat() if i["due_on"] else None, "service_id": i["service_id"]})
        tooth = next((i["tooth"] for i in items if i["tooth"] and i["visit_id"]), None)
        done = sum(1 for s in sessions if s["done"])
        plans.append({"id": plan_id, "title": items[0]["title"],
                      "name": items[0]["title"] or default_name(tooth, first or sessions[1]["name"]),
                      "total": len(sessions), "done": done, "open": done < len(sessions), "sessions": sessions})
    return plans


def of_patient(ctx, patient_id):
    """The patient's plans as chains, oldest first: {id, title, name, total, done, open, colour, sessions}. A colour
    per plan, in a fixed order, so a plan keeps its colour."""
    plans = _build(_rows(ctx, patient_id))
    for index, plan in enumerate(plans):
        plan["colour"] = index % COLOURS
    return plans


def visit_tags(plans):
    """Each visit's plan: {visit id: {plan, name, n, total, open, colour}}."""
    tags = {}
    for plan in plans:
        for s in plan["sessions"]:
            if s["visit"]:
                tags[s["visit"]] = {"plan": plan["id"], "name": plan["name"], "n": s["n"], "total": plan["total"],
                                    "open": plan["open"], "colour": plan["colour"]}
    return tags


def to_book(ctx, patient_id):
    """The next session of each open plan, soonest first: what booking and walk-in offer (Saged, 2026-11-28). A plan
    at 3 of 3 offers nothing. Only plans started in a visit the member may see (a doctor: their own)."""
    from .followups import _visible

    where, params = _visible(ctx)
    if where:
        where = " AND EXISTS (SELECT 1 FROM \"scheduling_appointment\" a WHERE a.clinic_id = p.clinic_id " \
                "AND a.id IN (SELECT o.visit_id FROM \"clinical_plan_item\" o WHERE o.clinic_id = p.clinic_id " \
                f"AND o.plan_id = p.id){where})"
    options = []
    for plan in _build(_rows(ctx, patient_id, where, params)):
        if not plan["open"]:
            continue
        step = next((s for s in plan["sessions"][1:] if s["bookable"] and not s["booked"] and not s["done"]), None)
        if step is None:
            continue  # every session left is booked already
        options.append({"plan_id": plan["id"], "name": plan["name"], "item_id": step["item"], "n": step["n"],
                        "total": plan["total"], "step": step["name"], "due_on": step["due_on"],
                        "service_id": step["service_id"],
                        "visits": [s["visit"] for s in plan["sessions"] if s["visit"]]})
    options.sort(key=lambda o: (o["due_on"] or "9999", o["plan_id"]))
    return options


def plan_for_visit(ctx, appointment, tooth):
    """The plan new follow-ups from this visit join (locked), or None for a new plan. A visit that is a session of a
    plan, or that started one, adds to it ("the doctor added sessions in the last one"). Another tooth starts its
    own plan."""
    rows = sql.rows(ctx, """
        SELECT p.id, array_remove(array_agg(DISTINCT i.tooth), NULL)
          FROM "clinical_plan" p
          JOIN "clinical_plan_item" i ON i.clinic_id = p.clinic_id AND i.plan_id = p.id
         WHERE p.clinic_id = %s AND p.patient_id = %s AND p.section_id = %s
           AND (i.visit_id = %s OR i.appointment_id = %s OR i.done_appointment_id = %s)
         GROUP BY p.id ORDER BY p.id DESC""", [ctx.clinic_id, appointment["patient_id"], appointment["section_id"],
                                              appointment["id"], appointment["id"], appointment["id"]])
    for plan_id, teeth in rows:
        if tooth is None or not teeth or tooth in teeth:
            return sql.row(ctx, 'SELECT id FROM "clinical_plan" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                           [ctx.clinic_id, plan_id])
    return None
