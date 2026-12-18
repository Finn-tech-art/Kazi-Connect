from rest_framework import serializers

from .models import Payment


class PayRequestSerializer(serializers.Serializer):
    """Optional: pay from a different number than the one on the account."""

    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)


class PaymentSerializer(serializers.ModelSerializer):
    """What the app shows while waiting for the PIN prompt to be answered. Never includes the raw callback."""

    booking = serializers.CharField(source="booking.reference")

    class Meta:
        model = Payment
        fields = ["id", "booking", "status", "amount_kes", "phone", "attempt_number", "result_desc", "mpesa_receipt", "paid_at"]
        read_only_fields = fields
