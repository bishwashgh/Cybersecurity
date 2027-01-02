"""Shared test setup.

The real CAPTCHA uses a random code. Tests replace the generator with a known
code so they can submit correct and wrong answers on purpose. The code is
still never placed in JSON or cookie by the application.
"""

import os
import sys
from pathlib import Path

import psycopg
import pytest

# Make the project root importable when pytest runs from another folder.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import captcha as captcha_module  # noqa: E402
from app import create_app  # noqa: E402
from app import emails as emails_module  # noqa: E402
from app.db import get_db  # noqa: E402

TEST_CAPTCHA_CODE = "ZQ7W9K"
TEST_SECRET_KEY = "test-secret-key-not-for-production"

# Tests need their own PostgreSQL database. They drop and rebuild the public
# schema for each test, so never point this at data you want to keep.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/secure_register_test",
)


def reset_database(url):
    """Make an empty schema so each test starts with no tables or rows."""

    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")


def database_text(app):
    """Return all stored rows as text, to check what the database holds."""

    with app.app_context():
        db = get_db()
        parts = []
        for table in ("users", "captchas", "login_attempts", "password_history"):
            rows = db.execute(
                f"SELECT row_to_json(t)::text AS row_text FROM {table} t"
            ).fetchall()
            parts.extend(row["row_text"] for row in rows)
        db.rollback()
        return "\n".join(parts)


@pytest.fixture
def app(monkeypatch):
    """A fresh application and a clean PostgreSQL schema for each test."""

    monkeypatch.setattr(
        captcha_module,
        "generate_code",
        lambda length=captcha_module.CODE_LENGTH: TEST_CAPTCHA_CODE[:length],
    )
    reset_database(TEST_DATABASE_URL)
    outbox = []
    monkeypatch.setattr(
        emails_module,
        "send_verification_email",
        lambda to_email, username, code: outbox.append(
            {"to": to_email, "username": username, "code": code}
        ),
    )
    next_code = {"value": 100000}

    def fake_code():
        code = f"{next_code['value']:06d}"
        next_code["value"] += 1
        return code

    monkeypatch.setattr(emails_module, "generate_verification_code", fake_code)
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": TEST_SECRET_KEY,
            "DATABASE_URL": TEST_DATABASE_URL,
            "FRONTEND_URL": "http://localhost:5173",
            "TEST_OUTBOX": outbox,
        }
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def get_csrf(client):
    """Return this session's CSRF token from the JSON API."""

    response = client.get("/api/csrf")
    assert response.status_code == 200
    token = response.get_json()["csrfToken"]
    assert token
    return token


def post_json(client, path, payload, csrf=None):
    """Send a JSON POST, with the CSRF header when a token is given."""

    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(path, headers=headers, json=payload)


def new_captcha(client, csrf, kind="text", previous_token=None):
    """Create a CAPTCHA through the API and return its public payload."""

    response = post_json(
        client,
        "/api/captcha/new",
        {"kind": kind, "previous_token": previous_token},
        csrf,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def last_verification_code(client):
    """Return the code from the newest captured verification email."""

    outbox = client.application.config["TEST_OUTBOX"]
    assert outbox, "No verification email was sent."
    code = outbox[-1]["code"]
    assert isinstance(code, str) and len(code) == 6 and code.isdigit()
    return code


def verify_code(client, email, code):
    """Submit a verification code through the JSON API."""

    csrf = get_csrf(client)
    return post_json(
        client, "/api/verify-email", {"email": email, "code": code}, csrf
    )


def verify_last_email(client):
    """Verify the newest captured verification email."""

    outbox = client.application.config["TEST_OUTBOX"]
    assert outbox, "No verification email was sent."
    return verify_code(client, outbox[-1]["to"], outbox[-1]["code"])


def register(
    client,
    username="alice",
    email=None,
    password="Correct-Horse-42",
    confirm_password=None,
    captcha_answer=TEST_CAPTCHA_CODE,
):
    """Start registration and verify the email link.

    This returns the verify response, so it does not sign in.
    """

    if confirm_password is None:
        confirm_password = password
    if email is None:
        email = f"{username.strip().lower().replace(' ', '.')}@example.com"
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    response = post_json(
        client,
        "/api/register",
        {
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": confirm_password,
            "captcha_token": captcha["token"],
            "captcha_answer": captcha_answer,
        },
        csrf,
    )
    if response.status_code != 202:
        return response
    return verify_last_email(client)


def create_account(client, username="alice", password="Correct-Horse-42"):
    """Register an account through the JSON API and assert that it worked."""

    response = register(client, username=username, password=password)
    assert response.status_code == 201, response.get_data(as_text=True)
    return response


def login(client, username="alice", password="Correct-Horse-42"):
    """Sign in through the JSON API and assert that it worked."""

    csrf = get_csrf(client)
    response = post_json(
        client,
        "/api/login",
        {"username": username, "password": password},
        csrf,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response
