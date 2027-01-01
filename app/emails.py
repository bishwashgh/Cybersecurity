"""Send account verification email through Brevo.

Brevo is a transactional email service. It has a small HTTPS API. This
module uses only the standard library, so no extra package is needed.

Set BREVO_API_KEY to the key from the Brevo dashboard. Set EMAIL_FROM to a
sender address that is verified in Brevo.
"""

import hashlib
import hmac
import html
import json
import urllib.error
import urllib.request
from email.utils import parseaddr

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
VERIFICATION_TTL_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT_SECONDS = 10

# Gmail and other free email domains cannot be authenticated with Brevo.
# Gmail quarantines those messages, so use the verified site domain instead.
FREE_EMAIL_DOMAINS = (
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.co.uk",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
)
AUTHENTICATED_SENDER_EMAIL = "no-reply@bishwasghimire.com.np"


class EmailError(Exception):
    """The email service did not accept the message."""


def verification_token_hash(token, secret_key):
    """Return a keyed hash of a verification token for storage."""

    message = f"verify-email:{token}".encode("utf-8")
    return hmac.new(
        secret_key.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def send_verification_email(to_email, username, verify_url):
    """Send the account verification link with Brevo."""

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
    if sender_domain in FREE_EMAIL_DOMAINS:
        current_app.logger.warning(
            "EMAIL_FROM uses a free email address (%s). Using %s instead "
            "so Gmail does not send the message to spam.",
            sender_email,
            AUTHENTICATED_SENDER_EMAIL,
        )
        sender_email = AUTHENTICATED_SENDER_EMAIL

    frontend_url = (
        (current_app.config.get("FRONTEND_URL") or "").strip().rstrip("/")
        or "http://localhost:5173"
    )
    logo_url = f"{frontend_url}/aegisid-logo.png"
    safe_name = html.escape(username)
    safe_url = html.escape(verify_url, quote=True)
    safe_logo_url = html.escape(logo_url, quote=True)
    subject = "Verify your email to create your AegisID account"
    text = (
        f"Hello {username},\n\n"
        "Open this link to verify your email and create your account:\n"
        f"{verify_url}\n\n"
        "This link works for 24 hours. If you did not sign up, ignore this email.\n"
    )
    html_body = (
        f'<p style="margin:0 0 20px;"><img src="{safe_logo_url}" '
        'alt="AegisID" width="150" '
        'style="display:block;width:150px;max-width:100%;height:auto;border:0;"></p>'
        f"<p>Hello {safe_name},</p>"
        "<p>Open this link to verify your email and create your account:</p>"
        f'<p><a href="{safe_url}">Verify email and create account</a></p>'
        "<p>This link works for 24 hours. If you did not sign up, "
        "ignore this email.</p>"
    )
    payload = json.dumps(
        {
            "sender": {"name": sender_name, "email": sender_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text,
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
