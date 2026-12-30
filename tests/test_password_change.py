"""Tests for Feature 6: password change and the last-5 reuse rule."""

import logging
from pathlib import Path

import pytest

from app.db import get_db, init_db
from app.passwords import hash_password, verify_password
from conftest import (
    CSRF_TOKEN_RE,
    fetch_registration_form,
    submit_registration,
)

# All six are strong passwords under our own strength rules.
PASSWORDS = [
    "Correct-Horse-42",
    "Silver-River-84",
    "Amber-Valley-71",
    "Copper-Meadow-58",
    "Velvet-Canyon-39",
    "Golden-Harbor-26",
]
PASSWORD = PASSWORDS[0]
NEW_PASSWORD = PASSWORDS[1]
LATER_PASSWORD = PASSWORDS[5]
WRONG_PASSWORD = "Wrong-Current-99"
REUSE_MESSAGE = "Choose a password you have not used in your last 5 passwords."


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


def fetch_change_form(client):
    return fetch_csrf(client, "/account/change-password")


def submit_change(
    client,
    *,
    csrf_token,
    current_password=PASSWORD,
    new_password=NEW_PASSWORD,
    confirm_password=None,
):
    """POST the password change form."""

    if confirm_password is None:
        confirm_password = new_password
    return client.post(
        "/account/change-password",
        data={
            "csrf_token": csrf_token,
            "current_password": current_password,
            "new_password": new_password,
            "confirm_password": confirm_password,
        },
    )


def user_row(app, username="alice"):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM users WHERE username_normalized = ?", (username,)
        ).fetchone()


def history_rows(app, username="alice"):
    """Return history rows newest first for one user."""

    with app.app_context():
        return get_db().execute(
            "SELECT h.* FROM password_history h "
            "JOIN users u ON u.id = h.user_id "
            "WHERE u.username_normalized = ? ORDER BY h.id DESC",
            (username,),
        ).fetchall()


def set_password_history(app, username, passwords):
    """Set the current password and seed history as if changes had happened."""

    with app.app_context():
        connection = get_db()
        user_id = connection.execute(
            "SELECT id FROM users WHERE username_normalized = ?", (username,)
        ).fetchone()["id"]
        connection.execute(
            "DELETE FROM password_history WHERE user_id = ?", (user_id,)
        )
        hashes = [hash_password(password) for password in passwords]
        for password_hash in hashes:
            connection.execute(
                "INSERT INTO password_history (user_id, password_hash) VALUES (?, ?)",
                (user_id, password_hash),
            )
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hashes[-1], user_id),
        )
        connection.commit()


# ---------------------------------------------------------------------------
# History storage
# ---------------------------------------------------------------------------

def test_registration_adds_current_password_hash_to_history(app, client):
    create_account(client)

    user = user_row(app)
    history = history_rows(app)

    assert len(history) == 1
    assert history[0]["password_hash"] == user["password_hash"]
    assert history[0]["password_hash"].startswith("$argon2id$")
    assert verify_password(history[0]["password_hash"], PASSWORD)
    assert PASSWORD not in history[0]["password_hash"]

    raw_database = Path(app.config["DATABASE"]).read_bytes()
    assert PASSWORD.encode("utf-8") not in raw_database


def test_init_db_backfills_history_for_accounts_without_rows(app, client):
    create_account(client)
    with app.app_context():
        connection = get_db()
        connection.execute("DELETE FROM password_history")
        connection.commit()

    with app.app_context():
        init_db()

    history = history_rows(app)
    assert len(history) == 1
    assert history[0]["password_hash"] == user_row(app)["password_hash"]


def test_deleting_user_removes_password_history(app, client):
    create_account(client)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "DELETE FROM users WHERE username_normalized = ?", ("alice",)
        )
        connection.commit()

    assert history_rows(app) == []


# ---------------------------------------------------------------------------
# The form
# ---------------------------------------------------------------------------

def test_change_password_page_requires_login(client):
    response = client.get("/account/change-password")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_account_page_links_to_change_password(client):
    create_account(client)
    login(client)

    page = client.get("/account")
    html = page.get_data(as_text=True)

    assert page.status_code == 200
    assert 'href="/account/change-password"' in html
    assert "Change password" in html


def test_change_password_page_has_fields_and_strength_feedback(client):
    create_account(client)
    login(client)

    response, csrf = fetch_change_form(client)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    for field in ("current_password", "new_password", "confirm_password", "csrf_token"):
        assert f'name="{field}"' in html
    assert csrf in html
    for element_id in (
        "password-strength",
        "strength-fill",
        "strength-label",
        "strength-tips",
        "password-config",
    ):
        assert f'id="{element_id}"' in html
    assert "data-password-strength-input" in html
    assert 'data-username="alice"' in html
    assert "js/password-strength.js" in html
    assert "last 5 passwords" in html
    assert PASSWORD not in html


# ---------------------------------------------------------------------------
# Validation and CSRF
# ---------------------------------------------------------------------------

def test_empty_change_fields_show_messages(app, client):
    create_account(client)
    login(client)
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password="",
        new_password="",
        confirm_password="",
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Enter your current password." in html
    assert "Enter a new password." in html
    assert "Enter your new password again." in html
    assert len(history_rows(app)) == 1


@pytest.mark.parametrize(
    ("new_password", "expected_message"),
    [
        ("password123", "This password is too weak. Avoid common passwords"),
        (
            "Alice-Str0ng-2026!",
            "This password is too weak. Do not use your username",
        ),
        ("short7!", "Password must be at least 8 characters."),
    ],
)
def test_weak_or_short_new_password_is_rejected(
    app, client, new_password, expected_message
):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client, csrf_token=csrf, new_password=new_password
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert expected_message in html
    assert new_password not in html
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_mismatched_new_passwords_are_rejected(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        new_password=NEW_PASSWORD,
        confirm_password="Silver-River-85",
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "The passwords do not match." in html
    assert NEW_PASSWORD not in html
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_wrong_current_password_is_rejected_and_not_reflected(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=WRONG_PASSWORD,
        new_password=NEW_PASSWORD,
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Your current password is not correct." in html
    assert WRONG_PASSWORD not in html
    assert NEW_PASSWORD not in html
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_change_password_needs_valid_csrf(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]

    response = submit_change(client, csrf_token="not-the-session-token")

    assert response.status_code == 400
    assert "session has expired" in response.get_data(as_text=True)
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


# ---------------------------------------------------------------------------
# Successful change and the reuse rule
# ---------------------------------------------------------------------------

def test_successful_change_updates_hash_history_and_login(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    _page, csrf = fetch_change_form(client)

    response = submit_change(client, csrf_token=csrf)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/account")

    page = client.get("/account")
    html = page.get_data(as_text=True)
    assert "Password changed." in html

    user = user_row(app)
    history = history_rows(app)
    assert user["password_hash"] != old_hash
    assert history[0]["password_hash"] == user["password_hash"]
    assert history[1]["password_hash"] == old_hash
    assert len(history) == 2
    assert verify_password(user["password_hash"], NEW_PASSWORD)
    assert not verify_password(user["password_hash"], PASSWORD)

    raw_database = Path(app.config["DATABASE"]).read_bytes()
    assert PASSWORD.encode("utf-8") not in raw_database
    assert NEW_PASSWORD.encode("utf-8") not in raw_database

    # Log out, then check that only the new password works.
    match = CSRF_TOKEN_RE.search(html)
    assert match is not None
    logout = client.post("/logout", data={"csrf_token": match.group(1)})
    assert logout.status_code == 302
    _login_page, login_csrf = fetch_csrf(client, "/login")
    old_login = submit_login(client, csrf_token=login_csrf, password=PASSWORD)
    assert old_login.status_code == 200
    assert "Incorrect username or password." in old_login.get_data(as_text=True)
    new_login = submit_login(
        client, csrf_token=login_csrf, password=NEW_PASSWORD
    )
    assert new_login.status_code == 302
    account = client.get("/account")
    assert "You are signed in as" in account.get_data(as_text=True)


def test_cannot_reuse_current_password(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=PASSWORD,
        new_password=PASSWORD,
        confirm_password=PASSWORD,
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert REUSE_MESSAGE in html
    assert PASSWORD not in html
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_cannot_reuse_previous_password(app, client):
    create_account(client)
    login(client)
    _page, csrf = fetch_change_form(client)
    first = submit_change(
        client, csrf_token=csrf, current_password=PASSWORD, new_password=NEW_PASSWORD
    )
    assert first.status_code == 302

    # The session stays signed in, so the same CSRF token still works.
    second = submit_change(
        client, csrf_token=csrf, current_password=NEW_PASSWORD, new_password=PASSWORD
    )
    html = second.get_data(as_text=True)

    assert second.status_code == 200
    assert REUSE_MESSAGE in html
    assert PASSWORD not in html
    assert verify_password(user_row(app)["password_hash"], NEW_PASSWORD)
    assert len(history_rows(app)) == 2


def test_all_last_five_passwords_are_blocked_then_oldest_is_allowed(app, client):
    create_account(client)
    five = PASSWORDS[:5]
    set_password_history(app, "alice", five)
    login(client, password=five[-1])
    _page, csrf = fetch_change_form(client)

    # Every one of the stored 5 passwords is refused.
    for old_password in five:
        response = submit_change(
            client,
            csrf_token=csrf,
            current_password=five[-1],
            new_password=old_password,
        )
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert REUSE_MESSAGE in html
        assert old_password not in html

    assert verify_password(user_row(app)["password_hash"], five[-1])
    assert len(history_rows(app)) == 5

    # A sixth password is new, so it is accepted.
    sixth = PASSWORDS[5]
    accepted = submit_change(
        client, csrf_token=csrf, current_password=five[-1], new_password=sixth
    )
    assert accepted.status_code == 302
    history = history_rows(app)
    assert len(history) == 5
    assert history[0]["password_hash"] == user_row(app)["password_hash"]
    assert verify_password(history[0]["password_hash"], sixth)
    assert verify_password(history[-1]["password_hash"], PASSWORDS[1])

    # The oldest password has dropped out of the 5 and can be used again.
    reused_oldest = submit_change(
        client, csrf_token=csrf, current_password=sixth, new_password=five[0]
    )
    assert reused_oldest.status_code == 302
    history = history_rows(app)
    assert len(history) == 5
    assert history[0]["password_hash"] == user_row(app)["password_hash"]
    assert verify_password(history[0]["password_hash"], five[0])
    assert verify_password(history[-1]["password_hash"], PASSWORDS[2])


def test_old_account_without_history_still_works_and_keeps_old_password(app, client):
    create_account(client)
    with app.app_context():
        connection = get_db()
        connection.execute("DELETE FROM password_history")
        connection.commit()
    login(client)
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client, csrf_token=csrf, current_password=PASSWORD, new_password=NEW_PASSWORD
    )

    assert response.status_code == 302
    history = history_rows(app)
    assert len(history) == 2
    assert history[0]["password_hash"] == user_row(app)["password_hash"]
    assert verify_password(history[0]["password_hash"], NEW_PASSWORD)
    assert verify_password(history[1]["password_hash"], PASSWORD)


def test_history_is_kept_per_user(app, client):
    create_account(client, username="alice", password=PASSWORD)
    create_account(client, username="bob", password=NEW_PASSWORD)
    login(client, username="alice", password=PASSWORD)
    _page, csrf = fetch_change_form(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=PASSWORD,
        new_password=LATER_PASSWORD,
    )

    assert response.status_code == 302
    alice_history = history_rows(app, "alice")
    bob_history = history_rows(app, "bob")
    assert len(alice_history) == 2
    assert len(bob_history) == 1
    assert bob_history[0]["password_hash"] == user_row(app, "bob")["password_hash"]
    assert verify_password(bob_history[0]["password_hash"], NEW_PASSWORD)


def test_change_password_does_not_log_passwords(app, client, caplog):
    create_account(client)
    login(client)
    _page, csrf = fetch_change_form(client)

    with caplog.at_level(logging.DEBUG):
        wrong = submit_change(
            client,
            csrf_token=csrf,
            current_password=WRONG_PASSWORD,
            new_password=NEW_PASSWORD,
        )
        assert wrong.status_code == 200
        good = submit_change(
            client,
            csrf_token=csrf,
            current_password=PASSWORD,
            new_password=NEW_PASSWORD,
        )
        assert good.status_code == 302

    for secret in (PASSWORD, NEW_PASSWORD, WRONG_PASSWORD):
        assert secret not in caplog.text
