"""Tests for Feature 1: registration, validation, duplicates and CAPTCHA gate."""

import logging
import time

import pytest

from app.db import get_db
from app.passwords import verify_password
from conftest import (
    TEST_CAPTCHA_CODE,
    database_text,
    get_csrf,
    new_captcha,
    post_json,
    register,
    verify_last_email,
)


def user_rows(app):
    """Return all users as a list of rows."""

    with app.app_context():
        return get_db().execute("SELECT * FROM users ORDER BY id").fetchall()


def captcha_row(app, token):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM captchas WHERE token = %s", (token,)
        ).fetchone()


def register_payload(token, username="alice", password="Correct-Horse-42"):
    return {
        "username": username,
        "email": f"{username.strip().lower().replace(' ', '.')}@example.com",
        "password": password,
        "confirm_password": password,
        "captcha_token": token,
        "captcha_answer": TEST_CAPTCHA_CODE,
    }


# ---------------------------------------------------------------------------
# The human check
# ---------------------------------------------------------------------------


def test_captcha_answer_is_not_in_reply_cookie_or_session(client):
    csrf = get_csrf(client)
    response = post_json(client, "/api/captcha/new", {"kind": "text"}, csrf)

    # The answer is not in the reply text or in any cookie header.
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)
    for cookie_header in response.headers.getlist("Set-Cookie"):
        assert TEST_CAPTCHA_CODE not in cookie_header

    # It is also not in the Flask session data stored inside the cookie.
    with client.session_transaction() as session:
        assert TEST_CAPTCHA_CODE not in str(dict(session))


def test_captcha_database_row_has_no_plain_answer(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)
    row = captcha_row(app, captcha["token"])

    assert row is not None
    assert row["answer_hash"] != TEST_CAPTCHA_CODE
    assert TEST_CAPTCHA_CODE not in row["answer_hash"]
    assert row["image_png"].startswith(b"\x89PNG\r\n\x1a\n")

    # The record lives for about three minutes.
    remaining = row["expires_at"] - time.time()
    assert 170 <= remaining <= 185


def test_captcha_image_is_served_without_caching(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)

    response = client.get(captcha["imageUrl"])

    assert response.status_code == 200
    assert response.content_type == "image/png"
    assert response.data.startswith(b"\x89PNG\r\n\x1a\n")
    assert "no-store" in response.headers["Cache-Control"]


def test_unknown_captcha_image_returns_404(client):
    response = client.get("/captcha/not-a-real-token.png")
    assert response.status_code == 404


def test_captcha_answer_ignores_case_and_spaces(app, client):
    response = register(client, captcha_answer=" zq7 w9k ")

    assert response.status_code == 201
    assert len(user_rows(app)) == 1


def test_wrong_captcha_is_rejected_and_uses_up_the_token(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)
    payload = register_payload(captcha["token"])

    first = post_json(client, "/api/register", {**payload, "captcha_answer": "WRONG1"}, csrf)
    assert first.status_code == 422
    assert "wrong or has expired" in first.get_json()["errors"]["captcha"]

    # The same token cannot be tried again, even with the correct answer.
    second = post_json(client, "/api/register", payload, csrf)
    assert second.status_code == 422
    assert "wrong or has expired" in second.get_json()["errors"]["captcha"]
    assert user_rows(app) == []


def test_captcha_is_single_use_after_success(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)
    payload = register_payload(captcha["token"])

    first = post_json(client, "/api/register", payload, csrf)
    assert first.status_code == 202
    assert verify_last_email(client).status_code == 201

    # Reuse the used token for a second account.
    second = post_json(
        client, "/api/register", {**payload, "username": "bob"}, csrf
    )
    assert second.status_code == 422
    assert "wrong or has expired" in second.get_json()["errors"]["captcha"]
    assert [row["username"] for row in user_rows(app)] == ["alice"]


def test_expired_captcha_is_rejected(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)

    with app.app_context():
        connection = get_db()
        connection.execute(
            "UPDATE captchas SET expires_at = %s WHERE token = %s",
            (time.time() - 1, captcha["token"]),
        )
        connection.commit()

    response = post_json(
        client, "/api/register", register_payload(captcha["token"]), csrf
    )

    assert response.status_code == 422
    assert "wrong or has expired" in response.get_json()["errors"]["captcha"]
    assert user_rows(app) == []


def test_refresh_endpoint_returns_a_new_public_token(app, client):
    csrf = get_csrf(client)
    old = new_captcha(client, csrf)

    response = post_json(
        client,
        "/api/captcha/new",
        {"kind": "text", "previous_token": old["token"]},
        csrf,
    )

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]

    data = response.get_json()
    assert data["token"] != old["token"]
    assert data["imageUrl"] == f"/captcha/{data['token']}.png"
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)

    image = client.get(data["imageUrl"])
    assert image.status_code == 200
    assert image.content_type == "image/png"


def test_refresh_endpoint_needs_a_valid_csrf_token(app, client):
    csrf = get_csrf(client)
    new_captcha(client, csrf)

    with app.app_context():
        before = get_db().execute(
            "SELECT COUNT(*) AS total FROM captchas"
        ).fetchone()["total"]

    response = post_json(client, "/api/captcha/new", {"kind": "text"})
    assert response.status_code == 400

    with app.app_context():
        after = get_db().execute(
            "SELECT COUNT(*) AS total FROM captchas"
        ).fetchone()["total"]
    assert after == before


# ---------------------------------------------------------------------------
# CSRF protection
# ---------------------------------------------------------------------------


def test_registration_needs_a_valid_csrf_token(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)

    response = post_json(
        client,
        "/api/register",
        register_payload(captcha["token"]),
        "not-the-session-token",
    )

    assert response.status_code == 400
    assert "session has expired" in response.get_json()["error"]
    assert user_rows(app) == []


def test_bad_csrf_does_not_use_up_the_captcha(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)

    bad = post_json(
        client, "/api/register", register_payload(captcha["token"]), "wrong"
    )
    assert bad.status_code == 400

    # The CAPTCHA was not checked on the bad request, so the original token
    # still works with the real CSRF token.
    good = post_json(client, "/api/register", register_payload(captcha["token"]), csrf)
    assert good.status_code == 202
    assert verify_last_email(client).status_code == 201
    assert len(user_rows(app)) == 1


# ---------------------------------------------------------------------------
# Successful registration and duplicates
# ---------------------------------------------------------------------------


def test_successful_registration_stores_only_a_password_hash(app, client, caplog):
    password = "Correct-Horse-42"

    with caplog.at_level(logging.DEBUG):
        response = register(client, password=password)

    assert response.status_code == 201
    body = response.get_data(as_text=True)
    assert "Account created" in response.get_json()["message"]
    assert password not in body

    rows = user_rows(app)
    assert len(rows) == 1
    user = rows[0]
    assert user["username"] == "alice"
    assert user["username_normalized"] == "alice"
    assert user["password_hash"] != password
    assert password not in user["password_hash"]
    assert password not in caplog.text

    # The stored database rows must not contain the plain password either.
    assert password not in database_text(app)


def test_stored_hash_can_verify_the_password(app, client):
    password = "Correct-Horse-42"
    register(client, password=password)

    stored_hash = user_rows(app)[0]["password_hash"]
    assert verify_password(stored_hash, password)
    assert not verify_password(stored_hash, "Wrong-Password-99")


def test_duplicate_username_is_rejected_with_case_insensitive_match(app, client):
    first = register(client)
    assert first.status_code == 201

    second = register(client, username="ALICE")

    assert second.status_code == 422
    assert "already taken" in second.get_json()["errors"]["username"]
    assert [row["username"] for row in user_rows(app)] == ["alice"]


# ---------------------------------------------------------------------------
# Server-side input validation
# ---------------------------------------------------------------------------


def test_username_is_trimmed_before_it_is_saved(app, client):
    response = register(client, username="  alice  ")

    assert response.status_code == 201
    assert user_rows(app)[0]["username"] == "alice"


@pytest.mark.parametrize(
    ("username", "expected_message"),
    [
        ("ab", "at least 3 characters"),
        ("a" * 21, "20 characters or fewer"),
        ("bad name", "letters, numbers and underscores"),
        ("bad!name", "letters, numbers and underscores"),
        ("", "Enter a username."),
        ("alice' OR '1'='1", "letters, numbers and underscores"),
    ],
)
def test_invalid_usernames_are_rejected(app, client, username, expected_message):
    response = register(client, username=username)

    assert response.status_code == 422
    assert expected_message in response.get_json()["errors"]["username"]
    assert user_rows(app) == []


@pytest.mark.parametrize("password", ["short7!", "x" * 129])
def test_passwords_outside_the_length_range_are_rejected(app, client, password):
    response = register(client, password=password)

    assert response.status_code == 422
    assert "Password must be" in response.get_json()["errors"]["password"]
    assert user_rows(app) == []


def test_mismatched_passwords_are_rejected(app, client):
    response = register(
        client,
        password="Correct-Horse-42",
        confirm_password="Correct-Horse-43",
    )

    assert response.status_code == 422
    assert "passwords do not match" in response.get_json()["errors"]["confirm_password"]
    assert user_rows(app) == []


def test_errors_do_not_refill_password_fields(app, client):
    password = "Correct-Horse-42"

    response = register(client, username="x", password=password)
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert password not in body
