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
    already given back of it. Lock order: appointment -> invoice -> payment -> shift -> doctor-days -> clinic-days.
    Returns (payment, invoice).
    """
    reason = edits.clean_reason(reason)
    ctx.require("billing.edit")
    first = payment(ctx, payment_id)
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
    if amount <= 0:
        raise ApiError("invalid", _("Enter an amount."), fields={"amount": "range"})
    if amount < current["refunded"]:
        raise ApiError("below_refunded", _("Part of this payment was already given back: it can't be less than that."),
                       409, fields={"amount": "range"})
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
                  invoice=invoice["id"], **({"shift": shift} if shift else {}))
    current["amount"] = amount
    return current, updated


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
    version = Deltas().clinic_day(services._visit_day(ctx, invoice, appointment)).write_clinics(ctx)
    return updated, version


def _created(ctx, invoice_id):
    return sql.row(ctx, 'SELECT created_at FROM "billing_invoice" WHERE clinic_id = %s AND id = %s',
                   [ctx.clinic_id, invoice_id])[0]
