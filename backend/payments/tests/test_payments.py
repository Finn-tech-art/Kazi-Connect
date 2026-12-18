from datetime import datetime, timedelta
from unittest import mock

from django.db import connection
from django.utils import timezone

from accounts.models import ProviderProfile
from bookings.models import Booking
from core.models import PlatformSettings
from core.testing import KaziAPITestCase
from listings.models import Listing, ServiceCategory
from payments import daraja
from payments.models import LedgerEntry, Payment


def stk_reply(checkout="ws_CO_1"):
    return {"ResponseCode": "0", "CheckoutRequestID": checkout, "MerchantRequestID": "m1"}


def success_callback(checkout="ws_CO_1", amount=1600, receipt="TKT1234567"):
    return {"Body": {"stkCallback": {
        "MerchantRequestID": "m1", "CheckoutRequestID": checkout, "ResultCode": 0, "ResultDesc": "The service request is processed successfully.",
        "CallbackMetadata": {"Item": [
            {"Name": "Amount", "Value": amount},
            {"Name": "MpesaReceiptNumber", "Value": receipt},
            {"Name": "TransactionDate", "Value": 20261108143015},
            {"Name": "PhoneNumber", "Value": 254722222222},
        ]},
    }}}


def failure_callback(checkout="ws_CO_1", code=1032, desc="Request cancelled by user"):
    return {"Body": {"stkCallback": {"MerchantRequestID": "m1", "CheckoutRequestID": checkout, "ResultCode": code, "ResultDesc": desc}}}


class PaymentTestCase(KaziAPITestCase):
    def setUp(self):
        super().setUp()
        self.provider_account = self.create_account(email="baraka@example.com", phone="+254711111111", full_name="Baraka Mwangi")
        provider = ProviderProfile.objects.create(account=self.provider_account, status=ProviderProfile.Status.ACTIVE)
        listing = Listing.objects.create(
            provider=provider, category=ServiceCategory.objects.get(slug="tutoring"), title="KCSE Maths revision",
            price=800, pricing_unit="per_session", area_name="Rongai", status=Listing.Status.PUBLISHED,
        )
        self.client_account = self.create_account(email="amina@example.com", phone="+254722222222")
        now = timezone.now()
        self.booking = Booking.objects.create(
            reference="KZ-204317", client=self.client_account, provider=provider, listing=listing, category=listing.category,
            scheduled_start=now + timedelta(days=2), quantity=2, location_text="Hostel B", unit_price_kes=800,
            pricing_unit="per_session", price_kes=1600, job_rules_snapshot="rules", client_accepted_rules_at=now,
            provider_accepted_rules_at=now, state=Booking.State.ACCEPTED, response_due_at=now + timedelta(hours=24),
            accepted_at=now, payment_due_at=now + timedelta(hours=2),
        )

    def act_as(self, account):
        self.sign_in(sub=account.supabase_user_id, email=account.email)

    def pay(self, **data):
        self.act_as(self.client_account)
        return self.client.post(f"/api/bookings/{self.booking.id}/pay/", data, format="json")

    def callback(self, payload):
        self.client.credentials()  # Safaricom sends no login
        return self.client.post("/api/payments/daraja/callback/", payload, format="json")


@mock.patch("payments.services.daraja.stk_push", return_value=stk_reply())
class PayBookingTests(PaymentTestCase):
    def test_pay_sends_a_prompt_for_the_booking_price(self, stk_push):
        response = self.pay()
        self.assertEqual(response.status_code, 201, response.data)
        stk_push.assert_called_once_with("+254722222222", 1600, "KZ-204317")
        payment = Payment.objects.get()
        self.assertEqual((payment.status, payment.amount_kes, payment.attempt_number), ("initiated", 1600, 1))
        self.assertEqual(payment.checkout_request_id, "ws_CO_1")
        self.assertNotIn("raw_callback", response.data)

    def test_pay_from_another_number(self, stk_push):
        self.pay(phone="0733 333 333")
        stk_push.assert_called_once_with("+254733333333", 1600, "KZ-204317")

    def test_a_bad_number_is_refused(self, stk_push):
        response = self.pay(phone="12345")
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_phone"))
        stk_push.assert_not_called()

    def test_only_an_accepted_booking_can_be_paid(self, stk_push):
        Booking.objects.filter(pk=self.booking.pk).update(state=Booking.State.REQUESTED)
        response = self.pay()
        self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_state"))
        stk_push.assert_not_called()

    def test_a_lapsed_payment_window_cancels_instead_of_charging(self, stk_push):
        Booking.objects.filter(pk=self.booking.pk).update(payment_due_at=timezone.now() - timedelta(minutes=1))
        response = self.pay()
        self.assertEqual(response.status_code, 400)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.state, Booking.State.CANCELLED)
        stk_push.assert_not_called()

    def test_someone_elses_booking_is_not_found(self, stk_push):
        self.act_as(self.provider_account)
        response = self.client.post(f"/api/bookings/{self.booking.id}/pay/", {}, format="json")
        self.assertEqual(response.status_code, 404)
        stk_push.assert_not_called()

    def test_a_second_prompt_is_refused_while_one_is_fresh(self, stk_push):
        self.pay()
        response = self.pay()
        self.assertEqual((response.status_code, response.data["code"]), (400, "prompt_pending"))
        self.assertEqual(stk_push.call_count, 1)

    def test_retry_allowed_after_a_failed_attempt_up_to_four_in_all(self, stk_push):
        for attempt in range(1, 5):
            stk_push.return_value = stk_reply(f"ws_CO_{attempt}")
            response = self.pay()
            self.assertEqual(response.status_code, 201, (attempt, response.data))
            self.callback(failure_callback(f"ws_CO_{attempt}"))
        response = self.pay()
        self.assertEqual((response.status_code, response.data["code"]), (400, "attempts_exhausted"))

    def test_daraja_outage_is_reported_and_does_not_use_up_an_attempt(self, stk_push):
        stk_push.side_effect = daraja.DarajaError("down")
        response = self.pay()
        self.assertEqual((response.status_code, response.data["code"]), (400, "mpesa_unavailable"))
        payment = Payment.objects.get()
        self.assertEqual((payment.status, payment.checkout_request_id), ("failed", None))
        stk_push.side_effect = None
        stk_push.return_value = stk_reply()
        retry = self.pay()
        self.assertEqual((retry.status_code, retry.data["attempt_number"]), (201, 1))

    def test_payment_status_is_visible_to_its_owner_only(self, stk_push):
        payment_id = self.pay().data["id"]
        self.assertEqual(self.client.get(f"/api/payments/{payment_id}/").data["status"], "initiated")
        self.act_as(self.provider_account)
        self.assertEqual(self.client.get(f"/api/payments/{payment_id}/").status_code, 404)


@mock.patch("payments.services.daraja.stk_push", return_value=stk_reply())
class CallbackTests(PaymentTestCase):
    def setUp(self):
        super().setUp()
        settings = PlatformSettings.load()
        settings.student_commission_percent, settings.general_commission_percent = 5, 10
        settings.save()

    def start_payment(self):
        self.assertEqual(self.pay().status_code, 201)

    def test_success_marks_paid_holds_the_money_and_moves_the_booking(self, stk_push):
        self.start_payment()
        response = self.callback(success_callback())
        self.assertEqual((response.status_code, response.data["ResultCode"]), (200, 0))

        payment = Payment.objects.get()
        self.assertEqual((payment.status, payment.mpesa_receipt, payment.result_code), ("succeeded", "TKT1234567", 0))
        # M-Pesa reports Nairobi time (UTC+3); Django stores and returns UTC. Same instant.
        self.assertEqual(payment.paid_at, datetime(2026, 11, 8, 14, 30, 15, tzinfo=daraja.NAIROBI))
        self.assertIsNotNone(payment.raw_callback)

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.state, Booking.State.PAID)
        self.assertEqual(self.booking.paid_at, payment.paid_at)
        self.assertEqual(self.booking.commission_percent, 10)  # the provider's account is General
        self.assertEqual(self.booking.provider_category, "general")
        self.assertTrue(self.booking.events.filter(to_state="paid", actor_type="system").exists())

    def test_ledger_hold_is_balanced(self, stk_push):
        self.start_payment()
        self.callback(success_callback())
        entries = list(LedgerEntry.objects.all())
        self.assertEqual(len(entries), 2)
        self.assertEqual(len({e.transaction_id for e in entries}), 1)
        self.assertEqual(sum(e.debit_kes for e in entries), sum(e.credit_kes for e in entries))
        debit = next(e for e in entries if e.debit_kes)
        credit = next(e for e in entries if e.credit_kes)
        self.assertEqual((debit.ledger_account, debit.debit_kes), ("mpesa_clearing", 1600))
        self.assertEqual((credit.ledger_account, credit.credit_kes), ("held_funds", 1600))

    def test_a_repeated_callback_changes_nothing(self, stk_push):
        self.start_payment()
        self.callback(success_callback())
        self.callback(success_callback())
        self.assertEqual(LedgerEntry.objects.count(), 2)
        self.assertEqual(self.booking.events.filter(to_state="paid").count(), 1)

    def test_a_late_failure_cannot_undo_a_success(self, stk_push):
        self.start_payment()
        self.callback(success_callback())
        self.callback(failure_callback())
        self.assertEqual(Payment.objects.get().status, "succeeded")

    def test_cancelled_prompt_leaves_the_booking_open_for_a_retry(self, stk_push):
        self.start_payment()
        self.callback(failure_callback(code=1032))
        payment = Payment.objects.get()
        self.assertEqual((payment.status, payment.result_code), ("cancelled", 1032))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.state, Booking.State.ACCEPTED)
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_failure_codes_map_to_statuses(self, stk_push):
        for code, expected in [(1037, "timed_out"), (1, "failed"), (2001, "failed")]:
            Payment.objects.all().delete()
            stk_push.return_value = stk_reply(f"ws_{code}")
            Booking.objects.filter(pk=self.booking.pk).update(state=Booking.State.ACCEPTED)
            self.start_payment()
            self.callback(failure_callback(f"ws_{code}", code=code))
            self.assertEqual(Payment.objects.get().status, expected, code)

    def test_wrong_amount_is_not_accepted_as_payment(self, stk_push):
        self.start_payment()
        self.callback(success_callback(amount=1))
        self.assertEqual(Payment.objects.get().status, "initiated")
        self.assertIsNotNone(Payment.objects.get().raw_callback)  # kept for the reconciliation team
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.state, Booking.State.ACCEPTED)
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_unknown_checkout_id_and_junk_are_ignored(self, stk_push):
        for payload in [success_callback("ws_unknown"), {"hello": "world"}, {"Body": {}}, {}]:
            self.assertEqual(self.callback(payload).status_code, 200)
        self.assertEqual(Payment.objects.count(), 0)

    def test_success_after_the_booking_was_cancelled_holds_money_but_keeps_state(self, stk_push):
        self.start_payment()
        Booking.objects.filter(pk=self.booking.pk).update(state=Booking.State.CANCELLED)
        with self.assertLogs("payments.services", level="ERROR"):
            self.callback(success_callback())
        self.assertEqual(Payment.objects.get().status, "succeeded")
        self.assertEqual(LedgerEntry.objects.count(), 2)  # the money is real, so it is recorded
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.state, Booking.State.CANCELLED)


class LedgerAppendOnlyTests(PaymentTestCase):
    def test_ledger_rows_cannot_be_changed_or_deleted(self):
        if connection.vendor != "postgresql":
            self.skipTest("The append-only trigger is PostgreSQL-only.")
        entry = LedgerEntry.objects.create(
            transaction_id="00000000-0000-0000-0000-000000000001", entry_type="hold", booking=self.booking,
            ledger_account="held_funds", credit_kes=100,
        )
        from django.db import DatabaseError, transaction
        with self.assertRaises(DatabaseError), transaction.atomic():
            LedgerEntry.objects.filter(pk=entry.pk).update(credit_kes=1)
        with self.assertRaises(DatabaseError), transaction.atomic():
            entry.delete()
