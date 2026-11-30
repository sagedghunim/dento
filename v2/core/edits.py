"""The patient file's «تعديل» button (Saged, 2026-11-30): who may change what was recorded, how long after, and the
reason every change needs.

A finished visit is changed from its own screen in edit mode: each of that screen's requests carries the reason in
the X-Edit-Reason header (percent-encoded UTF-8), read into ctx.edit_reason. A money change sends it in its body.
"""

from datetime import timedelta
from urllib.parse import unquote

from django.utils.translation import gettext as _

from core.errors import ApiError

REASON_MAX = 200
HEADER = "HTTP_X_EDIT_REASON"


def header_reason(request):
    raw = request.META.get(HEADER, "")
    try:
        return unquote(raw, errors="strict").strip()[:REASON_MAX] if raw else ""
    except (UnicodeDecodeError, ValueError):
        return ""


def clean_reason(value):
    reason = value.strip() if isinstance(value, str) else ""
    if not reason:
        raise ApiError("reason_needed", _("Write the reason for the change."), 400, fields={"reason": "required"})
    return reason[:REASON_MAX]


def days_allowed(clinic):
    from clinics.settings import effective

    return effective(clinic.settings)["edit_days"]


def window_open(ctx, day):
    """Whether something of business day `day` may still be changed: the owner always; anyone else within the
    clinic's edit_days, the day itself counting as the first (1 = the same day only; 0 = no limit)."""
    if ctx.membership is not None and ctx.membership.role == "owner":
        return True
    days = days_allowed(ctx.clinic)
    if days == 0:
        return True
    from core.days import business_day

    return day > business_day(ctx.clinic) - timedelta(days=days)


def check(ctx, code, day, reason):
    """Raise unless this person may change something of `day` under `code`; returns the cleaned reason."""
    ctx.require(code)
    if not window_open(ctx, day):
        raise ApiError("edit_closed", _("This is too old to change. Ask the account's owner."), 409,
                       fields={"day": "too_old"})
    return clean_reason(reason)
