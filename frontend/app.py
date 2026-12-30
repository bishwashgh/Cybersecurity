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
    """Normalise the backend address.

    A bare host name from Render is turned into a URL. A host without a dot
    is treated as a private service address on the default Gunicorn port.
    """

    raw = (raw or "").strip().rstrip("/")
    if not raw:
        return "http://127.0.0.1:5000"
    if "://" in raw:
        return raw

    host, sep, port = raw.partition(":")
    if host in ("localhost", "127.0.0.1"):
        scheme = "http"
    elif "." not in host:
        scheme = "http"
    else:
        scheme = "https"
    if not sep and scheme == "http" and host not in ("localhost", "127.0.0.1"):
        port = "10000"
    return f"{scheme}://{raw}" if sep else f"{scheme}://{raw}:{port}"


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
    except (urlerror.URLError, TimeoutError, OSError):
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

    try:
        with urlrequest.urlopen(
            app.config["BACKEND_URL"] + "/health", timeout=5
        ) as backend_response:
            if backend_response.status == 200:
                return jsonify(status="ok", backend="ok")
    except (urlerror.URLError, TimeoutError, OSError):
        pass
    return jsonify(status="error", backend="down"), 503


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
