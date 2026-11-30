"""«تعديل الحسابات» routes (Saged, 2026-11-30), apart from M1's billing routes and their endpoint matrix."""

from django.urls import path

from . import edit_views

urlpatterns = [
    path("api/v1/payments/<int:payment_id>/amount", edit_views.payment_amount_view),
    path("api/v1/invoices/<int:invoice_id>/edit-discount", edit_views.edit_discount_view),
]
