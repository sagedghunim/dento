"""The patient file's «تعديل» (Saged, 2026-11-30): one button at the top, the choices the member holds.

- the patient's details (patients.edit): the dialog the file always had;
- «الكشف» (visits.edit): a finished visit inside the clinic's edit window (the owner's any, anyone else's own),
  opened again on the visit screen (/visits/<id>/edit) with the reason;
- «الحسابات» (billing.edit, with money.view): a payment's amount, a bill's discount.

GET /patients/<id>/edit-choices answers the dialog's body, read when it opens: the file itself costs nothing more.
`edited` gives the file's «اتعدّل» marks: what changed through «تعديل», from the audit log.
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
    """The file's «اتعدّل» marks: {"visits": {appointment ids}, "payments": {payment ids}, "bills": {invoice ids}}.
    A visit changed through «تعديل» carries its reason in the log; one statement on the patient's audit rows."""
    marks = {"visits": set(), "payments": set(), "bills": set()}
    for action, target_id, appointment in sql.rows(ctx, """
        SELECT action, target_id, (details->>'appointment')::bigint FROM "audit_change"
         WHERE clinic_id = %s AND patient_id = %s AND details ? 'reason'
           AND (details ? 'late' OR action IN ('payment.edit', 'invoice.discount'))""",
                                                   [ctx.clinic_id, patient_id]):
        if action == "payment.edit":
            marks["payments"].add(target_id)
        elif action == "invoice.discount":
            marks["bills"].add(target_id)
        elif appointment is not None:
            marks["visits"].add(appointment)
    return marks
