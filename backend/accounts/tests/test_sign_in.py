import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone

from accounts import services
from accounts.models import EmailCode
from core.testing import KaziAPITestCase

User = get_user_model()
PASSWORD = "kazi-pass-2026"


class AuthFlowTestCase(KaziAPITestCase):
    def post(self, path, data):
        return self.client.post(f"/api/auth/{path}", data, format="json")

    def sign_up(self, email="amina@example.com", password=PASSWORD):
        return self.post("sign-up/", {"email": email, "password": password})

    def last_code(self):
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)

    def wrong(self, code):
        return "000000" if code != "000000" else "111111"

    def allow_resend(self):
        """Pretend the last code was sent over a minute ago, past the resend wait."""
        EmailCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))

    def confirm(self, code, email="amina@example.com"):
        return self.post("confirm-email/", {"email": email, "code": code})

    def signed_up_user(self, email="amina@example.com"):
        self.sign_up(email=email)
        self.confirm(self.last_code(), email=email)
        mail.outbox.clear()
        return User.objects.get(username=email)


class SignUpTests(AuthFlowTestCase):
    def test_sign_up_creates_an_inactive_user_and_emails_a_code(self):
        response = self.sign_up(email="Amina@Example.com")
        self.assertEqual(response.status_code, 201)
        user = User.objects.get()
        self.assertEqual(user.email, "amina@example.com")
        self.assertFalse(user.is_active)
        self.assertTrue(user.password.startswith("argon2"))
        self.assertEqual(mail.outbox[0].to, ["amina@example.com"])
        self.assertNotEqual(EmailCode.objects.get().code_hash, self.last_code())  # only the hash is stored

    def test_the_code_email_is_branded_html_with_a_plain_text_version(self):
        self.sign_up()
        message = mail.outbox[0]
        html, mime = message.alternatives[0]
        self.assertEqual(mime, "text/html")
        self.assertIn(self.last_code(), html)
        self.assertIn("/email/kazi-mark.png", html)
        self.assertNotIn("<", message.body)  # the text version has no HTML in it

    def test_weak_passwords_are_refused(self):
        for password in ["short1", "lettersonly", "12345678901", "amina@example.com1"]:
            response = self.sign_up(password=password)
            self.assertEqual(response.status_code, 400, password)
            self.assertIn("password", response.data)
        self.assertFalse(User.objects.exists())

    def test_the_right_code_activates_the_user_and_signs_them_in(self):
        self.sign_up()
        response = self.confirm(self.last_code())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.get().is_active)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me = self.client.get("/api/me/")
        self.assertEqual(me.data["code"], "no_account")  # signed in; the welcome page creates the account next

    def test_wrong_codes_are_counted_and_lock_after_five(self):
        self.sign_up()
        right = self.last_code()
        for _ in range(services.EMAIL_CODE_MAX_ATTEMPTS):
            self.assertEqual(self.confirm(self.wrong(right)).data["code"], "code_wrong")
        self.assertEqual(self.confirm(right).data["code"], "code_locked")
        self.assertFalse(User.objects.get().is_active)

    def test_expired_codes_are_refused(self):
        self.sign_up()
        EmailCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(self.last_code()).data["code"], "code_expired")

    def test_a_new_code_replaces_the_old_one(self):
        self.sign_up()
        old = self.last_code()
        self.assertEqual(self.post("sign-up/resend-code/", {"email": "amina@example.com"}).data["code"], "code_too_soon")
        self.allow_resend()
        self.assertEqual(self.post("sign-up/resend-code/", {"email": "amina@example.com"}).status_code, 200)
        new = self.last_code()
        if new != old:
            self.assertEqual(self.confirm(old).status_code, 400)
        self.assertEqual(self.confirm(new).status_code, 200)

    def test_at_most_five_codes_an_hour(self):
        self.sign_up()
        for _ in range(services.EMAIL_CODE_MAX_PER_HOUR - 1):
            self.allow_resend()
            self.post("sign-up/resend-code/", {"email": "amina@example.com"})
        self.allow_resend()
        EmailCode.objects.update(created_at=timezone.now() - timedelta(minutes=30))
        response = self.post("sign-up/resend-code/", {"email": "amina@example.com"})
        self.assertEqual(response.data["code"], "code_rate_limited")

    def test_resend_for_an_unknown_email_says_nothing(self):
        response = self.post("sign-up/resend-code/", {"email": "nobody@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_signing_up_twice_before_confirming_replaces_the_password(self):
        self.sign_up(password="first-pass-1")
        self.allow_resend()
        self.assertEqual(self.sign_up(password="second-pass-2").status_code, 201)
        self.assertTrue(User.objects.get().check_password("second-pass-2"))

    def test_a_confirmed_email_cannot_sign_up_again(self):
        self.signed_up_user()
        response = self.sign_up(password="takeover-pass-9")
        self.assertEqual(response.data["code"], "email_taken")
        self.assertTrue(User.objects.get().check_password(PASSWORD))


class SignInTests(AuthFlowTestCase):
    def sign_in_with(self, email="amina@example.com", password=PASSWORD):
        return self.post("sign-in/", {"email": email, "password": password})

    def test_right_password_returns_working_tokens(self):
        self.signed_up_user()
        response = self.sign_in_with(email="AMINA@example.com")
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(self.client.get("/api/me/").status_code, 404)  # authenticated, no account yet

    def test_wrong_password_and_unknown_email_give_the_same_answer(self):
        self.signed_up_user()
        for response in (self.sign_in_with(password="wrong-pass-1"), self.sign_in_with(email="nobody@example.com")):
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["code"], "invalid_credentials")

    def test_unconfirmed_user_gets_a_fresh_code_instead_of_tokens(self):
        self.sign_up()
        self.allow_resend()
        mail.outbox.clear()
        response = self.sign_in_with()
        self.assertEqual(response.data["code"], "email_not_confirmed")
        self.assertNotIn("access", response.data)
        self.assertEqual(self.confirm(self.last_code()).status_code, 200)

    def test_user_switched_off_by_staff_cannot_sign_in_or_reactivate(self):
        user = self.signed_up_user()
        user.is_active = False
        user.save()
        self.assertEqual(self.sign_in_with().data["code"], "user_inactive")
        self.assertEqual(mail.outbox, [])

    def test_five_wrong_passwords_lock_sign_in_even_for_the_right_one(self):
        self.signed_up_user()
        for _ in range(services.SIGN_IN_MAX_FAILURES):
            self.assertEqual(self.sign_in_with(password="wrong-pass-1").data["code"], "invalid_credentials")
        self.assertEqual(self.sign_in_with().data["code"], "sign_in_locked")

    def test_a_right_password_clears_earlier_failures(self):
        self.signed_up_user()
        for _ in range(services.SIGN_IN_MAX_FAILURES - 1):
            self.sign_in_with(password="wrong-pass-1")
        self.assertEqual(self.sign_in_with().status_code, 200)
        self.assertEqual(self.sign_in_with(password="wrong-pass-1").data["code"], "invalid_credentials")

    def test_resetting_the_password_lifts_the_lock(self):
        self.signed_up_user()
        for _ in range(services.SIGN_IN_MAX_FAILURES):
            self.sign_in_with(password="wrong-pass-1")
        self.post("password-reset/", {"email": "amina@example.com"})
        self.post("password-reset/confirm/", {"email": "amina@example.com", "code": self.last_code(), "password": "brand-new-pass-7"})
        self.assertEqual(self.sign_in_with(password="brand-new-pass-7").status_code, 200)

    def test_refresh_rotates_and_the_old_refresh_token_stops_working(self):
        self.signed_up_user()
        first = self.sign_in_with().data["refresh"]
        rotated = self.post("refresh/", {"refresh": first})
        self.assertEqual(rotated.status_code, 200)
        self.assertIn("access", rotated.data)
        self.assertEqual(self.post("refresh/", {"refresh": first}).status_code, 401)
        self.assertEqual(self.post("refresh/", {"refresh": rotated.data["refresh"]}).status_code, 200)

    def test_sign_out_retires_the_refresh_token(self):
        self.signed_up_user()
        refresh = self.sign_in_with().data["refresh"]
        self.assertEqual(self.post("sign-out/", {"refresh": refresh}).status_code, 200)
        self.assertEqual(self.post("refresh/", {"refresh": refresh}).status_code, 401)


class PasswordResetTests(AuthFlowTestCase):
    def test_reset_code_sets_a_new_password_and_signs_out_other_devices(self):
        self.signed_up_user()
        old_refresh = self.post("sign-in/", {"email": "amina@example.com", "password": PASSWORD}).data["refresh"]

        self.assertEqual(self.post("password-reset/", {"email": "amina@example.com"}).status_code, 200)
        response = self.post(
            "password-reset/confirm/", {"email": "amina@example.com", "code": self.last_code(), "password": "brand-new-pass-7"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertTrue(User.objects.get().check_password("brand-new-pass-7"))
        self.assertEqual(self.post("refresh/", {"refresh": old_refresh}).status_code, 401)

    def test_unknown_email_gets_the_same_answer_and_no_email(self):
        response = self.post("password-reset/", {"email": "nobody@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])

    def test_wrong_reset_codes_count_and_the_password_stays(self):
        self.signed_up_user()
        self.post("password-reset/", {"email": "amina@example.com"})
        right = self.last_code()
        for _ in range(services.EMAIL_CODE_MAX_ATTEMPTS):
            self.post("password-reset/confirm/", {"email": "amina@example.com", "code": self.wrong(right), "password": "brand-new-pass-7"})
        response = self.post("password-reset/confirm/", {"email": "amina@example.com", "code": right, "password": "brand-new-pass-7"})
        self.assertEqual(response.data["code"], "code_locked")
        self.assertTrue(User.objects.get().check_password(PASSWORD))

    def test_a_sign_up_code_cannot_reset_a_password(self):
        self.sign_up()
        code = self.last_code()
        response = self.post("password-reset/confirm/", {"email": "amina@example.com", "code": code, "password": "brand-new-pass-7"})
        self.assertEqual(response.status_code, 400)
