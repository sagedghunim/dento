"""The cash register, expenses and staff pay (design F1, F3, F4). Inside the request's shard transaction.

Lock order (design 5.0): request key -> [appointment -> invoice -> payment rows -> counters] -> the open shift
(8a: FOR SHARE to add to it, or opened by the cash entry when none is open; FOR NO KEY UPDATE only to close it)
-> inventory items -> expenses -> doctor-days -> money-days -> clinic-days. Closing locks the shift before it
sums what the shift holds and takes nothing after it, so a cash entry either commits before the sum (and is
counted) or waits, finds the shift closed, and opens a new one (auto_opened, float 0). Cash never fails for
want of a shift.
"""

import datetime as dt

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from audit.services import record_change
from core import sql
from core.days import business_day
from core.errors import ApiError
from summaries.services import Deltas

SHIFT_COLUMNS = ("id, status, opening_float, opened_at, opened_by_id, closed_at, closed_by_id, expected, counted, "
                 "difference, note, auto_opened, auto_closed")
CATEGORY_COLUMNS = "id, name, name_en, code, is_system, is_active, sort"
EXPENSE_COLUMNS = "id, category_id, amount, day, note, shift_id, purchase, created_at, created_by_id, voided_at"
RULE_COLUMNS = "membership_id, percent_bp, per_visit, per_procedure, monthly_salary, version"


def _cols(columns):
    return [c.strip() for c in columns.split(",")]


def category_row(values):
    """A category with its name in the request's language and both raw names for editing (design G3)."""
    from core.i18n import pick

    row = dict(zip(_cols(CATEGORY_COLUMNS), values)) if not isinstance(values, dict) else dict(values)
    row["name_ar"] = row["name"]
    row["name"] = pick(row["name_ar"], row["name_en"])
    return row


def not_found(what):
    messages = {
        "shift": _("This shift wasn't found."),
        "category": _("This category wasn't found."),
        "expense": _("This expense wasn't found."),
        "member": _("This member wasn't found."),
        "request": _("This request wasn't found."),
        "deduction": _("This deduction wasn't found."),
    }
    return ApiError("not_found", messages[what], 404)


def _savepoint(ctx, statement, params, duplicates):
    """Run one statement in a savepoint; a named unique violation becomes its ApiError."""
    try:
        with transaction.atomic(using=ctx.alias):
            return sql.row(ctx, statement, params)
    except IntegrityError as error:
        name = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
        if name in duplicates:
            refusal = duplicates[name]
            raise refusal() if callable(refusal) else refusal
        raise


# --- The register (F1) -----------------------------------------------------------------------------------------


OPEN_SHIFT_SQL = "SELECT id FROM \"finance_shift\" WHERE clinic_id = %s AND status = 'open' FOR SHARE"


def shift_for(ctx, method):
    """The open shift a payment, refund, cash movement, expense or payout joins, locked FOR SHARE (lock order 8a).

    Other methods join it when one is open. Cash needs the cash.collect code and never fails for want of a
    shift: with none open, it opens one (float 0, auto_opened, the actor as opener) in this transaction.
    Two first entries race on the one-open-shift index: ON CONFLICT DO NOTHING lets one insert; the other
    waits for it, then finds and shares it. An entry that waited behind a close finds no open shift (the
    FOR SHARE re-checks status = 'open') and opens a fresh one, so a closed shift never gains an entry.
    """
    if method != "cash":
        found = sql.row(ctx, OPEN_SHIFT_SQL, [ctx.clinic_id])
        return found[0] if found else None
    ctx.require("cash.collect")
    for _attempt in range(3):
        found = sql.row(ctx, OPEN_SHIFT_SQL, [ctx.clinic_id])
        if found:
            return found[0]
        opened = sql.row(ctx, """
            INSERT INTO "finance_shift" (clinic_id, status, opening_float, opened_at, opened_by_id, note, auto_opened)
            VALUES (%s, 'open', %s, %s, %s, '', true)
            ON CONFLICT (clinic_id) WHERE status = 'open' DO NOTHING RETURNING id""",
                         [ctx.clinic_id, carried_float(ctx), timezone.now(), ctx.membership_id])
        if opened:
            record_change(ctx, "shift.auto_open", "shift", opened[0])
            return opened[0]
        # Another request opened one and committed (or a close ended it) meanwhile: look again.
    raise ApiError("busy", _("The register is busy. Try again."), 409)


def _shift(values):
    return dict(zip(_cols(SHIFT_COLUMNS), values))


def carried_float(ctx):
    """A shift that closed by itself was never counted, so its cash is still in the drawer (Saged, 2026-11-24): the
    next shift opened by a cash entry starts with it. After a counted close it starts at 0, as before (F1)."""
    last = sql.row(ctx, 'SELECT expected, auto_closed FROM "finance_shift" WHERE clinic_id = %s AND status = %s '
                        "ORDER BY opened_at DESC, id DESC LIMIT 1", [ctx.clinic_id, "closed"])
    return max(last[0] or 0, 0) if last and last[1] else 0


def auto_close(ctx, today):
    """A register left open past its business day closes by itself (Saged, 2026-11-24), from the end-of-day sweep.
    Nobody counted it, so it closes at what it should hold (counted = expected, difference 0, auto_closed) and the
    next shift starts with that cash (carried_float). Locks the shift, then sums it, as close_shift. Returns what it
    held, or None when no shift of an earlier day was open."""
    found = sql.row(ctx, f'SELECT {SHIFT_COLUMNS} FROM "finance_shift" WHERE clinic_id = %s AND status = %s '
                         "FOR NO KEY UPDATE", [ctx.clinic_id, "open"])
    if found is None:
        return None
    shift = _shift(found)
    if business_day(ctx.clinic, shift["opened_at"]) >= today:
        return None
    expected = expected_cash(shift["opening_float"], shift_totals(ctx, shift["id"]))
    counted = max(expected, 0)
    sql.run(ctx, """
        UPDATE "finance_shift" SET status = 'closed', closed_at = %s, closed_by_id = NULL, expected = %s, counted = %s,
               difference = %s, auto_closed = true
         WHERE clinic_id = %s AND id = %s AND status = 'open'""",
            [timezone.now(), expected, counted, counted - expected, ctx.clinic_id, shift["id"]])
    record_change(ctx, "shift.auto_close", "shift", shift["id"], after={"expected": expected})
    return expected


def open_shift(ctx, opening_float, note=""):
    """One open shift per place: a second open is 409 shift_open with the open one's id."""
    found = _savepoint(ctx, f"""
        INSERT INTO "finance_shift" (clinic_id, status, opening_float, opened_at, opened_by_id, note)
        VALUES (%s, 'open', %s, %s, %s, %s) RETURNING {SHIFT_COLUMNS}""",
                       [ctx.clinic_id, opening_float, timezone.now(), ctx.membership_id, note],
                       {"shift_one_open": lambda: shift_open_error(ctx)})
    return _shift(found)


def shift_open_error(ctx):
    current = sql.row(ctx, "SELECT id FROM \"finance_shift\" WHERE clinic_id = %s AND status = 'open'", [ctx.clinic_id])
    return ApiError("shift_open", _("A shift is already open."), 409, extra={"shift_id": current[0] if current else None})


def shift_totals(ctx, shift_id):
    """What the shift holds: payments and refunds by method, cash in and out, expenses and payouts from the drawer.

    Five indexed reads of this shift's rows only (a day's worth at most).
    """
    methods = {}
    for method, kind, total in sql.rows(ctx, 'SELECT method, kind, sum(amount)::bigint FROM "billing_payment" '
                                             "WHERE clinic_id = %s AND shift_id = %s GROUP BY method, kind",
                                        [ctx.clinic_id, shift_id]):
        row = methods.setdefault(method, {"collected": 0, "refunded": 0})
        row["collected" if kind == "payment" else "refunded"] += total
    for row in methods.values():
        row["net"] = row["collected"] - row["refunded"]
    movements = sql.dicts(ctx, 'SELECT id, kind, amount, reason, at, by_id FROM "finance_cash_movement" '
                               "WHERE clinic_id = %s AND shift_id = %s ORDER BY id", [ctx.clinic_id, shift_id])
    expenses = sql.row(ctx, 'SELECT coalesce(sum(amount), 0)::bigint FROM "finance_expense" WHERE clinic_id = %s '
                            "AND shift_id = %s AND voided_at IS NULL", [ctx.clinic_id, shift_id])[0]
    payouts = sql.row(ctx, 'SELECT coalesce(sum(amount), 0)::bigint FROM "finance_payout" WHERE clinic_id = %s '
                           "AND shift_id = %s AND method = 'cash'", [ctx.clinic_id, shift_id])[0]
    cash_in = sum(m["amount"] for m in movements if m["kind"] == "in")
    cash_out = sum(m["amount"] for m in movements if m["kind"] == "out")
    return {"methods": methods, "movements": movements, "cash_in": cash_in, "cash_out": cash_out,
            "expenses": expenses, "payouts": payouts}


def expected_cash(opening_float, totals):
    cash = totals["methods"].get("cash", {"net": 0})["net"]
    return opening_float + cash + totals["cash_in"] - totals["cash_out"] - totals["expenses"] - totals["payouts"]


def require_cash(ctx, shift_id, amount):
    """Cash never leaves the drawer beyond what is in it (Saged, 2026-11-23): the shift is locked, then summed, so two
    takings at once can't both pass. 409 not_enough_cash with what the drawer holds."""
    found = sql.row(ctx, 'SELECT opening_float FROM "finance_shift" WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE',
                    [ctx.clinic_id, shift_id])
    if found is None:
        raise not_found("shift")
    held = expected_cash(found[0], shift_totals(ctx, shift_id))
    if amount > held:
        from web.format import money_plain

        raise ApiError("not_enough_cash", _("The drawer has only %(amount)s in cash.") % {"amount": money_plain(max(held, 0))},
                       409, fields={"amount": "over_drawer"}, extra={"in_drawer": held})


def close_shift(ctx, shift_id, counted, note=""):
    """Lock the shift, then sum it, then close it with the count and the difference. A repeat is 409 shift_closed."""
    found = sql.row(ctx, f'SELECT {SHIFT_COLUMNS} FROM "finance_shift" WHERE clinic_id = %s AND id = %s '
                         "FOR NO KEY UPDATE", [ctx.clinic_id, shift_id])
    if found is None:
        raise not_found("shift")
    shift = _shift(found)
    if shift["status"] != "open":
        raise ApiError("shift_closed", _("This shift is already closed."), 409)
    totals = shift_totals(ctx, shift_id)
    expected = expected_cash(shift["opening_float"], totals)
    closed = _shift(sql.row(ctx, f"""
        UPDATE "finance_shift" SET status = 'closed', closed_at = %s, closed_by_id = %s, expected = %s, counted = %s,
               difference = %s, note = CASE WHEN %s = '' THEN note ELSE %s END
         WHERE clinic_id = %s AND id = %s AND status = 'open' RETURNING {SHIFT_COLUMNS}""", [
        timezone.now(), ctx.membership_id, expected, counted, counted - expected, note, note, ctx.clinic_id, shift_id]))
    record_change(ctx, "shift.close", "shift", shift_id, after={"expected": expected, "counted": counted,
                                                               "difference": counted - expected})
    return closed, totals


def cash_movement(ctx, kind, amount, reason, by_id=None):
    """Cash in or out of the open shift's drawer, with a reason (F1). Audited. `by_id`: who asked, when the owner
    approved someone's request (Saged, 2026-11-25)."""
    shift_id = shift_for(ctx, "cash")
    if kind == "out":
        require_cash(ctx, shift_id, amount)
    movement_id = sql.row(ctx, """
        INSERT INTO "finance_cash_movement" (clinic_id, shift_id, kind, amount, reason, at, by_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, shift_id, kind, amount, reason, timezone.now(), by_id or ctx.membership_id])[0]
    record_change(ctx, "cash." + kind, "shift", shift_id, amount=amount, reason=reason, movement_id=movement_id)
    return shift_id, movement_id


def get_shift(ctx, shift_id):
    found = sql.row(ctx, f'SELECT {SHIFT_COLUMNS} FROM "finance_shift" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, shift_id])
    if found is None:
        raise not_found("shift")
    return _shift(found)


def current_shift(ctx):
    found = sql.row(ctx, f"SELECT {SHIFT_COLUMNS} FROM \"finance_shift\" WHERE clinic_id = %s AND status = 'open'",
                    [ctx.clinic_id])
    return _shift(found) if found else None


def shifts(ctx, size, after):
    """Newest first, keyset on (opened_at, id)."""
    where, params = "", []
    if after is not None:
        where, params = " AND (opened_at, id) < (%s, %s)", list(after)
    return [_shift(r) for r in sql.rows(ctx, f'SELECT {SHIFT_COLUMNS} FROM "finance_shift" WHERE clinic_id = %s{where} '
                                             "ORDER BY opened_at DESC, id DESC LIMIT %s",
                                        [ctx.clinic_id, *params, size + 1])]


# --- Expenses (F3) ---------------------------------------------------------------------------------------------

# (code, Arabic, English). No "salaries": staff pay reaches profit through pay rules (F4, F5), so a default
# salaries expense would count it twice (Appendix F).
DEFAULT_CATEGORIES = [
    ("rent", "إيجار", "Rent"),
    ("materials", "خامات ومستلزمات", "Materials"),
    ("lab", "معمل", "Lab"),
    ("utilities", "كهرباء ومياه وإنترنت", "Utilities"),
    ("other", "أخرى", "Other"),
]


def seed_categories(clinic_id, language="ar"):
    """The default categories a place doesn't have yet (by code). Never changes a category the place edited."""
    from .models import Category

    have = set(Category.objects.filter(clinic_id=clinic_id).values_list("code", flat=True))
    Category.objects.bulk_create([
        Category(clinic_id=clinic_id, code=code, name=arabic if language == "ar" else english, name_en=english,
                 is_system=True, sort=sort)
        for sort, (code, arabic, english) in enumerate(DEFAULT_CATEGORIES) if code not in have])


def ensure_categories(ctx):
    """The default categories, for a place made before M3 that has none yet (one statement)."""
    language = ctx.clinic.settings.get("print_language", "ar")
    rows = [(code, arabic if language == "ar" else english, english, sort) for sort, (code, arabic, english)
            in enumerate(DEFAULT_CATEGORIES)]
    sql.run(ctx, f"""
        INSERT INTO "finance_category" (clinic_id, name, name_en, code, is_system, is_active, sort)
        VALUES {", ".join(["(%s, %s, %s, %s, true, true, %s)"] * len(rows))} ON CONFLICT DO NOTHING""",
            [p for code, name, name_en, sort in rows for p in (ctx.clinic_id, name, name_en, code, sort)])


def _duplicate_category():
    return ApiError("duplicate", _("This category is already in the list."), 409, fields={"name": "duplicate"})


def categories(ctx, include_inactive=False):
    where = "" if include_inactive else " AND is_active"
    return [category_row(r) for r in sql.dicts(ctx, f'SELECT {CATEGORY_COLUMNS} FROM "finance_category" '
                                                    f"WHERE clinic_id = %s{where} ORDER BY sort, id", [ctx.clinic_id])]


def create_category(ctx, name, name_en=""):
    found = _savepoint(ctx, f'INSERT INTO "finance_category" (clinic_id, name, name_en, code, is_system, is_active, sort) '
                            f"VALUES (%s, %s, %s, '', false, true, 1000) RETURNING {CATEGORY_COLUMNS}",
                       [ctx.clinic_id, name, name_en], {"category_active_name_uniq": _duplicate_category()})
    return category_row(found)


def update_category(ctx, category_id, values):
    if not values:
        raise ApiError("invalid", _("Send the changes."), fields={"changes": "required"})
    assignments = ", ".join(f"{name} = %s" for name in values)
    found = _savepoint(ctx, f'UPDATE "finance_category" SET {assignments} WHERE clinic_id = %s AND id = %s '
                            f"RETURNING {CATEGORY_COLUMNS}", [*values.values(), ctx.clinic_id, category_id],
                       {"category_active_name_uniq": _duplicate_category()})
    if found is None:
        raise not_found("category")
    return category_row(found)


def _active_category(ctx, category_id):
    """The active category's default code ('' for one the place made)."""
    found = sql.row(ctx, 'SELECT is_active, code FROM "finance_category" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, category_id])
    if found is None:
        raise not_found("category")
    if not found[0]:
        raise ApiError("invalid", _("This category isn't used any more."), fields={"category_id": "inactive"})
    return found[1]


def category_by_code(ctx, code):
    """The active category with this default code, made again if the place removed it (stock purchases need one)."""
    found = sql.row(ctx, 'SELECT id FROM "finance_category" WHERE clinic_id = %s AND code = %s AND is_active '
                         "ORDER BY id LIMIT 1", [ctx.clinic_id, code])
    if found:
        return found[0]
    names = {c: (ar, en) for c, ar, en in DEFAULT_CATEGORIES}[code]
    name = names[0] if ctx.clinic.settings.get("print_language", "ar") == "ar" else names[1]
    return sql.row(ctx, """
        INSERT INTO "finance_category" (clinic_id, name, code, is_system, is_active, sort) VALUES (%s, %s, %s, true, true, 0)
        ON CONFLICT (clinic_id, name) WHERE is_active DO UPDATE SET code = EXCLUDED.code RETURNING id""",
                   [ctx.clinic_id, name, code])[0]


def add_expense(ctx, category_id, amount, day, note, from_shift, purchase=False, deltas=None, by_id=None):
    """An expense on a day (not after today), optionally paid from the open shift's drawer (lock order 8a, 10).
    The "other" category is money that fits no category, so it needs a note saying what it was; the rest don't.

    With `deltas` the caller writes the clinic-day; otherwise this does. Returns the expense.
    """
    today = business_day(ctx.clinic)
    if day > today:
        raise ApiError("invalid", _("An expense can't be dated after today."), fields={"day": "future"})
    if day < today - dt.timedelta(days=366):  # 1990 is a typing slip (Saged, 2026-11-23)
        raise ApiError("invalid", _("An expense can't be dated more than a year back."), fields={"day": "past"})
    if not purchase and _active_category(ctx, category_id) == "other" and not note.strip():
        raise ApiError("invalid", _("Write what this money was for."), fields={"note": "required"})
    shift_id = shift_for(ctx, "cash") if from_shift else None
    if shift_id is not None:
        require_cash(ctx, shift_id, amount)
    found = sql.row(ctx, f"""
        INSERT INTO "finance_expense" (clinic_id, category_id, amount, day, note, shift_id, purchase, created_at,
                                       created_by_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {EXPENSE_COLUMNS}""", [
        ctx.clinic_id, category_id, amount, day, note, shift_id, purchase, timezone.now(), by_id or ctx.membership_id])
    own = deltas is None
    deltas = deltas or Deltas()
    deltas.clinic_day(day, expenses=amount)
    if own:
        deltas.write_clinics(ctx)
    expense = dict(zip(_cols(EXPENSE_COLUMNS), found))
    record_change(ctx, "expense.add", "expense", expense["id"],
                  after={"category_id": category_id, "amount": amount, "day": day.isoformat(), "shift_id": shift_id,
                         "purchase": purchase})
    return expense


def void_expense(ctx, expense_id):
    """One conditional update; a repeat is a harmless 200. A purchase's expense goes only with the purchase. Audited."""
    found = sql.row(ctx, 'SELECT purchase, voided_at FROM "finance_expense" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, expense_id])
    if found is None:
        raise not_found("expense")
    if found[0]:
        raise ApiError("purchase_expense", _("This expense came from a stock purchase. Adjust the stock instead."), 409)
    changed = sql.row(ctx, 'UPDATE "finance_expense" SET voided_at = %s, voided_by_id = %s WHERE clinic_id = %s '
                           "AND id = %s AND voided_at IS NULL AND NOT purchase RETURNING amount, day",
                      [timezone.now(), ctx.membership_id, ctx.clinic_id, expense_id])
    if changed is None:
        return False
    amount, day = changed
    record_change(ctx, "expense.void", "expense", expense_id, before={"amount": amount, "day": day.isoformat()})
    Deltas().clinic_day(day, expenses=-amount).write_clinics(ctx)
    return True


def get_expense(ctx, expense_id):
    found = sql.row(ctx, f'SELECT {EXPENSE_COLUMNS} FROM "finance_expense" WHERE clinic_id = %s AND id = %s',
                    [ctx.clinic_id, expense_id])
    if found is None:
        raise not_found("expense")
    return dict(zip(_cols(EXPENSE_COLUMNS), found))


def expenses(ctx, first, last, category_id, size, after):
    """Expenses between two days, newest first, keyset on (day, id); with the period's total (not voided)."""
    where, params = "", []
    if category_id is not None:
        where, params = " AND category_id = %s", [category_id]
    page_where, page_params = "", []
    if after is not None:
        page_where, page_params = " AND (day, id) < (%s, %s)", list(after)
    items = sql.dicts(ctx, f'SELECT {EXPENSE_COLUMNS} FROM "finance_expense" WHERE clinic_id = %s AND day BETWEEN %s '
                           f"AND %s{where}{page_where} ORDER BY day DESC, id DESC LIMIT %s",
                      [ctx.clinic_id, first, last, *params, *page_params, size + 1])
    total = sql.row(ctx, f'SELECT coalesce(sum(amount), 0)::bigint FROM "finance_expense" WHERE clinic_id = %s '
                         f"AND day BETWEEN %s AND %s AND voided_at IS NULL{where}", [ctx.clinic_id, first, last, *params])[0]
    return items, total


# --- Staff pay (F4) --------------------------------------------------------------------------------------------


def _member(ctx, membership_id):
    found = sql.row(ctx, 'SELECT id, display_name, title, role, is_active FROM "clinics_membership" '
                         "WHERE clinic_id = %s AND id = %s", [ctx.clinic_id, membership_id])
    if found is None:
        raise not_found("member")
    return dict(zip(("id", "name", "title", "role", "is_active"), found))


def rules(ctx):
    """Every member with their pay rule (zeros when none is set). Two statements."""
    members = sql.dicts(ctx, 'SELECT id, display_name AS name, title, role, is_active FROM "clinics_membership" '
                             "WHERE clinic_id = %s ORDER BY is_active DESC, id", [ctx.clinic_id])
    found = {r["membership_id"]: r for r in sql.dicts(ctx, f'SELECT {RULE_COLUMNS} FROM "finance_pay_rule" '
                                                           "WHERE clinic_id = %s", [ctx.clinic_id])}
    return [{**m, "rule": rule_payload(found.get(m["id"]))} for m in members]


def rule_payload(rule):
    rule = rule or {"percent_bp": 0, "per_visit": 0, "per_procedure": 0, "monthly_salary": 0, "version": 0}
    return {"percent_bp": rule["percent_bp"], "per_visit": rule["per_visit"], "per_procedure": rule["per_procedure"],
            "monthly_salary": rule["monthly_salary"], "version": rule["version"]}


def set_rule(ctx, membership_id, values, expected_version):
    """Absolute values with the version they replace (0: no rule yet). A stale version is 409 stale. Audited."""
    _member(ctx, membership_id)
    names = ("percent_bp", "per_visit", "per_procedure", "monthly_salary")
    now = timezone.now()
    current = sql.row(ctx, f'SELECT {RULE_COLUMNS} FROM "finance_pay_rule" WHERE clinic_id = %s AND membership_id = %s '
                           "FOR NO KEY UPDATE", [ctx.clinic_id, membership_id])
    before = dict(zip(_cols(RULE_COLUMNS), current)) if current else None
    have = before["version"] if before else 0
    if have != expected_version:
        raise ApiError("stale", _("The pay rule changed meanwhile. Reload and try again."), 409,
                       fields={"version": have})
    if before is None:
        found = sql.row(ctx, f"""
            INSERT INTO "finance_pay_rule" (clinic_id, membership_id, percent_bp, per_visit, per_procedure, monthly_salary,
                                            version, updated_at, updated_by_id)
            VALUES (%s, %s, %s, %s, %s, %s, 1, %s, %s) ON CONFLICT (clinic_id, membership_id) DO NOTHING
            RETURNING {RULE_COLUMNS}""", [ctx.clinic_id, membership_id, *(values[n] for n in names), now,
                                          ctx.membership_id])
        if found is None:  # someone else made it first
            raise ApiError("stale", _("The pay rule changed meanwhile. Reload and try again."), 409,
                           fields={"version": 1})
    else:
        found = sql.row(ctx, f"""
            UPDATE "finance_pay_rule" SET percent_bp = %s, per_visit = %s, per_procedure = %s, monthly_salary = %s,
                   version = version + 1, updated_at = %s, updated_by_id = %s
             WHERE clinic_id = %s AND membership_id = %s AND version = %s RETURNING {RULE_COLUMNS}""", [
            *(values[n] for n in names), now, ctx.membership_id, ctx.clinic_id, membership_id, expected_version])
    after = dict(zip(_cols(RULE_COLUMNS), found))
    record_change(ctx, "pay_rule.set", "membership", membership_id,
                  before={n: before[n] for n in names} if before else None, after={n: after[n] for n in names})
    return after


def month_bounds(month):
    last = (month.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return month, last


def earned(rule, done, procedures, net):
    """What a rule pays for a month: salary + share of net revenue (half up) + per visit + per procedure."""
    rule = rule or {"percent_bp": 0, "per_visit": 0, "per_procedure": 0, "monthly_salary": 0}
    share = (net * rule["percent_bp"] + 5000) // 10000
    parts = {"salary": rule["monthly_salary"], "share": share, "visits": done * rule["per_visit"],
             "procedures": procedures * rule["per_procedure"]}
    return sum(parts.values()), parts


def statement(ctx, membership_id, month):
    """The month's statement (F4), from the doctor-day summaries: never a scan of visits. Four statements."""
    member = _member(ctx, membership_id)
    first, last = month_bounds(month)
    days = sql.dicts(ctx, 'SELECT day, done, procedures, collected, refunded FROM "summaries_doctor_day" '
                          "WHERE clinic_id = %s AND doctor_id = %s AND day BETWEEN %s AND %s "
                          "AND (done > 0 OR procedures > 0 OR collected > 0 OR refunded > 0) ORDER BY day",
                     [ctx.clinic_id, membership_id, first, last])
    rule = sql.dicts(ctx, f'SELECT {RULE_COLUMNS} FROM "finance_pay_rule" WHERE clinic_id = %s AND membership_id = %s',
                     [ctx.clinic_id, membership_id])
    payouts = sql.dicts(ctx, 'SELECT id, amount, method, shift_id, day, note, created_at FROM "finance_payout" '
                             "WHERE clinic_id = %s AND membership_id = %s AND month = %s ORDER BY id",
                        [ctx.clinic_id, membership_id, first])
    # Shortages the owner took from this member's pay this month (Saged, 2026-11-25).
    deductions = sql.dicts(ctx, 'SELECT id, amount, reason, shift_id, created_at, seen_at FROM "finance_deduction" '
                                "WHERE clinic_id = %s AND membership_id = %s AND month = %s AND voided_at IS NULL "
                                "ORDER BY id", [ctx.clinic_id, membership_id, first])
    done = sum(d["done"] for d in days)
    procedures = sum(d["procedures"] for d in days)
    collected = sum(d["collected"] for d in days)
    refunded = sum(d["refunded"] for d in days)
    total, parts = earned(rule[0] if rule else None, done, procedures, collected - refunded)
    paid = sum(p["amount"] for p in payouts)
    deducted = sum(d["amount"] for d in deductions)
    return {"member": member, "month": first, "rule": rule_payload(rule[0] if rule else None), "days": days,
            "visits": done, "procedures": procedures, "collected": collected, "refunded": refunded,
            "revenue": collected - refunded, "earned": total, "parts": parts, "payouts": payouts, "paid": paid,
            "deductions": deductions, "deducted": deducted, "balance": total - deducted - paid}


def payout(ctx, membership_id, month, amount, method, note):
    """A payout against a month's statement. Cash comes out of the open shift (opened if none is). Audited.

    Capped at what the month's statement still owes (Saged, 2026-11-23), never for a month still to come, and cash
    never beyond what the drawer holds.
    """
    _member(ctx, membership_id)
    if month > business_day(ctx.clinic).replace(day=1):
        raise ApiError("invalid", _("A month that hasn't come yet can't be paid."), fields={"month": "future"})
    left = statement(ctx, membership_id, month)["balance"]
    if amount > left:
        from web.format import money_plain

        raise ApiError("over_balance", _("That is more than this month still owes: %(amount)s.")
                       % {"amount": money_plain(max(left, 0))}, 409, fields={"amount": "over_balance"})
    shift_id = shift_for(ctx, method) if method == "cash" else None
    if shift_id is not None:
        require_cash(ctx, shift_id, amount)
    payout_id = sql.row(ctx, """
        INSERT INTO "finance_payout" (clinic_id, membership_id, month, amount, method, shift_id, day, note, created_at,
                                      created_by_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, membership_id, month, amount, method, shift_id, business_day(ctx.clinic), note, timezone.now(),
        ctx.membership_id])[0]
    record_change(ctx, "payout.add", "membership", membership_id, amount=amount, method=method,
                  month=month.isoformat(), payout_id=payout_id)
    return payout_id


# --- Money out of the drawer that waits for the owner's OK (Saged, 2026-11-25) ----------------------------------

REQUEST_COLUMNS = ("id, kind, amount, category_id, note, status, requested_by_id, requested_at, decided_by_id, "
                   "decided_at, result_id, data")


def needs_approval(ctx, what):
    """`what` ("cash", "line", "price") waits for the owner's permission: the owner listed it in `approvals` and
    this isn't the owner (Saged, 2026-11-25)."""
    from clinics import settings as clinic_settings

    return what in clinic_settings.effective(ctx.clinic.settings)["approvals"] and not ctx.membership.is_owner


def _request_row(values):
    import json

    row = dict(zip(_cols(REQUEST_COLUMNS), values))
    if isinstance(row["data"], str):
        row["data"] = json.loads(row["data"])
    return row


def ask_cash(ctx, kind, amount, category_id=None, note="", data=None):
    """A request that waits for the owner: checked as the real thing would be where it can be (an expense's
    category and note), then kept until the owner decides. Audited as cash.request."""
    import json

    if kind == "expense" and _active_category(ctx, category_id) == "other" and not note.strip():
        raise ApiError("invalid", _("Write what this money was for."), fields={"note": "required"})
    found = sql.row(ctx, f"""
        INSERT INTO "finance_cash_request" (clinic_id, kind, amount, category_id, note, status, requested_by_id,
                                            requested_at, data)
        VALUES (%s, %s, %s, %s, %s, 'pending', %s, %s, %s::jsonb) RETURNING {REQUEST_COLUMNS}""", [
        ctx.clinic_id, kind, amount, category_id if kind == "expense" else None, note, ctx.membership_id,
        timezone.now(), json.dumps(data or {})])
    request = _request_row(found)
    record_change(ctx, "cash.request", "cash_request", request["id"], kind=kind, amount=amount, note=note,
                  category_id=request["category_id"])
    return request


def line_asked(ctx, line_id):
    """A removal of this bill line already waits for the owner (one request per line, Saged 2026-12-02)."""
    return sql.row(ctx, 'SELECT 1 FROM "finance_cash_request" WHERE clinic_id = %s '
                        "AND kind = 'line' AND status = 'pending' AND (data->>'line_id')::bigint = %s LIMIT 1",
                   [ctx.clinic_id, line_id]) is not None


def decide_cash(ctx, request_id, approve):
    """The owner approves (the expense or cash-out is made now, in the open shift, as the one who asked) or rejects.
    The row is locked first, so two taps decide once; a decided request is 409 decided. Audited."""
    found = sql.row(ctx, f'SELECT {REQUEST_COLUMNS} FROM "finance_cash_request" WHERE clinic_id = %s AND id = %s '
                         "FOR NO KEY UPDATE", [ctx.clinic_id, request_id])
    if found is None:
        raise not_found("request")
    request = _request_row(found)
    if request["status"] != "pending":
        raise ApiError("decided", _("This request was already decided."), 409, extra={"status": request["status"]})
    result_id = None
    if approve:
        if request["kind"] == "expense":
            result_id = add_expense(ctx, request["category_id"], request["amount"], business_day(ctx.clinic),
                                    request["note"], True, by_id=request["requested_by_id"])["id"]
        elif request["kind"] == "line":
            from billing import services as billing

            d = request["data"]
            # A line already off the bill (a copy of an approved request, or the doctor removed it): it is off, as
            # asked, so the request is approved with nothing to do (Saged, 2026-12-02).
            billing.remove_line(ctx, d["invoice_id"], d["line_id"], missing_ok=True)
        elif request["kind"] == "price":
            from clinical import services as clinical

            clinical.update_procedure(ctx, request["data"]["procedure_id"], request["data"]["changes"])
        elif request["kind"] in ("discount", "refund", "void"):
            from billing import services as billing

            d = request["data"]
            if request["kind"] == "discount":
                billing.set_discount(ctx, d["invoice_id"], d["discount"], d["expected"])
            elif request["kind"] == "refund":
                billing.refund(ctx, d["payment_id"], d["amount"], d.get("method"), d.get("note", ""))  # an old request's lower_bill is ignored
            else:
                billing.void(ctx, d["invoice_id"])
        elif request["kind"] == "exvoid":
            void_expense(ctx, request["data"]["expense_id"])
        elif request["kind"] == "patient":  # deleting a patient was taken out (Saged, 2026-11-26)
            raise ApiError("gone", _("Deleting a patient isn't possible any more. Refuse this request."), 409)
        elif request["kind"] == "stock":
            from inventory import services as inventory

            d = request["data"]
            inventory.adjust(ctx, d["item_id"], d["counted"], d["expected"], d.get("reason", ""))
        else:
            result_id = cash_movement(ctx, "out", request["amount"], request["note"],
                                      by_id=request["requested_by_id"])[1]
    status = "approved" if approve else "rejected"
    sql.run(ctx, 'UPDATE "finance_cash_request" SET status = %s, decided_by_id = %s, decided_at = %s, result_id = %s '
                 "WHERE clinic_id = %s AND id = %s", [status, ctx.membership_id, timezone.now(), result_id,
                                                      ctx.clinic_id, request_id])
    record_change(ctx, "cash.request_" + status, "cash_request", request_id, amount=request["amount"],
                  requested_by_id=request["requested_by_id"])
    return {**request, "status": status, "result_id": result_id}


def cash_requests(ctx, pending_only=False, mine=False, limit=30):
    """Requests, newest first: the owner's pending ones, or one member's own (pending and decided today)."""
    where, params = "clinic_id = %s", [ctx.clinic_id]
    if pending_only:
        where += " AND status = 'pending'"
    if mine:
        where += " AND requested_by_id = %s AND (status = 'pending' OR decided_at >= %s)"
        params += [ctx.membership_id, timezone.now() - dt.timedelta(hours=24)]
    rows = sql.rows(ctx, f'SELECT {REQUEST_COLUMNS} FROM "finance_cash_request" WHERE {where} '
                         "ORDER BY requested_at DESC, id DESC LIMIT %s", [*params, limit])
    return [_request_row(r) for r in rows]


# --- A shortage taken from pay (Saged, 2026-11-25) -----------------------------------------------------------------


def shift_deduction(ctx, shift_id):
    """The active deduction made from this shift, or None."""
    return (sql.dicts(ctx, 'SELECT id, membership_id, amount, month, seen_at FROM "finance_deduction" WHERE clinic_id = %s '
                           "AND shift_id = %s AND voided_at IS NULL", [ctx.clinic_id, shift_id]) or [None])[0]


def deduct_shortage(ctx, shift_id, amount):
    """The owner takes a closed shift's shortage (all or part) from the pay of who closed it, or who opened it when it
    closed by itself. One per shift; never more than the shortage. Audited."""
    found = sql.row(ctx, 'SELECT status, difference, opened_by_id, closed_by_id, closed_at FROM "finance_shift" '
                         "WHERE clinic_id = %s AND id = %s FOR NO KEY UPDATE", [ctx.clinic_id, shift_id])
    if found is None:
        raise not_found("shift")
    status, difference, opened_by, closed_by, closed_at = found
    if status != "closed" or not difference or difference >= 0:
        raise ApiError("not_short", _("Only a shift that closed short can be taken from pay."), 409)
    if amount > -difference:
        from web.format import money_plain

        raise ApiError("over_shortage", _("That is more than the shortage: %(amount)s.") % {"amount": money_plain(-difference)},
                       409, fields={"amount": "over_shortage"})
    if shift_deduction(ctx, shift_id) is not None:
        raise ApiError("deducted", _("This shortage was already taken from pay."), 409)
    who = closed_by or opened_by
    if who is None:
        raise ApiError("no_member", _("Nobody is on this shift to take it from."), 409)
    month = business_day(ctx.clinic, closed_at).replace(day=1)  # the clinic day the shift closed on
    deduction_id = sql.row(ctx, """
        INSERT INTO "finance_deduction" (clinic_id, membership_id, month, amount, reason, shift_id, created_at,
                                         created_by_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""", [
        ctx.clinic_id, who, month, amount, _("Register short"), shift_id, timezone.now(), ctx.membership_id])[0]
    record_change(ctx, "deduction.add", "membership", who, amount=amount, shift_id=shift_id, deduction_id=deduction_id)
    return {"id": deduction_id, "membership_id": who, "amount": amount, "month": month}


def void_deduction(ctx, deduction_id):
    changed = sql.row(ctx, 'UPDATE "finance_deduction" SET voided_at = %s, voided_by_id = %s WHERE clinic_id = %s '
                           "AND id = %s AND voided_at IS NULL RETURNING membership_id, amount",
                      [timezone.now(), ctx.membership_id, ctx.clinic_id, deduction_id])
    if changed is None:
        if sql.row(ctx, 'SELECT 1 FROM "finance_deduction" WHERE clinic_id = %s AND id = %s', [ctx.clinic_id, deduction_id]):
            return False  # a repeat
        raise not_found("deduction")
    record_change(ctx, "deduction.void", "membership", changed[0], amount=changed[1], deduction_id=deduction_id)
    return True


def my_deductions(ctx):
    """This member's deductions not yet seen, and this month's, newest first."""
    return sql.dicts(ctx, 'SELECT id, amount, reason, month, created_at, seen_at FROM "finance_deduction" '
                          "WHERE clinic_id = %s AND membership_id = %s AND voided_at IS NULL "
                          "AND (seen_at IS NULL OR month >= %s) ORDER BY id DESC LIMIT 20",
                     [ctx.clinic_id, ctx.membership_id, business_day(ctx.clinic).replace(day=1)])


def see_deduction(ctx, deduction_id):
    """The member marks their own deduction seen (instead of signing a paper). Another's is 404."""
    found = sql.row(ctx, 'UPDATE "finance_deduction" SET seen_at = coalesce(seen_at, %s) WHERE clinic_id = %s AND id = %s '
                         "AND membership_id = %s AND voided_at IS NULL RETURNING id",
                    [timezone.now(), ctx.clinic_id, deduction_id, ctx.membership_id])
    if found is None:
        raise not_found("deduction")
