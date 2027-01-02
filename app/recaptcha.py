"""Google reCAPTCHA v2 verification for the registration form.

The browser gets the public site key from ``/api/config`` and sends the
reCAPTCHA response token with the registration form. The server checks that
token with Google before it accepts a registration.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app, request

RECAPTCHA_VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
REQUEST_TIMEOUT_SECONDS = 10


def recaptcha_configured():
    """Return True when both the site key and secret key are configured."""

    return bool(
        current_app.config.get("RECAPTCHA_SECRET_KEY", "").strip()
        and current_app.config.get("RECAPTCHA_SITE_KEY", "").strip()
    )


def verify_recaptcha(token, remote_ip=None):
    """Return True only when Google accepts the reCAPTCHA response token."""

    secret = (current_app.config.get("RECAPTCHA_SECRET_KEY") or "").strip()
    if not secret:
        return False
    if not isinstance(token, str) or not token.strip() or len(token) > 10000:
        return False

    payload = {
        "secret": secret,
        "response": token.strip(),
    }
    ip = remote_ip if remote_ip is not None else request.remote_addr
    if ip:
        payload["remoteip"] = ip

    data = urllib.parse.urlencode(payload).encode("utf-8")
    verify_request = urllib.request.Request(
        RECAPTCHA_VERIFY_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(
            verify_request, timeout=REQUEST_TIMEOUT_SECONDS
        ) as reply:
            body = reply.read(20000).decode("utf-8", "replace")
        result = json.loads(body)
    except (urllib.error.URLError, OSError, ValueError) as error:
        current_app.logger.warning("reCAPTCHA verification failed: %s", error)
        return False

    return isinstance(result, dict) and result.get("success") is True
