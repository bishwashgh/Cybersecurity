"""Frontend web service for the secure registration prototype.

This is a separate service from the account backend. It serves the HTML, CSS
and JavaScript pages and forwards ``/api/*`` and ``/captcha/*`` requests to
the backend service. The browser only talks to this origin, so the session
cookie stays simple and no CORS settings are needed.

Set ``BACKEND_URL`` to the backend base address, for example
``http://127.0.0.1:5000`` for local work. On Render, the blueprint fills it
from the backend service host.
"""

import os
from urllib import error as urlerror
from urllib import request as urlrequest

from flask import Flask, Response, jsonify, render_template, request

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

_FORWARD_REQUEST_HEADERS = ("Cookie", "Content-Type", "Accept", "X-CSRF-Token")
_FORWARD_RESPONSE_HEADERS = ("Content-Type", "Retry-After")


def _backend_url(raw):
    """Turn a bare host name from Render into a full URL.

    A name with a dot, such as ``myservice.onrender.com``, gets ``https``.
    A private name with no dot gets ``http`` and the default Gunicorn port.
    A value that already has a scheme is kept. A local name gets ``http``
    and port 5000 when no port is given.
    """

    raw = (raw or "").strip().rstrip("/")
    if not raw:
        return "http://127.0.0.1:5000"
    if "://" in raw:
        return raw
    raw = raw.rstrip(":")

    host, sep, port = raw.partition(":")
    local = host in ("localhost", "127.0.0.1")
    scheme = "http" if (local or "." not in host) else "https"
    if sep and port:
        return f"{scheme}://{host}:{port}"
    if scheme == "https":
        return f"https://{host}"
    if local:
        return f"http://{host}:5000"
    return f"http://{host}:10000"


FRONTEND_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(FRONTEND_DIR, "templates"),
    static_folder=os.path.join(FRONTEND_DIR, "static"),
)
app.config["BACKEND_URL"] = _backend_url(
    os.environ.get("BACKEND_URL") or os.environ.get("BACKEND_HOST")
)


@app.after_request
def add_security_headers(response):
    headers = response.headers
    headers.setdefault("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if request.endpoint != "static":
        headers.setdefault("Cache-Control", "no-store")
    return response


def _proxy(path):
    """Forward one request to the backend and return its reply."""

    target = app.config["BACKEND_URL"] + path
    query = request.query_string.decode("utf-8", "ignore")
    if query:
        target = f"{target}?{query}"

    headers = {}
    for name in _FORWARD_REQUEST_HEADERS:
        value = request.headers.get(name)
        if value:
            headers[name] = value

    data = request.get_data() if request.method in ("POST", "PUT", "PATCH") else None
    backend_request = urlrequest.Request(
        target, data=data, headers=headers, method=request.method
    )

    try:
        with urlrequest.urlopen(backend_request, timeout=20) as backend_response:
            status = backend_response.status
            body = backend_response.read()
            response_headers = backend_response.headers
    except urlerror.HTTPError as error:
        status = error.code
        body = error.read()
        response_headers = error.headers
    except (urlerror.URLError, TimeoutError, OSError, ValueError) as error:
        app.logger.warning(
            "Backend request failed for %s: %s", target, getattr(error, "reason", error)
        )
        if path.startswith("/api/"):
            return (
                jsonify(
                    error="The account service is not reachable. Try again soon."
                ),
                503,
            )
        return Response(status=503)

    response = Response(body, status=status)
    for name in _FORWARD_RESPONSE_HEADERS:
        value = response_headers.get(name)
        if value:
            response.headers[name] = value
    for cookie in response_headers.get_all("Set-Cookie") or []:
        response.headers.add("Set-Cookie", cookie)
    return response


@app.route("/api/<path:subpath>", methods=["GET", "POST", "OPTIONS"])
def proxy_api(subpath):
    return _proxy("/api/" + subpath)


@app.route("/captcha/<path:subpath>", methods=["GET"])
def proxy_captcha(subpath):
    return _proxy("/captcha/" + subpath)


@app.get("/health")
def health():
    """Return 200 only when this service and the backend both answer."""

    backend = app.config["BACKEND_URL"]
    try:
        with urlrequest.urlopen(backend + "/health", timeout=5) as backend_response:
            if backend_response.status == 200:
                return jsonify(status="ok", backend="ok")
            app.logger.warning(
                "Backend health check: %s/health returned %s",
                backend,
                backend_response.status,
            )
            return (
                jsonify(
                    status="error",
                    backend="down",
                    reason=f"backend returned {backend_response.status}",
                ),
                503,
            )
    except urlerror.HTTPError as error:
        app.logger.warning(
            "Backend health check: %s/health returned %s", backend, error.code
        )
        return (
            jsonify(
                status="error",
                backend="down",
                reason=f"backend returned {error.code}",
            ),
            503,
        )
    except (urlerror.URLError, TimeoutError, OSError, ValueError) as error:
        app.logger.warning(
            "Backend health check failed for %s/health: %s",
            backend,
            getattr(error, "reason", error),
        )
        return (
            jsonify(
                status="error",
                backend="down",
                reason="backend not reachable",
            ),
            503,
        )


@app.get("/")
def home():
    return render_template("home.html", page="home")


@app.get("/register")
def register():
    return render_template("register.html", page="register")


@app.get("/registered")
def registered():
    return render_template("registered.html", page="registered")


@app.get("/login")
def login():
    return render_template("login.html", page="login")


@app.get("/account")
def account():
    return render_template("account.html", page="account")


@app.get("/change-password")
def change_password():
    return render_template("change_password.html", page="change")


@app.errorhandler(404)
def page_not_found(_error):
    return (
        render_template(
            "error.html",
            page="error",
            title="Page not found",
            message="The page you asked for does not exist. Check the address or go back.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_error):
    return (
        render_template(
            "error.html",
            page="error",
            title="Something went wrong",
            message="The page could not be loaded. Try again in a moment.",
        ),
        500,
    )


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "5001")))
