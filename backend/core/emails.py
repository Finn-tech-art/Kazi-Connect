"""Branded emails: every message has an HTML version in the Kazi Connect style and a plain-text version.

Templates live in core/templates/emails/<name>.html and <name>.txt. The HTML extends emails/base.html,
which uses tables and inline styles, because that is all email apps reliably support.
"""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_branded_email(to, subject, template, context, preheader=""):
    """Send `template` to one address.

    `preheader` is the short line most inboxes show next to the subject. Keep it under about 90 characters.
    """
    context = {
        **context,
        "subject": subject,
        "preheader": preheader,
        "site_url": settings.FRONTEND_URL,
        # Served by the React app from frontend/public/email/. Email apps don't show SVG, so it's a PNG.
        "logo_url": f"{settings.FRONTEND_URL}/email/kazi-mark.png",
    }
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string(f"emails/{template}.txt", context).strip() + "\n",
        to=[to],
    )
    message.attach_alternative(render_to_string(f"emails/{template}.html", context), "text/html")
    message.send()
