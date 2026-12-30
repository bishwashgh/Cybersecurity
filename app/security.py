"""Security helpers: CSRF tokens and response headers.

A CSRF token is a secret value placed in a form. Another website cannot read
it, so it cannot make a logged-in user submit that form without help.

The response headers below limit script sources, block framing, stop browser
guesswork about file types and keep private pages out of caches.
"""

import hmac
import secrets

from flask import current_app, request, session

_SESSION_KEY = "_csrf_token"

# Only files from this site may load. There are no inline scripts or inline
# styles. The password strength bar uses CSS classes, not style attributes.
_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self'; "
    "style-src 'self'; "
    "script-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


def get_csrf_token():
    """Return this session's CSRF token, creating it on first use."""

    token = session.get(_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[_SESSION_KEY] = token
    return token


def csrf_is_valid(candidate):
    """Compare a submitted token with the saved token in constant time."""

    saved = session.get(_SESSION_KEY)
    if not isinstance(candidate, str) or not isinstance(saved, str):
        return False
    return hmac.compare_digest(saved.encode("utf-8"), candidate.encode("utf-8"))


def add_security_headers(response):
    """Add browser security headers to every response."""

    headers = response.headers
    headers.setdefault("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )

    # HSTS tells the browser to use HTTPS for future visits. Turn it on only
    # when the app is served over HTTPS and SESSION_COOKIE_SECURE=1.
    if current_app.config.get("SESSION_COOKIE_SECURE"):
        headers.setdefault("Strict-Transport-Security", "max-age=31536000")

    # Private pages and error pages must not stay in a shared cache or in the
    # browser's back-forward cache. Static files may still be cached.
    if not (request.endpoint or "").endswith(".static"):
        headers.setdefault("Cache-Control", "no-store")

    return response


def init_app(app):
    """Make every response use the security headers above."""

    app.after_request(add_security_headers)
