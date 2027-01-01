"""Send account verification email through Resend.

Resend is a transactional email service. It has a small HTTPS API. This
module uses only the standard library, so no extra package is needed.

Set RESEND_API_KEY to the key from the Resend dashboard. Set EMAIL_FROM to a
sender on a domain that is verified in Resend.
"""

import hashlib
import hmac
import html
import json
import urllib.error
import urllib.request

RESEND_API_URL = "https://api.resend.com/emails"
VERIFICATION_TTL_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 10


class EmailError(Exception):
    """The email service did not accept the message."""


def verification_token_hash(token, secret_key):
    """Return a keyed hash of a verification token for storage."""

    message = f"verify-email:{token}".encode("utf-8")
    return hmac.new(
        secret_key.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def send_verification_email(to_email, username, verify_url):
    """Send the account verification link with Resend."""

    from flask import current_app

    api_key = (current_app.config.get("RESEND_API_KEY") or "").strip()
    sender = (current_app.config.get("EMAIL_FROM") or "").strip()
    if not api_key or not sender:
        raise EmailError("Email delivery is not configured.")

    safe_name = html.escape(username)
    safe_url = html.escape(verify_url, quote=True)
    subject = "Verify your email to create your AegisID account"
    text = (
        f"Hello {username},\n\n"
        "Open this link to verify your email and create your account:\n"
        f"{verify_url}\n\n"
        "This link works for 24 hours. If you did not sign up, ignore this email.\n"
    )
    html_body = (
        f"<p>Hello {safe_name},</p>"
        "<p>Open this link to verify your email and create your account:</p>"
        f'<p><a href="{safe_url}">Verify email and create account</a></p>'
        "<p>This link works for 24 hours. If you did not sign up, "
        "ignore this email.</p>"
    )
    payload = json.dumps(
        {
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "text": text,
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        RESEND_API_URL,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as reply:
            if not 200 <= reply.status < 300:
                raise EmailError("Resend rejected the email.")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as error:
        raise EmailError("Could not send the email.") from error
