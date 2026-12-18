import logging

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsActiveAccount
from bookings.models import Booking

from . import services
from .models import Payment
from .serializers import PayRequestSerializer, PaymentSerializer

logger = logging.getLogger(__name__)


class PayBookingView(APIView):
    """POST /api/bookings/<id>/pay/: send the M-Pesa prompt for an accepted booking."""

    permission_classes = [IsActiveAccount]

    def post(self, request, pk):
        serializer = PayRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(Booking, pk=pk, client=request.user.account)
        payment = services.initiate_payment(booking, request.user.account, serializer.validated_data.get("phone"))
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class PaymentDetailView(APIView):
    """GET /api/payments/<id>/: the app polls this until the status leaves "initiated"."""

    permission_classes = [IsActiveAccount]

    def get(self, request, pk):
        payment = get_object_or_404(Payment.objects.select_related("booking"), pk=pk, booking__client=request.user.account)
        return Response(PaymentSerializer(payment).data)


class DarajaCallbackView(APIView):
    """POST /api/payments/daraja/callback/: where Safaricom reports each payment's result.

    Safaricom sends no login, so authentication is off. The payload is only believed if its
    CheckoutRequestID matches an attempt we started, and the service checks the amount.
    It always answers 200: a non-200 reply would not make Safaricom resend usefully.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        try:
            services.handle_stk_callback(request.data)
        except Exception:
            logger.exception("Error while recording a Daraja callback: %r", request.data)
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})
