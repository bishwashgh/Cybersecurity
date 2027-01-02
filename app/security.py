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

# The public React site is served from this custom domain.
_BUILT_IN_FRONTEND_ORIGINS = ("https://aegisid.bishwasghimire.com.np",)

# Only files from this site may load. There are no inline scripts or inline
# styles. The password strength bar uses CSS classes, not style attributes.
_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' https://www.gstatic.com; "
    "style-src 'self'; "
    "script-src 'self' https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/; "
    "frame-src https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/; "
    "connect-src 'self' https://www.google.com/recaptcha/; "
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


def _allowed_origins():
    """Return the browser origins allowed to call the JSON API."""

    raw = current_app.config.get("FRONTEND_ORIGIN", "")
    origins = []
    if isinstance(raw, str):
        origins = [
            item.strip().rstrip("/") for item in raw.split(",") if item.strip()
        ]
    for origin in _BUILT_IN_FRONTEND_ORIGINS:
        if origin not in origins:
            origins.append(origin)
    return origins


def _cors_headers_for_request():
    """Return CORS headers when the request comes from an allowed origin."""

    origin = request.headers.get("Origin")
    if not origin or origin.rstrip("/") not in _allowed_origins():
        return None
    return origin


def add_cors_headers(response):
    """Allow the frontend origin to call the JSON API with credentials.

    Only the exact configured origin gets the headers. Cookies and the CSRF
    token still decide who is signed in and which POST calls are valid.
    """

    origin = request.headers.get("Origin")
    if request.path.startswith("/api/"):
        vary = response.headers.get("Vary", "")
        parts = [part.strip() for part in vary.split(",") if part.strip()]
        if "Origin" not in parts:
            parts.append("Origin")
        response.headers["Vary"] = ", ".join(parts)

    allowed = _cors_headers_for_request()
    if allowed is None:
        return response

    headers = response.headers
    headers["Access-Control-Allow-Origin"] = allowed
    headers["Access-Control-Allow-Credentials"] = "true"
    return response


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

    # API replies and error replies must not stay in a shared cache or in the
    # browser's back-forward cache.
    headers.setdefault("Cache-Control", "no-store")

    return response


def handle_cors_preflight():
    """Answer API CORS preflight requests for POST calls with a CSRF header."""

    if request.method != "OPTIONS" or not request.path.startswith("/api/"):
        return None

    response = current_app.make_response(("", 204))
    allowed = _cors_headers_for_request()
    if allowed is not None:
        response.headers["Access-Control-Allow-Origin"] = allowed
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = (
            "Accept, Content-Type, X-CSRF-Token"
        )
        response.headers["Access-Control-Max-Age"] = "600"
    return response


def init_app(app):
    """Make every response use the security headers above."""

    app.before_request(handle_cors_preflight)
    app.after_request(add_security_headers)
    app.after_request(add_cors_headers)
