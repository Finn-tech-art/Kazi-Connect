from datetime import timedelta

import jwt
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from core.testing import KaziAPITestCase


class AccessTokenTests(KaziAPITestCase):
    url = "/api/me/"

    def use(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return self.client.get(self.url)

    def test_no_token_is_rejected_with_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_valid_token_without_account_gets_404(self):
        self.sign_in()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["code"], "no_account")

    def test_expired_token_is_rejected(self):
        token = AccessToken.for_user(self.sign_in())
        token.set_exp(lifetime=-timedelta(seconds=1))
        self.assertEqual(self.use(token).status_code, 401)

    def test_token_signed_with_another_key_is_rejected(self):
        payload = AccessToken.for_user(self.sign_in()).payload
        self.assertEqual(self.use(jwt.encode(payload, "not-our-secret", algorithm="HS256")).status_code, 401)

    def test_refresh_token_cannot_be_used_as_an_access_token(self):
        self.assertEqual(self.use(RefreshToken.for_user(self.sign_in())).status_code, 401)

    def test_switched_off_user_is_rejected(self):
        user = self.sign_in()
        user.is_active = False
        user.save()
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_changing_the_password_invalidates_existing_tokens(self):
        user = self.sign_in()
        user.set_password("new-pass-2026")
        user.save()
        self.assertEqual(self.client.get(self.url).status_code, 401)
