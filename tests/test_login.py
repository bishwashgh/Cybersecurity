"""Tests for Feature 5: sign-in, logout, session and temporary locks."""

import logging
import time

import pytest
from argon2 import PasswordHasher, Type

from app.db import get_db
from app.passwords import verify_password
from conftest import (
    CSRF_TOKEN_RE,
    fetch_registration_form,
    submit_registration,
)

PASSWORD = "Correct-Horse-42"
OTHER_PASSWORD = "Correct-Horse-43"
WRONG_PASSWORD = "Wrong-Password-99"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def create_account(client, username="alice", password=PASSWORD):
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


def fetch_csrf(client, path="/login"):
    """GET a page and return (response, csrf_token)."""

    response = client.get(path)
    match = CSRF_TOKEN_RE.search(response.get_data(as_text=True))
    assert match is not None, f"CSRF field is missing on {path}"
    return response, match.group(1)


def submit_login(client, *, csrf_token, username="alice", password=PASSWORD):
    """POST the sign-in form."""

    return client.post(
        "/login",
        data={
            "csrf_token": csrf_token,
            "username": username,
            "password": password,
        },
    )


def login(client, username="alice", password=PASSWORD):
    """Sign in and assert that it worked."""

    _page, csrf = fetch_csrf(client, "/login")
    response = submit_login(
        client, csrf_token=csrf, username=username, password=password
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/account")
    return response


def lock_username(client, username="alice"):
    """Make 5 failed sign-in tries and return the fifth response."""

    _page, csrf = fetch_csrf(client, "/login")
    response = None
    for _ in range(5):
        response = submit_login(
            client,
            csrf_token=csrf,
            username=username,
            password=WRONG_PASSWORD,
        )
    assert response is not None
    return response


def attempt_row(app, username_normalized):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM login_attempts WHERE username_normalized = %s",
            (username_normalized,),
        ).fetchone()


def count_attempts(app):
    with app.app_context():
        return get_db().execute(
            "SELECT COUNT(*) AS total FROM login_attempts"
        ).fetchone()["total"]


def expire_lock(app, username_normalized="alice"):
    with app.app_context():
        connection = get_db()
        connection.execute(
            "UPDATE login_attempts SET locked_until = %s "
            "WHERE username_normalized = %s",
            (time.time() - 1, username_normalized),
        )
        connection.commit()


# ---------------------------------------------------------------------------
# Pages and navigation
# ---------------------------------------------------------------------------

def test_login_page_has_form_and_lock_notice(client):
    response, csrf = fetch_csrf(client, "/login")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    for field in ("username", "password", "csrf_token"):
        assert f'name="{field}"' in html
    assert csrf in html
    assert "After 5 failed attempts" in html
    assert "15 minutes" in html
    assert 'href="/register"' in html


def test_default_lock_settings(app):
    assert app.config["LOGIN_MAX_FAILED_ATTEMPTS"] == 5
    assert app.config["LOGIN_LOCKOUT_SECONDS"] == 900


def test_home_sends_guests_to_new_start_page_and_signed_in_users_to_account(client):
    first = client.get("/")
    assert first.status_code == 302
    assert first.headers["Location"].endswith("/app/")

    create_account(client)
    login(client)
    second = client.get("/")
    assert second.status_code == 302
    assert second.headers["Location"].endswith("/app/account")


def test_registered_page_offers_sign_in(client):
    create_account(client)

    page = client.get("/registered")
    html = page.get_data(as_text=True)

    assert page.status_code == 200
    assert 'href="/login"' in html
    assert "Sign in" in html


def test_account_requires_login(client):
    response = client.get("/account")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    page = client.get(response.headers["Location"])
    assert "Sign in to see your account." in page.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Successful sign-in and session handling
# ---------------------------------------------------------------------------

def test_successful_login_opens_account_page_and_starts_a_session(app, client):
    create_account(client)

    login(client)

    page = client.get("/account")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "You are signed in as" in html
    assert "<strong>alice</strong>" in html

    with client.session_transaction() as session:
        assert session["username"] == "alice"
        assert isinstance(session["user_id"], int)
        assert session.permanent is True


def test_successful_login_starts_a_fresh_csrf_token(client):
    create_account(client)
    _page, old_csrf = fetch_csrf(client, "/login")

    response = submit_login(client, csrf_token=old_csrf)
    assert response.status_code == 302

    account = client.get("/account")
    match = CSRF_TOKEN_RE.search(account.get_data(as_text=True))
    assert match is not None
    assert match.group(1) != old_csrf


def test_login_trims_username_and_ignores_case(client):
    create_account(client, username="alice")

    login(client, username="  ALICE  ")

    page = client.get("/account")
    assert "<strong>alice</strong>" in page.get_data(as_text=True)


def test_signed_in_user_visits_login_and_goes_to_account(client):
    create_account(client)
    login(client)

    response = client.get("/login")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/account")


def test_successful_login_clears_failed_attempts(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")
    for _ in range(4):
        submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
    assert attempt_row(app, "alice")["failed_attempts"] == 4

    response = submit_login(client, csrf_token=csrf, password=PASSWORD)

    assert response.status_code == 302
    assert attempt_row(app, "alice") is None


def test_login_upgrades_an_old_argon2_hash(app, client):
    create_account(client)
    old_hash = PasswordHasher(
        time_cost=1,
        memory_cost=8192,
        parallelism=1,
        hash_len=16,
        salt_len=8,
        type=Type.ID,
    ).hash(PASSWORD)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "UPDATE users SET password_hash = %s WHERE username_normalized = %s",
            (old_hash, "alice"),
        )
        # Keep the history in step, as it would be for a real older account.
        connection.execute(
            "UPDATE password_history SET password_hash = %s "
            "WHERE user_id = (SELECT id FROM users WHERE username_normalized = %s)",
            (old_hash, "alice"),
        )
        connection.commit()

    login(client)

    with app.app_context():
        stored = get_db().execute(
            "SELECT password_hash FROM users WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()["password_hash"]
        history_hash = get_db().execute(
            "SELECT password_hash FROM password_history "
            "WHERE user_id = (SELECT id FROM users WHERE username_normalized = %s)",
            ("alice",),
        ).fetchone()["password_hash"]
    assert stored != old_hash
    assert stored.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert history_hash == stored
    assert verify_password(stored, PASSWORD)


def test_account_page_rejects_a_deleted_user(app, client):
    create_account(client)
    login(client)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "DELETE FROM users WHERE username_normalized = %s", ("alice",)
        )
        connection.commit()

    response = client.get("/account")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "user_id" not in session


# ---------------------------------------------------------------------------
# Wrong details, input checks and CSRF
# ---------------------------------------------------------------------------

def test_wrong_password_shows_generic_message_and_counts_one_failure(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Incorrect username or password." in html
    assert WRONG_PASSWORD not in html
    row = attempt_row(app, "alice")
    assert row["failed_attempts"] == 1
    assert row["locked_until"] is None
    assert client.get("/account").status_code == 302


def test_unknown_username_gets_the_same_message_and_is_counted(app, client):
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(
        client, csrf_token=csrf, username="ghost", password=WRONG_PASSWORD
    )

    assert response.status_code == 200
    assert "Incorrect username or password." in response.get_data(as_text=True)
    row = attempt_row(app, "ghost")
    assert row["failed_attempts"] == 1
    assert row["locked_until"] is None
    assert client.get("/account").status_code == 302


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("", ""),
        ("alice", ""),
        ("", PASSWORD),
    ],
)
def test_empty_fields_show_messages_and_are_not_counted(
    app, client, username, password
):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(
        client, csrf_token=csrf, username=username, password=password
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    if not username:
        assert "Enter your username." in html
    if not password:
        assert "Enter your password." in html
    assert count_attempts(app) == 0
    assert client.get("/account").status_code == 302


def test_bad_username_format_gets_generic_message_and_no_attempt_row(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(
        client,
        csrf_token=csrf,
        username="alice' OR '1'='1",
        password=PASSWORD,
    )

    assert response.status_code == 200
    assert "Incorrect username or password." in response.get_data(as_text=True)
    assert count_attempts(app) == 0
    assert client.get("/account").status_code == 302


def test_oversized_password_is_rejected_and_counted(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")
    long_password = "x" * 129

    response = submit_login(client, csrf_token=csrf, password=long_password)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Incorrect username or password." in html
    assert long_password not in html
    assert attempt_row(app, "alice")["failed_attempts"] == 1


def test_login_needs_valid_csrf_and_bad_csrf_does_not_count(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    bad = submit_login(client, csrf_token="not-the-session-token")
    assert bad.status_code == 400
    assert "session has expired" in bad.get_data(as_text=True)
    assert count_attempts(app) == 0
    assert client.get("/account").status_code == 302

    # The real token still works after the bad request.
    good = submit_login(client, csrf_token=csrf, password=PASSWORD)
    assert good.status_code == 302


def test_login_passwords_are_not_logged(app, client, caplog):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    with caplog.at_level(logging.DEBUG):
        submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
        response = submit_login(client, csrf_token=csrf, password=PASSWORD)

    assert response.status_code == 302
    assert WRONG_PASSWORD not in caplog.text
    assert PASSWORD not in caplog.text


# ---------------------------------------------------------------------------
# Failed-attempt lock
# ---------------------------------------------------------------------------

def test_failed_attempts_count_up_to_the_lock(app, client):
    create_account(client)
    _page, csrf = fetch_csrf(client, "/login")

    for attempt in range(1, 5):
        response = submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
        assert response.status_code == 200
        assert "Incorrect username or password." in response.get_data(as_text=True)
        row = attempt_row(app, "alice")
        assert row["failed_attempts"] == attempt
        assert row["locked_until"] is None

    before = time.time()
    fifth = submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
    after = time.time()
    html = fifth.get_data(as_text=True)
    row = attempt_row(app, "alice")

    assert fifth.status_code == 429
    assert "Too many failed attempts. Try again in 15 minutes." in html
    assert fifth.headers["Retry-After"] == "900"
    assert row["failed_attempts"] == 5
    assert before + 900 <= row["locked_until"] <= after + 900
    assert client.get("/account").status_code == 302


def test_correct_password_is_rejected_while_locked_and_does_not_extend_lock(
    app, client
):
    create_account(client)
    lock_username(client)
    row_before = attempt_row(app, "alice")

    _page, csrf = fetch_csrf(client, "/login")
    response = submit_login(client, csrf_token=csrf, password=PASSWORD)
    html = response.get_data(as_text=True)

    assert response.status_code == 429
    assert "Too many failed attempts. Try again in" in html
    assert 890 <= int(response.headers["Retry-After"]) <= 900
    row_after = attempt_row(app, "alice")
    assert row_after["failed_attempts"] == 5
    assert row_after["locked_until"] == row_before["locked_until"]
    assert client.get("/account").status_code == 302


def test_unknown_username_gets_the_same_lock(app, client):
    _page, csrf = fetch_csrf(client, "/login")

    for attempt in range(1, 5):
        response = submit_login(
            client, csrf_token=csrf, username="ghost", password=WRONG_PASSWORD
        )
        assert response.status_code == 200
        assert "Incorrect username or password." in response.get_data(as_text=True)
        assert attempt_row(app, "ghost")["failed_attempts"] == attempt

    fifth = submit_login(
        client, csrf_token=csrf, username="ghost", password=WRONG_PASSWORD
    )
    row = attempt_row(app, "ghost")

    assert fifth.status_code == 429
    assert "Too many failed attempts." in fifth.get_data(as_text=True)
    assert row["failed_attempts"] == 5
    assert row["locked_until"] is not None


def test_lock_only_blocks_that_username(app, client):
    create_account(client, username="alice", password=PASSWORD)
    create_account(client, username="bob", password=OTHER_PASSWORD)
    lock_username(client, "alice")
    assert attempt_row(app, "bob") is None

    _page, csrf = fetch_csrf(client, "/login")
    response = submit_login(
        client, csrf_token=csrf, username="bob", password=OTHER_PASSWORD
    )

    assert response.status_code == 302
    page = client.get("/account")
    assert "<strong>bob</strong>" in page.get_data(as_text=True)


def test_expired_lock_allows_login_and_clears_the_counter(app, client):
    create_account(client)
    lock_username(client)
    expire_lock(app)
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(client, csrf_token=csrf, password=PASSWORD)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/account")
    assert attempt_row(app, "alice") is None


def test_wrong_password_after_lock_expiry_starts_a_fresh_count(app, client):
    create_account(client)
    lock_username(client)
    expire_lock(app)
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(client, csrf_token=csrf, password=WRONG_PASSWORD)
    row = attempt_row(app, "alice")

    assert response.status_code == 200
    assert "Incorrect username or password." in response.get_data(as_text=True)
    assert row["failed_attempts"] == 1
    assert row["locked_until"] is None


def test_lock_message_rounds_partial_minutes_up(app, client):
    create_account(client)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "INSERT INTO login_attempts "
            "(username_normalized, failed_attempts, locked_until) VALUES (%s, %s, %s)",
            ("alice", 5, time.time() + 30),
        )
        connection.commit()
    _page, csrf = fetch_csrf(client, "/login")

    response = submit_login(client, csrf_token=csrf, password=PASSWORD)
    html = response.get_data(as_text=True)

    assert response.status_code == 429
    assert "Try again in 1 minute." in html
    assert 1 <= int(response.headers["Retry-After"]) <= 30


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

def test_logout_requires_post_and_valid_csrf(client):
    create_account(client)
    login(client)

    get_response = client.get("/logout")
    assert get_response.status_code == 405

    bad = client.post("/logout", data={"csrf_token": "not-the-session-token"})
    assert bad.status_code == 400
    assert "session has expired" in bad.get_data(as_text=True)
    assert client.get("/account").status_code == 200


def test_logout_clears_session_and_blocks_account(client):
    create_account(client)
    login(client)
    account = client.get("/account")
    match = CSRF_TOKEN_RE.search(account.get_data(as_text=True))
    assert match is not None
    csrf = match.group(1)

    response = client.post("/logout", data={"csrf_token": csrf})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "user_id" not in session
        assert "username" not in session

    blocked = client.get("/account")
    assert blocked.status_code == 302
    assert blocked.headers["Location"].endswith("/login")
    page = client.get("/login")
    assert "You have signed out." in page.get_data(as_text=True)
