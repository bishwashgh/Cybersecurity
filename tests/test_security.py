"""Tests for Feature 7: security review and hardening."""

import urllib.parse

from app import create_app
from app.db import get_db
from conftest import (
    TEST_DATABASE_URL,
    TEST_SECRET_KEY,
    create_account,
    get_csrf,
    login,
    post_json,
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
    response = client.get("/api/csrf")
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

    response = client.get("/api/csrf")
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


def test_oversized_request_body_is_rejected(client):
    csrf = get_csrf(client)
    response = client.post(
        "/api/login",
        headers={"X-CSRF-Token": csrf},
        json={"username": "a" * (17 * 1024), "password": "x"},
    )

    assert response.status_code == 413


# ---------------------------------------------------------------------------
# Response security headers and caching
# ---------------------------------------------------------------------------


def test_api_replies_send_security_headers_and_no_store(client):
    response = client.get("/api/csrf")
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
    assert "https://www.google.com/recaptcha/" in csp
    assert "frame-src https://www.google.com/recaptcha/" in csp
    assert "no-store" in headers["Cache-Control"]


def test_error_responses_still_get_security_headers(client):
    missing = client.get("/no-such-page")
    assert missing.status_code == 404
    assert missing.mimetype == "application/json"
    assert missing.headers["X-Content-Type-Options"] == "nosniff"
    assert missing.headers["X-Frame-Options"] == "DENY"
    assert "no-store" in missing.headers["Cache-Control"]

    old_static = client.get("/static/css/style.css")
    assert old_static.status_code == 404
    assert old_static.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in old_static.headers["Content-Security-Policy"]


def test_private_replies_are_not_stored_in_caches(client):
    create_account(client)
    login(client)

    for path in ("/api/account", "/api/config"):
        response = client.get(path)
        assert response.status_code == 200
        assert "no-store" in response.headers["Cache-Control"]


# ---------------------------------------------------------------------------
# CSRF token rotation
# ---------------------------------------------------------------------------


def test_csrf_token_rotates_on_login_and_logout(client):
    create_account(client)
    login_csrf = get_csrf(client)

    response = post_json(
        client,
        "/api/login",
        {"username": "alice", "password": PASSWORD},
        login_csrf,
    )
    assert response.status_code == 200
    account_csrf = get_csrf(client)
    assert account_csrf != login_csrf

    logout = post_json(client, "/api/logout", {}, account_csrf)
    assert logout.status_code == 200
    new_login_csrf = get_csrf(client)
    assert new_login_csrf != account_csrf

    # The old token belongs to the ended session and must not work again.
    old_token = post_json(
        client,
        "/api/login",
        {"username": "alice", "password": PASSWORD},
        account_csrf,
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
    assert other.get("/api/account").status_code == 200

    csrf = get_csrf(client)
    response = post_json(
        client,
        "/api/change-password",
        {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
        csrf,
    )
    assert response.status_code == 200

    # The current session stays signed in with the new version.
    assert client.get("/api/account").status_code == 200
    with client.session_transaction() as session:
        assert session["session_version"] == 1
    with app.app_context():
        stored = get_db().execute(
            "SELECT session_version FROM users WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()["session_version"]
    assert stored == 1

    # The other session still has version 0 and is signed out.
    blocked = other.get("/api/account")
    assert blocked.status_code == 401
    with other.session_transaction() as session:
        assert "user_id" not in session


def test_session_with_changed_version_is_rejected(client):
    create_account(client)
    login(client)
    with client.session_transaction() as session:
        session["session_version"] = 999

    response = client.get("/api/account")

    assert response.status_code == 401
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
    csrf = get_csrf(client)

    response = post_json(
        client,
        "/api/change-password",
        {
            "current_password": "x" * 129,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
        csrf,
    )
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert "Your current password is not correct." in response.get_json()["errors"]["current_password"]
    assert NEW_PASSWORD not in body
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
