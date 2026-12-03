"""Invoices and payments (design 5.3). Every function runs inside the request's shard transaction.

Lock order (design 5.0): the appointment, then the invoice, then [void, remove-line: its patient
packages (7a)], then the payment row, then the invoice counter, then the open cash shift (8a: FOR
SHARE, or opened by a cash entry when none is open), then doctor-days, then money-days, then
clinic-days. Recording a procedure takes the package before the invoice (7a); its appointment lock
keeps that from cycling. Invoice endpoints read the invoice without a lock first only to learn its
appointment, which never changes.

A booking deposit (Saged, 2026-11-16) is a payment taken with the booking (scheduling.services.book) through the
same `collect`. The invoice remembers how much of it is still held (`deposit`): only up to that may `paid` be more
than `total` (`fits`), because a deposit is taken before the visit's charges are known. What is paid over the total is
a credit the desk refunds by hand; nothing ever owes a negative amount. The visit's own line follows the visit
(`set_visit_line`): a no-show stops charging it, and the arrival recompute changes it, while only the deposit is paid.

Discount types (billing.discounts) add no lock to this order: applying one holds the appointment and the invoice
and reads the type without a lock (the invoice keeps its own copy of the name and the percent); managing them takes
the clinic row (6) and then the type's row, and nothing else.
"""

import json

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from audit.services import record_change
from clinics.services import take_numbers
from core import sql
from core.days import business_day
from core.errors import ApiError
from summaries.services import Deltas

APPOINTMENT_LOCK_SQL = """
    SELECT a.id, a.status, a.day, a.doctor_id, a.patient_id, a.service_id, a.fee, a.is_follow_up, s.name, a.section_id,
           a.qty
      FROM "scheduling_appointment" a
      JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id
     WHERE a.clinic_id = %s AND a.id = %s FOR NO KEY UPDATE OF a"""
INVOICE_COLUMNS = ("id, number, status, patient_id, appointment_id, subtotal, discount, total, paid, discount_type_id, "
                   "discount_name, discount_percent, deposit")
INVOICE_FIELDS = tuple(name.strip() for name in INVOICE_COLUMNS.split(","))


def _invoice(values):
    return dict(zip(INVOICE_FIELDS, values))


def fits(invoice, total):
    """Whether what is paid fits a bill of `total`: within it, or within the booking deposit still held. Checked
    when a bill's charge changes; more paid than that is the patient's credit only where a rule says so (a no-show,
    a payment over everything at booking: Saged, 2026-11-29). The invoice table only checks paid >= 0."""
    return invoice["paid"] <= max(total, invoice["deposit"])


def percent_of(subtotal, percent):
    """A percent discount in whole piastres, half a piastre rounding up. The invoice table checks the same sum
    (invoice_discount_percent_valid) and move_subtotal computes it in SQL."""
    return (subtotal * percent + 50) // 100


def move_subtotal(ctx, invoice_id, amount):
    """Under the invoice's lock: add `amount` (negative for a removed line) to the subtotal. An invoice that carries
    a percent discount type gets its discount computed again in the same statement; any other discount stays.
    Returns the invoice as it now is."""
    discount = ("CASE WHEN discount_percent IS NULL THEN discount "
                "ELSE ((subtotal + %(amount)s) * discount_percent + 50) / 100 END")
    return _invoice(sql.row(ctx, f"""
        UPDATE "billing_invoice"
           SET subtotal = subtotal + %(amount)s, discount = {discount}, total = subtotal + %(amount)s - {discount}
         WHERE clinic_id = %(clinic)s AND id = %(invoice)s RETURNING {INVOICE_COLUMNS}""",
                            {"amount": amount, "clinic": ctx.clinic_id, "invoice": invoice_id}))


def not_found(what):
    messages = {
        "appointment": _("This appointment wasn't found."),
        "invoice": _("This invoice wasn't found."),
        "payment": _("This payment wasn't found."),
        "line": _("This line wasn't found."),
        "service": _("This service wasn't found."),
    }
    return ApiError("not_found", messages[what], 404)


def lock_appointment(ctx, appointment_id):
    found = sql.row(ctx, APPOINTMENT_LOCK_SQL, [ctx.clinic_id, appointment_id])
    if found is None:
        raise not_found("appointment")
    appointment = dict(zip(("id", "status", "day", "doctor_id", "patient_id", "service_id", "fee", "is_follow_up",
                            "service_name", "section_id", "qty"), found))
    from scheduling.rules import check_scope

    check_scope(ctx, appointment["section_id"], appointment["doctor_id"])  # design G1: another section's visit is 404
    return appointment


def open_invoice(ctx, appointment_id, lock=True):
    found = sql.row(ctx, f'SELECT {INVOICE_COLUMNS} FROM "billing_invoice" WHERE clinic_id = %s AND appointment_id = %s '
                         "AND status = 'open'" + (" FOR NO KEY UPDATE" if lock else ""), [ctx.clinic_id, appointment_id])
    return _invoice(found) if found else None


def line_description(appointment):
    return appointment["service_name"][:200]


def booked_extras_of(ctx, appointment):
    """The visit's more procedures (scheduling Appointment.extras), from the dict when it carries them."""
    if "extras" in appointment:
        value = appointment["extras"]
    else:
        found = sql.row(ctx, 'SELECT extras FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s',
                        [ctx.clinic_id, appointment["id"]])
        value = found[0] if found else None
    if isinstance(value, (str, bytes)):  # raw SQL hands jsonb back as text (Django's driver setup)
        value = json.loads(value)
    return value or []


def create_invoice(ctx, appointment, number, paid=0, deposit=0):
    """The visit's invoice with one line for its service at the appointment's fee (one statement). `deposit` is
    the part of `paid` that is a booking deposit. A booking for 3 of a procedure is one line of qty 3. More
    procedures booked with it (Saged, 2026-11-27) are a line each, after it; the fee is the total of them all."""
    fee = appointment["fee"]
    extras = booked_extras_of(ctx, appointment)
    own = fee - sum(e["amount"] for e in extras)  # the first service's own line
    qty = appointment.get("qty") or 1
    if own % qty:
        qty = 1
    services = [appointment["service_id"]] + [e["service_id"] for e in extras]
    names = [line_description(appointment)] + [e["name"][:200] for e in extras]
    counts = [qty] + [e["qty"] if e["amount"] % e["qty"] == 0 else 1 for e in extras]
    amounts = [own] + [e["amount"] for e in extras]
    units = [a // c for a, c in zip(amounts, counts)]
    now = timezone.now()
    found = sql.row(ctx, f"""
        WITH inv AS (
            INSERT INTO "billing_invoice" (clinic_id, number, patient_id, appointment_id, status, subtotal, discount,
                                           total, paid, deposit, created_at, created_by_id)
            VALUES (%s, %s, %s, %s, 'open', %s, 0, %s, %s, %s, %s, %s) RETURNING {INVOICE_COLUMNS}),
        line AS (
            INSERT INTO "billing_invoice_line" (clinic_id, invoice_id, kind, service_id, description, qty, unit_price,
                                                amount, from_list, booked_n, created_by_id, created_at)
            SELECT %s, inv.id, 'service', l.service_id, l.description, l.qty, l.unit_price, l.amount, true,
                   CASE WHEN l.n > 1 THEN l.n - 1 END, %s, %s
              FROM inv, unnest(%s::bigint[], %s::text[], %s::int[], %s::bigint[], %s::bigint[])
                        WITH ORDINALITY AS l(service_id, description, qty, unit_price, amount, n)
             ORDER BY l.n)
        SELECT {INVOICE_COLUMNS} FROM inv""", [
        ctx.clinic_id, number, appointment["patient_id"], appointment["id"], fee, fee, paid, deposit, now,
        ctx.membership_id,
        ctx.clinic_id, ctx.membership_id, now, services, names, counts, units, amounts])
    return _invoice(found)


def ensure_invoice(ctx, appointment, number=None, paid=0):
    """The visit's open invoice, created if missing. Call it under the appointment's lock.

    Returns (invoice, created). `number` is an invoice number already taken (booking takes
    it before the summary rows, design 5.1); `paid` is used only when the invoice is new.
    """
    invoice = open_invoice(ctx, appointment["id"]) if number is None else None
    if invoice is not None:
        return invoice, False
    if number is None:
        number = take_numbers(ctx, "invoice")[0]
    return create_invoice(ctx, appointment, number, paid), True


def collect(ctx, appointment, amount, method, deltas, note="", invoice_number=None, today=None, shift_id=None,
            deposit=False):
    """Take a payment for a locked appointment and record its summary changes in `deltas`.

    `today` is the request's business day when the caller already worked it out, so one request
    never straddles two days. `shift_id` is the open cash shift when the caller already took it (booking takes
    it before its doctor-day, design 5.0 8a). `deposit` is a booking deposit: only with a new booking (so the
    invoice is new), and it may be more than the fee. Returns (payment dict, invoice dict).
    """
    if amount <= 0:
        raise ApiError("invalid", _("Enter an amount."), fields={"amount": "range"})
    invoice = None if invoice_number is not None else open_invoice(ctx, appointment["id"])
    if deposit and invoice is not None:
        raise ApiError("invalid", "a deposit is taken with the booking", fields={"payment.deposit": "booking"})
    if invoice is None:
        if amount > appointment["fee"] and not deposit:
            raise _over_balance()
        if invoice_number is None:
            invoice_number = take_numbers(ctx, "invoice")[0]
        invoice = create_invoice(ctx, appointment, invoice_number, paid=amount, deposit=amount if deposit else 0)
    else:
        updated = sql.row(ctx, f'UPDATE "billing_invoice" SET paid = paid + %s WHERE clinic_id = %s AND id = %s '
                               f"AND status = 'open' AND paid + %s <= total RETURNING {INVOICE_COLUMNS}",
                          [amount, ctx.clinic_id, invoice["id"], amount])
        if updated is None:
            raise _over_balance()
        invoice = _invoice(updated)
    today = today or business_day(ctx.clinic)
    section_id = appointment.get("section_id")
    if section_id is None and "section_id" not in appointment:
        section_id = _section_of(ctx, appointment["id"])
    payment = _insert_payment(ctx, invoice, appointment["patient_id"], appointment["doctor_id"], "payment", method,
                              amount, today, note, section_id=section_id, shift_id=shift_id, is_deposit=deposit)
    deltas.doctor_day(today, appointment["doctor_id"], collected=amount)
    deltas.money_day(today, section_id, method, collected=amount)
    deltas.clinic_day(today, collected=amount)
    deltas.clinic_day(appointment["day"])  # the visit's day shows what is owed
    return payment, invoice


def _over_balance():
    return ApiError("over_balance", _("The amount is more than what is owed."), 409, fields={"amount": "over_balance"})


def _section_of(ctx, appointment_id):
    """The visit's section, for a caller whose appointment row didn't carry it."""
    if appointment_id is None:
        return None
    found = sql.row(ctx, 'SELECT section_id FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, appointment_id])
    return found[0] if found else None


def _insert_payment(ctx, invoice, patient_id, doctor_id, kind, method, amount, day, note, refund_of=None,
                    section_id=None, shift_id=None, is_deposit=False):
    """Every payment and refund row comes through here, so the register rule (F1) holds in one place:
    cash always joins an open shift, opening one when none is open (finance.services.shift_for); other
    methods join one when it is open.

    For other methods the open shift is locked FOR SHARE inside the INSERT itself (lock order 8a). A close
    holds the shift FOR NO KEY UPDATE: a cash entry waits for it, re-checks `status = 'open'`, and opens a
    new shift, so a closed shift never gains a payment after its count.
    """
    now = timezone.now()
    if method == "credit":  # credit moved between bills: no money moves, so no shift (models.STORED_METHODS)
        payment_id = sql.row(ctx, """
            INSERT INTO "billing_payment" (clinic_id, invoice_id, patient_id, doctor_id, kind, method, amount,
                                           refunded, refund_of_id, received_at, day, received_by_id, note, shift_id,
                                           section_id, is_deposit)
            VALUES (%s, %s, %s, %s, %s, 'credit', %s, 0, %s, %s, %s, %s, %s, NULL, %s, false) RETURNING id""", [
            ctx.clinic_id, invoice["id"], patient_id, doctor_id, kind, amount, refund_of, now, day, ctx.membership_id,
            note, section_id])[0]
        return {"id": payment_id, "invoice_id": invoice["id"], "patient_id": patient_id, "doctor_id": doctor_id,
                "kind": kind, "method": method, "amount": amount, "refunded": 0, "refund_of_id": refund_of,
                "received_at": now, "day": day, "note": note, "shift_id": None, "section_id": section_id,
                "is_deposit": False}
    if method == "cash":
        from finance.services import shift_for

        shift_id = shift_id or shift_for(ctx, "cash")
        payment_id = sql.row(ctx, """
            INSERT INTO "billing_payment" (clinic_id, invoice_id, patient_id, doctor_id, kind, method, amount,
                                           refunded, refund_of_id, received_at, day, received_by_id, note, shift_id,
                                           section_id, is_deposit)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
            ctx.clinic_id, invoice["id"], patient_id, doctor_id, kind, method, amount, refund_of, now, day,
            ctx.membership_id, note, shift_id, section_id, is_deposit])[0]
        return {"id": payment_id, "invoice_id": invoice["id"], "patient_id": patient_id, "doctor_id": doctor_id,
                "kind": kind, "method": method, "amount": amount, "refunded": 0, "refund_of_id": refund_of,
                "received_at": now, "day": day, "note": note, "shift_id": shift_id, "section_id": section_id,
                "is_deposit": is_deposit}
    payment_id, shift_id = sql.row(ctx, """
        INSERT INTO "billing_payment" (clinic_id, invoice_id, patient_id, doctor_id, kind, method, amount, refunded,
                                       refund_of_id, received_at, day, received_by_id, note, shift_id, section_id,
                                       is_deposit)
        SELECT %s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, %s, s.id, %s, %s
          FROM (SELECT 1) one LEFT JOIN (SELECT id FROM "finance_shift" WHERE clinic_id = %s AND status = 'open'
                                          FOR SHARE) s ON true
        RETURNING id, shift_id""", [
        ctx.clinic_id, invoice["id"], patient_id, doctor_id, kind, method, amount, refund_of, now, day,
        ctx.membership_id, note, section_id, is_deposit, ctx.clinic_id])
    return {"id": payment_id, "invoice_id": invoice["id"], "patient_id": patient_id, "doctor_id": doctor_id,
            "kind": kind, "method": method, "amount": amount, "refunded": 0, "refund_of_id": refund_of,
            "received_at": now, "day": day, "note": note, "shift_id": shift_id, "section_id": section_id,
            "is_deposit": is_deposit}


def pay(ctx, appointment_id, amount, method, note=""):
    """POST appointments/{id}/payments. Returns (payment, invoice, version of the visit's day)."""
    appointment = lock_appointment(ctx, appointment_id)
    if appointment["status"] == "cancelled":
        raise _cancelled()
    deltas = Deltas()
    payment, invoice = collect(ctx, appointment, amount, method, deltas, note)
    deltas.write_doctors(ctx)
    versions = deltas.write_clinics(ctx)
    return payment, invoice, versions[appointment["day"]]


def _cancelled():
    return ApiError("cancelled", _("This visit was cancelled."), 409)


def invoice_for_visit(ctx, appointment_id):
    """POST appointments/{id}/invoice: ensure the visit's invoice, so lines and discounts can address it."""
    appointment = lock_appointment(ctx, appointment_id)
    if appointment["status"] == "cancelled":
        raise _cancelled()
    invoice, created = ensure_invoice(ctx, appointment)
    version = None
    if created:
        version = Deltas().clinic_day(appointment["day"]).write_clinics(ctx)[appointment["day"]]
    return invoice, created, version


def cancel_invoice(ctx, appointment_id):
    """For a cancel, under the appointment's lock: refuse while money is paid; void an unpaid open invoice."""
    invoice = open_invoice(ctx, appointment_id)
    if invoice is None:
        return None
    if invoice["paid"] > 0:
        raise ApiError("refund_first", _("Refund the payments before cancelling this visit."), 409)
    _void(ctx, invoice, reason="cancel")
    return invoice


def _void(ctx, invoice, reason):
    void_packages(ctx, invoice["id"])  # F7: a package with no session used goes with its invoice
    sql.run(ctx, "UPDATE \"billing_invoice\" SET status = 'void', voided_at = %s, voided_by_id = %s "
                 "WHERE clinic_id = %s AND id = %s AND status = 'open' AND paid = 0",
            [timezone.now(), ctx.membership_id, ctx.clinic_id, invoice["id"]])
    record_change(ctx, "invoice.void", "invoice", invoice["id"], before={"status": "open", "total": invoice["total"]},
                  after={"status": "void"}, reason=reason, patient_id=invoice["patient_id"])


def _lock_invoice(ctx, invoice_id):
    """Lock the invoice's appointment, then the invoice. Returns (invoice, appointment or None)."""
    found = sql.row(ctx, 'SELECT appointment_id FROM "billing_invoice" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, invoice_id])
    if found is None:
        raise not_found("invoice")
    appointment = lock_appointment(ctx, found[0]) if found[0] else None
    invoice = _invoice(sql.row(ctx, f'SELECT {INVOICE_COLUMNS} FROM "billing_invoice" WHERE clinic_id = %s AND id = %s '
                                    "FOR NO KEY UPDATE", [ctx.clinic_id, invoice_id]))
    return invoice, appointment


def _require_open(invoice):
    if invoice["status"] != "open":
        raise ApiError("invoice_void", _("This invoice was voided."), 409)


def _visit_day(ctx, invoice, appointment):
    return appointment["day"] if appointment else business_day(ctx.clinic)


def price_locked():
    """No one charges a price that isn't the clinic's list price, the owner included (Saged, 2026-11-16). A lower
    bill is a discount (a discount type, or a typed amount under billing.discount)."""
    return ApiError("price_locked", _("The price comes from the clinic's price list."), 403,
                    fields={"unit_price": "locked"})


def add_line(ctx, invoice_id, kind, service_id, description, qty, unit_price):
    """A service from the list at its list price (billing.collect, the endpoint's code). A line with no service, or
    a price other than the list's, is refused for everyone: 403 price_locked (Saged, 2026-11-16)."""
    invoice, appointment = _lock_invoice(ctx, invoice_id)
    _require_open(invoice)
    if service_id is None:
        raise price_locked()
    service = sql.row(ctx, 'SELECT id, name, price, is_active, kind FROM "clinics_service" WHERE clinic_id = %s AND id = %s',
                      [ctx.clinic_id, service_id])
    if service is None:
        raise not_found("service")
    if not service[3]:
        raise ApiError("invalid", _("This service isn't offered any more."), fields={"service_id": "inactive"})
    if service[4] == "consultation" and sql.row(ctx, """
            SELECT 1 FROM "billing_invoice_line" l
              JOIN "clinics_service" s ON s.clinic_id = l.clinic_id AND s.id = l.service_id
             WHERE l.clinic_id = %s AND l.invoice_id = %s AND s.kind = 'consultation' LIMIT 1""",
                                                [ctx.clinic_id, invoice["id"]]):
        # One consultation a visit (Saged, 2026-11-19): it is never charged twice on one bill.
        raise ApiError("already_added", _("This visit already has a consultation."), 409,
                       fields={"service_id": "already_added"})
    if unit_price is not None and unit_price != service[2]:
        raise price_locked()
    description = description or service[1]
    unit_price, from_list = service[2], True
    amount = qty * unit_price
    line_id = sql.row(ctx, """
        INSERT INTO "billing_invoice_line" (clinic_id, invoice_id, kind, service_id, description, qty, unit_price, amount,
                                            from_list, created_by_id, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, invoice["id"], kind, service_id, description[:200], qty, unit_price, amount, from_list,
        ctx.membership_id, timezone.now()])[0]
    move_subtotal(ctx, invoice["id"], amount)
    version = Deltas().clinic_day(_visit_day(ctx, invoice, appointment)).write_clinics(ctx)
    return line_id, version


def is_visit_line(line, visit_service_id):
    """The visit's own service line: the one that charges the visit's service. Removing it is a 100% discount."""
    return line["kind"] == "service" and visit_service_id is not None and line["service_id"] == visit_service_id


def may_remove_line(ctx, line, visit_service_id, today=None):
    """Who may remove a line (chief judge M1, decision 2; design 5.3).

    billing.discount may remove any line. Without it, a person with billing.collect may remove only a line they
    added themselves on the current business day, and never the visit's own service line, so the desk can fix its
    own mis-tap without lowering what the visit costs.
    """
    if ctx.can("billing.discount"):
        return True
    if not ctx.can("billing.collect") or is_visit_line(line, visit_service_id):
        return False
    today = today or business_day(ctx.clinic)
    return line["created_by_id"] == ctx.membership_id and business_day(ctx.clinic, line["created_at"]) == today


def lock_invoice(ctx, invoice_id):
    """The invoice's lock (appointment, then invoice) for a caller that checks before it acts."""
    return _lock_invoice(ctx, invoice_id)


def remove_line(ctx, invoice_id, line_id, missing_ok=False):
    """Only for who may_remove_line allows; drop_line holds the rules (paid within the new total, the discount).
    `missing_ok`: a line already gone is fine (an approved request whose line is off already), decided under the
    lock; returns None then."""
    invoice, appointment = _lock_invoice(ctx, invoice_id)
    line = invoice_line(ctx, invoice["id"], line_id)
    if line is None and missing_ok:
        return None
    _require_open(invoice)
    if line is None:
        raise not_found("line")
    if not may_remove_line(ctx, line, appointment["service_id"] if appointment else None):
        raise ApiError("forbidden", _("You don't have permission to do this."), 403)
    drop_line(ctx, invoice, appointment, line)
    return Deltas().clinic_day(_visit_day(ctx, invoice, appointment)).write_clinics(ctx)


LINE_FIELDS = ("id", "kind", "service_id", "description", "qty", "unit_price", "amount", "from_list", "created_by_id",
               "created_at")


def remove_visit_line(ctx, appointment, line_id):
    """Under the appointment's lock: take a recorded procedure's line off the visit's open invoice (drop_line's
    rules, no desk permission: the record's own endpoint decides who may). Lock order: appointment -> invoice ->
    [patient package]. Returns the invoice as it now is, or None when the line is gone already or sits on a
    voided invoice (nothing is charged for it any more)."""
    found = sql.row(ctx, 'SELECT invoice_id FROM "billing_invoice_line" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, line_id])
    if found is None:
        return None
    found = sql.row(ctx, f'SELECT {INVOICE_COLUMNS} FROM "billing_invoice" WHERE clinic_id = %s AND id = %s '
                         "AND appointment_id = %s FOR NO KEY UPDATE", [ctx.clinic_id, found[0], appointment["id"]])
    if found is None or found[2] != "open":
        return None
    invoice = _invoice(found)
    return drop_line(ctx, invoice, appointment, invoice_line(ctx, invoice["id"], line_id), from_procedure=True)


def invoice_line(ctx, invoice_id, line_id):
    found = sql.row(ctx, f'SELECT {", ".join(LINE_FIELDS)} FROM "billing_invoice_line" '
                         "WHERE clinic_id = %s AND invoice_id = %s AND id = %s", [ctx.clinic_id, invoice_id, line_id])
    return dict(zip(LINE_FIELDS, found)) if found else None


def drop_line(ctx, invoice, appointment, line, from_procedure=False):
    """Take a line off an open invoice, under the appointment's and the invoice's locks. The caller decided who may.

    Shared by remove_line (the desk) and a doctor removing a procedure recorded by mistake (clinical
    remove_procedure). Only while paid stays within the new total and the deposit held (`fits`). A percent
    discount type is computed again on what is left; any other discount must fit what is left first. A package
    line goes only while unused; a procedure line that used a prepaid session gives it back. Audited. Returns the
    invoice as it now is; the caller bumps the day's version.
    """
    amount = line["amount"]
    left = invoice["subtotal"] - amount
    percent = invoice["discount_percent"]
    # The discount is named first: with it larger than what is left, "refund first" would send the desk the wrong way.
    if percent is None and invoice["discount"] > left:
        raise ApiError("discount_exceeds", _("Lower the discount before removing this line."), 409)
    discount = invoice["discount"] if percent is None else percent_of(left, percent)
    # More paid than what is left stays as the patient's credit, given back from the drawer (give_back): no
    # "refund first" (Saged, 2026-11-22).
    if line["kind"] == "package":
        void_packages(ctx, invoice["id"], line["id"])  # F7: refused once a session was used
    elif line["kind"] == "procedure" and appointment:
        _return_package_session(ctx, appointment["id"], line["id"])
    updated = move_subtotal(ctx, invoice["id"], -amount)
    sql.run(ctx, 'DELETE FROM "billing_invoice_line" WHERE clinic_id = %s AND id = %s', [ctx.clinic_id, line["id"]])
    record_change(ctx, "invoice.line_remove", "invoice", invoice["id"], patient_id=invoice["patient_id"],
                  before={"line": line["id"], "kind": line["kind"], "service_id": line["service_id"],
                          "description": line["description"], "qty": line["qty"], "unit_price": line["unit_price"],
                          "amount": amount, "from_list": line["from_list"]},
                  after={"discount": discount} if percent is not None else None,
                  # The doctor removed the procedure (its own alert says so): the owner hears of it once (Saged, 2026-11-24).
                  **({"from_procedure": True} if from_procedure else {}))
    return updated


def _return_package_session(ctx, appointment_id, line_id):
    """Under the invoice's lock (invoice, then package, as void does): a removed procedure line that used a prepaid
    session gives it back, and the record keeps no link to the line or the package. Audited."""
    procedure = sql.row(ctx, 'SELECT id, patient_package_id FROM "clinical_visit_procedure" WHERE clinic_id = %s '
                             "AND appointment_id = %s AND invoice_line_id = %s AND patient_package_id IS NOT NULL",
                        [ctx.clinic_id, appointment_id, line_id])
    if procedure is None:
        return
    returned = sql.run(ctx, 'UPDATE "billing_patient_package" SET used = used - 1 WHERE clinic_id = %s AND id = %s '
                            "AND used > 0", [ctx.clinic_id, procedure[1]])
    sql.run(ctx, 'UPDATE "clinical_visit_procedure" SET patient_package_id = NULL, invoice_line_id = NULL '
                 "WHERE clinic_id = %s AND id = %s", [ctx.clinic_id, procedure[0]])
    record_change(ctx, "package.session_return", "patient_package", procedure[1],
                  visit_procedure=procedure[0], line=line_id, returned=bool(returned))


def set_discount(ctx, invoice_id, discount, expected):
    """An absolute, free-typed discount with the value it replaces (design 5.3). Audited.

    It takes the place of a discount type: the invoice forgets the type, its name and its percent.
    """
    invoice, appointment = _lock_invoice(ctx, invoice_id)
    _require_open(invoice)
    if invoice["discount"] == discount and invoice["discount_type_id"] is None:
        return invoice, None  # already so: a harmless repeat
    if invoice["discount"] != expected:
        raise ApiError("stale", _("The discount changed meanwhile. Reload and try again."), 409,
                       fields={"discount": invoice["discount"]})
    if discount > invoice["subtotal"]:
        raise ApiError("discount_too_large", _("The discount can't be more than the invoice."), 409,
                       fields={"discount": "range"})
    # More paid than the new total stays as the patient's credit, shown in the file and given back from the drawer
    # (give_back), as for a removed line: no "refund first" (Saged, 2026-11-26).
    updated = write_discount(ctx, invoice["id"], discount)
    before = {"discount": invoice["discount"]}
    if invoice["discount_type_id"] is not None:
        before["type"] = invoice["discount_type_id"]
    record_change(ctx, "invoice.discount", "invoice", invoice["id"], before=before, after={"discount": discount},
                  patient_id=invoice["patient_id"])
    version = Deltas().clinic_day(_visit_day(ctx, invoice, appointment)).write_clinics(ctx)
    return updated, version


def write_discount(ctx, invoice_id, discount, type_id=None, name="", percent=None):
    """Under the invoice's lock: the discount and the type it came from (none for a free-typed amount)."""
    return _invoice(sql.row(ctx, f'UPDATE "billing_invoice" SET discount = %s, total = subtotal - %s, '
                                 "discount_type_id = %s, discount_name = %s, discount_percent = %s "
                                 f"WHERE clinic_id = %s AND id = %s RETURNING {INVOICE_COLUMNS}",
                            [discount, discount, type_id, name, percent, ctx.clinic_id, invoice_id]))


def void(ctx, invoice_id):
    """Only while nothing is paid (design 5.3). Audited. A void invoice no longer blocks a new one for the visit."""
    invoice, appointment = _lock_invoice(ctx, invoice_id)
    if invoice["status"] == "void":
        return None  # a harmless repeat
    if invoice["paid"] > 0:
        raise ApiError("void_paid", _("Refund the payments before voiding this invoice."), 409)
    _void(ctx, invoice, reason="")
    return Deltas().clinic_day(_visit_day(ctx, invoice, appointment)).write_clinics(ctx)


def check_refund_request(ctx, payment_id, amount):
    """Before a refund waits for the owner's OK (Saged, 2026-11-26): the checks the refund itself makes on the amount,
    now, so the desk hears at once and the owner never gets a request that can't be done. One refund of a payment
    waits at a time: a second one is refused while the first is pending. The payment row stays locked until the
    request is kept (one transaction per call), so two taps at once make one request."""
    found = sql.row(ctx, 'SELECT kind, amount - refunded, is_deposit FROM "billing_payment" WHERE clinic_id = %s AND id = %s '
                         "FOR NO KEY UPDATE", [ctx.clinic_id, payment_id])
    if found is None:
        raise not_found("payment")
    if found[0] != "payment":
        raise ApiError("invalid", _("Only payments can be refunded."), fields={"payment": "refund"})
    visit = sql.row(ctx, """
        SELECT a.id, a.status, i.paid - i.total, i.paid, greatest(0, i.paid - greatest(i.total, i.deposit))
          FROM "billing_payment" p
          JOIN "billing_invoice" i ON i.clinic_id = p.clinic_id AND i.id = p.invoice_id
          LEFT JOIN "scheduling_appointment" a ON a.clinic_id = i.clinic_id AND a.id = i.appointment_id
         WHERE p.clinic_id = %s AND p.id = %s""", [ctx.clinic_id, payment_id])
    appointment = {"status": visit[1]} if visit and visit[0] else None
    refundable(ctx, appointment, amount, visit[2] if visit else 0, found[2], whole=visit[3] if visit else None,
               held=visit[4] if visit else None)
    if sql.row(ctx, 'SELECT 1 FROM "finance_cash_request" WHERE clinic_id = %s AND kind = \'refund\' '
                    "AND status = 'pending' AND (data->>'payment_id')::bigint = %s LIMIT 1", [ctx.clinic_id, payment_id]):
        raise ApiError("already_asked", _("A refund of this payment is already waiting for the owner's OK."), 409,
                       fields={"amount": "already_asked"})
    if amount > found[1] and not _whole_visit(appointment, amount, visit[2] if visit else 0):
        raise over_refund(found[1])


REFUNDABLE = ("booked", "waiting")  # before going in (Saged, 2026-11-26)
GONE_IN = ("with_assistant", "ready", "in_room", "done")


def _whole_visit(appointment, amount, over):
    """Before going in, a refund beyond what was paid over the bill gives back all of the visit's money."""
    return appointment is not None and appointment["status"] in REFUNDABLE and amount > over


def refundable(ctx, appointment, amount=0, over=0, deposit=False, whole=None, held=None):
    """Money goes back only before the patient goes in: a booking called off or a patient who leaves the waiting
    room (Saged, 2026-11-26). Then all of the visit's money goes back at once, never a part (`whole`: what the bill
    holds paid), and the visit is cancelled (`refund`); only money paid over the bill may go back alone. A no-show's
    deposit only when the owner's switch says so; what it paid beyond the deposit always (2026-11-27). After going in, only what was paid over the bill (`over`: a
    deposit over a smaller bill), never the visit's own money. A bill with no visit has no going in."""
    from clinics import settings as clinic_settings

    if appointment is None:
        return
    status = appointment["status"]
    if amount <= over and status in REFUNDABLE + GONE_IN:
        return
    if status in REFUNDABLE:
        if whole is not None and amount > whole:
            raise over_refund(whole)
        if whole is not None and amount != whole:
            raise ApiError("refund_all", _("Before going in, all of the payment goes back and the visit is cancelled."),
                           409, fields={"amount": "refund_all"}, extra={"left": whole})
        return
    if status == "no_show":
        # What a no-show paid beyond the deposit is his credit (Saged, 2026-11-29): it may go back, never more than
        # he holds (`held`); the deposit only by the owner's switch, which makes it his too.
        back = clinic_settings.effective(ctx.clinic.settings)["deposit_back_no_show"]
        if deposit and not back:
            raise ApiError("not_refundable", _("The clinic keeps the deposit of a patient who didn't come."), 409)
        limit = over if back or held is None else held
        if amount > limit:
            raise over_refund(max(0, limit))
        return
    raise ApiError("not_refundable", _("Money goes back only before the patient goes in."), 409)


def over_refund(left):
    from web.format import money_plain

    return ApiError("over_refund", _("The refund is more than what is left of this payment (%(left)s).")
                    % {"left": money_plain(left)}, 409, fields={"amount": "over_refund"}, extra={"left": left})


def refund(ctx, payment_id, amount, method=None, note="", given_back=False, cancelling=False):
    """Refund part or all of a payment (design 5.3). Audited.

    Before going in, `amount` is all of the visit's paid money (Saged, 2026-11-26): every payment on the bill goes
    back, this one first, and the visit is cancelled, out of the waiting room or off the book, so no one goes in on
    a refunded bill (`_refund_visit`; `cancelling` marks its parts). The bill is never lowered by a refund.

    Returns (refund row, invoice, version of the visit's day).
    """
    original = sql.row(ctx, 'SELECT id, invoice_id, kind FROM "billing_payment" WHERE clinic_id = %s AND id = %s',
                       [ctx.clinic_id, payment_id])
    if original is None:
        raise not_found("payment")
    if original[2] != "payment":
        raise ApiError("invalid", _("Only payments can be refunded."), fields={"payment": "refund"})
    invoice, appointment = _lock_invoice(ctx, original[1])
    if not given_back and not cancelling and _whole_visit(appointment, amount, invoice["paid"] - invoice["total"]):
        return _refund_visit(ctx, invoice, appointment, payment_id, amount, method, note)
    updated = sql.row(ctx, 'UPDATE "billing_payment" SET refunded = refunded + %s WHERE clinic_id = %s AND id = %s '
                           "AND kind = 'payment' AND refunded + %s <= amount "
                           "RETURNING patient_id, doctor_id, method, amount, refunded, section_id, is_deposit",
                      [amount, ctx.clinic_id, payment_id, amount])
    if updated is None:
        raise ApiError("over_refund", _("The refund is more than what is left of this payment."), 409,
                       fields={"amount": "over_refund"})
    patient_id, doctor_id, original_method, original_amount, refunded, section_id, was_deposit = updated
    if not given_back and not cancelling:
        refundable(ctx, appointment, amount, invoice["paid"] - invoice["total"], was_deposit, held=credit_of(invoice))
    today = business_day(ctx.clinic)
    method = method or original_method
    if method == "credit":
        method = "cash"  # a bill paid from credit gives the money back for real: that credit came in as money
    if method == "cash":  # cash never leaves the drawer beyond what is in it (Saged, 2026-11-23)
        from finance.services import require_cash, shift_for

        require_cash(ctx, shift_for(ctx, "cash"), amount)
    row = _insert_payment(ctx, invoice, patient_id, doctor_id, "refund", method, amount, today, note,
                          refund_of=payment_id, section_id=section_id)
    # A refunded deposit is no longer held: the bill's allowance to hold more than its total shrinks with it.
    # Never under 0: a deposit already released (the booked line taken off, remove_service) holds nothing more.
    invoice = _invoice(sql.row(ctx, f'UPDATE "billing_invoice" SET paid = paid - %s, deposit = greatest(deposit - %s, 0) '
                                    f"WHERE clinic_id = %s AND id = %s RETURNING {INVOICE_COLUMNS}",
                               [amount, amount if was_deposit else 0, ctx.clinic_id, invoice["id"]]))
    deltas = Deltas()
    record_change(ctx, "payment.refund", "payment", payment_id, before={"refunded": refunded - amount},
                  after={"refunded": refunded}, amount=amount, refund_id=row["id"], patient_id=invoice["patient_id"],
                  # paid over the bill (a discount or a removed line after paying): one alert tells both (2026-11-26)
                  **({"given_back": True} if given_back else {}), **({"cancelled": True} if cancelling else {}))
    if doctor_id is not None:
        deltas.doctor_day(today, doctor_id, refunded=amount)
    deltas.money_day(today, section_id, method, refunded=amount)
    deltas.clinic_day(today, refunded=amount)
    visit_day = _visit_day(ctx, invoice, appointment)
    deltas.clinic_day(visit_day)
    deltas.write_doctors(ctx)
    versions = deltas.write_clinics(ctx)
    return row, invoice, versions[visit_day]


def _refund_visit(ctx, invoice, appointment, payment_id, amount, method, note):
    """All of a visit's money back before it went in, and the visit cancelled (Saged, 2026-11-26). Under the
    appointment's lock (`refund` took it): the amount must be all the bill holds paid; each payment goes back through
    `refund` (the drawer, the audit, the owner's alerts), the one tapped first, then the latest. Money paid over the
    bill alone never comes here, so a free visit with a deposit stays."""
    from scheduling.services import cancel_refunded

    refundable(ctx, appointment, amount, invoice["paid"] - invoice["total"], whole=invoice["paid"])
    payments = sql.rows(ctx, 'SELECT id, amount - refunded FROM "billing_payment" WHERE clinic_id = %s '
                             "AND invoice_id = %s AND kind = 'payment' AND refunded < amount "
                             "ORDER BY id = %s DESC, id DESC", [ctx.clinic_id, invoice["id"], payment_id])
    if sum(left for _id, left in payments) != amount:
        raise ApiError("refund_all", _("Before going in, all of the payment goes back and the visit is cancelled."),
                       409, fields={"amount": "refund_all"}, extra={"left": invoice["paid"]})
    for part_id, left in payments:
        row, invoice, _version = refund(ctx, part_id, left, method, note, cancelling=True)
    deltas = Deltas().clinic_day(appointment["day"])
    cancel_refunded(ctx, appointment, deltas)
    _void(ctx, invoice, reason="refund")
    deltas.write_doctors(ctx)
    versions = deltas.write_clinics(ctx)
    return row, {**invoice, "status": "void"}, versions[appointment["day"]]


def give_back(ctx, invoice_id, method="cash"):
    """What was paid over the bill (a line removed after paying), given back to the patient (Saged, 2026-11-22).

    The credit is what is paid over the total, beyond a booking deposit still held. It is refunded from the bill's
    payments, latest first, each through `refund` (audited, the drawer for cash, the owner's alerts). Returns the
    last refund's (row, invoice, version).
    """
    invoice, _appointment = _lock_invoice(ctx, invoice_id)
    credit = invoice["paid"] - max(invoice["total"], invoice["deposit"])
    if credit <= 0:
        raise ApiError("no_credit", _("Nothing was paid over this bill."), 409)
    payments = sql.rows(ctx, 'SELECT id, amount - refunded FROM "billing_payment" WHERE clinic_id = %s '
                             "AND invoice_id = %s AND kind = 'payment' AND (NOT is_deposit OR %s) AND refunded < amount "
                             "ORDER BY id DESC", [ctx.clinic_id, invoice["id"], invoice["deposit"] == 0])
    left, answer = credit, None
    for payment_id, available in payments:
        part = min(left, available)
        answer = refund(ctx, payment_id, part, method, _("Paid over the bill, given back"), given_back=True)
        left -= part
        if not left:
            break
    if answer is None or left:
        raise ApiError("no_credit", _("Nothing was paid over this bill."), 409)
    return answer


# --- The visit's own line (Saged, 2026-11-16) ------------------------------------------------------------------


def restore_deposit(ctx, appointment_id):
    """Undoing "didn't come": a deposit the owner's switch made his credit (settle_no_show) is held again, as much
    of it as is still on the bill. Part of a deposit may have been paid from his credit (plan_ahead_money): those
    "credit" rows count too; they never paid more than the visit's fee, so nothing beyond the bill is held."""
    from clinics import settings as clinic_settings

    if not clinic_settings.effective(ctx.clinic.settings)["deposit_back_no_show"]:
        return
    sql.run(ctx, """
        UPDATE "billing_invoice" i SET deposit = least(i.paid, (
            SELECT coalesce(sum(p.amount - p.refunded), 0) FROM "billing_payment" p
             WHERE p.clinic_id = i.clinic_id AND p.invoice_id = i.id AND p.kind = 'payment'
               AND (p.is_deposit OR p.method = 'credit')))
         WHERE i.clinic_id = %s AND i.appointment_id = %s AND i.status = 'open' AND i.deposit = 0""",
            [ctx.clinic_id, appointment_id])


def set_visit_line(ctx, appointment_id, service_id, amount, reason, only_from=None, extras=None, credit_ok=False):
    """Under the appointment's lock: the visit's own line (its service, the first such line) now charges `amount`.

    Used when the visit is marked "didn't come" (0: a visit that didn't happen charges no fee, so a kept deposit
    owes nothing), when that is undone (the fee again), and by the arrival recompute. It never
    takes the ground from under money already paid: refused (False, nothing changes) when the bill has no such
    line, when a typed discount wouldn't fit what is left, or when more was paid than the new total and the
    deposit held (`fits`). A percent discount is computed again. Audited. Returns True when the line changed.
    `extras` [(service_id, amount)]: the more procedures booked with the visit move with it, all or none.
    `credit_ok` (a no-show, Saged 2026-11-29): more paid than the new total stays as the patient's credit.
    """
    invoice = open_invoice(ctx, appointment_id)
    if invoice is None:
        return False
    line = sql.row(ctx, 'SELECT id, amount, qty FROM "billing_invoice_line" WHERE clinic_id = %s AND invoice_id = %s '
                        "AND kind = 'service' AND service_id = %s ORDER BY id LIMIT 1",
                   [ctx.clinic_id, invoice["id"], service_id])
    if only_from is not None and (line is None or line[1] != only_from):
        return False
    moves = _booked_lines(ctx, invoice["id"], extras)
    if line is None:
        if not moves:
            return False
        amount = 0  # the desk took the visit's own line off: only its booked extras move
    elif line[1] == amount and all(old == new for _id, old, _qty, new in moves):
        return False
    left = invoice["subtotal"] - (line[1] if line else 0) + amount + sum(new - old for _id, old, _qty, new in moves)
    percent = invoice["discount_percent"]
    if percent is None and invoice["discount"] > left:
        return False
    discount = invoice["discount"] if percent is None else percent_of(left, percent)
    if not credit_ok and not fits(invoice, left - discount):
        return False
    for line_id, old, count, new in [*([(line[0], line[1], line[2], amount)] if line else []), *moves]:
        if old == new:
            continue
        qty = count if new % count == 0 else 1  # a booking for 3 keeps its count: the unit price changes
        sql.run(ctx, 'UPDATE "billing_invoice_line" SET qty = %s, unit_price = %s, amount = %s WHERE clinic_id = %s '
                     "AND id = %s", [qty, new // qty, new, ctx.clinic_id, line_id])
    move_subtotal(ctx, invoice["id"], left - invoice["subtotal"])
    record_change(ctx, "invoice.visit_fee", "invoice", invoice["id"],
                  before={"line": line[0], "amount": line[1]} if line else {"line": None},
                  after={"amount": amount, **({"extras": [[m[0], m[3]] for m in moves]} if moves else {})},
                  reason=reason, patient_id=invoice["patient_id"])
    return True


def _booked_lines(ctx, invoice_id, extras):
    """The bill's lines of a visit's more procedures, with the amount each is to charge: [(line id, amount, qty, new
    amount)]. `extras` [(service_id, new amount)] in the booking's order; the Nth is the line made for it
    (booked_n), never a line the desk added for the same service. A line the bill no longer has is left out."""
    if not extras:
        return []
    rows = sql.rows(ctx, 'SELECT id, booked_n, amount, qty FROM "billing_invoice_line" WHERE clinic_id = %s '
                         "AND invoice_id = %s AND booked_n BETWEEN 1 AND %s ORDER BY booked_n",
                    [ctx.clinic_id, invoice_id, len(extras)])
    return [(r[0], r[2], r[3], extras[r[1] - 1][1]) for r in rows]


def settle_no_show(ctx, appointment_id, service_id, reason, keep_deposit=False):
    """Under the appointment's lock: a visit that didn't happen charges nothing for it (Saged, 2026-11-27). What he
    paid beyond a kept deposit is his credit (Saged, 2026-11-29: "يفضلوا ويتحسبوله في الكشف اللي بعده"): it pays
    his next visit, or goes back if he asks. With the owner's switch "the deposit goes back" on, the deposit is his
    credit too: the bill holds it no more. The visit's own line and its booked extras go to 0; other things on the
    bill stay charged; a typed discount stays (the line keeps what it needs so the total is never under 0).
    Returns the invoice as it is now, or None without one."""
    from clinics import settings as clinic_settings

    invoice = open_invoice(ctx, appointment_id)
    if invoice is None:
        return None
    if invoice["deposit"] and not keep_deposit and clinic_settings.effective(ctx.clinic.settings)["deposit_back_no_show"]:
        sql.run(ctx, 'UPDATE "billing_invoice" SET deposit = 0 WHERE clinic_id = %s AND id = %s',
                [ctx.clinic_id, invoice["id"]])
        invoice = open_invoice(ctx, appointment_id)
    line = sql.row(ctx, 'SELECT id, amount FROM "billing_invoice_line" WHERE clinic_id = %s AND invoice_id = %s '
                        "AND kind = 'service' AND service_id = %s ORDER BY id LIMIT 1",
                   [ctx.clinic_id, invoice["id"], service_id])
    # The more procedures booked with it didn't happen either (Saged, 2026-11-27): their lines go to 0 with it.
    extras = [(e["service_id"], 0) for e in booked_extras_of(ctx, {"id": appointment_id})]
    booked = sum(old for _id, old, _q, _n in _booked_lines(ctx, invoice["id"], extras))
    others = invoice["subtotal"] - (line[1] if line else 0) - booked
    amount = max(0, invoice["discount"] - others) if invoice["discount_percent"] is None else 0
    if set_visit_line(ctx, appointment_id, service_id, amount, reason, extras=extras, credit_ok=True):
        return open_invoice(ctx, appointment_id)
    return invoice


# --- The visit (design E3) ------------------------------------------------------------------------------------


def add_visit_line(ctx, appointment, kind, description, qty, unit_price, from_list, item_id=None):
    """A line on a locked visit's invoice (a recorded procedure). Creates the invoice if it has none.

    Lock order: the appointment (held by the caller) -> the invoice (or the invoice counter for a new one).
    A percent discount type on the invoice is computed again with the new line (move_subtotal).
    Returns (line id, invoice). The caller bumps the visit day's version.
    """
    invoice, _created = ensure_invoice(ctx, appointment)
    _require_open(invoice)
    amount = qty * unit_price
    line_id = sql.row(ctx, """
        INSERT INTO "billing_invoice_line" (clinic_id, invoice_id, kind, service_id, item_id, description, qty, unit_price,
                                            amount, from_list, created_by_id, created_at)
        VALUES (%s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, invoice["id"], kind, item_id, description[:200], qty, unit_price, amount, from_list,
        ctx.membership_id, timezone.now()])[0]
    return line_id, move_subtotal(ctx, invoice["id"], amount)


def lock_patient_invoices(ctx, patient_id, appointment_id):
    """The visit's own open invoice and the patient's other open invoices with something owed, locked in one
    statement in id order (design 5.0: several rows of one table in key order). Returns them oldest first."""
    rows = sql.rows(ctx, f'SELECT {INVOICE_COLUMNS}, created_at FROM "billing_invoice" WHERE clinic_id = %s '
                         "AND patient_id = %s AND status = 'open' AND (paid < total OR appointment_id = %s) "
                         "ORDER BY id FOR NO KEY UPDATE", [ctx.clinic_id, patient_id, appointment_id])
    found = [dict(_invoice(r[:-1]), created_at=r[-1]) for r in rows]
    return sorted(found, key=lambda i: (i["created_at"], i["id"]))


def collect_earlier(ctx, invoices, appointment_id, amount, method, deltas, today, note=None):
    """'Also collect the earlier balance' (design E3): pay the patient's older unpaid invoices, oldest first.

    `invoices` come from lock_patient_invoices. The amount may not exceed what they owe. Each payment row
    carries its invoice's visit doctor, and the summaries change as for any payment (design 5.3).
    """
    older = [i for i in invoices if i["appointment_id"] != appointment_id and i["paid"] < i["total"]]
    owed = sum(i["total"] - i["paid"] for i in older)
    if amount > owed:
        raise ApiError("over_balance", _("The amount is more than what is owed."), 409, fields={"earlier.amount": "over_balance"})
    visits = {r[0]: (r[1], r[2], r[3]) for r in sql.rows(
        ctx, 'SELECT id, doctor_id, day, section_id FROM "scheduling_appointment" WHERE clinic_id = %s '
             "AND id = ANY(%s::bigint[])", [ctx.clinic_id, [i["appointment_id"] for i in older if i["appointment_id"]]])}
    payments, left = [], amount
    for invoice in older:
        if left <= 0:
            break
        part = min(left, invoice["total"] - invoice["paid"])
        sql.run(ctx, 'UPDATE "billing_invoice" SET paid = paid + %s WHERE clinic_id = %s AND id = %s',
                [part, ctx.clinic_id, invoice["id"]])
        doctor_id, day, section_id = visits.get(invoice["appointment_id"], (None, None, None))
        payments.append(_insert_payment(ctx, invoice, invoice["patient_id"], doctor_id, "payment", method, part, today,
                                        note or _("Earlier balance"), section_id=section_id))
        if doctor_id is not None:
            deltas.doctor_day(today, doctor_id, collected=part)
        deltas.money_day(today, section_id, method, collected=part)
        deltas.clinic_day(today, collected=part)
        if day is not None:
            deltas.clinic_day(day)  # that visit's day shows what is owed
        left -= part
    return payments


def collect_balance(ctx, patient_id, amount, method):
    """POST patients/{id}/balance/payments (Saged, 2026-11-28): "take 500 from him" on the just-out card, taken there.

    What may be taken is what the card says he owes: his unpaid bills less the credit he holds, leaving out the bills
    of visits still ahead (billing.selectors.balances). It pays those bills oldest first. More than that is his
    credit (Saged, 2026-11-29: "زيادة بتتسجل له رصيد… وبتبقى موجودة في المردود", no cap): it stays paid over the
    newest of those bills, where it can go back as a refund or pay his next visit. Returns (payments, what he still
    owes, never below 0)."""
    from .installments import close_if_paid

    if sql.row(ctx, 'SELECT id FROM "patients_patient" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
               [ctx.clinic_id, patient_id]) is None:
        raise ApiError("not_found", _("This patient wasn't found."), 404)
    # Bills that owe and bills that hold credit, all locked in id order as booking locks them (database review).
    bills = patient_money(ctx, patient_id)
    owing = owing_bills(bills)
    owes = sum(b["total"] - b["paid"] for b in owing) - sum(credit_of(b) for b in bills)
    if owes <= 0:  # his credit covers it all: nothing to take here (the card shows no Collect then)
        raise ApiError("over_balance", _("The amount is more than what is owed."), 409, fields={"amount": "over_balance"})
    extra = max(0, amount - owes)
    plan = sql.row(ctx, 'SELECT id, created_at FROM "billing_installment_plan" WHERE clinic_id = %s AND patient_id = %s '
                        "AND status = 'active'", [ctx.clinic_id, patient_id])
    if plan is not None:
        # The bills outside the plan first (a new procedure's), then the plan's (Saged, 2026-11-28: "take from him"
        # is the new price + the part due; more than that comes off his installments).
        owing = sorted(owing, key=lambda b: b["created_at"] <= plan[1])
    today = business_day(ctx.clinic)
    # The credit he holds pays those bills first (Saged, 2026-11-29: "ليه 200، خدي منه 200"), so each bill shows
    # what it really owes; the cash then pays what is left.
    left = [b["total"] - b["paid"] for b in owing]
    for source, index, part in _use_credit(bills, owing, left, range(len(owing))):
        target = owing[index]
        move_credit(ctx, source, target, target["doctor_id"], target["section_id"], patient_id, part, today)
        target["paid"] += part
    deltas = Deltas()
    payments = collect_earlier(ctx, owing, 0, amount - extra, method, deltas, today)
    if extra:
        newest = max(owing, key=lambda b: (b["created_at"], b["id"]))
        sql.run(ctx, 'UPDATE "billing_invoice" SET paid = paid + %s WHERE clinic_id = %s AND id = %s',
                [extra, ctx.clinic_id, newest["id"]])
        payments.append(_insert_payment(ctx, newest, patient_id, newest["doctor_id"], "payment", method, extra, today,
                                        _("Credit for later"), section_id=newest["section_id"]))
        if newest["doctor_id"] is not None:
            deltas.doctor_day(today, newest["doctor_id"], collected=extra)
        deltas.money_day(today, newest["section_id"], method, collected=extra)
        deltas.clinic_day(today, collected=extra)
        if newest["day"] is not None:
            deltas.clinic_day(newest["day"])
    deltas.write_doctors(ctx)
    deltas.write_clinics(ctx)
    if plan is not None:  # paid off, it is done, so a new one can start (backend review)
        close_if_paid(ctx, plan[0])
    return payments, max(0, owes - amount)


# --- Old debt and credit at booking (Saged, 2026-11-24) -------------------------------------------------------
# A payment taken with a booking (or a walk-in) pays the new visit's fee first, then the patient's older unpaid bills,
# oldest first. More than that stays his credit (Saged, 2026-11-29; it was refused before). Credit the patient already
# holds is used first, before any cash: it moves
# from the bill that holds it to the bill it pays (a "credit" refund row there, a "credit" payment row here), so it
# never counts as money in the drawer twice. Lock order: the patient's open bills are locked (id order, as
# lock_patient_invoices) before the invoice counter, the shift and the doctor-days, as for the finish dialog's
# earlier balance; their visits are not locked, only read.


def credit_of(invoice):
    """What a bill holds for its patient: paid over its total, beyond a booking deposit still held."""
    return max(0, invoice["paid"] - max(invoice["total"], invoice["deposit"]))


def patient_money(ctx, patient_id):
    """The patient's open bills that owe something or hold credit, locked in id order, oldest first, each with its
    visit's doctor, day and section (None for a bill with no visit). `ahead`: its visit has not come yet (booked,
    today or later): the rest of its fee is not owed yet, so it is never paid as an old debt (panel review, 2026-11-27)."""
    rows = sql.rows(ctx, f"""
        SELECT {", ".join("i." + f for f in INVOICE_FIELDS)}, i.created_at, a.doctor_id, a.day, a.section_id,
               a.status = 'booked' AND a.day >= %s AS ahead
          FROM "billing_invoice" i
          LEFT JOIN "scheduling_appointment" a ON a.clinic_id = i.clinic_id AND a.id = i.appointment_id
         WHERE i.clinic_id = %s AND i.patient_id = %s AND i.status = 'open' AND i.paid <> i.total
         ORDER BY i.id FOR NO KEY UPDATE OF i""", [business_day(ctx.clinic), ctx.clinic_id, patient_id])
    n = len(INVOICE_FIELDS)
    found = [dict(_invoice(r[:n]), created_at=r[n], doctor_id=r[n + 1], day=r[n + 2], section_id=r[n + 3],
                  ahead=bool(r[n + 4])) for r in rows]
    return sorted(found, key=lambda i: (i["created_at"], i["id"]))


def owing_bills(bills):
    """The bills that owe now: not those of a visit still ahead."""
    return [b for b in bills if b["paid"] < b["total"] and not b.get("ahead")]


def _use_credit(bills, targets, left, order):
    """The credit the patient holds pays `left` (what each target still needs) in `order`. Returns the moves."""
    moves = []
    for bill, credit in [(b, credit_of(b)) for b in bills if credit_of(b) > 0]:
        for index in order:
            part = min(credit, left[index])
            if part > 0:
                moves.append((bill, index, part))
                left[index] -= part
                credit -= part
    return moves


def _pay_cash(left, order, rest, paid):
    """`rest` cash pays `left` in `order`; anything over all of it goes into the new visit's bill (target 0) as the
    patient's credit (Saged, 2026-11-29: "لو زودت قوي هيتحسب له مردود")."""
    for index in order:
        part = min(rest, left[index])
        if part > 0:
            paid.append((index, part))
            left[index] -= part
            rest -= part
    if rest > 0:
        paid.append((0, rest))
    return paid


def plan_booking_money(bills, fee, cash):
    """Where a booking's payment goes. `bills` come from patient_money (none for a new patient); target 0 is the new
    visit's bill (its fee), then the older bills that owe, oldest first. Credit the patient holds pays first;
    cash over everything stays his credit on the new bill (Saged, 2026-11-29). A payment that pays nothing is refused.

    Returns {"targets": [bill or None, ...], "moves": [(source bill, target index, amount)],
    "cash": [(target index, amount)]}.
    """
    owing = owing_bills(bills)  # never a visit still ahead
    targets, left = [None, *owing], [fee, *(b["total"] - b["paid"] for b in owing)]
    order = list(range(len(targets)))
    moves = _use_credit(bills, targets, left, order)
    paid = _pay_cash(left, order, cash, [])
    if not moves and not paid:
        raise ApiError("invalid", _("Enter an amount."), fields={"amount": "range"})
    return {"targets": targets, "moves": moves, "cash": paid}


def plan_ahead_money(bills, fee, deposit, cash):
    """Where the money taken with a booking ahead goes (Saged, 2026-11-27): the deposit first, then the patient's
    older unpaid bills oldest first, then the rest of the new visit's fee. Target 0 is the new visit's bill.

    Credit the patient holds pays first (Saged, 2026-11-29: "يتحسبوله في الكشف اللي بعده"): the older bills, then
    the new visit's fee, the deposit part first. The desk writes everything that went into the drawer: with the
    deposit ticked, less than what credit leaves of it is refused (`least`). Cash over everything stays his credit
    on the new bill. Same shape as plan_booking_money; a cash entry of 3 marks the deposit's payment.
    """
    owing = owing_bills(bills)  # never a visit still ahead
    targets = [None, *owing]
    left = [fee, *(b["total"] - b["paid"] for b in owing)]
    order = [*range(1, len(targets)), 0]  # the old bills, then the new fee
    moves = _use_credit(bills, targets, left, order)
    need = max(0, deposit - (fee - left[0]))  # the deposit less what credit paid of the new fee
    if cash < need:
        raise ApiError("below_deposit", _("The amount can't be less than the deposit. Or untick the deposit."),
                       fields={"payment.amount": "below_deposit"}, extra={"least": need})
    paid = [(0, need, True)] if need else []
    left[0] = max(0, left[0] - need)
    paid = _pay_cash(left, order, cash - need, paid)
    if not moves and not paid:
        raise ApiError("invalid", _("Enter an amount."), fields={"payment.amount": "range"})
    return {"targets": targets, "moves": moves, "cash": paid, "deposit": deposit}


def booking_money_deltas(plan, deltas, today, method, doctor_id, section_id, day):
    """The summary changes of a planned booking payment, before the doctor-days are written: the cash by the
    doctor and section of the visit it pays, and each touched bill's visit day (it shows what is owed)."""
    for index, amount, *_deposit in plan["cash"]:
        bill = plan["targets"][index]
        doctor, section = (doctor_id, section_id) if bill is None else (bill["doctor_id"], bill["section_id"])
        if doctor is not None:
            deltas.doctor_day(today, doctor, collected=amount)
        deltas.money_day(today, section, method, collected=amount)
        deltas.clinic_day(today, collected=amount)
    for bill in [*plan["targets"][1:], *(source for source, _index, _amount in plan["moves"])]:
        if bill["day"] is not None:
            deltas.clinic_day(bill["day"])
    deltas.clinic_day(day)


def pays_new_bill(plan):
    """Whether any of a planned booking payment goes into the new visit's bill (target 0)."""
    return any(entry[0] == 0 for entry in plan["cash"]) or any(index == 0 for _s, index, _a in plan["moves"])


def pay_booking(ctx, plan, appointment, number, patient_id, method, today, shift_id, doctor_id, section_id):
    """Carry out plan_booking_money: the new visit's bill (`number` already taken) is created with all it is paid,
    then the payment rows. The summaries were changed with booking_money_deltas. Returns the new bill."""
    into_new = sum(a for _s, i, a in plan["moves"] if i == 0) + sum(entry[1] for entry in plan["cash"] if entry[0] == 0)
    # The deposit is part of the visit's total, not on top of it (Saged, 2026-11-27): 2,000 owed less 100 paid.
    # No bill for the new visit when nothing goes into it (pays_new_bill); `number` is then None.
    invoice = None if number is None else create_invoice(ctx, appointment, number, paid=into_new,
                                                          deposit=plan.get("deposit", 0))

    def target(index):
        bill = plan["targets"][index]
        return (invoice, doctor_id, section_id) if bill is None else (bill, bill["doctor_id"], bill["section_id"])

    for source, index, amount in plan["moves"]:
        bill, doctor, section = target(index)
        move_credit(ctx, source, bill, doctor, section, patient_id, amount, today, paid_in=index == 0)
    for index, amount, *deposit in plan["cash"]:
        bill, doctor, section = target(index)
        if index:
            # Never past the old bill's total: the lock in patient_money holds it, and this says so (panel, 2026-11-27).
            if sql.row(ctx, 'UPDATE "billing_invoice" SET paid = paid + %s WHERE clinic_id = %s AND id = %s '
                            "AND paid + %s <= total RETURNING id", [amount, ctx.clinic_id, bill["id"], amount]) is None:
                raise ApiError("over_balance", _("The amount is more than what is owed."), 409,
                               fields={"payment.amount": "over_balance"})
        _insert_payment(ctx, bill, patient_id, doctor, "payment", method, amount, today,
                        _("Earlier balance") if index else "", section_id=section,
                        shift_id=shift_id if method == "cash" else None, is_deposit=bool(deposit))
    return invoice


def move_credit(ctx, source, target, doctor_id, section_id, patient_id, amount, today, paid_in=False):
    """Under both bills' locks: `amount` of the credit `source` holds now pays `target`. The source's payments give
    it up latest first (a "credit" refund row each, so none of it can be refunded again); the target gets one
    "credit" payment row (`paid_in`: its `paid` already counts it). Audited. No drawer, no summary: no money moved."""
    payments = sql.rows(ctx, 'SELECT id, amount - refunded, doctor_id, section_id, is_deposit FROM "billing_payment" '
                             "WHERE clinic_id = %s AND invoice_id = %s AND kind = 'payment' "
                             "AND refunded < amount ORDER BY is_deposit, id DESC", [ctx.clinic_id, source["id"]])
    # Deposit payments give up only what the bill no longer holds as a deposit (a no-show's, by the owner's switch,
    # or one released when the booked line came off), after every other payment.
    free = max(0, sum(p[1] for p in payments if p[4]) - source["deposit"])
    left = amount
    note = _("Credit used on bill %(number)s") % {"number": target["number"]}
    for payment_id, available, doctor, section, is_deposit in payments:
        if is_deposit:
            available = min(available, free)
            free -= available
        part = min(left, available)
        if not part:
            continue
        sql.run(ctx, 'UPDATE "billing_payment" SET refunded = refunded + %s WHERE clinic_id = %s AND id = %s',
                [part, ctx.clinic_id, payment_id])
        _insert_payment(ctx, source, patient_id, doctor, "refund", "credit", part, today, note, refund_of=payment_id,
                        section_id=section)
        left -= part
        if not left:
            break
    if left:
        raise ApiError("credit_changed", _("The patient's credit changed. Reload and try again."), 409)
    sql.run(ctx, 'UPDATE "billing_invoice" SET paid = paid - %s WHERE clinic_id = %s AND id = %s',
            [amount, ctx.clinic_id, source["id"]])
    if not paid_in:
        sql.run(ctx, 'UPDATE "billing_invoice" SET paid = paid + %s WHERE clinic_id = %s AND id = %s',
                [amount, ctx.clinic_id, target["id"]])
    _insert_payment(ctx, target, patient_id, doctor_id, "payment", "credit", amount, today,
                    _("From credit on bill %(number)s") % {"number": source["number"]}, section_id=section_id)
    record_change(ctx, "invoice.credit_move", "invoice", target["id"], before={"from_invoice": source["id"]},
                  after={"amount": amount}, patient_id=patient_id)


# --- Session packages (F7) ------------------------------------------------------------------------------------
# Lock order: selling is key -> appointment -> invoice (or counter invoice); using a session is part of recording a
# procedure, after the plan item and before the invoice (see clinical.services); voiding takes the packages after
# the invoice. Two flows on one visit are serialised by the appointment lock they both take first.

PACKAGE_COLUMNS = "id, section_id, procedure_id, name, sessions, price, is_active"
PATIENT_PACKAGE_COLUMNS = ("id, patient_id, package_id, procedure_id, name, sessions, used, price, invoice_id, "
                           "invoice_line_id, appointment_id, sold_at, voided_at")


def _package(values):
    return dict(zip([c.strip() for c in PACKAGE_COLUMNS.split(",")], values))


def _patient_package(values):
    return dict(zip([c.strip() for c in PATIENT_PACKAGE_COLUMNS.split(",")], values))


def package_not_found():
    return ApiError("not_found", _("This package wasn't found."), 404)


def _duplicate_package():
    return ApiError("duplicate", _("This package is already in the list."), 409, fields={"name": "duplicate"})


def _package_savepoint(ctx, statement, params):
    try:
        with transaction.atomic(using=ctx.alias):
            return sql.row(ctx, statement, params)
    except IntegrityError as error:
        if getattr(getattr(error.__cause__, "diag", None), "constraint_name", None) == "package_active_name_uniq":
            raise _duplicate_package()
        raise


def packages(ctx, include_inactive=False):
    """The place's packages with their procedure's names (a few dozen at most), one statement."""
    where = "" if include_inactive else " AND k.is_active"
    return sql.dicts(ctx, f"""
        SELECT k.id, k.section_id, k.procedure_id, k.name, k.sessions, k.price, k.is_active, p.name_ar AS procedure_ar,
               p.name_en AS procedure_en
          FROM "billing_package" k JOIN "clinical_procedure" p ON p.clinic_id = k.clinic_id AND p.id = k.procedure_id
         WHERE k.clinic_id = %s{where} ORDER BY k.section_id, k.name, k.id""", [ctx.clinic_id])


def create_package(ctx, procedure_id, name, sessions, price):
    """A package of an active procedure; its section is the procedure's. Audited (it sets a price)."""
    found = sql.row(ctx, 'SELECT section_id, is_active FROM "clinical_procedure" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, procedure_id])
    if found is None:
        raise ApiError("not_found", _("This procedure wasn't found."), 404)
    if not found[1]:
        raise ApiError("invalid", _("This procedure isn't used any more."), fields={"procedure_id": "inactive"})
    package = _package(_package_savepoint(ctx, f"""
        INSERT INTO "billing_package" (clinic_id, section_id, procedure_id, name, sessions, price, is_active, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, true, %s) RETURNING {PACKAGE_COLUMNS}""", [
        ctx.clinic_id, found[0], procedure_id, name, sessions, price, timezone.now()]))
    record_change(ctx, "package.create", "package", package["id"],
                  after={"name": name, "sessions": sessions, "price": price})
    return package


def update_package(ctx, package_id, values):
    """Absolute values for name, sessions, price, is_active. Packages already sold keep what they were sold with."""
    if not values:
        raise ApiError("invalid", _("Send the changes."), fields={"changes": "required"})
    before = sql.row(ctx, f'SELECT {PACKAGE_COLUMNS} FROM "billing_package" WHERE clinic_id = %s AND id = %s '
                          "FOR NO KEY UPDATE", [ctx.clinic_id, package_id])
    if before is None:
        raise package_not_found()
    before = _package(before)
    assignments = ", ".join(f"{name} = %s" for name in values)
    after = _package(_package_savepoint(
        ctx, f'UPDATE "billing_package" SET {assignments} WHERE clinic_id = %s AND id = %s RETURNING {PACKAGE_COLUMNS}',
        [*values.values(), ctx.clinic_id, package_id]))
    record_change(ctx, "package.update", "package", package_id, before={n: before[n] for n in values},
                  after={n: after[n] for n in values})
    return after


def sell_package(ctx, appointment_id, package_id):
    """Sell a package on a visit (F7): a `package` line on the visit's invoice at the package price, and the
    patient's package with all its sessions left. Returns (patient package, invoice, version of the visit's day).
    """
    appointment = lock_appointment(ctx, appointment_id)
    if appointment["status"] in ("cancelled", "no_show"):
        raise ApiError("visit_closed", _("This visit was cancelled."), 409, fields={"status": appointment["status"]})
    found = sql.row(ctx, f'SELECT {PACKAGE_COLUMNS} FROM "billing_package" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, package_id])
    if found is None:
        raise package_not_found()
    package = _package(found)
    if not package["is_active"]:
        raise ApiError("invalid", _("This package isn't sold any more."), fields={"package_id": "inactive"})
    if package["section_id"] != appointment["section_id"]:
        raise ApiError("invalid", _("This package belongs to another section."), fields={"package_id": "section"})
    line_id, invoice = add_visit_line(ctx, appointment, "package", package["name"], 1, package["price"], True)
    sold = _patient_package(sql.row(ctx, f"""
        INSERT INTO "billing_patient_package" (clinic_id, patient_id, package_id, procedure_id, name, sessions, used, price,
                                               invoice_id, invoice_line_id, appointment_id, sold_at, sold_by_id)
        VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, %s, %s) RETURNING {PATIENT_PACKAGE_COLUMNS}""", [
        ctx.clinic_id, appointment["patient_id"], package["id"], package["procedure_id"], package["name"],
        package["sessions"], package["price"], invoice["id"], line_id, appointment_id, timezone.now(),
        ctx.membership_id]))
    version = Deltas().clinic_day(appointment["day"]).write_clinics(ctx)[appointment["day"]]
    return sold, invoice, version


USE_SESSION_SQL = f"""
    UPDATE "billing_patient_package" SET used = used + 1
     WHERE clinic_id = %s AND used < sessions AND voided_at IS NULL AND id = (
         SELECT id FROM "billing_patient_package"
          WHERE clinic_id = %s AND patient_id = %s AND procedure_id = %s AND used < sessions AND voided_at IS NULL
          ORDER BY sold_at, id LIMIT 1 FOR NO KEY UPDATE)
    RETURNING {PATIENT_PACKAGE_COLUMNS}"""


def use_session(ctx, patient_id, procedure_id):
    """Use one prepaid session of this procedure (F7): the oldest package with sessions left, or None.

    One conditional UPDATE. When two recordings race for a package's last session, the loser's re-check finds it
    used up and gets no row; it then tries the next package, at most three times.
    """
    for _attempt in range(3):
        found = sql.row(ctx, USE_SESSION_SQL, [ctx.clinic_id, ctx.clinic_id, patient_id, procedure_id])
        if found is not None:
            return _patient_package(found)
        if sql.row(ctx, 'SELECT 1 FROM "billing_patient_package" WHERE clinic_id = %s AND patient_id = %s '
                        "AND procedure_id = %s AND used < sessions AND voided_at IS NULL LIMIT 1",
                   [ctx.clinic_id, patient_id, procedure_id]) is None:
            return None
    return None


def void_packages(ctx, invoice_id, line_id=None):
    """Under the invoice's lock: void the patient packages sold on this invoice (or on this line), refusing with
    409 package_used when any of their sessions was used. Returns how many were voided."""
    where, params = "", []
    if line_id is not None:
        where, params = " AND invoice_line_id = %s", [line_id]
    rows = sql.rows(ctx, f'SELECT id, used FROM "billing_patient_package" WHERE clinic_id = %s AND invoice_id = %s'
                         f"{where} AND voided_at IS NULL ORDER BY id FOR NO KEY UPDATE",
                    [ctx.clinic_id, invoice_id, *params])
    if not rows:
        return 0
    if any(used > 0 for _id, used in rows):
        raise ApiError("package_used", _("Sessions of this package were already used."), 409)
    sql.run(ctx, 'UPDATE "billing_patient_package" SET voided_at = %s WHERE clinic_id = %s AND id = ANY(%s::bigint[]) '
                 "AND used = 0 AND voided_at IS NULL", [timezone.now(), ctx.clinic_id, [r[0] for r in rows]])
    return len(rows)


# --- A visit booked on a price-list item that the doctor then records (Saged, 2026-11-22) ------------------------------


def booked_seeded(ctx, appointment_id):
    """The booked procedures came into the doctor's list as his records (clinical.seed_booked, Saged 2026-12-02). From
    then on they are his choices: taking every one off never brings the booked prices back (Saged, 2026-12-02, final:
    "مسح كله ولسه ما سجلش اي حاجه. هيظهر عنده الاجمالي بصفر عادي"). A consultation keeps its own rule."""
    found = sql.row(ctx, 'SELECT booked_seeded FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, appointment_id])
    return bool(found and found[0])


def booked_procedure_rule(ctx, appointment, invoice, procedure_id, recorded):
    """Under the appointment's and the invoice's locks, after the doctor recorded or removed `procedure_id`. A visit
    booked on that price-list item has its booking line on the bill; while the doctor's record of the same procedure
    is there (`recorded`), the booking line costs 0, so it is never charged twice, and its price comes back when the
    last such record goes. Nothing changes when it would leave more paid than the total. Returns the invoice."""
    if invoice is None or invoice["status"] != "open" or appointment["service_id"] is None:
        return invoice
    found = sql.row(ctx, """
        SELECT l.id, l.unit_price, l.qty, s.price FROM "billing_invoice_line" l
          JOIN "clinics_service" s ON s.clinic_id = l.clinic_id AND s.id = l.service_id
         WHERE l.clinic_id = %s AND l.invoice_id = %s AND l.kind = 'service' AND l.service_id = %s
           AND s.procedure_id = %s ORDER BY l.id LIMIT 1""", [ctx.clinic_id, invoice["id"], appointment["service_id"], procedure_id])
    if found is None:
        return invoice
    line_id, unit_price, qty, list_price = found
    new_price = 0 if recorded else list_price
    if new_price == unit_price:
        return invoice
    if not recorded and booked_seeded(ctx, appointment["id"]):
        return invoice  # the doctor took his own record off: the booked price stays off (swap_rule takes the line)
    change = qty * (new_price - unit_price)
    if change < 0 and not fits(invoice, invoice["total"] + change):
        return invoice
    sql.run(ctx, 'UPDATE "billing_invoice_line" SET unit_price = %s, amount = %s WHERE clinic_id = %s AND id = %s',
            [new_price, qty * new_price, ctx.clinic_id, line_id])
    after = move_subtotal(ctx, invoice["id"], change)
    record_change(ctx, "invoice_line.booked_recorded" if new_price == 0 else "invoice_line.booked_charged",
                  "invoice_line", line_id, before={"unit_price": unit_price}, after={"unit_price": new_price})
    return after


# --- A free consultation when a procedure is done in the same visit (Saged, 2026-11-19) ------------------------------


def consultation_rule(ctx, appointment, invoice):
    """Under the appointment's and the invoice's locks, after a procedure line came or went: with the owner's option
    `consultation_free_with_procedure`, the visit's consultation line costs 0 while the visit has a procedure line,
    and its list price again when the last one goes. Nothing changes when it would leave more paid than the total
    (the desk refunds first) or the option is off. Returns the invoice as it now is."""
    from clinics import settings as clinic_settings

    if invoice is None or invoice["status"] != "open" or appointment["service_id"] is None:
        return invoice
    if not clinic_settings.effective(ctx.clinic.settings)["consultation_free_with_procedure"]:
        return invoice
    found = sql.row(ctx, """
        SELECT l.id, l.unit_price, l.qty, s.price FROM "billing_invoice_line" l
          JOIN "clinics_service" s ON s.clinic_id = l.clinic_id AND s.id = l.service_id
         WHERE l.clinic_id = %s AND l.invoice_id = %s AND l.kind = 'service' AND l.service_id = %s
           AND s.kind = 'consultation' ORDER BY l.id LIMIT 1""", [ctx.clinic_id, invoice["id"], appointment["service_id"]])
    if found is None:
        return invoice
    line_id, unit_price, qty, list_price = found
    has_procedure = sql.row(ctx, 'SELECT 1 FROM "billing_invoice_line" WHERE clinic_id = %s AND invoice_id = %s '
                                 "AND kind = 'procedure' AND amount > 0 LIMIT 1", [ctx.clinic_id, invoice["id"]])
    new_price = 0 if has_procedure else list_price
    if new_price == unit_price:
        return invoice
    change = qty * (new_price - unit_price)
    if change < 0 and not fits(invoice, invoice["total"] + change):
        return invoice
    sql.run(ctx, 'UPDATE "billing_invoice_line" SET unit_price = %s, amount = %s WHERE clinic_id = %s AND id = %s',
            [new_price, qty * new_price, ctx.clinic_id, line_id])
    after = move_subtotal(ctx, invoice["id"], change)
    record_change(ctx, "invoice_line.consultation_free" if new_price == 0 else "invoice_line.consultation_charged",
                  "invoice_line", line_id, before={"unit_price": unit_price}, after={"unit_price": new_price})
    return after


def swap_rule(ctx, appointment, invoice):
    """Under the appointment's and the invoice's locks, after the doctor recorded or removed a procedure
    (Saged, 2026-11-27): a visit booked on a procedure that the doctor recorded something else for, and not the
    booked one, was something else. The booked line comes off the bill by itself, and comes back when the last
    record goes. More paid than the bill is then the patient's credit ('مردود'), given back from the drawer; the
    owner hears of it at the finish (tell_service_over). A consultation keeps its own rule (consultation_rule).
    Returns the invoice."""
    if invoice is None or invoice["status"] != "open" or appointment["service_id"] is None:
        return invoice
    invoice = _extras_rule(ctx, appointment, invoice)
    found = sql.row(ctx, """
        SELECT a.service_removed, s.procedure_id,
               EXISTS (SELECT 1 FROM "clinical_visit_procedure" v WHERE v.clinic_id = a.clinic_id AND v.appointment_id = a.id),
               EXISTS (SELECT 1 FROM "clinical_visit_procedure" v WHERE v.clinic_id = a.clinic_id AND v.appointment_id = a.id
                          AND v.procedure_id = s.procedure_id)
          FROM "scheduling_appointment" a
          JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id
         WHERE a.clinic_id = %s AND a.id = %s AND s.kind = 'procedure' AND s.procedure_id IS NOT NULL""",
                    [ctx.clinic_id, appointment["id"]])
    if found is None:
        return invoice
    was, procedure_id, any_record, booked_record = found
    # Seeded: the booked procedure was the doctor's record; with it taken off the line stays off, even with nothing
    # left (Saged, 2026-12-02, final).
    removed = (any_record or booked_seeded(ctx, appointment["id"])) and not booked_record
    if was == removed:
        return invoice
    invoice = _set_removed(ctx, appointment, invoice, was, removed)
    if not removed and booked_record:
        # Back because the booked procedure itself was recorded: its record prices it, so the line costs 0 again
        # (booked_procedure_rule ran before, with no line to find); never charged twice.
        invoice = booked_procedure_rule(ctx, appointment, invoice, procedure_id, True)
    if removed and appointment.get("status") == "done":
        tell_service_over(ctx, appointment["id"])  # recorded after the finish: the owner still hears of it
    return invoice


def _extras_rule(ctx, appointment, invoice):
    """The more procedures booked with a visit (Saged, 2026-11-27): once the doctor records what was done, the record
    charges it, so their booked lines cost 0 (done or not done, never twice); with no record left they cost their
    booked prices again. More paid than the bill is then the patient's credit, as with the booked line (swap_rule)."""
    extras = booked_extras_of(ctx, appointment)
    if not extras:
        return invoice
    recorded = sql.row(ctx, 'SELECT 1 FROM "clinical_visit_procedure" WHERE clinic_id = %s AND appointment_id = %s '
                            "LIMIT 1", [ctx.clinic_id, appointment["id"]]) is not None
    # Seeded: the more procedures were the doctor's records; with every one taken off they stay at 0 (Saged,
    # 2026-12-02, final: "الاجمالي توتال صفر").
    recorded = recorded or booked_seeded(ctx, appointment["id"])
    moves = _booked_lines(ctx, invoice["id"], [(e["service_id"], 0 if recorded else e["amount"]) for e in extras])
    change = sum(new - old for _id, old, _qty, new in moves)
    if not change:
        return invoice
    if invoice["discount_percent"] is None and invoice["discount"] > invoice["subtotal"] + change:
        # A fixed discount bigger than what is left: it comes down to it (the bill charges 0), never the booked
        # lines staying charged next to the record (twice). The doctor's record is never refused for it.
        lowered = invoice["subtotal"] + change
        record_change(ctx, "invoice.discount", "invoice", invoice["id"], before={"discount": invoice["discount"]},
                      after={"discount": lowered}, reason="booked_extras", patient_id=invoice["patient_id"])
        invoice = _invoice(sql.row(ctx, f'UPDATE "billing_invoice" SET discount = %s, total = subtotal - %s '
                                        f"WHERE clinic_id = %s AND id = %s RETURNING {INVOICE_COLUMNS}",
                                   [lowered, lowered, ctx.clinic_id, invoice["id"]]))
    for line_id, old, count, new in moves:
        if old != new:
            qty = count if new % count == 0 else 1
            sql.run(ctx, 'UPDATE "billing_invoice_line" SET qty = %s, unit_price = %s, amount = %s '
                         "WHERE clinic_id = %s AND id = %s", [qty, new // qty, new, ctx.clinic_id, line_id])
    invoice = move_subtotal(ctx, invoice["id"], change)
    if recorded and invoice["deposit"]:
        # The patient came in, so the booking's deposit holds nothing now (as _set_removed).
        invoice = _invoice(sql.row(ctx, f'UPDATE "billing_invoice" SET deposit = 0 WHERE clinic_id = %s AND id = %s '
                                        f"RETURNING {INVOICE_COLUMNS}", [ctx.clinic_id, invoice["id"]]))
    record_change(ctx, "invoice.booked_extras", "invoice", invoice["id"], before={"recorded": not recorded},
                  after={"recorded": recorded, "change": change}, patient_id=invoice["patient_id"])
    return invoice


def _set_removed(ctx, appointment, invoice, was, removed):
    appointment_id = appointment["id"]
    # The booking's own line: its service, as set_visit_line finds it (a service line the desk added is another).
    line = sql.row(ctx, 'SELECT id, amount FROM "billing_invoice_line" WHERE clinic_id = %s AND invoice_id = %s '
                        "AND kind = 'service' AND service_id = %s ORDER BY id LIMIT 1",
                   [ctx.clinic_id, invoice["id"], appointment["service_id"]])
    if removed:
        amount = line[1] if line else 0
        if line is not None:
            if invoice["discount_percent"] is None and invoice["discount"] > invoice["subtotal"] - amount:
                return invoice  # a fixed discount bigger than what is left: the line stays (the desk lowers it)
            sql.run(ctx, 'DELETE FROM "billing_invoice_line" WHERE clinic_id = %s AND id = %s', [ctx.clinic_id, line[0]])
            invoice = move_subtotal(ctx, invoice["id"], -amount)
        if invoice["deposit"]:
            # The patient came in, so the booking's deposit holds nothing now: what it paid over the visit is the
            # patient's credit like any other payment, given back from the drawer (give_back).
            invoice = _invoice(sql.row(ctx, f'UPDATE "billing_invoice" SET deposit = 0 WHERE clinic_id = %s AND id = %s '
                                            f"RETURNING {INVOICE_COLUMNS}", [ctx.clinic_id, invoice["id"]]))
    elif line is not None:
        amount = 0  # the line is there already (put back another way): nothing to add twice
    else:
        fee, qty = appointment["fee"] - sum(e["amount"] for e in booked_extras_of(ctx, appointment)), appointment.get("qty") or 1
        if fee % qty:
            qty = 1
        sql.run(ctx, """
            INSERT INTO "billing_invoice_line" (clinic_id, invoice_id, kind, service_id, description, qty, unit_price,
                                                amount, from_list, created_by_id, created_at)
            VALUES (%s, %s, 'service', %s, %s, %s, %s, %s, true, %s, %s)""", [
            ctx.clinic_id, invoice["id"], appointment["service_id"], line_description(appointment), qty, fee // qty, fee,
            ctx.membership_id, timezone.now()])
        invoice = move_subtotal(ctx, invoice["id"], fee)
        amount = fee
    sql.run(ctx, 'UPDATE "scheduling_appointment" SET service_removed = %s, updated_at = %s, updated_by_id = %s '
                 "WHERE clinic_id = %s AND id = %s",
            [removed, timezone.now(), ctx.membership_id, ctx.clinic_id, appointment_id])
    if not removed:  # back on the bill: the rules that price it as if it had never left
        if sql.row(ctx, 'SELECT 1 FROM "billing_invoice_line" WHERE clinic_id = %s AND invoice_id = %s '
                        "AND kind = 'procedure' AND amount > 0 LIMIT 1", [ctx.clinic_id, invoice["id"]]):
            # Only to make it free with a paid procedure: with none, it stays at the booking's fee (a follow-up's).
            invoice = consultation_rule(ctx, appointment, invoice)
    record_change(ctx, "appointment.service_remove" if removed else "appointment.service_restore", "appointment",
                  appointment_id, patient_id=appointment["patient_id"],
                  before={"service": appointment["service_name"], "amount": amount, "removed": was},
                  after={"removed": removed, "total": invoice["total"]})
    return invoice


def tell_service_over(ctx, appointment_id):
    """At the finish, in its transaction (Saged, 2026-11-27): a visit whose booked line came off and that leaves
    money paid over the bill is an alert for the owner, with what it changed from and to and what is owed back."""
    found = sql.row(ctx, """
        SELECT a.patient_id, s.name, i.id, i.total, i.paid - greatest(i.total, i.deposit)
          FROM "scheduling_appointment" a
          JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id
          JOIN "billing_invoice" i ON i.clinic_id = a.clinic_id AND i.appointment_id = a.id AND i.status = 'open'
         WHERE a.clinic_id = %s AND a.id = %s AND a.service_removed""", [ctx.clinic_id, appointment_id])
    if found is None or found[4] <= 0:
        return
    patient_id, booked, invoice_id, total, over = found
    record_change(ctx, "appointment.service_over", "appointment", appointment_id, patient_id=patient_id,
                  before={"service": booked},
                  after={"done": done_names(ctx, appointment_id), "invoice_id": invoice_id, "total": total, "over": over})


def done_names(ctx, appointment_id):
    """What the doctor recorded in a visit, by name, in order (the 'changed from X to Y' sentence)."""
    return [r[0] for r in sql.rows(ctx, """
        SELECT p.name_ar FROM "clinical_visit_procedure" v
          JOIN "clinical_procedure" p ON p.clinic_id = v.clinic_id AND p.id = v.procedure_id
         WHERE v.clinic_id = %s AND v.appointment_id = %s ORDER BY v.id LIMIT 20""", [ctx.clinic_id, appointment_id])]
