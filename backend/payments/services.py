"""Payment rules: starting an STK Push and recording what Safaricom reports back (SR-F-PAY).

The browser never decides whether a payment succeeded. Only the callback handler does,
and it changes the payment, the booking and the ledger in one database transaction.
"""

import logging
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.phone import normalize_kenyan_mobile
from bookings import services as booking_services
from bookings.models import Booking
from core.exceptions import BusinessRuleError
from core.models import PlatformSettings

from . import daraja
from .models import LedgerEntry, Payment

logger = logging.getLogger(__name__)

# While a prompt this young is unanswered, a second one would just confuse the customer.
PROMPT_LIFETIME = timedelta(minutes=2)

# Daraja ResultCode -> our status. Anything else is a plain failure.
RESULT_CANCELLED = 1032  # the customer dismissed the prompt
RESULT_TIMED_OUT = 1037  # the prompt expired without an answer


def initiate_payment(booking, account, phone=None):
    """SR-F-PAY-01 to 03: send an STK Push prompt for an accepted booking the client owns."""
    number = normalize_kenyan_mobile(phone) if phone else account.phone
    if not number:
        raise BusinessRuleError("Enter a valid Safaricom number, like 0712 345 678.", "invalid_phone")

    # Settle an overdue payment window first, so a lapsed booking can't be paid.
    booking_services.apply_due_deadlines(Q(pk=booking.pk))

    # Reserve the attempt inside a short transaction. The Daraja call happens after it ends,
    # so no database lock is held while we wait on the network.
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=booking.pk, client=account)
        if booking.state != Booking.State.ACCEPTED:
            raise BusinessRuleError(
                f"This booking can't be paid: it's {booking.get_state_display().lower()}.", "invalid_state"
            )
        sent = booking.payments.filter(checkout_request_id__isnull=False)
        if sent.count() >= Payment.MAX_ATTEMPTS:
            raise BusinessRuleError("You've used all your payment attempts for this booking.", "attempts_exhausted")
        if booking.payments.filter(status=Payment.Status.INITIATED, created_at__gt=timezone.now() - PROMPT_LIFETIME).exists():
            raise BusinessRuleError("Check your phone: an M-Pesa prompt was just sent. Wait a moment before trying again.", "prompt_pending")
        payment = Payment.objects.create(
            booking=booking, phone=number, amount_kes=booking.price_kes, attempt_number=sent.count() + 1,
        )

    try:
        reply = daraja.stk_push(number, booking.price_kes, booking.reference)
    except daraja.DarajaError as exc:
        logger.error("STK Push failed for booking %s: %s", booking.reference, exc)
        payment.status = Payment.Status.FAILED
        payment.result_desc = "The M-Pesa request could not be sent."
        payment.save(update_fields=["status", "result_desc", "updated_at"])
        raise BusinessRuleError("We couldn't reach M-Pesa. Please try again in a moment.", "mpesa_unavailable")

    payment.checkout_request_id = reply["CheckoutRequestID"]
    payment.merchant_request_id = reply.get("MerchantRequestID", "")
    payment.save(update_fields=["checkout_request_id", "merchant_request_id", "updated_at"])
    return payment


def handle_stk_callback(payload):
    """SR-F-PAY-04, 05: record the result Safaricom posted for one STK Push attempt.

    Safe to call any number of times with the same payload: only the first one changes anything.
    """
    try:
        callback = payload["Body"]["stkCallback"]
        checkout_request_id = callback["CheckoutRequestID"]
        result_code = int(callback["ResultCode"])
    except (KeyError, TypeError, ValueError):
        logger.warning("Ignoring a malformed Daraja callback: %r", payload)
        return None

    with transaction.atomic():
        payment = Payment.objects.select_for_update().filter(checkout_request_id=checkout_request_id).first()
        if payment is None:
            logger.warning("Daraja callback for an unknown CheckoutRequestID %s", checkout_request_id)
            return None
        if payment.status != Payment.Status.INITIATED:
            return payment  # a repeat: already recorded

        payment.raw_callback = payload
        payment.result_code = result_code
        payment.result_desc = str(callback.get("ResultDesc", ""))[:500]

        if result_code != 0:
            payment.status = {
                RESULT_CANCELLED: Payment.Status.CANCELLED,
                RESULT_TIMED_OUT: Payment.Status.TIMED_OUT,
            }.get(result_code, Payment.Status.FAILED)
            payment.save()
            return payment

        _record_success(payment, callback)
        return payment


def _callback_items(callback):
    items = callback.get("CallbackMetadata", {}).get("Item", [])
    return {item.get("Name"): item.get("Value") for item in items if isinstance(item, dict)}


def _record_success(payment, callback):
    """Mark the payment paid, hold the money in the ledger and move the booking to Paid."""
    items = _callback_items(callback)
    try:
        amount = int(Decimal(str(items["Amount"])))
        receipt = str(items["MpesaReceiptNumber"])
        paid_at = datetime.strptime(str(items["TransactionDate"]), "%Y%m%d%H%M%S").replace(tzinfo=daraja.NAIROBI)
    except (KeyError, ValueError, ArithmeticError):
        logger.error("Payment %s: success callback is missing or has bad details; needs manual review.", payment.pk)
        payment.save()  # keep the raw callback; status stays "initiated" for reconciliation
        return

    booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
    already_paid = booking.payments.filter(status=Payment.Status.SUCCEEDED).exists()
    if amount != payment.amount_kes or already_paid:
        # Real money arrived but doesn't fit the booking. Don't guess: leave it visible for a person.
        logger.error(
            "Payment %s (%s): received KES %s, expected %s, already paid=%s. Needs manual reconciliation or a refund.",
            payment.pk, receipt, amount, payment.amount_kes, already_paid,
        )
        payment.save()
        return

    payment.status = Payment.Status.SUCCEEDED
    payment.mpesa_receipt = receipt
    payment.paid_at = paid_at
    payment.save()

    transaction_id = uuid.uuid4()
    LedgerEntry.objects.bulk_create([
        LedgerEntry(transaction_id=transaction_id, entry_type=LedgerEntry.EntryType.HOLD, booking=booking, payment=payment,
                    ledger_account=LedgerEntry.Account.MPESA_CLEARING, debit_kes=amount),
        LedgerEntry(transaction_id=transaction_id, entry_type=LedgerEntry.EntryType.HOLD, booking=booking, payment=payment,
                    ledger_account=LedgerEntry.Account.HELD_FUNDS, credit_kes=amount),
    ])

    if booking.state == Booking.State.ACCEPTED:
        category = booking.provider.account.category
        booking_services.transition(
            booking, Booking.State.PAID, Booking.Actor.SYSTEM, note=f"M-Pesa receipt {receipt}",
            paid_at=paid_at,
            provider_category=category,
            commission_percent=PlatformSettings.load().commission_percent_for(category),
        )
    else:
        # e.g. the payment window closed while the customer was entering their PIN.
        logger.error(
            "Payment %s (%s) succeeded but booking %s is %s. The money is held; refund the client.",
            payment.pk, receipt, booking.reference, booking.state,
        )
