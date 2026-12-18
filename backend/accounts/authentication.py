from functools import cached_property

from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Account


class ApiUser:
    """The person behind a valid access token. Views see this as `request.user`.

    `account` is their Kazi Connect account, or None if they confirmed their email but
    haven't finished their profile on the welcome page yet.
    """

    is_authenticated = True
    is_anonymous = False

    def __init__(self, user):
        self.user = user
        self.id = user.pk
        self.pk = user.pk  # DRF's throttles identify users by pk
        self.email = user.email

    @cached_property
    def account(self):
        return Account.objects.select_related("provider_profile").filter(user_id=self.pk).first()


class AccountJWTAuthentication(JWTAuthentication):
    """Accepts `Authorization: Bearer <access token>` issued by our own sign-in (accounts.services.issue_tokens).

    simplejwt checks the signature, the expiry and the token type, that the user still exists and is
    active, and that the password hasn't changed since the token was issued. Roles are never read from
    the token: they come from our own Account rows (SDD section 6, rule 2).
    """

    def get_user(self, validated_token):
        return ApiUser(super().get_user(validated_token))
