"""Booking, status changes and reschedule (design 5.1, 5.2). Inside the request's shard transaction.

Lock order (design 5.0): request key → appointment → invoice → counters (patient_file,
invoice) → doctor-days (one statement) → clinic-days (one statement, last).
"""

import datetime as dt

from django.db import IntegrityError
from django.utils import timezone
from django.utils.translation import gettext as _

from audit.services import record_change
from billing import services as billing
from clinics import settings as clinic_settings
from clinics.services import take_numbers
from core import sql
from core.days import business_day
from core.errors import ApiError
from patients import services as patients
from summaries import selectors as summaries_read
from summaries.services import Deltas, record_visits

from . import rules
from .models import Appointment

# action: (the statuses it starts from, to, timestamp column). The stages (design E3):
# booked -> waiting -> with_assistant (optional) -> ready -> in_room -> done.
TRANSITIONS = {
    "arrive": (("booked",), "waiting", "arrived_at"),
    "assist": (("waiting",), "with_assistant", "with_assistant_at"),
    "ready": (("waiting", "with_assistant"), "ready", "ready_at"),
    "call": (("waiting", "ready"), "in_room", "called_at"),
    "finish": (("in_room",), "done", "finished_at"),
    "cancel": (("booked",), "cancelled", "cancelled_at"),
}
# Undo on the desk (design D4, E3): one step back from each stage, clearing its time. The step back is
# worked out from the times still set, so "ready" goes back to with_assistant only if the visit was there.
UNDO = {
    "undo_arrive": ("waiting", "arrived_at", "'booked'", ("booked",)),
    "undo_assist": ("with_assistant", "with_assistant_at", "'waiting'", ("waiting",)),
    "undo_ready": ("ready", "ready_at", "CASE WHEN with_assistant_at IS NULL THEN 'waiting' ELSE 'with_assistant' END",
                   ("waiting", "with_assistant")),
    "undo_call": ("in_room", "called_at", "CASE WHEN ready_at IS NULL THEN 'waiting' ELSE 'ready' END",
                  ("waiting", "ready")),
    # The doctor's answer to the desk's "ready" (Saged, 2026-11-22): not yet. Back a step, with the time it was said.
    "wait": ("ready", "ready_at", "CASE WHEN with_assistant_at IS NULL THEN 'waiting' ELSE 'with_assistant' END",
             ("waiting", "with_assistant")),
}


def _slot_taken():
    return ApiError("slot_taken", _("This time is already booked."), 409, fields={"starts_at": "taken"})


SLOT_CONSTRAINTS = ("appointment_slot_uniq", "appointment_no_overlap")  # an equal start, or an overlapping slot


def _constraint(error):
    cause = error.__cause__
    diag = getattr(cause, "diag", None)
    return getattr(diag, "constraint_name", None)


def book(ctx, request, deltas=None):
    """POST /appointments (design 5.1). `request` is the validated body (see views.book_view).

    Returns (appointment payload, version of the appointment's day). With `deltas` (the finish dialog's "book
    the next visit", design E3) the summary changes join the caller's: this writes the doctor-days in the one
    statement that also takes the turn, and the caller writes the clinic-days; the version is then None.
    """
    own = deltas is None
    clinic = ctx.clinic
    day = request["day"]
    today = rules.check_day(clinic, day)
    payment = request["payment"]
    if request["new_patient"] is not None:
        ctx.require("patients.edit")
    is_deposit = bool(payment is not None and payment.get("deposit"))
    # Money taken with a booking ahead (Saged, 2026-11-27): the deposit, the old balance and the next visit's fee in
    # one amount, all that went into the drawer (billing.plan_ahead_money). Today's "collect now" pays the fee first.
    # The deposit box ("deposit" sent, ticked or not) is money ahead too, even for a booking later today.
    # Never for a patient here now: today's visit is paid first (panel review, 2026-11-27).
    ahead = payment is not None and not request["arrive"] and (is_deposit or day != today or "deposit" in payment)
    deposit = 0
    shown = payment.get("deposit_amount", payment["amount"]) if is_deposit else 0  # the deposit the screen showed
    if payment is not None:
        ctx.require("billing.collect")
        if is_deposit:
            # A booking deposit (Saged, 2026-11-16): for any day, and the clinic's own amount, never the screen's.
            # Not for a patient who is here now (a walk-in, or "here now" in Book): they pay at the visit, so a
            # deposit is only ever money taken before the visit.
            percent = clinic_settings.deposit_percent(clinic)  # a percent is checked once the fee is known, below
            deposit = clinic_settings.deposit(clinic)
            if request["arrive"]:
                raise ApiError("invalid", _("A patient who is here now pays at the visit, not a deposit."),
                               fields={"payment.deposit": "here_now"})
            if not percent and not deposit:
                raise ApiError("deposit_off", _("This clinic doesn't take a deposit with bookings."), 409,
                               fields={"payment": "deposit_off"})
            if not percent and shown != deposit:
                raise ApiError("deposit_changed", _("The deposit amount changed. Reload and try again."), 409,
                               fields={"payment.amount": "changed"}, extra={"amount": deposit})
    if request["arrive"]:
        ctx.require("appointments.queue")
        if day != today:
            raise _not_today()

    rules.require_doctor(ctx, request["doctor_id"])  # a doctor books only for themselves (Saged, 2026-11-13)
    doctor, service = rules.doctor_day_and_service(ctx, request["doctor_id"], request["service_id"], day, lock=True)
    scope = rules.section_scope(ctx)
    if scope is not None and service.section_id not in scope:
        raise rules.not_found("service")  # a limited assistant books only in their sections (design G1)
    # The section comes from the service; the doctor must have a session in it that day (design D1).
    if request.get("walk_in"):
        # A walk-in takes the next turn with no time, even with a slot doctor (design G5).
        rules.require_working(doctor, service.section_id)
        starts_at, ends_at = None, None
    else:
        starts_at, ends_at = rules.resolve_slot(clinic, day, doctor, request["starts_at"], service.section_id)
    is_extra = bool(request["extra"] and starts_at is not None)

    if request["patient_id"] is not None:
        mine, mine_params = rules.patient_sql(ctx, "p.clinic_id", "p.id")  # another doctor's patient is 404 to a doctor
        found = sql.row(ctx, f'SELECT p.id, p.full_name, p.phone, p.file_no, {rules.history_sql("p.id")} '
                             f'FROM "patients_patient" p WHERE p.clinic_id = %s AND p.id = %s AND p.archived_at IS NULL{mine}',
                        [*rules.history_params(ctx, doctor.doctor_id, day, rules.follow_up_window(clinic)),
                         ctx.clinic_id, request["patient_id"], *mine_params])
        if found is None:
            raise rules.not_found("patient")
        patient = {"id": found[0], "full_name": found[1], "phone": found[2], "file_no": found[3]}
        eligible, has_arrived = found[4], found[5]
        fields = None
        check_same_day(ctx, patient, doctor.doctor_id, day, request.get("confirm_other_doctor", False))
    else:
        fields = patients.clean_fields(request["new_patient"], today)
        eligible, has_arrived = False, False
    continues_id, course_no = _course(ctx, patient["id"], request.get("continues_id")) if fields is None else (None, 1)
    if continues_id is not None:
        eligible = False  # a visit of a treatment that goes on is charged in full, no follow-up price (Saged, 2026-11-22)
    visit_price = ""
    if request.get("follow_up_id") is not None:
        # The plan session's own visit fee (set on the follow-up when the doctor added it; it never changes after),
        # read here without a lock; `claim` below locks the follow-up and checks whose it is.
        from clinical.followups import visit_price_of

        found_price = visit_price_of(ctx, request["follow_up_id"])
        visit_price = found_price if service.kind == "consultation" else ""
    fee, is_follow_up = rules.fee_for(service, eligible, visit_price)
    from clinics.booking_services import count_limit

    # 3 fillings: 3 times the price; a cleaning is one. The unit is read only when more than one is asked for.
    qty = (request.get("qty") or 1) if service.kind == "procedure" else 1
    if qty > 1:
        limit = count_limit(ctx, service.id, service.kind)
        if not limit:
            qty = 1
        elif qty > limit:
            raise ApiError("invalid", _("Enter a count from 1 to %(max)s.") % {"max": limit}, fields={"qty": "range"})
    fee *= qty
    # More procedures booked with it (Saged, 2026-11-27): each its own line on the one bill, the fee their total.
    extras = rules.booked_extras(ctx, request.get("more"), service.id)
    fee += rules.extras_total(extras)
    if is_deposit and clinic_settings.deposit_percent(clinic):
        deposit = clinic_settings.deposit(clinic, fee)  # a percent of this visit's fee (Saged, 2026-11-19)
        if not deposit:
            raise ApiError("deposit_off", _("This visit has no fee, so it takes no deposit."), 409,
                           fields={"payment": "deposit_off"})
        if shown != deposit:
            raise ApiError("deposit_changed", _("The deposit amount changed. Reload and try again."), 409,
                           fields={"payment.amount": "changed"}, extra={"amount": deposit})
    money = None
    if ahead:
        bills = billing.patient_money(ctx, patient["id"]) if fields is None else []  # locked, before the counters
        money = billing.plan_ahead_money(bills, fee, deposit, payment["amount"])
    elif payment is not None:
        # The fee first, then the patient's older bills, never more (2026-11-27); credit held pays first
        # (Saged, 2026-11-24). The patient's open bills are locked here, before the counters (billing lock order).
        bills = billing.patient_money(ctx, patient["id"]) if fields is None else []
        money = billing.plan_booking_money(bills, fee, payment["amount"])

    # Writes, in the global lock order.
    if fields is not None:
        patient = patients.create(ctx, fields)  # counter patient_file
    # The new visit gets a bill only when money goes into it: all of it paying the old balance opens none.
    opens_bill = money is not None and billing.pays_new_bill(money)
    invoice_number = take_numbers(ctx, "invoice")[0] if opens_bill else None  # kept for ensure_invoice
    shift_id = None
    if payment is not None and payment["method"] == "cash":
        from finance.services import shift_for

        shift_id = shift_for(ctx, "cash")  # the open shift (8a), opened if none is, before the doctor-day
    deltas = (Deltas() if own else deltas).take_turn(day, doctor.doctor_id, doctor.cap)
    deltas.clinic_day(day)
    if money is not None:
        billing.booking_money_deltas(money, deltas, today, payment["method"], doctor.doctor_id, service.section_id, day)
    queue_no = deltas.write_doctors(ctx)

    now = timezone.now()
    try:
        appointment = Appointment.objects.create(
            clinic_id=ctx.clinic_id, patient_id=patient["id"], doctor_id=doctor.doctor_id, service_id=service.id,
            section_id=service.section_id, day=day, queue_no=queue_no, starts_at=starts_at, ends_at=ends_at,
            is_extra=is_extra,
            status="waiting" if request["arrive"] else "booked", source=request["source"], fee=fee,
            is_follow_up=is_follow_up, is_new=not has_arrived, note=request["note"], visit_price=visit_price, qty=qty,
            extras=extras,
            continues_id=continues_id, course_no=course_no,
            arrived_at=now if request["arrive"] else None, created_at=now, created_by_id=ctx.membership_id,
            updated_at=now, updated_by_id=ctx.membership_id)
    except IntegrityError as error:
        if _constraint(error) in SLOT_CONSTRAINTS:
            raise _slot_taken()
        raise

    invoice = None
    if money is not None:
        locked = {"id": appointment.id, "patient_id": patient["id"], "service_id": service.id, "fee": fee,
                  "service_name": service.name, "qty": qty, "extras": extras}
        invoice = billing.pay_booking(ctx, money, locked, invoice_number, patient["id"], payment["method"], today,
                                      shift_id, doctor.doctor_id, service.section_id)
    if request.get("follow_up_id") is not None:
        # The plan's session this booking is for: claimed under its row lock, or the whole booking is refused
        # (two people booking one session, a resend under a new key). Today's strip hears through the version.
        from clinical.followups import claim

        visit_day = claim(ctx, request["follow_up_id"], appointment.id, patient["id"])
        if visit_day == today:
            deltas.clinic_day(today)
    version = deltas.write_clinics(ctx)[day] if own else None

    from .selectors import payload

    body = payload(clinic, {
        "id": appointment.id, "day": day, "queue_no": queue_no, "status": appointment.status, "starts_at": starts_at,
        "ends_at": ends_at, "is_extra": is_extra, "source": request["source"], "fee": fee, "is_follow_up": is_follow_up,
        "is_new": not has_arrived, "auto_closed": False, "note": request["note"], "arrived_at": appointment.arrived_at,
        "visit_price": visit_price, "qty": qty, "continues_id": continues_id, "course_no": course_no,
        "extras": extras, "called_at": None, "finished_at": None, "cancelled_at": None, "cancel_reason": "", "created_at": now,
        "doctor_id": doctor.doctor_id,
        "patient_id": patient["id"], "patient_name": patient["full_name"], "patient_phone": patient["phone"],
        "patient_file_no": patient["file_no"], "service_id": service.id, "service_name": service.name,
        "section_id": service.section_id,
        "invoice_id": invoice["id"] if invoice else None, "invoice_number": invoice["number"] if invoice else None,
        "invoice_total": invoice["total"] if invoice else None, "invoice_paid": invoice["paid"] if invoice else None,
    })
    return body, version


ACTIVE = ("booked", "waiting", "with_assistant", "ready", "in_room")
HERE = ("waiting", "with_assistant", "ready", "in_room")  # arrived and not finished: in the clinic now


def _where(status):
    return {"waiting": _("waiting"), "with_assistant": _("with the assistant"), "ready": _("ready for the doctor"),
            "in_room": _("with the doctor")}[status]


def same_day_visits(ctx, patient_id, day, exclude_id=None):
    """The patient's open visits on `day` (booked, or here and not finished), with the doctor's names: one statement
    on index appointment_patient_hist."""
    return sql.dicts(ctx, """
        SELECT a.id, a.doctor_id, a.section_id, a.status, a.queue_no, a.starts_at, m.display_name, m.display_name_en
          FROM "scheduling_appointment" a
          JOIN "clinics_membership" m ON m.clinic_id = a.clinic_id AND m.id = a.doctor_id
         WHERE a.clinic_id = %s AND a.patient_id = %s AND a.day = %s AND a.status = ANY(%s) AND a.id <> %s
         ORDER BY a.id LIMIT 20""", [ctx.clinic_id, patient_id, day, list(ACTIVE), exclude_id or 0])


def _lock_patient_day(ctx, patient_id, day):
    sql.row(ctx, "SELECT pg_advisory_xact_lock(hashtextextended('visit:' || %s || ':' || %s || ':' || %s, 0))",
            [ctx.clinic_id, patient_id, day.isoformat()])


def visible_visit(ctx, visit):
    """A limited assistant sees only their sections' visits, a doctor only their own (design G1)."""
    scope = rules.section_scope(ctx)
    doctor = rules.own_doctor(ctx)
    return (scope is None or visit["section_id"] in scope) and (doctor is None or visit["doctor_id"] == doctor)


def visit_extra(ctx, visit):
    from core.days import local_iso
    from core.i18n import pick

    return {"id": visit["id"], "status": visit["status"], "queue_no": visit["queue_no"],
            "starts_at": local_iso(ctx.clinic, visit["starts_at"]) if visit["starts_at"] else None,
            "doctor_id": visit["doctor_id"], "doctor_name": pick(visit["display_name"], visit["display_name_en"])}


def check_same_day(ctx, patient, doctor_id, day, confirm=False, exclude_id=None):
    """No double booking of one patient (Saged, 2026-11-17), under a lock on (clinic, patient, day):

    - a patient who is in the clinic now (arrived, not finished) gets no second visit that day, with any doctor;
    - a patient with an open visit with this doctor that day gets no second one with them;
    - an open booking with another doctor that day is a warning the desk confirms (`confirm`): centers.
    A finished, cancelled or missed visit doesn't count. The transaction-level advisory lock makes two desks (or a
    double tap under two keys) go one at a time: the second's read, a new statement after the lock, sees the
    first's visit. Taken after the doctor's FOR SHARE (or the appointment's own lock) and before the counters
    (design 5.0); only booking, reschedule and undo-no-show take it, and they take no older lock after it.
    """
    _lock_patient_day(ctx, patient["id"], day)
    visits = same_day_visits(ctx, patient["id"], day, exclude_id)
    name = patient["full_name"]
    for visit in visits:
        if visit["status"] in HERE or visit["doctor_id"] == doctor_id:
            shown = visible_visit(ctx, visit)
            if not shown:
                message = _("This patient already has an open visit in the clinic that day.")
            elif visit["status"] in HERE:
                message = _("%(name)s is already here now: %(where)s (turn %(n)s).") % {
                    "name": name, "where": _where(visit["status"]), "n": visit["queue_no"]}
            elif visit["starts_at"] is not None:
                from web.format import clock_text

                message = _("%(name)s is already booked with this doctor at %(time)s.") % {
                    "name": name, "time": clock_text(visit["starts_at"], ctx.clinic)}
            else:
                message = _("%(name)s is already booked with this doctor that day (turn %(n)s).") % {
                    "name": name, "n": visit["queue_no"]}
            raise ApiError("already_booked", message, 409, fields={"patient_id": "already_booked"},
                           extra={"appointment": visit_extra(ctx, visit) if shown else None})
    others = [v for v in visits if visible_visit(ctx, v)]
    if others and not confirm:
        doctor_name = visit_extra(ctx, others[0])["doctor_name"]
        raise ApiError("other_doctor_today", _("%(name)s has a booking that day with %(doctor)s.") % {
            "name": name, "doctor": doctor_name}, 409, fields={"confirm_other_doctor": "required"},
            extra={"appointments": [visit_extra(ctx, v) for v in others]})


def _course(ctx, patient_id, continues):
    """The treatment a new visit continues (Saged, 2026-11-22): (the first visit's id, the next number), or (None, 1)
    for a new treatment. `continues` is any visit of that treatment, of this patient."""
    if continues is None:
        return None, 1
    found = sql.row(ctx, 'SELECT coalesce(continues_id, id) FROM "scheduling_appointment" '
                         "WHERE clinic_id = %s AND id = %s AND patient_id = %s", [ctx.clinic_id, continues, patient_id])
    if found is None:
        raise rules.not_found("appointment")
    root = found[0]
    last = sql.row(ctx, 'SELECT max(course_no) FROM "scheduling_appointment" WHERE clinic_id = %s AND patient_id = %s '
                        "AND (id = %s OR continues_id = %s) AND status NOT IN ('cancelled', 'no_show')",
                   [ctx.clinic_id, patient_id, root, root])[0]
    return root, (last or 0) + 1


def check_patient(ctx, patient_id):
    """404 for another place's patient, or another doctor's for a doctor."""
    mine, mine_params = rules.patient_sql(ctx, "p.clinic_id", "p.id")  # another place's or doctor's patient: 404
    if sql.row(ctx, f'SELECT 1 FROM "patients_patient" p WHERE p.clinic_id = %s AND p.id = %s{mine}',
               [ctx.clinic_id, patient_id, *mine_params]) is None:
        raise rules.not_found("patient")


def courses(ctx, patient_id):
    """The patient's treatments of the last year, latest first: the first visit, its service, the last number.
    Only real treatments (Saged, 2026-11-28: a long list of "Continues: Consultation" made no sense): never a
    consultation, a follow-up, an examination, an x-ray or a cleaning."""
    check_patient(ctx, patient_id)
    own, own_params = rules.visit_sql(ctx, "a.doctor_id")
    rows = sql.rows(ctx, f"""
        SELECT c.root, c.last_no, c.last_day, r.day, s.name, s.name_en, s.id FROM (
            SELECT coalesce(a.continues_id, a.id) AS root, max(a.course_no) AS last_no, max(a.day) AS last_day
              FROM "scheduling_appointment" a
             WHERE a.clinic_id = %s AND a.patient_id = %s AND a.status NOT IN ('cancelled', 'no_show')
               AND a.day >= %s{own}
             GROUP BY 1 ORDER BY 3 DESC LIMIT 8) c
          JOIN "scheduling_appointment" r ON r.clinic_id = %s AND r.id = c.root
          JOIN "clinics_service" s ON s.clinic_id = r.clinic_id AND s.id = r.service_id
          LEFT JOIN "clinical_procedure" pr ON pr.clinic_id = s.clinic_id AND pr.id = s.procedure_id
         WHERE s.kind = 'procedure' AND coalesce(pr.category, '') NOT IN ('diagnosis', 'consultation', 'assessment', 'radiology')
           AND coalesce(pr.family, '') <> 'scaling'
         ORDER BY c.last_day DESC""",
                    [ctx.clinic_id, patient_id, business_day(ctx.clinic) - dt.timedelta(days=365), *own_params,
                     ctx.clinic_id])
    from core.i18n import pick

    # service_id: the visit that goes on with it is booked on the same service (Saged, 2026-11-22).
    return [{"id": r[0], "last_no": r[1], "last_day": r[2].isoformat(), "started": r[3].isoformat(),
             "service": pick(r[4], r[5]), "service_id": r[6]} for r in rows]


def _not_today():
    return ApiError("not_today", _("A visit can be marked arrived only on its own day."), 409, fields={"day": "not_today"})


def change_status(ctx, appointment_id, action, seen, *, reason="", payment=None, earlier=None, next_visit=None,
                  uses=None, records=None, outcome=None):
    """arrive, call, finish (optionally with a payment) and cancel (design 5.2).

    The client sends the status it saw. One conditional UPDATE decides; a repeat of a change
    that already happened is a harmless 200. Returns the version of the appointment's day.
    """
    sources, target, column = TRANSITIONS[action]
    rules.guard(ctx, appointment_id)  # another section's visit, or another doctor's for a doctor, is 404
    if seen not in sources:
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    source = seen
    clinic = ctx.clinic
    today = business_day(clinic)
    now = timezone.now()
    extra_set, extra_params, extra_where = "", [], ""
    if action == "cancel":
        extra_set, extra_params = ", cancel_reason = %s", [reason]
    if action in ("ready", "call"):
        extra_set = ", wait_at = NULL"  # asked again, or let in: the doctor's "wait" is over
    if action == "arrive":
        extra_where = " AND day = %s"  # arrive is allowed only on the visit's business day
    if action == "call":
        _one_in_room(ctx, appointment_id)
    if action == "ready":
        _one_asked(ctx, appointment_id)
    params =[target, now, now, ctx.membership_id, *extra_params, ctx.clinic_id, appointment_id, source]
    if action == "arrive":
        params.append(today)
    changed = sql.row(ctx, f'UPDATE "scheduling_appointment" SET status = %s, {column} = %s, updated_at = %s, '
                           f"updated_by_id = %s{extra_set} WHERE clinic_id = %s AND id = %s AND status = %s{extra_where} "
                           "RETURNING id, status, day, doctor_id, patient_id, service_id, fee, is_follow_up, "
                           '(SELECT name FROM "clinics_service" s WHERE s.clinic_id = "scheduling_appointment".clinic_id '
                           'AND s.id = "scheduling_appointment".service_id), section_id, arrived_at, called_at, '
                           "finished_at, visit_price, qty, extras", params)
    if changed is None:
        return _unchanged(ctx, appointment_id, action, target, today,
                          with_payment=payment is not None or earlier is not None or next_visit is not None or bool(uses))
    appointment = dict(zip(("id", "status", "day", "doctor_id", "patient_id", "service_id", "fee", "is_follow_up",
                            "service_name", "section_id", "arrived_at", "called_at", "finished_at", "visit_price", "qty",
                            "extras"), changed))
    day, doctor_id = appointment["day"], appointment["doctor_id"]
    deltas = Deltas().clinic_day(day)
    if action == "arrive":
        _already_here(ctx, appointment)
        _recheck_follow_up(ctx, appointment)
    elif action == "finish":
        # The booked line off and nothing in its place (Saged, 2026-11-27): checked under the row's lock, so a removal
        # at the same moment can't slip a visit out that charges nothing.
        from clinical.services import require_done

        require_done(ctx, appointment_id, doctor_id)
        deltas.doctor_day(day, doctor_id, done=1).clinic_day(day, done=1)
        deltas.timing(day, doctor_id, appointment["arrived_at"], appointment["called_at"], appointment["finished_at"])
        if earlier is not None:
            # The visit's invoice and the patient's older unpaid ones, in one statement in id order (design 5.0).
            ctx.require("billing.collect")
            invoices = billing.lock_patient_invoices(ctx, appointment["patient_id"], appointment_id)
        if payment is not None:
            ctx.require("billing.collect")
            billing.collect(ctx, appointment, payment["amount"], payment["method"], deltas, today=today)
        else:
            billing.ensure_invoice(ctx, appointment)  # design 5.3: finish ensures the invoice, paid or owed
        if earlier is not None:
            billing.collect_earlier(ctx, invoices, appointment_id, earlier["amount"], earlier["method"], deltas, today)
        # What the visit used comes off the stock (Saged, 2026-11-25): the card's list, or the procedures' own
        # materials when it was finished without the card. Items are lock order 9, before the patient's stats (11a).
        from inventory.services import finish_visit

        finish_visit(ctx, appointment, uses, deltas, records)
        from billing.services import tell_service_over

        tell_service_over(ctx, appointment_id)  # once, on the finish that happened (Saged, 2026-11-27)
        record_visits(ctx, [(appointment["patient_id"], day)])  # the patient's stats row (F6, lock order 11a)
        if next_visit is not None:
            # "Book the next visit" (design E3), in this transaction; its turn goes into the one doctor-day write.
            ctx.require("appointments.book")
            body, _version = book(ctx, {**next_visit, "patient_id": appointment["patient_id"], "new_patient": None,
                                        "arrive": False, "payment": None, "source": "clinic",
                                        # the doctor chose it: another doctor's booking that day doesn't stop it
                                        "confirm_other_doctor": True}, deltas=deltas)
            if outcome is not None:
                outcome["next_appointment"] = body
    elif action == "cancel":
        billing.cancel_invoice(ctx, appointment_id)
        deltas.doctor_day(day, doctor_id, booked=-1)
    if not (action == "finish" and next_visit is not None):
        deltas.write_doctors(ctx)  # a next visit's booking already wrote them all, with its turn, in one statement
    return deltas.write_clinics(ctx)[day]


def cancel_refunded(ctx, appointment, deltas):
    """All of a visit's money went back before it went in (Saged, 2026-11-26): it is cancelled, out of the waiting
    room or off the book. Under the appointment's lock (billing.refund holds it); the caller voids the bill."""
    now = timezone.now()
    changed = sql.row(ctx, 'UPDATE "scheduling_appointment" SET status = \'cancelled\', cancelled_at = %s, '
                           "updated_at = %s, updated_by_id = %s, cancel_reason = %s "
                           "WHERE clinic_id = %s AND id = %s AND status IN ('booked', 'waiting') RETURNING id",
                      [now, now, ctx.membership_id, _("Money given back"), ctx.clinic_id, appointment["id"]])
    if changed is not None:
        deltas.doctor_day(appointment["day"], appointment["doctor_id"], booked=-1).clinic_day(appointment["day"])


def _already_here(ctx, appointment):
    """A patient is in the clinic once at a time (Saged, 2026-11-17): marking a second visit of theirs arrived (one
    booked with another doctor) is refused while the first is still here. Under the same lock as booking."""
    _lock_patient_day(ctx, appointment["patient_id"], appointment["day"])
    here = [v for v in same_day_visits(ctx, appointment["patient_id"], appointment["day"], appointment["id"])
            if v["status"] in HERE]
    if here:
        visit = here[0]
        shown = visible_visit(ctx, visit)
        message = (_("This patient is already here now: %(where)s with %(doctor)s (turn %(n)s).") % {
            "where": _where(visit["status"]), "doctor": visit_extra(ctx, visit)["doctor_name"], "n": visit["queue_no"]}
            if shown else _("This patient already has an open visit in the clinic that day."))
        raise ApiError("already_here", message, 409, fields={"status": "already_here"},
                       extra={"appointment": visit_extra(ctx, visit) if shown else None})


def _one_in_room(ctx, appointment_id):
    """A doctor has one patient in the room at a time (Saged, 2026-11-13): calling a second is 409 doctor_busy.

    A transaction-level advisory lock on the doctor serialises two call-ins for the same doctor, so the second
    reads the first's committed row and is refused. Only call-ins take it, so it joins no other lock order.
    The check is on the visit's own day (index appointment_turn_uniq on clinic, day, doctor).
    """
    # One statement reads the visit and, only if it can be called in, waits for the doctor's lock.
    found = sql.row(ctx, "SELECT a.doctor_id, a.day, a.status, CASE WHEN a.status IN ('waiting', 'ready') THEN "
                         "pg_advisory_xact_lock(hashtextextended('in_room:' || a.clinic_id || ':' || a.doctor_id, 0)) END "
                         'FROM "scheduling_appointment" a WHERE a.clinic_id = %s AND a.id = %s', [ctx.clinic_id, appointment_id])
    if found is None or found[2] not in TRANSITIONS["call"][0]:
        return  # the conditional UPDATE answers: 404, a harmless repeat, or status_changed
    doctor_id, day = found[0], found[1]
    # A new statement, so a new snapshot: it sees a call-in that committed while this one waited for the lock.
    busy = sql.row(ctx, 'SELECT id FROM "scheduling_appointment" WHERE clinic_id = %s AND day = %s AND doctor_id = %s '
                        "AND status = 'in_room' AND id <> %s LIMIT 1", [ctx.clinic_id, day, doctor_id, appointment_id])
    if busy is not None:
        raise ApiError("doctor_busy", _("The doctor already has a patient in the room. Finish that visit first."), 409,
                       fields={"status": "doctor_busy"}, extra={"appointment_id": busy[0]})


def _one_asked(ctx, appointment_id):
    """The desk asks a doctor about one patient at a time (Saged, 2026-11-24): a second "ask the doctor" while
    another is waiting for the doctor's answer is 409 doctor_asked, naming that patient, so the desk takes that
    request back first. Serialised per doctor with an advisory lock, as _one_in_room."""
    found = sql.row(ctx, "SELECT a.doctor_id, a.day, a.status, CASE WHEN a.status IN ('waiting', 'with_assistant') THEN "
                         "pg_advisory_xact_lock(hashtextextended('asked:' || a.clinic_id || ':' || a.doctor_id, 0)) END "
                         'FROM "scheduling_appointment" a WHERE a.clinic_id = %s AND a.id = %s', [ctx.clinic_id, appointment_id])
    if found is None or found[2] not in TRANSITIONS["ready"][0]:
        return  # the conditional UPDATE answers
    doctor_id, day = found[0], found[1]
    other = sql.row(ctx, 'SELECT a.id, p.full_name FROM "scheduling_appointment" a '
                         'JOIN "patients_patient" p ON p.clinic_id = a.clinic_id AND p.id = a.patient_id '
                         "WHERE a.clinic_id = %s AND a.day = %s AND a.doctor_id = %s AND a.status = 'ready' AND a.id <> %s "
                         "LIMIT 1", [ctx.clinic_id, day, doctor_id, appointment_id])
    if other is not None:
        raise ApiError("doctor_asked", _("The doctor is already asked about %(name)s. Take that request back first.")
                       % {"name": other[1]}, 409, fields={"status": "doctor_asked"},
                       extra={"appointment_id": other[0], "name": other[1]})


def undo(ctx, appointment_id, action, seen):
    """One step back from a stage (design D4, E3): undo_arrive, undo_assist, undo_ready and undo_call.

    One conditional UPDATE decides, so an undo racing the next step takes effect only if it gets there
    first; the loser sees 409 status_changed. The turn number stays. Only Today's version changes
    (design 5.3: the stages and their undo change no counter). Each undo goes to the change log.
    Returns the version of the appointment's day, or None for a harmless repeat.
    """
    source, column, target_sql, targets = UNDO[action]
    rules.guard(ctx, appointment_id)
    if seen != source:
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    now = timezone.now()
    extra_set, extra_params = "", []
    if action == "wait":  # the screens offer it to the visit's doctor; the change log says who
        extra_set, extra_params = ", wait_at = %s", [now]
    changed = sql.row(ctx, f'UPDATE "scheduling_appointment" SET status = {target_sql}, {column} = NULL{extra_set}, '
                           "updated_at = %s, updated_by_id = %s WHERE clinic_id = %s AND id = %s AND status = %s "
                           f"RETURNING day, OLD.{column}, status",
                      [*extra_params, now, ctx.membership_id, ctx.clinic_id, appointment_id, source])
    if changed is None:
        return _unchanged(ctx, appointment_id, action, targets, None)
    day, undone_at, target = changed
    record_change(ctx, f"appointment.{action}", "appointment", appointment_id,
                  before={"status": source, column: undone_at.isoformat()}, after={"status": target, column: None})
    return Deltas().clinic_day(day).write_clinics(ctx)[day]


REOPEN_SECONDS = 300  # "Back to the visit" after a finish tapped by mistake (Saged, 2026-11-24)


def reopen(ctx, appointment_id, seen):
    """POST appointments/{id}/reopen {status: "done"}: a visit finished in the last five minutes goes back to the
    room, with its call-in time, so the timer goes on (Saged, 2026-11-24: a finish tapped by mistake).

    Refused when it is later than that (too_late) or the doctor already has another patient in the room
    (doctor_busy). The finish's counters are taken back: done, the timing, and the patient's visit count. The bill,
    payments and a next visit booked with the finish stay. Lock order: the appointment, the doctor-days, the
    clinic-days, then the patient's stats row (11a). Audited. Returns the version of the visit's day.
    """
    rules.guard(ctx, appointment_id)
    if seen != "done":
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    found = sql.row(ctx, 'SELECT status, day, doctor_id, patient_id, arrived_at, called_at, finished_at '
                         'FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                    [ctx.clinic_id, appointment_id])
    if found is None:
        raise rules.not_found("appointment")
    status, day, doctor_id, patient_id, arrived_at, called_at, finished_at = found
    if status == "in_room":
        return None  # a harmless repeat
    if status != "done":
        raise ApiError("status_changed", _("This visit changed meanwhile."), 409, extra={"status": status})
    now = timezone.now()
    if finished_at is None or called_at is None or (now - finished_at).total_seconds() > REOPEN_SECONDS:
        raise ApiError("too_late", _("More than five minutes passed since the visit was finished."), 409)
    busy = sql.row(ctx, 'SELECT id FROM "scheduling_appointment" WHERE clinic_id = %s AND day = %s AND doctor_id = %s '
                        "AND status = 'in_room' AND id <> %s LIMIT 1", [ctx.clinic_id, day, doctor_id, appointment_id])
    if busy is not None:
        raise ApiError("doctor_busy", _("The doctor already has a patient in the room. Finish that visit first."), 409,
                       fields={"status": "doctor_busy"}, extra={"appointment_id": busy[0]})
    sql.run(ctx, 'UPDATE "scheduling_appointment" SET status = \'in_room\', finished_at = NULL, updated_at = %s, '
                 "updated_by_id = %s WHERE clinic_id = %s AND id = %s", [now, ctx.membership_id, ctx.clinic_id,
                                                                         appointment_id])
    deltas = Deltas().doctor_day(day, doctor_id, done=-1).clinic_day(day, done=-1)
    if arrived_at is not None:  # the finish counted its timing (Deltas.timing): taken back the same way
        wait = max(0, int((called_at - arrived_at).total_seconds()))
        room = max(0, int((finished_at - called_at).total_seconds()))
        deltas.doctor_day(day, doctor_id, timed=-1, wait_secs=-wait, room_secs=-room)
    deltas.write_doctors(ctx)
    version = deltas.write_clinics(ctx)[day]
    # The patient's stats row (F6) counted this visit; the finish again counts it again.
    if sql.row(ctx, 'UPDATE "summaries_patient" SET visits = visits - 1 WHERE clinic_id = %s AND patient_id = %s '
                    "AND visits > 1 RETURNING visits", [ctx.clinic_id, patient_id]) is None:
        sql.run(ctx, 'DELETE FROM "summaries_patient" WHERE clinic_id = %s AND patient_id = %s AND visits = 1',
                [ctx.clinic_id, patient_id])
    record_change(ctx, "appointment.reopen", "appointment", appointment_id,
                  before={"status": "done", "finished_at": finished_at.isoformat()}, after={"status": "in_room"},
                  patient_id=patient_id)
    return version


def _only_today():
    return ApiError("not_today", _("This can be done only on the visit's own day."), 409, fields={"day": "not_today"})


UNFINISHED = ("waiting", "with_assistant", "ready", "in_room")
CARRY_DAYS = 7  # as the sweep's catch-up: older days were closed long ago


def carry_over(ctx, today=None):
    """Whoever is still waiting or in the room when the day ends moves to the new day (Saged, 2026-11-24).

    The day ends at a fixed time (core.days). A visit that isn't over keeps its status, its bill and its times and
    takes a new turn on the new day; the old day gives back its booking. Called by the sweep and, so nobody waits
    for it, by Today and the doctor's room on their first look at a new day. Returns how many moved.
    """
    today = today or business_day(ctx.clinic)
    rows = sql.dicts(ctx, 'SELECT id, day, doctor_id FROM "scheduling_appointment" '
                          "WHERE clinic_id = %s AND day >= %s AND day < %s AND status = ANY(%s) "
                          "ORDER BY id FOR NO KEY UPDATE",
                     [ctx.clinic_id, today - dt.timedelta(days=CARRY_DAYS), today, list(UNFINISHED)])
    now = timezone.now()
    for r in rows:
        deltas = Deltas()
        deltas.take_turn(today, r["doctor_id"])
        deltas.doctor_day(r["day"], r["doctor_id"], booked=-1)
        number = deltas.write_doctors(ctx)
        sql.run(ctx, 'UPDATE "scheduling_appointment" SET day = %s, queue_no = %s, updated_at = %s, updated_by_id = NULL '
                     "WHERE clinic_id = %s AND id = %s", [today, number, now, ctx.clinic_id, r["id"]])
        deltas.clinic_day(r["day"])
        deltas.clinic_day(today)
        deltas.write_clinics(ctx)
    return len(rows)


def carry_over_today(ctx, day):
    """carry_over when `day` is today, so Today never shows a new day without last night's unfinished visits."""
    today = business_day(ctx.clinic)
    return carry_over(ctx, today) if day == today else 0


def mark_no_show(ctx, appointment_id, seen):
    """The desk marks a booked visit "didn't come" (desk review 7): today only, once its time has passed.

    A queue booking has no time, so it may be marked any time on its day. One conditional UPDATE decides; the
    slot is freed (holds_slot); the doctor-day's no-show count rises, as the nightly sweep's does. Goes to the
    change log. Returns the version of the day, or None for a harmless repeat.
    """
    rules.guard(ctx, appointment_id)
    if seen != "booked":
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    now = timezone.now()
    today = business_day(ctx.clinic)
    changed = sql.row(ctx, 'UPDATE "scheduling_appointment" SET status = %s, updated_at = %s, updated_by_id = %s '
                           "WHERE clinic_id = %s AND id = %s AND status = 'booked' AND day = %s "
                           "AND (starts_at IS NULL OR starts_at <= %s) RETURNING day, doctor_id, service_id",
                      ["no_show", now, ctx.membership_id, ctx.clinic_id, appointment_id, today, now])
    if changed is None:
        current = Appointment.objects.filter(clinic_id=ctx.clinic_id, id=appointment_id).values_list(
            "status", "day", "starts_at").first()
        if current is None:
            raise rules.not_found("appointment")
        status, day, starts_at = current
        if status == "no_show":
            return None
        if status == "booked" and day != today:
            raise _only_today()
        if status == "booked":
            raise ApiError("not_yet", _("This booking's time hasn't come yet."), 409, fields={"status": "not_yet"})
        raise ApiError("status_changed", _("This visit's status changed meanwhile."), 409, fields={"status": status})
    day, doctor_id, service_id = changed
    record_change(ctx, "appointment.no_show", "appointment", appointment_id,
                  before={"status": "booked"}, after={"status": "no_show"})
    # A visit that didn't happen charges no visit fee: a deposit taken with the booking stays, and nothing is owed;
    # more paid than the deposit is his credit for the next visit (billing.settle_no_show, Saged, 2026-11-29).
    billing.settle_no_show(ctx, appointment_id, service_id, "no_show")
    deltas = Deltas().doctor_day(day, doctor_id, no_shows=1).clinic_day(day)
    deltas.write_doctors(ctx)
    return deltas.write_clinics(ctx)[day]


def undo_no_show(ctx, appointment_id, seen):
    """Undo a hand-marked "didn't come", today only: back to booked. A visit the nightly sweep closed stays.

    If someone took the slot meanwhile, the slot constraint refuses it (409 slot_taken).
    """
    rules.guard(ctx, appointment_id)
    if seen != "no_show":
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    today = business_day(ctx.clinic)
    try:
        changed = sql.row(ctx, 'UPDATE "scheduling_appointment" SET status = %s, updated_at = %s, updated_by_id = %s '
                               "WHERE clinic_id = %s AND id = %s AND status = 'no_show' AND day = %s "
                               "AND NOT auto_closed RETURNING day, doctor_id, service_id, fee, extras",
                          ["booked", timezone.now(), ctx.membership_id, ctx.clinic_id, appointment_id, today])
    except IntegrityError as error:
        if _constraint(error) in SLOT_CONSTRAINTS:
            raise _slot_taken()
        raise
    if changed is None:
        current = Appointment.objects.filter(clinic_id=ctx.clinic_id, id=appointment_id).values_list(
            "status", "day").first()
        if current is None:
            raise rules.not_found("appointment")
        status, day = current
        if status == "booked":
            return None
        if status == "no_show" and day != today:
            raise _only_today()
        raise ApiError("status_changed", _("This visit's status changed meanwhile."), 409, fields={"status": status})
    day, doctor_id, service_id, fee, extras = changed
    extras = rules.as_extras(extras)
    # Booked again only if no other open visit took its place meanwhile (Saged, 2026-11-17).
    patient = sql.dicts(ctx, 'SELECT p.id, p.full_name FROM "patients_patient" p JOIN "scheduling_appointment" a '
                             "ON a.clinic_id = p.clinic_id AND a.patient_id = p.id WHERE a.clinic_id = %s AND a.id = %s",
                        [ctx.clinic_id, appointment_id])[0]
    check_same_day(ctx, patient, doctor_id, day, confirm=True, exclude_id=appointment_id)
    record_change(ctx, "appointment.undo_no_show", "appointment", appointment_id,
                  before={"status": "no_show"}, after={"status": "booked"})
    billing.restore_deposit(ctx, appointment_id)  # a deposit the switch made his credit is held again
    if fee:
        # The fee is back, after any refund; the more procedures booked with it each get their own price back.
        # Paid more than the fee (credit he holds on this bill) still takes the fee back: booked again, it is owed.
        billing.set_visit_line(ctx, appointment_id, service_id, fee - rules.extras_total(extras), "undo_no_show",
                               extras=[(e["service_id"], e["amount"]) for e in extras or ()], credit_ok=True)
    deltas = Deltas().doctor_day(day, doctor_id, no_shows=-1).clinic_day(day)
    deltas.write_doctors(ctx)
    return deltas.write_clinics(ctx)[day]


def _unchanged(ctx, appointment_id, action, target, today, with_payment=False):
    current = Appointment.objects.filter(clinic_id=ctx.clinic_id, id=appointment_id).values_list("status", "day").first()
    if current is None:
        raise rules.not_found("appointment")
    status, day = current
    targets = target if isinstance(target, tuple) else (target,)
    if status in targets and action == "finish" and with_payment:
        # Someone else finished it first. This request's cash was never recorded, so it must not look like
        # a success: the desk takes the payment on the done visit instead (chief judge M1, R2; design 5.2).
        from .selectors import appointment as appointment_row

        raise ApiError("already_finished", _("The visit was already finished. Nothing was collected."), 409,
                       fields={"status": status}, extra={"appointment": appointment_row(ctx, appointment_id)})
    if status in targets:
        return None  # already done: a harmless repeat, nothing changes
    if action == "arrive" and status == "booked" and day != today:
        raise _not_today()
    raise ApiError("status_changed", _("This visit's status changed meanwhile."), 409, fields={"status": status})


def _recheck_follow_up(ctx, appointment):
    """The follow-up rule is checked again at arrival. A plan session keeps its own visit fee rule (visit_price).

    The fee changes while the visit has no invoice, or while its invoice holds nothing but a booking deposit:
    then the visit's line changes with it (billing.set_visit_line), or neither does."""
    found = sql.row(ctx, f"""
        SELECT s.kind, s.price, fu.price, fu.is_active, {rules.history_sql("%s")},
               EXISTS (SELECT 1 FROM "billing_invoice" i WHERE i.clinic_id = %s AND i.appointment_id = %s AND i.status = 'open'),
               EXISTS (SELECT 1 FROM "scheduling_appointment" c WHERE c.clinic_id = %s AND c.id = %s
                          AND c.continues_id IS NOT NULL)
          FROM "clinics_service" s
          LEFT JOIN "clinics_service" fu ON fu.clinic_id = s.clinic_id AND fu.id = s.follow_up_service_id
         WHERE s.clinic_id = %s AND s.id = %s""", [
        *_with_patient(rules.history_params(ctx, appointment["doctor_id"], appointment["day"],
                                            rules.follow_up_window(ctx.clinic), appointment["id"]), appointment["patient_id"]),
        ctx.clinic_id, appointment["id"], ctx.clinic_id, appointment["id"], ctx.clinic_id, appointment["service_id"]])
    kind, price, follow_price, follow_active, eligible, _arrived, has_invoice, goes_on = found
    eligible = eligible and not goes_on  # a visit of a treatment that goes on is charged in full (Saged, 2026-11-22)
    service = rules.ServiceInfo(appointment["service_id"], "", kind, price, follow_price if follow_active else None)
    fee, is_follow_up = rules.fee_for(service, eligible, appointment.get("visit_price") or "")
    booked = rules.extras_total(appointment.get("extras"))  # the more procedures booked with it keep their prices
    fee = fee * (appointment.get("qty") or 1) + booked
    if (fee, is_follow_up) != (appointment["fee"], appointment["is_follow_up"]):
        if has_invoice:
            invoice = billing.open_invoice(ctx, appointment["id"])
            only_deposit = invoice is not None and 0 < invoice["deposit"] and invoice["paid"] <= invoice["deposit"]
            if fee != appointment["fee"] and not (only_deposit and billing.set_visit_line(
                    ctx, appointment["id"], appointment["service_id"], fee - booked, "arrival",
                    only_from=appointment["fee"] - booked)):
                return
            if fee == appointment["fee"] and not only_deposit:
                return
        sql.run(ctx, 'UPDATE "scheduling_appointment" SET fee = %s, is_follow_up = %s WHERE clinic_id = %s AND id = %s',
                [fee, is_follow_up, ctx.clinic_id, appointment["id"]])


def _with_patient(params, patient_id):
    """history_sql("%s") takes the patient id as a parameter after each clinic id."""
    clinic_id, doctor_id, start, day, exclude, clinic_id2, exclude2 = params
    return [clinic_id, patient_id, doctor_id, start, day, exclude, clinic_id2, patient_id, exclude2]


def reschedule(ctx, appointment_id, seen, doctor_id, day, starts_at, extra):
    """Move a booked visit (design 5.2). Returns the version of the new day, or None when nothing changed."""
    rules.guard(ctx, appointment_id)
    if seen != "booked":
        raise ApiError("invalid_transition", _("This action doesn't apply to a visit in that status."), 400,
                       fields={"status": "invalid"})
    clinic = ctx.clinic
    current = sql.row(ctx, 'SELECT status, day, doctor_id, starts_at, is_extra, queue_no, section_id '
                           'FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                      [ctx.clinic_id, appointment_id])
    if current is None:
        raise rules.not_found("appointment")
    status, old_day, old_doctor, old_starts, old_extra, queue_no, section_id = current
    if status != "booked":
        raise ApiError("status_changed", _("This visit's status changed meanwhile."), 409, fields={"status": status})
    rules.check_day(clinic, day)
    rules.require_doctor(ctx, doctor_id)
    doctor = rules.doctor_day(ctx, doctor_id, day, lock=True)
    new_starts, new_ends = rules.resolve_slot(clinic, day, doctor, starts_at, section_id)  # the visit keeps its section
    is_extra = bool(extra and new_starts is not None)
    if (doctor_id, day, new_starts, is_extra) == (old_doctor, old_day, old_starts, old_extra):
        return None
    if (doctor_id, day) != (old_doctor, old_day):
        # Moved to another doctor or day: not onto a second open visit of this patient (Saged, 2026-11-17).
        patient = sql.dicts(ctx, 'SELECT p.id, p.full_name FROM "patients_patient" p JOIN "scheduling_appointment" a '
                                 "ON a.clinic_id = p.clinic_id AND a.patient_id = p.id WHERE a.clinic_id = %s AND a.id = %s",
                            [ctx.clinic_id, appointment_id])[0]
        check_same_day(ctx, patient, doctor_id, day, confirm=True, exclude_id=appointment_id)
    deltas = Deltas()
    if (doctor_id, day) == (old_doctor, old_day):
        deltas.doctor_day(day, doctor_id)  # lock only: slot moves on one doctor-day go one at a time; the turn stays
        deltas.write_doctors(ctx)
    else:
        deltas.doctor_day(old_day, old_doctor, booked=-1)
        deltas.take_turn(day, doctor_id, doctor.cap)  # the old number stays a gap; last_queue_no never goes down
        queue_no = deltas.write_doctors(ctx)
    try:
        sql.run(ctx, 'UPDATE "scheduling_appointment" SET day = %s, doctor_id = %s, queue_no = %s, starts_at = %s, '
                     "ends_at = %s, is_extra = %s, updated_at = %s, updated_by_id = %s WHERE clinic_id = %s AND id = %s",
                [day, doctor_id, queue_no, new_starts, new_ends, is_extra, timezone.now(), ctx.membership_id,
                 ctx.clinic_id, appointment_id])
    except IntegrityError as error:
        if _constraint(error) in SLOT_CONSTRAINTS:
            raise _slot_taken()
        raise
    deltas.clinic_day(old_day).clinic_day(day)
    return deltas.write_clinics(ctx)[day]


def current_version(ctx, appointment_id):
    day = Appointment.objects.filter(clinic_id=ctx.clinic_id, id=appointment_id).values_list("day", flat=True).first()
    if day is None:
        raise rules.not_found("appointment")
    return summaries_read.clinic_day(ctx, day)["version"]



# --- A walk-in (design G5) -------------------------------------------------------------------------------------

WAITING = ("waiting", "with_assistant", "ready")


def _walk_in_doctor(ctx, today, section_id=None):
    """The doctor a walk-in goes to when the desk doesn't pick one: a doctor takes it themselves (they book only for
    themselves); else the only working doctor, else the one with the fewest people waiting (then the lowest id).
    Only doctors working today in the member's sections (and the given section) count. One statement."""
    scope = rules.section_scope(ctx)
    rows = sql.rows(ctx, """
        SELECT m.id, array_agg(DISTINCT s.section_id),
               (SELECT count(*) FROM "scheduling_appointment" a WHERE a.clinic_id = m.clinic_id AND a.day = %s
                   AND a.doctor_id = m.id AND a.status = ANY(%s))
          FROM "clinics_membership" m
          JOIN "clinics_schedule" s ON s.clinic_id = m.clinic_id AND s.doctor_id = m.id AND s.weekday = %s
         WHERE m.clinic_id = %s AND m.is_active AND m.role IN ('owner', 'doctor')
         GROUP BY m.id, m.clinic_id ORDER BY m.id""", [today, list(WAITING), today.weekday(), ctx.clinic_id])
    working = []
    for doctor_id, sections, waiting in rows:
        sections = [s for s in sections if (scope is None or s in scope) and (section_id is None or s == section_id)]
        if sections:
            working.append((waiting, doctor_id, sections))
    if rules.own_doctor(ctx) is not None:
        working = [item for item in working if item[1] == ctx.membership_id]
    if not working:
        raise ApiError("no_doctor", _("No doctor works today."), 409, fields={"doctor_id": "none_working"})
    _waiting, doctor_id, sections = min(working)
    return doctor_id, sections


def _walk_in_service(ctx, doctor_id, today, sections=None):
    """The first consultation of the doctor's first section today (by session start), among `sections`."""
    found = sql.row(ctx, """
        SELECT sv.id FROM "clinics_schedule" s
          JOIN "clinics_service" sv ON sv.clinic_id = s.clinic_id AND sv.section_id = s.section_id
         WHERE s.clinic_id = %s AND s.doctor_id = %s AND s.weekday = %s AND sv.kind = 'consultation' AND sv.is_active
           AND (%s::bigint[] IS NULL OR s.section_id = ANY(%s::bigint[]))
         ORDER BY s.starts, sv.sort, sv.id LIMIT 1""", [ctx.clinic_id, doctor_id, today.weekday(), sections, sections])
    if found is None:
        if not sql.row(ctx, 'SELECT 1 FROM "clinics_membership" WHERE clinic_id = %s AND id = %s AND is_active '
                            "AND role IN ('owner', 'doctor')", [ctx.clinic_id, doctor_id]):
            raise rules.not_found("doctor")
        raise ApiError("no_service", _("This doctor has no consultation service. Pick the service."), 409,
                       fields={"service_id": "required"})
    return found[0]


def walk_in(ctx, request):
    """POST /appointments/walk-in: today, the next turn, no time, already arrived, with an optional payment.

    `request` has patient_id or new_patient, and optional doctor_id, service_id, section_id, payment and note.
    The defaults are resolved here, then booking runs as for any visit (one transaction, the same lock order).
    Returns (appointment, version, ahead): ahead is how many wait for that doctor before this turn.
    """
    today = business_day(ctx.clinic)
    doctor_id, service_id = request["doctor_id"], request["service_id"]
    scope = rules.section_scope(ctx)
    sections = [request["section_id"]] if request.get("section_id") else (sorted(scope) if scope is not None else None)
    if doctor_id is None:
        section_id = request.get("section_id")
        if service_id is not None:
            found = sql.row(ctx, 'SELECT section_id FROM "clinics_service" WHERE clinic_id = %s AND id = %s',
                            [ctx.clinic_id, service_id])
            if found is None:
                raise rules.not_found("service")
            section_id = found[0]
        doctor_id, sections = _walk_in_doctor(ctx, today, section_id)
    if service_id is None:
        service_id = _walk_in_service(ctx, doctor_id, today, sections)
    appointment, version = book(ctx, {
        "patient_id": request["patient_id"], "new_patient": request["new_patient"], "doctor_id": doctor_id,
        "service_id": service_id, "day": today, "starts_at": None, "extra": False, "arrive": True, "walk_in": True,
        "source": "clinic", "note": request["note"], "payment": request["payment"], "qty": request.get("qty") or 1,
        "more": request.get("more"), "continues_id": request.get("continues_id"),
        "follow_up_id": request.get("follow_up_id"),
        "confirm_other_doctor": request.get("confirm_other_doctor", False)})
    return appointment, version, waiting_ahead(ctx, appointment)


def waiting_ahead(ctx, appointment):
    return sql.row(ctx, 'SELECT count(*) FROM "scheduling_appointment" WHERE clinic_id = %s AND day = %s '
                        "AND doctor_id = %s AND status = ANY(%s) AND queue_no < %s",
                   [ctx.clinic_id, appointment["day"], appointment["doctor_id"], list(WAITING),
                    appointment["queue_no"]])[0]
