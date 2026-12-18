from django.urls import path

from . import views

urlpatterns = [
    path("bookings/<int:pk>/pay/", views.PayBookingView.as_view(), name="booking-pay"),
    path("payments/<int:pk>/", views.PaymentDetailView.as_view(), name="payment-detail"),
    path("payments/daraja/callback/", views.DarajaCallbackView.as_view(), name="daraja-callback"),
]
