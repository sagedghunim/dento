"""Installment routes (Saged, 2026-11-19); billing.test_installments checks them."""

from django.urls import path

from core.api import by_method

from . import views

urlpatterns = [
    path("api/v1/patients/<int:patient_id>/installments",
         by_method(GET=views.installments_view, POST=views.installments_make_view, PUT=views.installments_reschedule_view, DELETE=views.installments_cancel_view)),
    path("api/v1/patients/<int:patient_id>/installments/payments", views.installments_pay_view),
    # The just-out card's "collect" (Saged, 2026-11-28).
    path("api/v1/patients/<int:patient_id>/balance/payments", views.balance_pay_view),
]
