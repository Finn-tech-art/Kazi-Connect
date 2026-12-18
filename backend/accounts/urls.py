from django.urls import path
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView

from . import views

urlpatterns = [
    # Sign-up and sign-in (system evolution E-09)
    path("auth/sign-up/", views.SignUpView.as_view(), name="auth-sign-up"),
    path("auth/sign-up/resend-code/", views.ResendSignUpCodeView.as_view(), name="auth-sign-up-resend"),
    path("auth/confirm-email/", views.ConfirmEmailView.as_view(), name="auth-confirm-email"),
    path("auth/sign-in/", views.SignInView.as_view(), name="auth-sign-in"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="auth-refresh"),  # POST {refresh} -> new {access, refresh}
    path("auth/sign-out/", TokenBlacklistView.as_view(), name="auth-sign-out"),  # POST {refresh}: it stops working
    path("auth/password-reset/", views.PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path("auth/password-reset/confirm/", views.PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
    path("me/", views.MeView.as_view(), name="me"),
    path("me/phone/send-code/", views.SendPhoneCodeView.as_view(), name="me-phone-send-code"),
    path("me/phone/verify/", views.VerifyPhoneView.as_view(), name="me-phone-verify"),
    path("me/mode/", views.SwitchModeView.as_view(), name="me-mode"),
    path("me/student-verification/", views.StudentVerificationRequestView.as_view(), name="student-verification"),
    path("student-verification/confirm/", views.StudentVerificationConfirmView.as_view(), name="student-verification-confirm"),
    path("provider/", views.ProviderView.as_view(), name="provider"),
    path("provider/payout-phone/", views.PayoutPhoneView.as_view(), name="payout-phone"),
    path("provider/payout-phone/send-code/", views.PayoutPhoneSendCodeView.as_view(), name="payout-phone-send-code"),
    path("provider/payout-phone/verify/", views.PayoutPhoneVerifyView.as_view(), name="payout-phone-verify"),
    path("provider/category/", views.ProviderCategoryView.as_view(), name="provider-category"),
    path("provider/code-of-conduct/", views.CodeOfConductView.as_view(), name="provider-code-of-conduct"),
]
