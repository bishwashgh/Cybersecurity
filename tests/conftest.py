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


def register(
    client,
    username="alice",
    password="Correct-Horse-42",
    confirm_password=None,
    captcha_answer=TEST_CAPTCHA_CODE,
):
    """Register an account through the JSON API. This does not sign in."""

    if confirm_password is None:
        confirm_password = password
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    return post_json(
        client,
        "/api/register",
        {
            "username": username,
            "password": password,
            "confirm_password": confirm_password,
            "captcha_token": captcha["token"],
            "captcha_answer": captcha_answer,
        },
        csrf,
    )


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
