from django.db import models
from django.db.models import Q

from bookings.models import Booking


class PaymentStatus(models.TextChoices):
    INITIATED = "initiated", "Initiated"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    TIMED_OUT = "timed_out", "Timed out"


class Payment(models.Model):
    """One M-Pesa STK Push attempt for a booking (SR-F-PAY-01 to 05).

    Verified badge fees will add a second owner (`badge_application`) with the badge module.
    """

    Status = PaymentStatus
    MAX_ATTEMPTS = 4  # the first try plus 3 retries (SR-F-PAY-03)

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    phone = models.CharField(max_length=13, help_text="The number that was prompted, e.g. +254712345678")
    amount_kes = models.PositiveIntegerField()
    merchant_request_id = models.CharField(max_length=64, blank=True)
    # Empty until Daraja accepts the request. Unique, so a repeated callback is recognised (SR-F-PAY-05).
    checkout_request_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.INITIATED)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.TextField(blank=True)
    mpesa_receipt = models.CharField(max_length=20, unique=True, null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True, help_text="Time reported by M-Pesa")
    attempt_number = models.PositiveSmallIntegerField()
    raw_callback = models.JSONField(null=True, blank=True, help_text="Kept for reconciliation (SR-F-PAY-12)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount_kes__gte=1), name="payment_amount_positive"),
            models.CheckConstraint(condition=Q(attempt_number__gte=1, attempt_number__lte=4), name="payment_attempt_1_to_4"),
            models.CheckConstraint(condition=Q(status__in=PaymentStatus.values), name="payment_status_valid"),
            # A booking is paid once.
            models.UniqueConstraint(fields=["booking"], condition=Q(status="succeeded"), name="payment_one_success_per_booking"),
        ]

    def __str__(self):
        return f"{self.booking} attempt {self.attempt_number} ({self.status})"


class LedgerEntryType(models.TextChoices):
    HOLD = "hold", "Hold"
    RELEASE = "release", "Release"
    COMMISSION = "commission", "Commission"
    REFUND = "refund", "Refund"
    PAYOUT = "payout", "Payout"
    BADGE_FEE = "badge_fee", "Badge fee"
    LATE_CANCELLATION_FEE = "late_cancellation_fee", "Late cancellation fee"


class LedgerAccount(models.TextChoices):
    MPESA_CLEARING = "mpesa_clearing", "M-Pesa clearing"
    HELD_FUNDS = "held_funds", "Held funds"
    PROVIDER_PAYABLE = "provider_payable", "Provider payable"
    CLIENT_REFUNDABLE = "client_refundable", "Client refundable"
    PLATFORM_REVENUE = "platform_revenue", "Platform revenue"


class LedgerEntry(models.Model):
    """One side of a money movement (SR-F-PAY-06). Rows are only ever added.

    Double entry: the rows sharing a `transaction_id` have debits equal to credits.
    On PostgreSQL a trigger (migration 0002) refuses any UPDATE or DELETE.
    """

    EntryType = LedgerEntryType
    Account = LedgerAccount

    transaction_id = models.UUIDField(db_index=True, help_text="Groups the rows of one movement")
    entry_type = models.CharField(max_length=24, choices=LedgerEntryType.choices)
    ledger_account = models.CharField(max_length=24, choices=LedgerAccount.choices)
    debit_kes = models.PositiveIntegerField(default=0)
    credit_kes = models.PositiveIntegerField(default=0)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="ledger_entries")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="ledger_entries")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name_plural = "ledger entries"
        constraints = [
            models.CheckConstraint(
                condition=(Q(debit_kes__gt=0, credit_kes=0) | Q(credit_kes__gt=0, debit_kes=0)),
                name="ledger_one_side_only",
            ),
            models.CheckConstraint(condition=Q(entry_type__in=LedgerEntryType.values), name="ledger_entry_type_valid"),
            models.CheckConstraint(condition=Q(ledger_account__in=LedgerAccount.values), name="ledger_account_valid"),
        ]

    def __str__(self):
        side = f"Dr {self.debit_kes}" if self.debit_kes else f"Cr {self.credit_kes}"
        return f"{self.entry_type} {self.ledger_account} {side}"
