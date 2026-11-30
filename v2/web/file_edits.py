"""The patient file's «تعديل» (Saged, 2026-11-30): one button at the top, the choices the member holds.

- the patient's details (patients.edit): the dialog the file always had;
- «الكشف» (visits.edit): a finished visit inside the clinic's edit window (the owner's any, anyone else's own),
  opened again on the visit screen (/visits/<id>/edit) with the reason;
- «الحسابات» (billing.edit, with money.view): a payment's amount, a bill's discount.

GET /patients/<id>/edit-choices answers the dialog's body, read when it opens: the file itself costs nothing more.
`edited` gives what changed through «تعديل» (from the audit log) to those who may see it; others read the file clean.
"""

from datetime import timedelta

from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string

from core import edits, sql
from core.days import business_day
from core.i18n import pick

from .http import fragment

LIST_LIMIT = 30


def _since(ctx):
    """The first business day still open to change, or None (the owner, or no limit)."""
    if ctx.membership is not None and ctx.membership.role == "owner":
        return None
    days = edits.days_allowed(ctx.clinic)
    return None if days == 0 else business_day(ctx.clinic) - timedelta(days=days - 1)


def _visits(ctx, patient_id, since):
    own = "" if ctx.membership is not None and ctx.membership.role == "owner" else " AND a.doctor_id = %s"
    params = [ctx.clinic_id, patient_id] + ([since] if since else []) + ([ctx.membership_id] if own else [])
    return [{"id": r[0], "day": r[1], "service": pick(r[2], r[3]) if r[2] else ""} for r in sql.rows(ctx, f"""
        SELECT a.id, a.day, s.name, s.name_en FROM "scheduling_appointment" a
          LEFT JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id
         WHERE a.clinic_id = %s AND a.patient_id = %s AND a.status = 'done'{" AND a.day >= %s" if since else ""}{own}
         ORDER BY a.day DESC, a.id DESC LIMIT {LIST_LIMIT}""", params)]


def _scope(ctx):
    """The SQL limit and its parameters matching billing.edits' check_scope on the visit `a`: an assistant's sections,
    a doctor's own visits (review, 2026-11-30). A bill with no visit is not limited, as there."""
    from scheduling.rules import own_doctor, section_scope

    sections, doctor = section_scope(ctx), own_doctor(ctx)
    where, params = "", []
    if sections is not None:
        where += " AND (a.id IS NULL OR a.section_id = ANY(%s::bigint[]))"
        params.append(sorted(sections))
    if doctor is not None:
        where += " AND (a.id IS NULL OR a.doctor_id = %s)"
        params.append(doctor)
    return where, params


def _payments(ctx, patient_id, since):
    scope, scoped = _scope(ctx)
    params = [ctx.clinic_id, patient_id] + ([since] if since else []) + scoped
    return [{"id": r[0], "day": r[1], "amount": r[2], "method": r[3], "refunded": r[4]} for r in sql.rows(ctx, f"""
        SELECT p.id, p.day, p.amount, p.method, p.refunded FROM "billing_payment" p
          JOIN "billing_invoice" i ON i.clinic_id = p.clinic_id AND i.id = p.invoice_id AND i.status = 'open'
          LEFT JOIN "scheduling_appointment" a ON a.clinic_id = i.clinic_id AND a.id = i.appointment_id
         WHERE p.clinic_id = %s AND p.patient_id = %s AND p.kind = 'payment' AND p.method <> 'credit'
           AND p.refund_of_id IS NULL{" AND p.day >= %s" if since else ""}{scope}
         ORDER BY p.day DESC, p.id DESC LIMIT {LIST_LIMIT}""", params)]


def _bills(ctx, patient_id, since):
    """Open bills with something on them, by the visit's day (or the business day it was written)."""
    scope, scoped = _scope(ctx)
    rows = sql.rows(ctx, f"""
        SELECT i.id, a.day, i.created_at, i.subtotal, i.discount, i.discount_type_id, i.discount_name, i.total
          FROM "billing_invoice" i
          LEFT JOIN "scheduling_appointment" a ON a.clinic_id = i.clinic_id AND a.id = i.appointment_id
         WHERE i.clinic_id = %s AND i.patient_id = %s AND i.status = 'open' AND i.subtotal > 0{scope}
         ORDER BY i.id DESC LIMIT {LIST_LIMIT * 2}""", [ctx.clinic_id, patient_id] + scoped)
    found = [{"id": r[0], "day": r[1] or business_day(ctx.clinic, r[2]), "subtotal": r[3], "discount": r[4],
              "type_id": r[5], "type_name": r[6], "total": r[7]} for r in rows]
    return [b for b in found if since is None or b["day"] >= since][:LIST_LIMIT]


@fragment(any_of=("patients.edit", "visits.edit", "billing.edit"))
def edit_choices(request, ctx, patient_id):
    """GET /patients/<id>/edit-choices: the «تعديل» dialog's body, only what this member may change."""
    from patients import selectors

    from .pages import _labels

    try:
        selectors.get(ctx, patient_id)
    except Exception:  # noqa: BLE001 - another clinic's file, or none: the same empty answer
        return render(request, "web/not_found.html", {"ctx": ctx}, status=404)
    since = _since(ctx)
    money = ctx.can("billing.edit") and ctx.can("money.view")
    context = {
        "patient_id": patient_id, "since": since, "details": ctx.can("patients.edit"),
        "visits": _visits(ctx, patient_id, since) if ctx.can("visits.edit") else None,
        "payments": _payments(ctx, patient_id, since) if money else None,
        "bills": _bills(ctx, patient_id, since) if money else None,
        "method_names": dict(_labels()["methods"]),
    }
    if money:
        from billing import discounts

        free = ctx.can("billing.discount")
        context["discount_types"] = [d for d in discounts.types(ctx) if free or d["desk_can_apply"]]
    return HttpResponse(render_to_string("web/_edit_choices.html", context, request=request))


def edited(ctx, patient_id):
    """What was changed through «تعديل», for those who may see it (round 2, Saged 2026-11-30): the owner always,
    anyone else with «يشوف تفاصيل تعديلات الكشف» / «... الحسابات». Everyone else reads the file as if it had been
    recorded so from the start: no mark, and a payment fixed to 0 is not listed at all.

    {"visits": {appointment id: [entry]}, "payments": {payment id: [entry]}, "bills": {invoice id: [entry]},
     "zero_was": {payment id: the amount first recorded}, read only for a payment now at 0} with entry = {what, detail, was, now, who, at, reason},
    oldest first. One statement on the patient's audit rows."""
    import json

    marks = {"visits": {}, "payments": {}, "bills": {}, "zero_was": {}}
    visits, money = ctx.can("visits.edit_details"), ctx.can("billing.edit_details") and ctx.can("money.view")
    if not (visits or money):
        return marks
    actions = (["payment.edit", "invoice.discount"] if money else [])
    found = sql.dicts(ctx, """
        SELECT id, action, target_id, membership_id, details, at FROM "audit_change"
         WHERE clinic_id = %s AND patient_id = %s AND details ? 'reason'
           AND (action = ANY(%s) OR (%s AND details ? 'late'))
         ORDER BY at, id""", [ctx.clinic_id, patient_id, actions, visits])
    for r in found:
        if isinstance(r["details"], str):
            r["details"] = json.loads(r["details"])
    from .file_history import describe
    from .pages import _doctor_names

    names = _doctor_names(ctx)
    late = [r for r in found if r["action"] not in ("payment.edit", "invoice.discount")]
    described = dict(zip((r["id"] for r in late), describe(ctx, late)))
    for r in found:
        d = r["details"] or {}
        entry = {"what": "", "detail": "", "was": None, "now": None, "who": names.get(r["membership_id"], ""),
                 "at": r["at"], "reason": d.get("reason", "")}
        before, after = d.get("before") or {}, d.get("after") or {}
        if r["action"] == "payment.edit":
            entry["was"], entry["now"] = before.get("amount"), after.get("amount")
            marks["payments"].setdefault(r["target_id"], []).append(entry)
            marks["zero_was"].setdefault(r["target_id"], entry["was"])  # what was first recorded
        elif r["action"] == "invoice.discount":
            entry["was"], entry["now"] = before.get("discount", 0), after.get("discount", 0)
            marks["bills"].setdefault(r["target_id"], []).append(entry)
        elif d.get("appointment") is not None:
            item = described.get(r["id"], {})
            entry.update(what=item.get("what", ""), detail=item.get("detail", ""), changes=item.get("changes", []))
            marks["visits"].setdefault(d["appointment"], []).append(entry)
    return marks
