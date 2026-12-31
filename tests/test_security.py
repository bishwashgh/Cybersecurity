"""Tests for Feature 7: security review and hardening."""

import urllib.parse

from app import create_app
from app.db import get_db
from conftest import (
    TEST_DATABASE_URL,
    TEST_SECRET_KEY,
    create_account,
    fetch_csrf,
    login,
)

PASSWORD = "Correct-Horse-42"
NEW_PASSWORD = "Silver-River-84"


def cookie_flags(response):
    """Return the Set-Cookie header and its flag names."""

    header = response.headers.get("Set-Cookie", "")
    assert header, "The response did not set a cookie"
    flags = {
        part.strip().split("=", 1)[0] for part in header.split(";")[1:]
    }
    return header, flags


# ---------------------------------------------------------------------------
# Cookie settings and request limits
# ---------------------------------------------------------------------------

def test_default_cookie_and_form_settings(app):
    assert app.config["SESSION_COOKIE_NAME"] == "secure_register_session"
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] is False
    assert app.config["SESSION_COOKIE_PATH"] == "/"
    assert app.config["MAX_CONTENT_LENGTH"] == 16 * 1024
    assert app.config["MAX_FORM_MEMORY_SIZE"] == 16 * 1024
    assert app.config["MAX_FORM_PARTS"] == 20


def test_session_cookie_uses_safe_flags_on_local_http(client):
    response = client.get("/login")
    header, flags = cookie_flags(response)

    assert "secure_register_session=" in header
    assert "HttpOnly" in flags
    assert "SameSite=Lax" in header
    assert "Path=/" in header
    assert "Secure" not in flags
    assert "Strict-Transport-Security" not in response.headers


def test_session_cookie_and_hsts_add_secure_flag_in_https_mode(app):
    app.config.update(SESSION_COOKIE_SECURE=True)
    client = app.test_client()

    response = client.get("/login")
    header, flags = cookie_flags(response)

    assert "secure_register_session=" in header
    assert "Secure" in flags
    assert "HttpOnly" in flags
    assert "SameSite=Lax" in header
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"


def test_frontend_origin_uses_cross_site_cookie_and_cors(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://frontend.example/")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "1")

    fresh = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": TEST_SECRET_KEY,
            "DATABASE_URL": TEST_DATABASE_URL,
        }
    )
    assert fresh.config["FRONTEND_ORIGIN"] == "https://frontend.example"
    assert fresh.config["SESSION_COOKIE_SAMESITE"] == "None"
    assert fresh.config["SESSION_COOKIE_SECURE"] is True

    response = fresh.test_client().get(
        "/api/csrf", headers={"Origin": "https://frontend.example"}
    )
    header, flags = cookie_flags(response)
    assert "Secure" in flags
    assert "HttpOnly" in flags
    assert "SameSite=None" in header
    assert response.headers["Access-Control-Allow-Origin"] == "https://frontend.example"
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


def test_oversized_form_body_is_rejected(client):
    response = client.post(
        "/login",
        data={
            "csrf_token": "x",
            "username": "a" * (17 * 1024),
            "password": "x",
        },
    )

    assert response.status_code == 413


def test_too_many_form_parts_are_rejected(client):
    data = {f"field{index}": "x" for index in range(21)}
    data["csrf_token"] = "x"

    # The part limit is enforced by the multipart form parser.
    response = client.post(
        "/login", data=data, content_type="multipart/form-data"
    )

    assert response.status_code == 413


# ---------------------------------------------------------------------------
# Response security headers and caching
# ---------------------------------------------------------------------------

def test_pages_send_security_headers_and_no_store(client):
    response = client.get("/login")
    headers = response.headers

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert (
        headers["Permissions-Policy"]
        == "camera=(), microphone=(), geolocation=()"
    )

    csp = headers["Content-Security-Policy"]
    for directive in (
        "default-src 'self'",
        "img-src 'self'",
        "style-src 'self'",
        "script-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ):
        assert directive in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert "no-store" in headers["Cache-Control"]


def test_static_and_error_responses_still_get_security_headers(client):
    missing = client.get("/no-such-page")
    assert missing.status_code == 404
    assert missing.headers["X-Content-Type-Options"] == "nosniff"
    assert missing.headers["X-Frame-Options"] == "DENY"
    assert "no-store" in missing.headers["Cache-Control"]

    static = client.get("/static/css/style.css")
    assert static.status_code == 200
    assert static.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in static.headers["Content-Security-Policy"]


def test_private_pages_are_not_stored_in_caches(client):
    create_account(client)
    login(client)

    for path in ("/account", "/account/change-password"):
        response = client.get(path)
        assert response.status_code == 200
        assert "no-store" in response.headers["Cache-Control"]


# ---------------------------------------------------------------------------
# CSRF token rotation
# ---------------------------------------------------------------------------

def test_csrf_token_rotates_on_login_and_logout(client):
    create_account(client)
    _page, login_csrf = fetch_csrf(client, "/login")

    response = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "username": "alice",
            "password": PASSWORD,
        },
    )
    assert response.status_code == 302
    _account_page, account_csrf = fetch_csrf(client, "/account")
    assert account_csrf != login_csrf

    logout = client.post("/logout", data={"csrf_token": account_csrf})
    assert logout.status_code == 302
    _login_page, new_login_csrf = fetch_csrf(client, "/login")
    assert new_login_csrf != account_csrf

    # The old token belongs to the ended session and must not work again.
    old_token = client.post(
        "/login",
        data={
            "csrf_token": account_csrf,
            "username": "alice",
            "password": PASSWORD,
        },
    )
    assert old_token.status_code == 400


# ---------------------------------------------------------------------------
# Session invalidation after a password change
# ---------------------------------------------------------------------------

def test_password_change_ends_other_sessions_and_keeps_current_session(app, client):
    create_account(client)
    login(client)

    other = app.test_client()
    login(other)
    assert other.get("/account").status_code == 200

    _page, csrf = fetch_csrf(client, "/account/change-password")
    response = client.post(
        "/account/change-password",
        data={
            "csrf_token": csrf,
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    )
    assert response.status_code == 302

    # The current session stays signed in with the new version.
    assert client.get("/account").status_code == 200
    with client.session_transaction() as session:
        assert session["session_version"] == 1
    with app.app_context():
        stored = get_db().execute(
            "SELECT session_version FROM users WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()["session_version"]
    assert stored == 1

    # The other session still has version 0 and is sent to sign in.
    blocked = other.get("/account")
    assert blocked.status_code == 302
    assert blocked.headers["Location"].endswith("/login")
    with other.session_transaction() as session:
        assert "user_id" not in session


def test_session_with_changed_version_is_rejected(client):
    create_account(client)
    login(client)
    with client.session_transaction() as session:
        session["session_version"] = 999

    response = client.get("/account")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_init_db_adds_session_version_to_old_users_table(app):
    # Build an old users table without the session_version column.
    with app.app_context():
        connection = get_db()
        connection.execute("DROP TABLE users CASCADE")
        connection.execute(
            """
            CREATE TABLE users (
                id                  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                username            TEXT        NOT NULL,
                username_normalized TEXT        NOT NULL UNIQUE,
                password_hash       TEXT        NOT NULL,
                created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        connection.execute(
            "INSERT INTO users "
            "(username, username_normalized, password_hash) "
            "VALUES ('old_user', 'old_user', 'not-a-real-hash')"
        )
        connection.commit()

    # Starting the app again runs init_db(), which adds the missing column.
    old_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": TEST_SECRET_KEY,
            "DATABASE_URL": app.config["DATABASE_URL"],
        }
    )

    with old_app.app_context():
        columns = {
            row["column_name"]
            for row in get_db().execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'users'"
            ).fetchall()
        }
        row = get_db().execute(
            "SELECT session_version FROM users WHERE username_normalized = %s",
            ("old_user",),
        ).fetchone()
    assert "session_version" in columns
    assert row["session_version"] == 0


# ---------------------------------------------------------------------------
# Input limits and SQL-safe token handling
# ---------------------------------------------------------------------------

def test_oversized_current_password_is_rejected_without_changing_hash(app, client):
    create_account(client)
    login(client)
    with app.app_context():
        before = get_db().execute(
            "SELECT password_hash FROM users WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()["password_hash"]
    _page, csrf = fetch_csrf(client, "/account/change-password")

    response = client.post(
        "/account/change-password",
        data={
            "csrf_token": csrf,
            "current_password": "x" * 129,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Your current password is not correct." in html
    assert NEW_PASSWORD not in html
    with app.app_context():
        after = get_db().execute(
            "SELECT password_hash FROM users WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()["password_hash"]
    assert after == before


def test_captcha_image_token_with_sql_text_returns_404(client):
    token = urllib.parse.quote("x' OR '1'='1", safe="")

    response = client.get(f"/captcha/{token}.png")

    assert response.status_code == 404
