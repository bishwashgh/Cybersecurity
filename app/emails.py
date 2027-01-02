"""Send account verification email through Brevo.

Brevo is a transactional email service. It has a small HTTPS API. This
module uses only the standard library, so no extra package is needed.

Set BREVO_API_KEY to the key from the Brevo dashboard. Set EMAIL_FROM to a
sender address that is verified in Brevo.
"""

import base64
import hashlib
import hmac
import html
import json
import secrets
import urllib.error
import urllib.request
from email.utils import parseaddr
from pathlib import Path

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
VERIFICATION_TTL_SECONDS = 10 * 60
REQUEST_TIMEOUT_SECONDS = 10

# Brevo authenticates the site domain. Gmail quarantines mail from free
# addresses such as Gmail, so always send from the verified site domain.
AUTHENTICATED_SENDER_DOMAIN = "bishwasghimire.com.np"
AUTHENTICATED_SENDER_EMAIL = "no-reply@bishwasghimire.com.np"
EMAIL_LOGO_NAME = "aegisid-email-logo.png"
EMAIL_LOGO_PATH = Path(__file__).with_name(EMAIL_LOGO_NAME)


class EmailError(Exception):
    """The email service did not accept the message."""


def generate_verification_code():
    """Return a random 6-digit verification code."""

    return f"{secrets.randbelow(1_000_000):06d}"


def verification_code_hash(email_normalized, code, secret_key):
    """Return a keyed hash of an email code for storage."""

    message = f"verify-email:{email_normalized}:{code}".encode("utf-8")
    return hmac.new(
        secret_key.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def send_verification_email(to_email, username, code):
    """Send the account verification code with Brevo."""

    from flask import current_app

    api_key = (current_app.config.get("BREVO_API_KEY") or "").strip()
    sender = (current_app.config.get("EMAIL_FROM") or "").strip()
    if not api_key or not sender:
        current_app.logger.warning(
            "Brevo email is not configured: set BREVO_API_KEY and EMAIL_FROM."
        )
        raise EmailError(
            "Email delivery is not configured on the server. "
            "Set BREVO_API_KEY and EMAIL_FROM."
        )

    sender_name, sender_email = parseaddr(sender)
    if not sender_email or "@" not in sender_email:
        current_app.logger.warning(
            "EMAIL_FROM is not a valid sender address: %s", sender
        )
        raise EmailError("EMAIL_FROM is not a valid sender address.")
    if not sender_name:
        sender_name = "AegisID"

    sender_domain = sender_email.rsplit("@", 1)[-1].lower()
    if sender_domain != AUTHENTICATED_SENDER_DOMAIN:
        current_app.logger.warning(
            "EMAIL_FROM uses %s instead of the authenticated domain. "
            "Using %s instead so Gmail does not send the message to spam.",
            sender_email,
            AUTHENTICATED_SENDER_EMAIL,
        )
        sender_email = AUTHENTICATED_SENDER_EMAIL

    safe_name = html.escape(username)
    safe_code = html.escape(code)
    subject = "Your AegisID verification code"
    text = (
        f"Hello {username},\n\n"
        "Enter this code to verify your email and create your account:\n"
        f"{code}\n\n"
        "This code works for 10 minutes. If you did not sign up, ignore this email.\n"
    )
    html_body = (
        f'<p style="margin:0 0 20px;"><img src="cid:{EMAIL_LOGO_NAME}" '
        'alt="AegisID" width="150" '
        'style="display:block;width:150px;max-width:100%;height:auto;border:0;"></p>'
        f"<p>Hello {safe_name},</p>"
        "<p>Enter this code to verify your email and create your account:</p>"
        f'<p style="font-size:28px;font-weight:700;letter-spacing:6px;'
        f'margin:12px 0;">{safe_code}</p>'
        "<p>This code works for 10 minutes. If you did not sign up, "
        "ignore this email.</p>"
    )
    logo_content = base64.b64encode(EMAIL_LOGO_PATH.read_bytes()).decode("ascii")
    payload = json.dumps(
        {
            "sender": {"name": sender_name, "email": sender_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text,
            "attachment": [{"name": EMAIL_LOGO_NAME, "content": logo_content}],
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        BREVO_API_URL,
        data=payload,
        method="POST",
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as reply:
            if not 200 <= reply.status < 300:
                raise EmailError("Brevo rejected the email.")
    except urllib.error.HTTPError as error:
        raw = ""
        try:
            raw = error.read().decode("utf-8", "replace")[:300]
        except OSError:
            pass
        current_app.logger.warning(
            "Brevo email failed with status %s: %s", error.code, raw
        )
        brevo_message = raw.strip()
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and parsed.get("message"):
                brevo_message = str(parsed["message"])
        except ValueError:
            pass
        if len(brevo_message) > 200:
            brevo_message = brevo_message[:200]
        raise EmailError(
            f"Brevo rejected the email (HTTP {error.code}: {brevo_message})."
        ) from error
    except (urllib.error.URLError, OSError, ValueError) as error:
        current_app.logger.warning("Brevo email request failed: %s", error)
        reason = getattr(error, "reason", error)
        raise EmailError(f"Could not reach Brevo: {reason}.") from error
