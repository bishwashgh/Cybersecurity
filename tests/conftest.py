"""Shared test setup.

The real CAPTCHA uses a random code. Tests replace the generator with a known
code so they can submit correct and wrong answers on purpose. The code is
still never placed in the page, JSON or cookie by the application.
"""

import os
import re
import sys
from pathlib import Path

import psycopg
import pytest

# Make the project root importable when pytest runs from another folder.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import captcha as captcha_module  # noqa: E402
from app import create_app  # noqa: E402
from app.db import get_db  # noqa: E402

TEST_CAPTCHA_CODE = "ZQ7W9K"
TEST_SECRET_KEY = "test-secret-key-not-for-production"

# Tests need their own PostgreSQL database. They drop and rebuild the public
# schema for each test, so never point this at data you want to keep.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/secure_register_test",
)

CAPTCHA_TOKEN_RE = re.compile(r'<input[^>]*name="captcha_token"[^>]*value="([^"]+)"')
CSRF_TOKEN_RE = re.compile(r'<input[^>]*name="csrf_token"[^>]*value="([^"]+)"')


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
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": TEST_SECRET_KEY,
            "DATABASE_URL": TEST_DATABASE_URL,
        }
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def fetch_registration_form(client):
    """GET /register and return (response, captcha_token, csrf_token)."""

    response = client.get("/register")
    html = response.get_data(as_text=True)
    captcha_match = CAPTCHA_TOKEN_RE.search(html)
    csrf_match = CSRF_TOKEN_RE.search(html)
    assert captcha_match is not None, "CAPTCHA hidden field is missing"
    assert csrf_match is not None, "CSRF hidden field is missing"
    return response, captcha_match.group(1), csrf_match.group(1)


def submit_registration(
    client,
    *,
    captcha_token,
    csrf_token,
    username="alice",
    password="Correct-Horse-42",
    confirm_password=None,
    captcha_answer=TEST_CAPTCHA_CODE,
):
    """POST the registration form with sensible defaults for each field."""

    if confirm_password is None:
        confirm_password = password
    return client.post(
        "/register",
        data={
            "csrf_token": csrf_token,
            "username": username,
            "password": password,
            "confirm_password": confirm_password,
            "captcha_token": captcha_token,
            "captcha_answer": captcha_answer,
        },
    )


def fetch_csrf(client, path="/login"):
    """GET a page and return (response, csrf_token)."""

    response = client.get(path)
    match = CSRF_TOKEN_RE.search(response.get_data(as_text=True))
    assert match is not None, f"CSRF field is missing on {path}"
    return response, match.group(1)


def create_account(client, username="alice", password="Correct-Horse-42"):
    """Register an account through the real form. This does not sign in."""

    _response, captcha_token, csrf_token = fetch_registration_form(client)
    response = submit_registration(
        client,
        captcha_token=captcha_token,
        csrf_token=csrf_token,
        username=username,
        password=password,
    )
    assert response.status_code == 302
    return response


def login(client, username="alice", password="Correct-Horse-42"):
    """Sign in through the real form and assert that it worked."""

    _page, csrf = fetch_csrf(client, "/login")
    response = client.post(
        "/login",
        data={
            "csrf_token": csrf,
            "username": username,
            "password": password,
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/account")
    return response
