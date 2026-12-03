"""The doctor's visit screen (Saged, 2026-11-13): it opens when the doctor calls a patient in and stays put.

/visits/<appointment> is for the visit's own doctor while the patient is in the room: the patient's band, the
visit notes (autosaved through PUT appointments/{id}/note), the procedures with their prices, a prescription,
the dental chart on demand (/visits/<id>/chart, the same part as the teeth page) and "Finish the visit".
Opening Today or the home page while a visit is open comes back here (`open_visit`). The server checks every
action again; hiding a button protects nothing.
"""

from datetime import date
from urllib.parse import quote

from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET

from audit.models import AuditAccess
from audit.services import record_access
from core import sql
from core.api import page
from core.days import business_day, local_iso
from core.errors import ApiError
from core.i18n import pick

from . import format as fmt
from . import tooth_names
from . import teeth
from .http import clinic_page, fragment

NOTE_CODE = "visits.notes"


def treats(ctx):
    """Whether this member treats patients: a doctor, or an owner who works sessions or runs the clinic alone."""
    from scheduling.rules import owner_mode

    member = ctx.membership
    return member is not None and (member.role == "doctor" or owner_mode(ctx) in ("solo", "doctor"))


def open_visit(ctx):
    """The id of this member's own visit in the room today, or None. One read on (clinic, day, doctor)."""
    if not ctx.can(NOTE_CODE) or not treats(ctx):
        return None
    from scheduling.services import carry_over_today

    carry_over_today(ctx, business_day(ctx.clinic))  # last night's visit still in the room is on today (Saged, 2026-11-24)
    found = sql.row(ctx, 'SELECT id FROM "scheduling_appointment" WHERE clinic_id = %s AND day = %s AND doctor_id = %s '
                         "AND status = 'in_room' ORDER BY called_at DESC LIMIT 1",
                    [ctx.clinic_id, business_day(ctx.clinic), ctx.membership_id])
    return found[0] if found else None


def _own_visit(ctx, appointment_id):
    """The visit, if it is this member's own: anyone else's is 404, as another clinic's is."""
    from scheduling.selectors import appointment

    try:
        visit = appointment(ctx, appointment_id)
    except ApiError:
        return None
    return visit if visit["doctor_id"] == ctx.membership_id else None


def _last_visit(ctx, patient_id, appointment_id):
    """The patient's previous finished visit (a doctor's own only) and what was done in it."""
    from clinical.selectors import note, visit_procedures
    from scheduling.rules import visit_sql

    own, params = visit_sql(ctx, "a.doctor_id")
    found = sql.row(ctx, 'SELECT a.id, a.day, s.name, s.name_en FROM "scheduling_appointment" a '
                         'JOIN "clinics_service" s ON s.clinic_id = a.clinic_id AND s.id = a.service_id '
                         "WHERE a.clinic_id = %s AND a.patient_id = %s AND a.id <> %s AND a.status = 'done'" + own +
                         " ORDER BY a.day DESC, a.id DESC LIMIT 1", [ctx.clinic_id, patient_id, appointment_id, *params])
    if found is None:
        return None
    done = [pick(p["name_ar"], p["name_en"]) for p in visit_procedures(ctx, found[0])]
    text = note(ctx, found[0])
    return {"day": found[1], "service": pick(found[2], found[3]), "procedures": done,
            "note": (text["notes"] or text["complaint"] or text["diagnosis"]) if text else ""}


def _discount_types(ctx, appointment_id):
    """The clinic's active discount types as the doctor's chips, the one suggested for this visit marked (two reads;
    one when the clinic has none). For discounts.suggest only; the percent or amount only with money.view, otherwise
    the names alone (Saged, 2026-11-16)."""
    from billing import discounts

    if not ctx.can("discounts.suggest"):
        return []
    found = discounts.types(ctx)
    if not found:
        return []
    suggested = discounts.suggested(ctx, appointment_id)
    values = ctx.can("money.view")
    return [{"id": d["id"], "name": d["name"], "label": fmt.discount_label(d) if values else "",
             "suggested": bool(suggested and suggested["id"] == d["id"])} for d in found]


# Procedure search (Saged, 2026-11-17): typing the start of a section's name finds all its procedures.
CATEGORY_WORDS = {
    "assessment": ("تقييم", "assessment"), "casting": ("جبس", "casting"), "consultation": ("استشارة", "consultation"),
    "cosmetic": ("تجميل", "cosmetic"), "diagnosis": ("كشف", "تشخيص", "diagnosis"), "endodontics": ("عصب", "endodontics"),
    "endoscopy": ("مناظير", "endoscopy"), "grooming": ("تنظيف", "grooming"), "imaging": ("أشعة", "imaging"),
    "implants": ("زراعة", "implants"), "injectables": ("حقن", "injectables"), "injections": ("حقن", "injections"),
    "laser": ("ليزر", "laser"), "orthodontics": ("تقويم", "orthodontics"), "packages": ("باقات", "packages"),
    "pediatric": ("أطفال", "pediatric"), "periodontics": ("لثة", "periodontics"), "preventive": ("وقاية", "preventive"),
    "procedures": ("إجراءات", "procedures"), "prosthodontics": ("تركيبات", "prosthodontics"),
    "radiology": ("أشعة", "radiology", "x-ray"), "reports": ("تقارير", "reports"), "restorative": ("حشو", "restorative"),
    "sessions": ("جلسات", "sessions"), "surgery": ("جراحة", "خلع", "surgery"), "tests": ("تحاليل", "tests"),
    "treatment": ("علاج", "treatment"), "ultrasound": ("سونار", "ultrasound"), "vaccination": ("تطعيم", "vaccination"),
}


def _procedures(ctx, section_id):
    from clinical.followups import VISIT_FEE_CATEGORIES
    from clinical.selectors import procedures

    return [{"id": p["id"], "name": pick(p["name_ar"], p["name_en"]), "price": p["price"], "unit": p["unit"],
             # What the search matches: both names and the section's words in both languages (Saged, 2026-11-17).
             "find": " ".join(filter(None, (p["name_ar"], p["name_en"], *CATEGORY_WORDS.get(p["category"], ())))),
             # Its follow-up recipe, offered once it is recorded: the days and each session's name.
             "follow_up": [{"days": step["days"], "label": pick(step["label"], step.get("label_en", ""))}
                           for step in p["follow_up"] or []]}
            for p in procedures(ctx, section_id)["items"] if p["category"] not in VISIT_FEE_CATEGORIES]


@require_GET
@ensure_csrf_cookie
@page(perm=NOTE_CODE)
@clinic_page
def visit_page(request, ctx, appointment_id):
    return _visit_screen(request, ctx, appointment_id)


@require_GET
@ensure_csrf_cookie
@page(perm="visits.edit")
@clinic_page
def visit_edit_page(request, ctx, appointment_id):
    """/visits/<id>/edit?reason=…: a finished visit opened again from the file's «تعديل» (Saged, 2026-11-30), the
    same screen without the timer and the finish. The owner opens any visit, anyone else his own; inside the
    clinic's edit window (the owner any time); the reason goes with every change (X-Edit-Reason) and into the log."""
    from core import edits

    reason = edits.header_reason(request) or (request.GET.get("reason") or "").strip()[:edits.REASON_MAX]
    return _visit_screen(request, ctx, appointment_id, edit=reason)


def _edit_visit(ctx, appointment_id):
    """The finished visit to open for «تعديل», or None (404): the owner's any visit, anyone else's own."""
    from scheduling.selectors import appointment

    try:
        visit = appointment(ctx, appointment_id)
    except ApiError:
        return None
    owner = ctx.membership is not None and ctx.membership.role == "owner"
    return visit if owner or visit["doctor_id"] == ctx.membership_id else None


def _visit_screen(request, ctx, appointment_id, edit=None):
    from clinical import followups
    from clinical.selectors import visit_record
    from patients import selectors as patients

    from .pages import _dialog_context, _perms

    visit = _edit_visit(ctx, appointment_id) if edit is not None else _own_visit(ctx, appointment_id)
    if visit is None:
        return render(request, "web/not_found.html", {"ctx": ctx}, status=404)
    if edit is not None:
        from core import edits

        back = f"/patients/{visit['patient']['id']}"
        if visit["status"] != "done" or not edit or not edits.window_open(ctx, date.fromisoformat(visit["day"])):
            return redirect(back + "?edit=closed")  # not finished, no reason, or too old: the file says so (review F4)
    elif visit["status"] != "in_room":
        return redirect("/")  # finished, or sent back: Today shows where it is
    elif ctx.can("procedures.record") and visit["doctor_id"] == ctx.membership_id:
        # What the desk booked comes in as chosen, each with its X (Saged, 2026-12-02); once per visit, when the
        # visit's own doctor opens it (an owner looking in records nothing in the doctor's name).
        from clinical.services import seed_booked

        seed_booked(ctx, visit["id"])
    today = business_day(ctx.clinic)
    patient_id = visit["patient"]["id"]
    record = visit_record(ctx, visit["id"])
    record_access(ctx, patient_id, AuditAccess.Action.NOTE)
    for p in record["procedures"]:
        p["name"] = pick(p["name_ar"], p["name_en"])
    patient = patients.file_payload(patients.get(ctx, patient_id), today)
    perms = _perms(ctx)
    perms["prescribe"] = ctx.can("prescriptions.write")
    perms["finish"] = ctx.can("appointments.queue") and edit is None
    # The file's chronic conditions, allergies and notes, written from the visit (Saged, 2026-11-23): the same fields
    # and rule as the file (patients.edit with clinical.write); the desk still fills them when it opens a new file.
    perms["medical"] = ctx.can("patients.edit") and ctx.can("clinical.write")
    note = record["note"] or {"complaint": "", "diagnosis": "", "notes": "", "version": 0}
    config = {
        "appointment_id": visit["id"], "patient_id": patient_id, "section_id": visit["section_id"],
        "called_at": visit["called_at"], "server_time": local_iso(ctx.clinic, timezone.now()),
        "note": {k: note[k] for k in ("complaint", "diagnosis", "notes", "version")},
        "procedures": _procedures(ctx, visit["section_id"]) if perms["record"] else [],
        "upcoming": followups.upcoming(ctx, patient_id, today), "today": today.isoformat(),
        "medical": {k: patient[k] or "" for k in ("chronic_conditions", "medications", "allergies", "notes")},
        # For the finish's check and "Back to the visit" after it (Saged, 2026-11-24).
        "patient_name": visit["patient"]["name"],
        "consult_only": sql.row(ctx, 'SELECT consult_only FROM "scheduling_appointment" WHERE clinic_id = %s AND id = %s',
                                [ctx.clinic_id, visit["id"]])[0],
        "charted": sql.row(ctx, 'SELECT EXISTS (SELECT 1 FROM "clinical_tooth_history" WHERE clinic_id = %s '
                                "AND patient_id = %s AND appointment_id = %s)",
                           [ctx.clinic_id, patient_id, visit["id"]])[0],
    }
    # The booked line taken off the bill (Saged, 2026-11-27): shown struck through, with "Bring it back".
    config["service_removed"] = sql.row(ctx, 'SELECT service_removed FROM "scheduling_appointment" WHERE clinic_id = %s '
                                             "AND id = %s", [ctx.clinic_id, visit["id"]])[0]
    # A consultation made free by a procedure leaves the small bill too (Saged, 2026-11-28); back when it goes.
    from clinical.views import consultation_free

    config["booked_free"] = consultation_free(ctx, visit["id"])
    # The booked procedures came in as the doctor's records (Saged, 2026-12-02): taken off, they never come back.
    from billing.services import booked_seeded

    config["seeded"] = booked_seeded(ctx, visit["id"])
    # The doctor's six most used procedures are one tap each; the rest are found by typing (Saged, 2026-11-13).
    by_id = {p["id"]: p for p in config["procedures"]}
    top = [by_id[i] for i in followups.top_procedures(ctx, visit["doctor_id"], visit["section_id"], today) if i in by_id]         if by_id else []
    config["top"] = [p["id"] for p in top]
    # The plan session this visit was booked for, when its step names the procedure done in it (Saged, 2026-11-16):
    # one tap records it against the plan item, at the plan's price (from `upcoming`, read above: no extra query).
    plan_offer = [{"plan_item_id": u["id"], "procedure_id": u["procedure_id"], "name": by_id[u["procedure_id"]]["name"],
                   "price": u["price"]}
                  for u in config["upcoming"] if u["appointment_id"] == visit["id"] and u["procedure_id"] in by_id]
    config["plan_offer"] = [{k: o[k] for k in ("plan_item_id", "procedure_id")} for o in plan_offer]
    # The small bill: the consultation, then each procedure. The invoice's own total once it has one. Only for
    # holders of money.view: anyone else sees what was done without any amount (Saged, 2026-11-16).
    bill = None
    if ctx.can("money.view"):
        done = sum(p["amount"] for p in record["procedures"])
        # More procedures booked with it (Saged, 2026-11-27): a line each until the doctor records what was done.
        from billing.services import booked_extras_of

        extras = booked_extras_of(ctx, {"id": visit["id"]})
        own = visit["fee"] - sum(e["amount"] for e in extras)
        # The extras rows stay in the page, hidden while anything is recorded: when the doctor takes every record off,
        # their prices come back and showBooked shows them again (review 2026-12-02); never once they were seeded.
        bill = {"fee": own, "extras": extras,
                # No invoice yet: once anything is recorded the booked extras cost 0 (billing._extras_rule).
                "total": record["invoice"]["total"] if record["invoice"] else (own + done if record["procedures"]
                                                                               else visit["fee"])}
    # The visit's use card (Saged, 2026-11-25): the section's items with what is left, each procedure's materials,
    # the procedures recorded whose materials haven't come off yet, and what this visit already took. What the card
    # holds comes off the stock at "Done with this visit". Stock only: no prices, never the bill.
    perms["stock"] = ctx.can("inventory.use")
    if edit is not None:
        # «تعديل» (Saged, 2026-11-30): the doctor's own decisions only. Money is the desk's «الحسابات», booking is
        # the desk's: the small bill and the Book window stay out of this screen.
        bill = None
        perms["book"] = False
        config["edit"] = {"reason": edit, "back": f"/patients/{patient_id}", "day": visit["day"]}
    if perms["stock"]:
        from inventory import services as stock

        config["stock"] = {
            "items": [{k: i[k] for k in ("id", "name", "unit", "quantity", "allow_negative")}
                      for i in stock.items(ctx, section_id=visit["section_id"])],
            "recipes": stock.recipes(ctx, visit["section_id"]),
            "pending": [{"id": r[0], "procedure_id": r[1], "qty": r[2]} for r in sql.rows(ctx, """
                SELECT id, procedure_id, qty FROM "clinical_visit_procedure"
                 WHERE clinic_id = %s AND appointment_id = %s AND NOT stock_taken ORDER BY id""",
                                                                                  [ctx.clinic_id, visit["id"]])],
            "used": stock.visit_uses(ctx, visit["id"]),
        }
    return render(request, "web/visit.html", {
        "ctx": ctx, "nav_active": "patients" if edit is not None else "today", "visit": visit, "patient": patient,
        "perms": perms, "edit": config.get("edit"),
        "last": _last_visit(ctx, patient_id, visit["id"]), "record": record, "config": config, "top": top, "bill": bill,
        "plan_offer": plan_offer,
        "dental": perms["chart"] and teeth.is_dental(ctx, visit["section_id"]),
        "discount_types": _discount_types(ctx, visit["id"]),
        # The doctor books with the desk's own Book window when the owner allows it (Saged, 2026-11-28).
        "book": _dialog_context(ctx, today) if perms["book"] else None,
    })


@fragment(perm="clinical.view")
def visit_chart(request, ctx, appointment_id):
    """GET /visits/<id>/chart: the dental chart part for the visit screen, loaded when the doctor opens it."""
    visit = _own_visit(ctx, appointment_id)
    if visit is None or not teeth.is_dental(ctx, visit["section_id"]):
        from scheduling.rules import not_found

        raise not_found("appointment")
    patient = {"id": visit["patient"]["id"], "full_name": visit["patient"]["name"], "file_no": visit["patient"]["file_no"]}
    record_access(ctx, patient["id"], AuditAccess.Action.HISTORY)
    return HttpResponse(render_to_string("web/_chart.html", teeth.chart_context(ctx, patient, visit), request=request))


def summary_text(ctx, name, procedures, prescriptions, sessions):
    """The visit summary the patient gets on WhatsApp (Saged, 2026-11-27): what was done today, the prescription's
    medicines and the coming sessions. Never a price."""
    from .followup_pages import session_lines

    lines = [_("Hello %(name)s, this is a summary of your visit today at %(clinic)s:") % {
        "name": name, "clinic": ctx.clinic.name}]
    if procedures:
        lines += ["", _("What we did today:")]
        for p in procedures:
            what = pick(p["name_ar"], p["name_en"])
            if p["tooth"]:
                what = f"{what} - {tooth_names.plain(p['tooth'])}"
            lines.append(f"- {what}")
    if prescriptions:
        lines += ["", _("Your prescription:")]
        for m in prescriptions:
            what = " ".join(filter(None, [m["name"], m["strength"]]))
            lines.append(f"- {what}: {m['dose']}" if m["dose"] else f"- {what}")
    if sessions:
        lines += ["", _("Your coming sessions:"), *session_lines(ctx, sessions)]
    return "\n".join(lines)


@require_GET
@page(perm=NOTE_CODE)
@clinic_page
def whatsapp_summary(request, ctx, appointment_id):
    """GET /visits/<id>/whatsapp: on to wa.me with the visit summary written out, built at the tap. 404 for a visit
    that isn't this doctor's own, or a patient with no usable phone."""
    from clinical import followups
    from clinical.selectors import visit_procedures

    visit = _own_visit(ctx, appointment_id) if appointment_id < 2**63 else None
    patient = visit and sql.row(ctx, 'SELECT full_name, phone FROM "patients_patient" WHERE clinic_id = %s AND id = %s',
                                [ctx.clinic_id, visit["patient"]["id"]])
    number = fmt.whatsapp(patient[1]) if patient else ""
    if not number:
        return render(request, "web/not_found.html", {"ctx": ctx}, status=404)
    patient_id = visit["patient"]["id"]
    medicines = sql.dicts(ctx, """
        SELECT i.name, i.strength, i.dose FROM "clinical_prescription" r
          JOIN "clinical_prescription_item" i ON i.clinic_id = r.clinic_id AND i.prescription_id = r.id
         WHERE r.clinic_id = %s AND r.appointment_id = %s ORDER BY r.id, i.position""", [ctx.clinic_id, visit["id"]])
    _patient, sessions = followups.plan_sessions(ctx, patient_id)
    text = summary_text(ctx, patient[0], visit_procedures(ctx, visit["id"]), medicines, sessions)
    record_access(ctx, patient_id, AuditAccess.Action.EXPORT)  # the summary leaves the system
    response = HttpResponseRedirect(f"https://wa.me/{number}?text={quote(text)}")
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response
