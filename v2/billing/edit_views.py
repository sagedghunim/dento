"""«تعديل الحسابات» (Saged, 2026-11-30): a payment's amount and a bill's discount, each with its reason."""

from core import validate
from core.api import Result, api
from core.numbers import parse_money

from . import edits, selectors, services
from .views import _invoice_answer, _payment_answer, _version_of_invoice


def _replay_amount(ctx, stored):
    payment = selectors.payment(ctx, stored["target_id"])
    return _payment_answer(ctx, payment, selectors.invoice_row(ctx, payment["invoice_id"]),
                           _version_of_invoice(ctx, payment["invoice_id"]))


@api("PUT", perm="billing.edit", replay=_replay_amount)
def payment_amount_view(request, ctx, data, payment_id):
    """PUT {amount, expected, reason}: the amount the patient really paid (piastres in, as every amount)."""
    payment_id = validate.path_id(payment_id, services.not_found("payment"))
    amount = parse_money(data.get("amount"), "amount", low=0)  # 0: «ما اتدفعتش» (Saged, 2026-11-30)
    expected = parse_money(data.get("expected"), "expected")
    edits.edit_payment(ctx, payment_id, amount, expected, data.get("reason"))
    return Result(_replay_amount(ctx, {"target_id": payment_id}), target_type="payment", target_id=payment_id)


@api("PUT", perm="billing.edit")
def edit_discount_view(request, ctx, data, invoice_id):
    """PUT {type_id | null, expected_discount, reason}: one of the clinic's discounts on the bill, or none."""
    invoice_id = validate.path_id(invoice_id, services.not_found("invoice"))
    type_id = validate.ident(data["type_id"], "type_id") if data.get("type_id") is not None else None
    _, version = edits.edit_discount(ctx, invoice_id, type_id, parse_money(data.get("expected_discount"),
                                                                           "expected_discount"), data.get("reason"))
    return Result(_invoice_answer(ctx, invoice_id, next(iter(version.values())) if version else None),
                  target_type="invoice", target_id=invoice_id)
