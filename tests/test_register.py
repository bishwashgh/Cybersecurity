"""Tests for Feature 1: registration, validation, duplicates and CAPTCHA gate."""

import logging
import time

import pytest

from app.db import get_db
from app.passwords import verify_password
from conftest import (
    TEST_CAPTCHA_CODE,
    database_text,
    fetch_registration_form,
    submit_registration,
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


# ---------------------------------------------------------------------------
# The form and the human check
# ---------------------------------------------------------------------------

def test_registration_page_has_all_fields(client):
    response, captcha_token, _csrf = fetch_registration_form(client)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    for field in ("username", "password", "confirm_password", "captcha_answer"):
        assert f'name="{field}"' in html
    assert TEST_CAPTCHA_CODE not in html
    assert captcha_token in html


def test_captcha_answer_is_not_in_page_cookie_or_session(client):
    response, _captcha_token, _csrf = fetch_registration_form(client)

    # The answer is not in the page text or in any cookie header.
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)
    for cookie_header in response.headers.getlist("Set-Cookie"):
        assert TEST_CAPTCHA_CODE not in cookie_header

    # It is also not in the Flask session data stored inside the cookie.
    with client.session_transaction() as session:
        assert TEST_CAPTCHA_CODE not in str(dict(session))


def test_captcha_database_row_has_no_plain_answer(app, client):
    _response, token, _csrf = fetch_registration_form(client)
    row = captcha_row(app, token)

    assert row is not None
    assert row["answer_hash"] != TEST_CAPTCHA_CODE
    assert TEST_CAPTCHA_CODE not in row["answer_hash"]
    assert row["image_png"].startswith(b"\x89PNG\r\n\x1a\n")

    # The record lives for about three minutes.
    remaining = row["expires_at"] - time.time()
    assert 170 <= remaining <= 185


def test_captcha_image_is_served_without_caching(app, client):
    _response, token, _csrf = fetch_registration_form(client)

    response = client.get(f"/captcha/{token}.png")

    assert response.status_code == 200
    assert response.content_type == "image/png"
    assert response.data.startswith(b"\x89PNG\r\n\x1a\n")
    assert "no-store" in response.headers["Cache-Control"]


def test_unknown_captcha_image_returns_404(client):
    response = client.get("/captcha/not-a-real-token.png")
    assert response.status_code == 404


def test_captcha_answer_ignores_case_and_spaces(app, client):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client,
        captcha_token=token,
        csrf_token=csrf,
        captcha_answer=" zq7 w9k ",
    )

    assert response.status_code == 302
    assert len(user_rows(app)) == 1


def test_wrong_captcha_is_rejected_and_uses_up_the_token(app, client):
    _response, token, csrf = fetch_registration_form(client)

    first = submit_registration(
        client, captcha_token=token, csrf_token=csrf, captcha_answer="WRONG1"
    )
    assert first.status_code == 200
    assert "wrong or has expired" in first.get_data(as_text=True)

    # The same token cannot be tried again, even with the correct answer.
    second = submit_registration(
        client, captcha_token=token, csrf_token=csrf, captcha_answer=TEST_CAPTCHA_CODE
    )
    assert second.status_code == 200
    assert "wrong or has expired" in second.get_data(as_text=True)
    assert user_rows(app) == []


def test_captcha_is_single_use_after_success(app, client):
    _response, token, csrf = fetch_registration_form(client)

    first = submit_registration(client, captcha_token=token, csrf_token=csrf)
    assert first.status_code == 302

    # Reuse the used token for a second account.
    second = submit_registration(
        client, captcha_token=token, csrf_token=csrf, username="bob"
    )
    assert second.status_code == 200
    assert "wrong or has expired" in second.get_data(as_text=True)
    assert [row["username"] for row in user_rows(app)] == ["alice"]


def test_expired_captcha_is_rejected(app, client):
    _response, token, csrf = fetch_registration_form(client)

    with app.app_context():
        connection = get_db()
        connection.execute(
            "UPDATE captchas SET expires_at = %s WHERE token = %s",
            (time.time() - 1, token),
        )
        connection.commit()

    response = submit_registration(client, captcha_token=token, csrf_token=csrf)

    assert response.status_code == 200
    assert "wrong or has expired" in response.get_data(as_text=True)
    assert user_rows(app) == []


def test_refresh_button_endpoint_returns_a_new_public_token(app, client):
    _response, old_token, csrf = fetch_registration_form(client)

    response = client.post("/captcha/new", headers={"X-CSRF-Token": csrf})

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]

    data = response.get_json()
    assert set(data) == {"token", "image_url"}
    assert data["token"] != old_token
    assert data["image_url"] == f"/captcha/{data['token']}.png"
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)

    image = client.get(data["image_url"])
    assert image.status_code == 200
    assert image.content_type == "image/png"


def test_refresh_endpoint_needs_a_valid_csrf_token(app, client):
    _response, _token, _csrf = fetch_registration_form(client)

    with app.app_context():
        before = get_db().execute(
            "SELECT COUNT(*) AS total FROM captchas"
        ).fetchone()["total"]

    response = client.post("/captcha/new")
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
    _response, token, _csrf = fetch_registration_form(client)

    response = submit_registration(
        client, captcha_token=token, csrf_token="not-the-session-token"
    )

    assert response.status_code == 400
    assert "session has expired" in response.get_data(as_text=True)
    assert user_rows(app) == []


def test_bad_csrf_does_not_use_up_the_captcha(app, client):
    _response, token, csrf = fetch_registration_form(client)

    bad = submit_registration(client, captcha_token=token, csrf_token="wrong")
    assert bad.status_code == 400

    # The CAPTCHA was not checked on the bad request, so the original token
    # still works with the real CSRF token.
    good = submit_registration(client, captcha_token=token, csrf_token=csrf)
    assert good.status_code == 302
    assert len(user_rows(app)) == 1


# ---------------------------------------------------------------------------
# Successful registration and duplicates
# ---------------------------------------------------------------------------

def test_successful_registration_stores_only_a_password_hash(app, client, caplog):
    password = "Correct-Horse-42"
    _response, token, csrf = fetch_registration_form(client)

    with caplog.at_level(logging.DEBUG):
        response = submit_registration(
            client, captcha_token=token, csrf_token=csrf, password=password
        )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/registered")

    page = client.get(response.headers["Location"])
    assert "Account created" in page.get_data(as_text=True)

    rows = user_rows(app)
    assert len(rows) == 1
    user = rows[0]
    assert user["username"] == "alice"
    assert user["username_normalized"] == "alice"
    assert user["password_hash"] != password
    assert password not in user["password_hash"]
    assert password not in page.get_data(as_text=True)
    assert password not in caplog.text

    # The stored database rows must not contain the plain password either.
    assert password not in database_text(app)


def test_stored_hash_can_verify_the_password(app, client):
    password = "Correct-Horse-42"
    _response, token, csrf = fetch_registration_form(client)
    submit_registration(client, captcha_token=token, csrf_token=csrf, password=password)

    stored_hash = user_rows(app)[0]["password_hash"]
    assert verify_password(stored_hash, password)
    assert not verify_password(stored_hash, "Wrong-Password-99")


def test_duplicate_username_is_rejected_with_case_insensitive_match(app, client):
    _response, token, csrf = fetch_registration_form(client)
    first = submit_registration(client, captcha_token=token, csrf_token=csrf)
    assert first.status_code == 302

    _response, token, csrf = fetch_registration_form(client)
    second = submit_registration(
        client, captcha_token=token, csrf_token=csrf, username="ALICE"
    )

    assert second.status_code == 200
    assert "already taken" in second.get_data(as_text=True)
    assert [row["username"] for row in user_rows(app)] == ["alice"]


# ---------------------------------------------------------------------------
# Server-side input validation
# ---------------------------------------------------------------------------

def test_username_is_trimmed_before_it_is_saved(app, client):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client, captcha_token=token, csrf_token=csrf, username="  alice  "
    )

    assert response.status_code == 302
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
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client, captcha_token=token, csrf_token=csrf, username=username
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert expected_message in html
    assert user_rows(app) == []


@pytest.mark.parametrize("password", ["short7!", "x" * 129])
def test_passwords_outside_the_length_range_are_rejected(app, client, password):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client, captcha_token=token, csrf_token=csrf, password=password
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Password must be" in html
    assert user_rows(app) == []


def test_mismatched_passwords_are_rejected(app, client):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client,
        captcha_token=token,
        csrf_token=csrf,
        password="Correct-Horse-42",
        confirm_password="Correct-Horse-43",
    )

    assert response.status_code == 200
    assert "passwords do not match" in response.get_data(as_text=True)
    assert user_rows(app) == []


def test_errors_do_not_refill_password_fields(app, client):
    _response, token, csrf = fetch_registration_form(client)
    password = "Correct-Horse-42"

    response = submit_registration(
        client,
        captcha_token=token,
        csrf_token=csrf,
        username="x",
        password=password,
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert password not in html
