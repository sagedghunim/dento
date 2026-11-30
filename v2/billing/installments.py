"""Installments (Saged, 2026-11-19; set by the desk, 2026-11-28): what a patient owes, paid in parts on set days.

The desk sets each plan in the patient file (no owner defaults): a down payment today, then the parts she wants,
each pre-filled with what is left divided by their count and each with its own gap after the one before, like the
visit's next-visit rows. Nothing is moved on the bills: payments are taken on the bills as always, and those on the
plan's bills from the moment it was made cover its parts in order. So a part is paid, partly paid, due today, late
or still ahead, worked out when it is read.

Paying ahead never re-splits the plan by itself (Saged, 2026-11-28): a whole number of parts simply drops them; a
payment that leaves a coming part half paid marks the plan `broken`, shown on the Today card, and the desk sets
the rest again (`reschedule`).

A new visit after the plan has its own bill and is paid on its own. One running plan per patient.
"""

import datetime as dt

from django.utils import timezone
from django.utils.translation import gettext as _

from audit.services import record_change
from core import sql
from core.days import business_day
from core.errors import ApiError

MAX_PARTS = 60


def owed(ctx, patient_id):
    """What a new plan must cover: the same sum make() checks (open bills, what is left on each), for the dialog."""
    return int(sql.row(ctx, 'SELECT coalesce(sum(total - paid), 0) FROM "billing_invoice" WHERE clinic_id = %s '
                            "AND patient_id = %s AND status = 'open' AND paid < total", [ctx.clinic_id, patient_id])[0])


def _lock_patient(ctx, patient_id):
    found = sql.row(ctx, 'SELECT id FROM "patients_patient" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                    [ctx.clinic_id, patient_id])  # one plan change at a time for this patient
    if found is None:
        raise ApiError("not_found", _("This patient wasn't found."), 404)


def _checked_parts(request, must_be, today):
    """The desk's parts sorted by day: each with an amount, none before today, adding up to `must_be`."""
    parts = sorted((p["due_on"], p["amount"]) for p in request.get("parts") or [])
    if not parts or any(amount <= 0 for _day, amount in parts) or len(parts) > MAX_PARTS:
        raise ApiError("invalid", _("Each installment needs an amount."), fields={"parts": "amount"})
    if sum(amount for _day, amount in parts) != must_be:
        raise ApiError("invalid", _("The installments must add up to what is owed."), 409,
                       fields={"parts": "sum"}, extra={"owed": must_be})
    if any(day < today for day, _amount in parts):
        raise ApiError("invalid", _("An installment can't be due before today."), fields={"parts": "past"})
    return parts


def _write_parts(ctx, plan_id, patient_id, parts):
    values, params = [], []
    for position, (day, amount) in enumerate(parts):
        values.append("(%s, %s, %s, %s, %s, %s)")
        params += [ctx.clinic_id, plan_id, patient_id, position, day, amount]
    sql.run(ctx, 'INSERT INTO "billing_installment" (clinic_id, plan_id, patient_id, position, due_on, amount) '
                 f"VALUES {', '.join(values)}", params)


def make(ctx, patient_id, request):
    """POST patients/{id}/installments. `request`: `parts` [{due_on, amount}] as the desk set them, the down
    payment being a part due today; they must add up to what is owed. Returns the plan as read."""
    from .services import lock_patient_invoices

    _lock_patient(ctx, patient_id)
    # What is owed, read from the bills locked (patient, then bills by id, as pay does): a checkout paying at the
    # same moment waits, so the plan's total never counts money taken just before it is stored.
    owed = sum(i["total"] - i["paid"] for i in lock_patient_invoices(ctx, patient_id, 0) if i["paid"] < i["total"])
    if owed <= 0:
        raise ApiError("nothing_owed", _("This patient owes nothing to split."), 409)
    running = sql.row(ctx, 'SELECT id FROM "billing_installment_plan" WHERE clinic_id = %s AND patient_id = %s '
                           "AND status = 'active'", [ctx.clinic_id, patient_id])
    if running and not close_if_paid(ctx, running[0]):
        raise ApiError("plan_exists", _("This patient already has installments. Cancel them first."), 409)
    parts = _checked_parts(request, owed, business_day(ctx.clinic))
    plan_id = sql.row(ctx, """
        INSERT INTO "billing_installment_plan" (clinic_id, patient_id, total, status, note, created_at, created_by_id)
        VALUES (%s, %s, %s, 'active', %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, patient_id, owed, (request.get("note") or "")[:200], timezone.now(), ctx.membership_id])[0]
    _write_parts(ctx, plan_id, patient_id, parts)
    record_change(ctx, "installment_plan.create", "installment_plan", plan_id,
                  after={"total": owed, "parts": [[d.isoformat(), a] for d, a in parts]})
    return read(ctx, patient_id)


def reschedule(ctx, patient_id, request):
    """PUT patients/{id}/installments (Saged, 2026-11-28): the desk sets again what is left of the running plan.
    What was paid stays on its day (a half-paid part keeps its paid share); `parts` are the new parts for the rest
    and must add up to it. Returns the plan as read."""
    _lock_patient(ctx, patient_id)
    found = sql.dicts(ctx, 'SELECT id, total FROM "billing_installment_plan" WHERE clinic_id = %s '
                           "AND patient_id = %s AND status = 'active'", [ctx.clinic_id, patient_id])
    if not found:
        raise ApiError("not_found", _("This patient has no installments."), 404)
    plan = found[0]
    today = business_day(ctx.clinic)
    covered = max(0, min(_covered(ctx, [plan["id"]]).get(plan["id"], 0), plan["total"]))
    if covered >= plan["total"]:
        raise ApiError("nothing_owed", _("These installments are paid in full."), 409)
    before = _parts(ctx, [plan["id"]]).get(plan["id"], [])
    # A paid share is paid by now: never dated after today, so the kept parts come first in day order.
    kept = [(min(dt.date.fromisoformat(p["due_on"]), today), p["paid"])
            for p in _states(before, covered, today) if p["paid"] > 0]
    new = _checked_parts(request, plan["total"] - covered, today)
    if len(kept) + len(new) > MAX_PARTS:
        raise ApiError("invalid", _("Each installment needs an amount."), fields={"parts": "amount"})
    parts = kept + new  # kept are all <= today <= new: already in day order
    sql.run(ctx, 'DELETE FROM "billing_installment" WHERE clinic_id = %s AND plan_id = %s', [ctx.clinic_id, plan["id"]])
    _write_parts(ctx, plan["id"], patient_id, parts)
    record_change(ctx, "installment_plan.reschedule", "installment_plan", plan["id"],
                  before={"parts": [[p["due_on"].isoformat(), p["amount"]] for p in before]},
                  after={"parts": [[d.isoformat(), a] for d, a in parts]}, patient_id=patient_id)
    return read(ctx, patient_id)


def pay(ctx, patient_id, amount, method):
    """POST patients/{id}/installments/payments (Saged, 2026-11-22): the patient pays any amount toward the plan.
    It is taken on the plan's bills, the oldest first, and covers the parts in order. More than is due never
    re-splits the plan (Saged, 2026-11-28): see `broken`. Returns (plan, payments)."""
    from summaries.services import Deltas

    from .services import collect_earlier, lock_patient_invoices

    _lock_patient(ctx, patient_id)
    found = sql.dicts(ctx, 'SELECT id, total, created_at FROM "billing_installment_plan" WHERE clinic_id = %s '
                           "AND patient_id = %s AND status = 'active'", [ctx.clinic_id, patient_id])
    if not found:
        raise ApiError("not_found", _("This patient has no installments."), 404)
    plan = found[0]
    today = business_day(ctx.clinic)
    covered = _covered(ctx, [plan["id"]]).get(plan["id"], 0)
    if amount > plan["total"] - covered:
        raise ApiError("over_balance", _("The amount is more than what is left of the installments."), 409,
                       fields={"amount": "over_balance"})
    bills = [i for i in lock_patient_invoices(ctx, patient_id, 0) if i["created_at"] <= plan["created_at"]]
    deltas = Deltas()
    payments = collect_earlier(ctx, bills, 0, amount, method, deltas, today, note=_("Installment"))
    deltas.write_doctors(ctx)
    deltas.write_clinics(ctx)
    close_if_paid(ctx, plan["id"])
    return read(ctx, patient_id), payments


def broken(states, today):
    """True when money paid ahead left a coming part half paid (Saged, 2026-11-28: owes 200 in parts of 20, pays
    110): the plan is never re-split by itself; the Today card tells the desk to set it again."""
    day = today.isoformat()
    return any(p["due_on"] > day and 0 < p["paid"] < p["amount"] for p in states)


def close_if_paid(ctx, plan_id, reason=None):
    """A running plan paid in full is done (Saged, 2026-11-23), so a new one can start. True when it is closed."""
    total = sql.row(ctx, 'SELECT total FROM "billing_installment_plan" WHERE clinic_id = %s AND id = %s '
                         "AND status = 'active'", [ctx.clinic_id, plan_id])
    if total is None or _covered(ctx, [plan_id]).get(plan_id, 0) < total[0]:
        return False
    sql.run(ctx, 'UPDATE "billing_installment_plan" SET status = %s, ended_at = %s WHERE clinic_id = %s AND id = %s '
                 "AND status = 'active'", ["done", timezone.now(), ctx.clinic_id, plan_id])
    record_change(ctx, "installment_plan.done", "installment_plan", plan_id,
                  **({"reason": reason, "edit": True} if reason else {}))  # closed by a «تعديل» fix
    return True


def cancel(ctx, patient_id):
    """DELETE patients/{id}/installments: the running plan stops; what is owed stays on the bills."""
    found = sql.row(ctx, 'UPDATE "billing_installment_plan" SET status = %s, ended_at = %s WHERE clinic_id = %s '
                         "AND patient_id = %s AND status = 'active' RETURNING id", [
        "cancelled", timezone.now(), ctx.clinic_id, patient_id])
    if found is None:
        raise ApiError("not_found", _("This patient has no installments."), 404)
    record_change(ctx, "installment_plan.cancel", "installment_plan", found[0])
    return read(ctx, patient_id)


def _covered(ctx, plans):
    """{plan id: what of it is covered}: what was paid on its bills since it was made (payments less refunds), or
    more when its bills now owe less than that leaves (a discount, a procedure taken off, a bill voided after the
    plan: Saged, 2026-11-29, "370 left, 197.34 refused"): the plan never asks for more than its bills owe, and what
    came off covers the parts in order, like a payment. One statement."""
    if not plans:
        return {}
    rows = sql.rows(ctx, """
        SELECT pl.id, pl.total,
               coalesce((SELECT sum(CASE WHEN y.kind = 'refund' THEN -y.amount ELSE y.amount END)
                           FROM "billing_invoice" i
                           JOIN "billing_payment" y ON y.clinic_id = i.clinic_id AND y.invoice_id = i.id
                                                   AND y.received_at >= pl.created_at
                          WHERE i.clinic_id = pl.clinic_id AND i.patient_id = pl.patient_id
                            AND i.created_at <= pl.created_at), 0),
               coalesce((SELECT sum(greatest(i.total - i.paid, 0)) FROM "billing_invoice" i
                          WHERE i.clinic_id = pl.clinic_id AND i.patient_id = pl.patient_id
                            AND i.created_at <= pl.created_at AND i.status = 'open'), 0)
          FROM "billing_installment_plan" pl
         WHERE pl.clinic_id = %s AND pl.id = ANY(%s::bigint[])""", [ctx.clinic_id, list(plans)])
    return {plan_id: max(int(paid), int(total) - int(owes)) for plan_id, total, paid, owes in rows}


def _parts(ctx, plan_ids):
    found = {}
    for r in sql.rows(ctx, 'SELECT plan_id, position, due_on, amount FROM "billing_installment" WHERE clinic_id = %s '
                           "AND plan_id = ANY(%s::bigint[]) ORDER BY plan_id, position", [ctx.clinic_id, list(plan_ids)]):
        found.setdefault(r[0], []).append({"position": r[1], "due_on": r[2], "amount": r[3]})
    return found


def _states(parts, covered, today):
    """Each part with what of it is paid and its state; the money paid goes to the earliest parts first."""
    left, out = covered, []
    for p in parts:
        paid = max(0, min(p["amount"], left))
        left -= paid
        state = ("paid" if paid >= p["amount"] else "late" if p["due_on"] < today
                 else "today" if p["due_on"] == today else "ahead")
        out.append({**p, "due_on": p["due_on"].isoformat(), "paid": paid, "state": state})
    return out


def read(ctx, patient_id):
    """The running plan (or the last one) with its parts and their states, or None."""
    row = sql.dicts(ctx, 'SELECT id, total, status, note, created_at FROM "billing_installment_plan" '
                         "WHERE clinic_id = %s AND patient_id = %s ORDER BY (status = 'active') DESC, id DESC LIMIT 1",
                    [ctx.clinic_id, patient_id])
    if not row:
        return None
    plan = row[0]
    today = business_day(ctx.clinic)
    covered = _covered(ctx, [plan["id"]]).get(plan["id"], 0)
    parts = _states(_parts(ctx, [plan["id"]]).get(plan["id"], []), covered, today)
    late = sum(p["amount"] - p["paid"] for p in parts if p["state"] == "late")
    return {"id": plan["id"], "total": plan["total"], "status": plan["status"], "note": plan["note"],
            "created_at": plan["created_at"].isoformat(), "paid": min(covered, plan["total"]),
            "left": max(0, plan["total"] - covered), "late": late, "parts": parts,
            "finished": covered >= plan["total"], "broken": plan["status"] == "active" and broken(parts, today)}


def earlier(ctx, patient_id, skip=None, limit=10):
    """The patient's ended plans (paid in full or cancelled), newest first, kept in sight (Saged, 2026-11-28):
    a new plan closes the old one but never wipes it. [{id, total, status, created_at, ended_at, parts}]."""
    rows = sql.dicts(ctx, 'SELECT id, total, status, created_at, ended_at FROM "billing_installment_plan" '
                          "WHERE clinic_id = %s AND patient_id = %s AND status <> 'active' AND id <> %s "
                          "ORDER BY id DESC LIMIT %s", [ctx.clinic_id, patient_id, skip or 0, limit])
    parts = _parts(ctx, [r["id"] for r in rows]) if rows else {}
    return [{**r, "parts": parts.get(r["id"], [])} for r in rows]


def due(ctx, today=None, limit=50):
    """Running plans with a part due today or late and not paid: [{patient, amount due today, late}], for Today."""
    # Nearly every running plan has a part due by now (the down payment), and whether it is still unpaid is only
    # known in Python: so the plans are read in pages by id until `limit` are due, never cut before the check.
    today = today or business_day(ctx.clinic)
    out, after = [], 0
    while len(out) < limit:
        plans = sql.dicts(ctx, """
            SELECT pl.id, pl.patient_id, pl.total, p.full_name, p.file_no FROM "billing_installment_plan" pl
              JOIN "patients_patient" p ON p.clinic_id = pl.clinic_id AND p.id = pl.patient_id
             WHERE pl.clinic_id = %s AND pl.status = 'active' AND pl.id > %s
               AND EXISTS (SELECT 1 FROM "billing_installment" i WHERE i.clinic_id = pl.clinic_id AND i.plan_id = pl.id
                            AND i.due_on <= %s)
             ORDER BY pl.id LIMIT 200""", [ctx.clinic_id, after, today])
        if not plans:
            break
        after = plans[-1]["id"]
        covered = _covered(ctx, [p["id"] for p in plans])
        parts = _parts(ctx, [p["id"] for p in plans])
        for p in plans:
            states = _states(parts.get(p["id"], []), covered.get(p["id"], 0), today)
            late = sum(s["amount"] - s["paid"] for s in states if s["state"] == "late")
            now = sum(s["amount"] - s["paid"] for s in states if s["state"] == "today")
            half = broken(states, today)
            if late or now or half:
                out.append({"patient_id": p["patient_id"], "name": p["full_name"], "file_no": p["file_no"],
                            "today": now, "late": late, "broken": half})
        if len(plans) < 200:
            break
    return out[:limit]


def by_patient(ctx, patient_ids, today=None):
    """{patient id: {late, ahead, broken}} for the patients given who have a running plan: what of it is late,
    what is not due yet (the just-out card leaves it out of "take from him", Saged 2026-11-28) and whether it
    needs setting again."""
    if not patient_ids:
        return {}
    today = today or business_day(ctx.clinic)
    plans = dict(sql.rows(ctx, 'SELECT id, patient_id FROM "billing_installment_plan" WHERE clinic_id = %s '
                               "AND status = 'active' AND patient_id = ANY(%s::bigint[])", [ctx.clinic_id, list(patient_ids)]))
    if not plans:
        return {}
    covered, parts = _covered(ctx, plans), _parts(ctx, plans)
    out = {}
    for plan_id, patient_id in plans.items():
        states = _states(parts.get(plan_id, []), covered.get(plan_id, 0), today)
        out[patient_id] = {
            "late": sum(s["amount"] - s["paid"] for s in states if s["state"] == "late"),
            "ahead": sum(s["amount"] - s["paid"] for s in states if s["state"] == "ahead"),
            "broken": broken(states, today)}
    return out


def late_by_patient(ctx, patient_ids, today=None):
    """{patient id: late amount} for the patients given (search results, Book's warning)."""
    return {pid: v["late"] for pid, v in by_patient(ctx, patient_ids, today).items() if v["late"]}
