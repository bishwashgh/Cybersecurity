"""Google reCAPTCHA v3 verification for the registration form.

The browser gets the public site key from ``/api/config``, runs the invisible
reCAPTCHA v3 check and sends the token with the registration form. The server
checks that token with Google, including the score and the action name.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app, request

RECAPTCHA_VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"
RECAPTCHA_ACTION = "register"
# Google returns a score from 0.0 (likely a bot) to 1.0 (likely a person).
# Keep only requests at or above this score.
RECAPTCHA_MIN_SCORE = 0.5
REQUEST_TIMEOUT_SECONDS = 10


def recaptcha_configured():
    """Return True when both the site key and secret key are configured."""

    return bool(
        current_app.config.get("RECAPTCHA_SECRET_KEY", "").strip()
        and current_app.config.get("RECAPTCHA_SITE_KEY", "").strip()
    )


def verify_recaptcha(token, remote_ip=None):
    """Return True only when Google accepts the v3 token and score."""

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

    if not isinstance(result, dict) or result.get("success") is not True:
        return False

    # reCAPTCHA v2 replies have no score or action. Require both, so an old
    # v2 key cannot pass the v3 check.
    score = result.get("score")
    if (
        not isinstance(score, (int, float))
        or isinstance(score, bool)
        or score < RECAPTCHA_MIN_SCORE
    ):
        current_app.logger.warning("reCAPTCHA score too low: %r", score)
        return False

    if result.get("action") != RECAPTCHA_ACTION:
        current_app.logger.warning(
            "reCAPTCHA action mismatch: %r", result.get("action")
        )
        return False

    return True
