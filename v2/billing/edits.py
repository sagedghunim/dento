"""«تعديل الحسابات» (Saged, 2026-11-30): the desk fixes a mistake in the money it recorded, from the patient file.

Two changes, each with its reason, inside the clinic's edit window (core.edits), audited and told to the owner:

- a payment's amount (recorded 500, really 400). The bill's paid moves with it, and so does the day the money was
  taken: its report, the doctor's and the clinic's day, and, when that day's drawer was closed already, the closed
  drawer's expected amount (Saged: "تقرير 28 يتغير"; today's drawer is not touched: she really took 400).
- a bill's discount: one given by mistake taken off, or a forgotten one put on. Never a procedure's price.
"""

from django.utils.translation import gettext as _

from audit.services import record_change
from core import edits, sql
from core.days import business_day
from core.errors import ApiError
from summaries.services import Deltas

from . import discounts, services

PAYMENT_FIELDS = ("id", "invoice_id", "patient_id", "doctor_id", "kind", "method", "amount", "refunded", "refund_of_id",
                  "day", "shift_id", "section_id", "is_deposit")


def _not_editable():
    return ApiError("not_editable", _("This payment can't be changed here."), 409)


def payment(ctx, payment_id):
    found = sql.row(ctx, f'SELECT {", ".join(PAYMENT_FIELDS)} FROM "billing_payment" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, payment_id])
    if found is None:
        raise services.not_found("payment")
    return dict(zip(PAYMENT_FIELDS, found))


def edit_payment(ctx, payment_id, amount, expected, reason):
    """PUT payments/{id}/amount {amount, expected, reason}: the amount the patient really paid.

    `expected` is the amount the screen showed: another is 409 `stale`. The same amount again is a harmless repeat.
    Only a payment taken from the patient (not a refund, not credit moved between his bills), never below what was
    already given back of it. 0 means he paid nothing (Saged, 2026-11-30: «ما اتدفعتش»): the row stays at 0, out of
    the drawer, the day and the bill's paid, so he owes it again; the procedure and its bill are untouched.
    A closed drawer's shortage taken from pay follows a fix that shrinks it, and his installment plan is checked
    again (round 2). Lock order: patient -> appointment -> invoice -> payment -> shift -> deduction -> plan ->
    doctor-days -> clinic-days. Returns (payment, invoice).
    """
    reason = edits.clean_reason(reason)
    ctx.require("billing.edit")
    first = payment(ctx, payment_id)
    _lock_patient(ctx, first["patient_id"])
    invoice, appointment = services._lock_invoice(ctx, first["invoice_id"])
    if appointment is not None:
        from scheduling.rules import check_scope

        check_scope(ctx, appointment["section_id"], appointment["doctor_id"])
    found = sql.row(ctx, f'SELECT {", ".join(PAYMENT_FIELDS)} FROM "billing_payment" WHERE clinic_id = %s AND id = %s '
                         "FOR UPDATE", [ctx.clinic_id, payment_id])
    current = dict(zip(PAYMENT_FIELDS, found))
    if current["kind"] != "payment" or current["method"] == "credit" or current["refund_of_id"] is not None:
        raise _not_editable()
    if invoice["status"] != "open":
        raise ApiError("invoice_void", _("This invoice was voided."), 409)
    if current["amount"] == amount:
        return current, invoice
    edits.check(ctx, "billing.edit", current["day"], reason)
    if current["amount"] != expected:
        raise ApiError("stale", _("This payment changed meanwhile. Reload and try again."), 409,
                       fields={"amount": current["amount"]})
    if amount < 0:
        raise ApiError("invalid", _("Enter an amount."), fields={"amount": "range"})
    if amount < current["refunded"]:
        raise ApiError("below_refunded", _("Part of this payment was already given back: it can't be less than that."),
                       409, fields={"amount": "range"})
    # A refund waiting for the owner's OK was asked on this amount (review, 2026-11-30): settle it first. Safe without
    # a lock on the request: check_refund_request holds this payment's row lock until its request is kept.
    if sql.row(ctx, 'SELECT 1 FROM "finance_cash_request" WHERE clinic_id = %s AND kind = \'refund\' '
                    "AND status = 'pending' AND (data->>'payment_id')::bigint = %s LIMIT 1", [ctx.clinic_id, payment_id]):
        raise ApiError("refund_waiting", _("A refund of this payment is waiting for the owner's OK: settle it first."),
                       409, fields={"amount": "refund_waiting"})
    change = amount - current["amount"]
    sql.run(ctx, 'UPDATE "billing_payment" SET amount = %s WHERE clinic_id = %s AND id = %s',
            [amount, ctx.clinic_id, payment_id])
    # The deposit held moves with a deposit payment, and never stays above what is paid.
    deposit_change = change if current["is_deposit"] else 0
    updated = services._invoice(sql.row(ctx, f"""
        UPDATE "billing_invoice" SET paid = paid + %s, deposit = greatest(0, least(deposit + %s, paid + %s))
         WHERE clinic_id = %s AND id = %s RETURNING {services.INVOICE_COLUMNS}""",
                                         [change, deposit_change, change, ctx.clinic_id, invoice["id"]]))
    shift = _move_closed_shift(ctx, current, change)
    deduction = _follow_deduction(ctx, shift, reason) if shift and change < 0 else None
    _recheck_plan(ctx, current["patient_id"], reason)
    day = current["day"]
    deltas = Deltas()
    if current["doctor_id"] is not None:
        deltas.doctor_day(day, current["doctor_id"], collected=change)
    deltas.money_day(day, current["section_id"], current["method"], collected=change)
    deltas.clinic_day(day, collected=change)
    if appointment is not None:
        deltas.clinic_day(appointment["day"])  # the visit's day shows what is owed
    deltas.write_doctors(ctx)
    deltas.write_clinics(ctx)
    record_change(ctx, "payment.edit", "payment", payment_id, patient_id=current["patient_id"],
                  before={"amount": current["amount"]}, after={"amount": amount}, reason=reason, day=day.isoformat(),
                  invoice=invoice["id"], **({"shift": shift} if shift else {}),
                  **({"deduction": deduction} if deduction else {}))
    current["amount"] = amount
    return current, updated


def _lock_patient(ctx, patient_id):
    """The patient first, as collecting and installments lock him: his plan is checked again after the change."""
    sql.row(ctx, 'SELECT id FROM "patients_patient" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
            [ctx.clinic_id, patient_id])


def _follow_deduction(ctx, shift_id, reason):
    """A fix that leaves a closed drawer less short (Saged, 2026-11-30: "عرفت ترجع 100 فكده الخصم هيتشال"): the
    shortage taken from pay is cut to what is still short, or voided when nothing is. The member sees it again
    (seen_at cleared). A fix that makes it shorter leaves it: the owner decides. Returns what was done, or None."""
    from django.utils import timezone

    # No lock here: the caller (_move_closed_shift) already holds this shift's row, and deduct_shortage locks it
    # too, so the difference read is the one the deduction follows (review, 2026-11-30). Keep that order.
    difference = sql.row(ctx, 'SELECT difference FROM "finance_shift" WHERE clinic_id = %s AND id = %s',
                         [ctx.clinic_id, shift_id])[0] or 0
    found = sql.row(ctx, 'SELECT id, membership_id, amount FROM "finance_deduction" WHERE clinic_id = %s '
                         "AND shift_id = %s AND voided_at IS NULL FOR NO KEY UPDATE", [ctx.clinic_id, shift_id])
    if found is None:
        return None
    deduction_id, member, amount = found
    short = max(0, -difference)
    if amount <= short:
        return None
    if short == 0:
        sql.run(ctx, 'UPDATE "finance_deduction" SET voided_at = %s, voided_by_id = %s WHERE clinic_id = %s AND id = %s',
                [timezone.now(), ctx.membership_id, ctx.clinic_id, deduction_id])
        record_change(ctx, "deduction.void", "membership", member, amount=amount, deduction_id=deduction_id,
                      shift_id=shift_id, reason=reason, edit=True)
        return {"id": deduction_id, "voided": True}
    sql.run(ctx, 'UPDATE "finance_deduction" SET amount = %s, seen_at = NULL WHERE clinic_id = %s AND id = %s',
            [short, ctx.clinic_id, deduction_id])
    record_change(ctx, "deduction.cut", "membership", member, before={"amount": amount}, after={"amount": short},
                  deduction_id=deduction_id, shift_id=shift_id, reason=reason, edit=True)
    return {"id": deduction_id, "amount": short}


def _recheck_plan(ctx, patient_id, reason):
    """His installment plan follows a fix (Saged, 2026-11-30: "حوار التقسيط... اعمل برضو"): a running plan now
    covered is done; his last plan, closed as paid, opens again when the fix leaves it short (none other running)."""
    from .installments import _covered, close_if_paid

    found = sql.row(ctx, 'SELECT id, total, status FROM "billing_installment_plan" WHERE clinic_id = %s '
                         "AND patient_id = %s ORDER BY (status = 'active') DESC, id DESC LIMIT 1 FOR NO KEY UPDATE",
                    [ctx.clinic_id, patient_id])
    if found is None:
        return
    plan_id, total, status = found
    if status == "active":
        close_if_paid(ctx, plan_id, reason)
    elif status == "done" and _covered(ctx, [plan_id]).get(plan_id, 0) < total:
        sql.run(ctx, 'UPDATE "billing_installment_plan" SET status = %s, ended_at = NULL WHERE clinic_id = %s '
                     "AND id = %s AND status = 'done'", ["active", ctx.clinic_id, plan_id])
        record_change(ctx, "installment_plan.reopen", "installment_plan", plan_id, patient_id=patient_id,
                      reason=reason, edit=True)


def _move_closed_shift(ctx, current, change):
    """A cash payment of a drawer already closed: what that drawer should have held moves with it. Counted by hand,
    the difference moves too; closed by itself (counted = expected), both move. Returns the shift's id when moved."""
    if current["shift_id"] is None or current["method"] != "cash":
        return None
    # A drawer still open is held FOR SHARE (as a cash entry holds it), so its closing waits for this change and
    # counts the new amount (review, 2026-11-30). A closed drawer is final: its figures move below.
    status = sql.row(ctx, 'SELECT status FROM "finance_shift" WHERE clinic_id = %s AND id = %s',
                     [ctx.clinic_id, current["shift_id"]])
    if status is not None and status[0] == "open":
        status = sql.row(ctx, 'SELECT status FROM "finance_shift" WHERE clinic_id = %s AND id = %s FOR SHARE',
                         [ctx.clinic_id, current["shift_id"]])
        if status[0] == "open":
            return None
    found = sql.row(ctx, """
        UPDATE "finance_shift"
           SET expected = expected + %(change)s,
               counted = CASE WHEN auto_closed THEN greatest(expected + %(change)s, 0) ELSE counted END,
               difference = CASE WHEN auto_closed THEN greatest(expected + %(change)s, 0) - (expected + %(change)s)
                                 ELSE counted - (expected + %(change)s) END
         WHERE clinic_id = %(clinic)s AND id = %(shift)s AND status = 'closed' RETURNING id""",
                    {"change": change, "clinic": ctx.clinic_id, "shift": current["shift_id"]})
    return found[0] if found else None


def edit_discount(ctx, invoice_id, type_id, expected, reason):
    """PUT invoices/{id}/edit-discount {type_id | null, expected_discount, reason}: put one of the clinic's discounts
    on the bill, or take its discount off (null). A type the desk may not apply still needs billing.discount.
    Returns (invoice, versions or None)."""
    reason = edits.clean_reason(reason)
    ctx.require("billing.edit")
    owner = sql.row(ctx, 'SELECT patient_id FROM "billing_invoice" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, invoice_id])
    if owner is None:
        raise services.not_found("invoice")
    _lock_patient(ctx, owner[0])
    invoice, appointment = services._lock_invoice(ctx, invoice_id)
    if appointment is not None:
        from scheduling.rules import check_scope

        check_scope(ctx, appointment["section_id"], appointment["doctor_id"])
    services._require_open(invoice)
    day = appointment["day"] if appointment else business_day(ctx.clinic, _created(ctx, invoice["id"]))
    if type_id is None:
        if invoice["discount"] == 0:
            return invoice, None  # nothing to take off
        edits.check(ctx, "billing.edit", day, reason)
        if invoice["discount"] != expected:
            raise discounts._stale(invoice)
        updated = services.write_discount(ctx, invoice["id"], 0)
    else:
        kind = discounts.get(ctx, type_id)
        percent = kind["value"] if kind["kind"] == "percent" else None
        amount = services.percent_of(invoice["subtotal"], percent) if percent is not None else kind["value"]
        if (invoice["discount_type_id"], invoice["discount"], invoice["discount_percent"]) == (kind["id"], amount, percent):
            return invoice, None  # already so
        edits.check(ctx, "billing.edit", day, reason)
        if not kind["desk_can_apply"]:
            ctx.require("billing.discount")
        if not kind["is_active"]:
            raise discounts._stopped()
        if invoice["discount"] != expected:
            raise discounts._stale(invoice)
        if amount > invoice["subtotal"]:
            raise ApiError("discount_too_large", _("The discount can't be more than the invoice."), 409,
                           fields={"discount": "range"})
        # More paid than the new total stays as the patient's credit (Saged, 2026-11-26).
        updated = services.write_discount(ctx, invoice["id"], amount, kind["id"], kind["name"], percent)
    record_change(ctx, "invoice.discount", "invoice", invoice["id"], patient_id=invoice["patient_id"],
                  before={"discount": invoice["discount"], "type": invoice["discount_type_id"]},
                  after={"discount": updated["discount"], "type": updated["discount_type_id"]}, reason=reason,
                  edit=True)
    _recheck_plan(ctx, invoice["patient_id"], reason)
    version = Deltas().clinic_day(services._visit_day(ctx, invoice, appointment)).write_clinics(ctx)
    return updated, version


def _created(ctx, invoice_id):
    return sql.row(ctx, 'SELECT created_at FROM "billing_invoice" WHERE clinic_id = %s AND id = %s',
                   [ctx.clinic_id, invoice_id])[0]
