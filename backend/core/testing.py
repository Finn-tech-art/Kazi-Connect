"""Test helpers: sign in with real tokens from our own sign-in code."""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Account


class KaziAPITestCase(APITestCase):
    def setUp(self):
        super().setUp()
        # Rate limits are counted in the cache, which outlives each test's database rollback.
        cache.clear()

    def sign_in(self, email="amina@example.com"):
        """Act as the confirmed user with this email, creating them if needed. Returns the Django user."""
        email = email.lower()
        user, _ = get_user_model().objects.get_or_create(username=email, defaults={"email": email, "is_active": True})
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
        return user

    def create_account(self, email="amina@example.com", phone="+254712345678", active=True, **fields):
        """Create an account directly and sign in as its owner."""
        user = self.sign_in(email=email)
        now = timezone.now()
        return Account.objects.create(
            user=user,
            email=user.email,
            full_name=fields.pop("full_name", "Amina Otieno"),
            phone=phone,
            email_verified_at=now,
            phone_verified_at=now if active else None,
            status=Account.Status.ACTIVE if active else Account.Status.PENDING_VERIFICATION,
            **fields,
        )
