"""Tests for Feature 6: password change and the last-5 reuse rule."""

import logging

import pytest

from app.db import get_db, init_db
from app.passwords import hash_password, verify_password
from conftest import (
    create_account,
    database_text,
    get_csrf,
    login,
    post_json,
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


def submit_change(
    client,
    *,
    csrf_token,
    current_password=PASSWORD,
    new_password=NEW_PASSWORD,
    confirm_password=None,
):
    """POST the password change JSON body."""

    if confirm_password is None:
        confirm_password = new_password
    return post_json(
        client,
        "/api/change-password",
        {
            "current_password": current_password,
            "new_password": new_password,
            "confirm_password": confirm_password,
        },
        csrf_token,
    )


def user_row(app, username="alice"):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM users WHERE username_normalized = %s", (username,)
        ).fetchone()


def history_rows(app, username="alice"):
    """Return history rows newest first for one user."""

    with app.app_context():
        return get_db().execute(
            "SELECT h.* FROM password_history h "
            "JOIN users u ON u.id = h.user_id "
            "WHERE u.username_normalized = %s ORDER BY h.id DESC",
            (username,),
        ).fetchall()


def set_password_history(app, username, passwords):
    """Set the current password and seed history as if changes had happened."""

    with app.app_context():
        connection = get_db()
        user_id = connection.execute(
            "SELECT id FROM users WHERE username_normalized = %s", (username,)
        ).fetchone()["id"]
        connection.execute(
            "DELETE FROM password_history WHERE user_id = %s", (user_id,)
        )
        hashes = [hash_password(password) for password in passwords]
        for password_hash in hashes:
            connection.execute(
                "INSERT INTO password_history (user_id, password_hash) VALUES (%s, %s)",
                (user_id, password_hash),
            )
        connection.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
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

    assert PASSWORD not in database_text(app)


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
            "DELETE FROM users WHERE username_normalized = %s", ("alice",)
        )
        connection.commit()

    assert history_rows(app) == []


# ---------------------------------------------------------------------------
# Sign-in requirement
# ---------------------------------------------------------------------------


def test_change_password_requires_login(client):
    csrf = get_csrf(client)
    response = submit_change(client, csrf_token=csrf)

    assert response.status_code == 401
    assert "Sign in" in response.get_json()["error"]


# ---------------------------------------------------------------------------
# Validation and CSRF
# ---------------------------------------------------------------------------


def test_empty_change_fields_show_messages(app, client):
    create_account(client)
    login(client)
    csrf = get_csrf(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password="",
        new_password="",
        confirm_password="",
    )
    errors = response.get_json()["errors"]

    assert response.status_code == 422
    assert errors["current_password"] == "Enter your current password."
    assert errors["new_password"] == "Enter a new password."
    assert errors["confirm_password"] == "Enter your new password again."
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
    csrf = get_csrf(client)

    response = submit_change(client, csrf_token=csrf, new_password=new_password)
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert expected_message in response.get_json()["errors"]["new_password"]
    assert new_password not in body
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_mismatched_new_passwords_are_rejected(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    csrf = get_csrf(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        new_password=NEW_PASSWORD,
        confirm_password="Silver-River-85",
    )
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert "The passwords do not match." in response.get_json()["errors"]["confirm_password"]
    assert NEW_PASSWORD not in body
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_wrong_current_password_is_rejected_and_not_reflected(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    csrf = get_csrf(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=WRONG_PASSWORD,
        new_password=NEW_PASSWORD,
    )
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert "Your current password is not correct." in response.get_json()["errors"]["current_password"]
    assert WRONG_PASSWORD not in body
    assert NEW_PASSWORD not in body
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_change_password_needs_valid_csrf(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]

    response = submit_change(client, csrf_token="not-the-session-token")

    assert response.status_code == 400
    assert "session has expired" in response.get_json()["error"]
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


# ---------------------------------------------------------------------------
# Successful change and the reuse rule
# ---------------------------------------------------------------------------


def test_successful_change_updates_hash_history_and_login(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    csrf = get_csrf(client)

    response = submit_change(client, csrf_token=csrf)

    assert response.status_code == 200
    assert "Password changed." in response.get_json()["message"]

    account = client.get("/api/account")
    assert account.status_code == 200

    user = user_row(app)
    history = history_rows(app)
    assert user["password_hash"] != old_hash
    assert history[0]["password_hash"] == user["password_hash"]
    assert history[1]["password_hash"] == old_hash
    assert len(history) == 2
    assert verify_password(user["password_hash"], NEW_PASSWORD)
    assert not verify_password(user["password_hash"], PASSWORD)

    stored_text = database_text(app)
    assert PASSWORD not in stored_text
    assert NEW_PASSWORD not in stored_text

    # Log out, then check that only the new password works.
    csrf = get_csrf(client)
    logout = post_json(client, "/api/logout", {}, csrf)
    assert logout.status_code == 200
    csrf = get_csrf(client)
    old_login = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    assert old_login.status_code == 401
    assert "Incorrect username or password." in old_login.get_json()["error"]
    new_login = post_json(
        client, "/api/login", {"username": "alice", "password": NEW_PASSWORD}, csrf
    )
    assert new_login.status_code == 200
    account = client.get("/api/account")
    assert account.get_json()["username"] == "alice"


def test_cannot_reuse_current_password(app, client):
    create_account(client)
    login(client)
    old_hash = user_row(app)["password_hash"]
    csrf = get_csrf(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=PASSWORD,
        new_password=PASSWORD,
        confirm_password=PASSWORD,
    )
    body = response.get_data(as_text=True)

    assert response.status_code == 422
    assert REUSE_MESSAGE in response.get_json()["errors"]["new_password"]
    assert PASSWORD not in body
    assert user_row(app)["password_hash"] == old_hash
    assert len(history_rows(app)) == 1


def test_cannot_reuse_previous_password(app, client):
    create_account(client)
    login(client)
    csrf = get_csrf(client)
    first = submit_change(
        client, csrf_token=csrf, current_password=PASSWORD, new_password=NEW_PASSWORD
    )
    assert first.status_code == 200

    # The session stays signed in, so the same CSRF token still works.
    second = submit_change(
        client, csrf_token=csrf, current_password=NEW_PASSWORD, new_password=PASSWORD
    )
    body = second.get_data(as_text=True)

    assert second.status_code == 422
    assert REUSE_MESSAGE in second.get_json()["errors"]["new_password"]
    assert PASSWORD not in body
    assert verify_password(user_row(app)["password_hash"], NEW_PASSWORD)
    assert len(history_rows(app)) == 2


def test_all_last_five_passwords_are_blocked_then_oldest_is_allowed(app, client):
    create_account(client)
    five = PASSWORDS[:5]
    set_password_history(app, "alice", five)
    login(client, password=five[-1])
    csrf = get_csrf(client)

    # Every one of the stored 5 passwords is refused.
    for old_password in five:
        response = submit_change(
            client,
            csrf_token=csrf,
            current_password=five[-1],
            new_password=old_password,
        )
        body = response.get_data(as_text=True)
        assert response.status_code == 422
        assert REUSE_MESSAGE in response.get_json()["errors"]["new_password"]
        assert old_password not in body

    assert verify_password(user_row(app)["password_hash"], five[-1])
    assert len(history_rows(app)) == 5

    # A sixth password is new, so it is accepted.
    sixth = PASSWORDS[5]
    accepted = submit_change(
        client, csrf_token=csrf, current_password=five[-1], new_password=sixth
    )
    assert accepted.status_code == 200
    history = history_rows(app)
    assert len(history) == 5
    assert history[0]["password_hash"] == user_row(app)["password_hash"]
    assert verify_password(history[0]["password_hash"], sixth)
    assert verify_password(history[-1]["password_hash"], PASSWORDS[1])

    # The oldest password has dropped out of the 5 and can be used again.
    reused_oldest = submit_change(
        client, csrf_token=csrf, current_password=sixth, new_password=five[0]
    )
    assert reused_oldest.status_code == 200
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
    csrf = get_csrf(client)

    response = submit_change(
        client, csrf_token=csrf, current_password=PASSWORD, new_password=NEW_PASSWORD
    )

    assert response.status_code == 200
    history = history_rows(app)
    assert len(history) == 2
    assert history[0]["password_hash"] == user_row(app)["password_hash"]
    assert verify_password(history[0]["password_hash"], NEW_PASSWORD)
    assert verify_password(history[1]["password_hash"], PASSWORD)


def test_history_is_kept_per_user(app, client):
    create_account(client, username="alice", password=PASSWORD)
    create_account(client, username="bob", password=NEW_PASSWORD)
    login(client, username="alice", password=PASSWORD)
    csrf = get_csrf(client)

    response = submit_change(
        client,
        csrf_token=csrf,
        current_password=PASSWORD,
        new_password=LATER_PASSWORD,
    )

    assert response.status_code == 200
    alice_history = history_rows(app, "alice")
    bob_history = history_rows(app, "bob")
    assert len(alice_history) == 2
    assert len(bob_history) == 1
    assert bob_history[0]["password_hash"] == user_row(app, "bob")["password_hash"]
    assert verify_password(bob_history[0]["password_hash"], NEW_PASSWORD)


def test_change_password_does_not_log_passwords(app, client, caplog):
    create_account(client)
    login(client)
    csrf = get_csrf(client)

    with caplog.at_level(logging.DEBUG):
        wrong = submit_change(
            client,
            csrf_token=csrf,
            current_password=WRONG_PASSWORD,
            new_password=NEW_PASSWORD,
        )
        assert wrong.status_code == 422
        good = submit_change(
            client,
            csrf_token=csrf,
            current_password=PASSWORD,
            new_password=NEW_PASSWORD,
        )
        assert good.status_code == 200

    for secret in (PASSWORD, NEW_PASSWORD, WRONG_PASSWORD):
        assert secret not in caplog.text
