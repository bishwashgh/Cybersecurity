"""Tests for Feature 2: password strength rules, tips and server rejection."""

import pytest

from app.db import get_db
from app.password_strength import (
    COMMON_PASSWORDS,
    evaluate_password,
    find_repeated_run,
    find_sequential_run,
)
from conftest import register


def user_rows(app):
    with app.app_context():
        return get_db().execute("SELECT * FROM users ORDER BY id").fetchall()


# ---------------------------------------------------------------------------
# The algorithm itself
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("password", "username", "expected_level"),
    [
        ("Correct-Horse-42", "alice", "strong"),
        ("Sunflower9", "alice", "medium"),
        ("sunflower", "alice", "weak"),
        ("password123", "alice", "weak"),
        ("P@ssw0rd", "alice", "weak"),
        ("Qwerty12", "alice", "weak"),
        ("Alice-Str0ng-2026!", "alice", "weak"),
        ("Aaa1!bbb", "bob", "weak"),
        ("Abcdefg1!", "alice", "weak"),
        ("Zyx9!wvu8", "alice", "weak"),
    ],
)
def test_strength_levels(password, username, expected_level):
    result = evaluate_password(password, username)
    assert result["level"] == expected_level
    assert result["valid"] is (expected_level != "weak")


def test_repeated_and_sequential_runs_are_found():
    assert find_repeated_run("correct-horse-aaa") == "aaa"
    assert find_repeated_run("Correct-Horse-42") is None
    assert find_sequential_run("MyAbcPass1!") == "abc"
    assert find_sequential_run("Pass321word") == "321"
    assert find_sequential_run("PassCbaWord") == "cba"
    assert find_sequential_run("Correct-Horse-42") is None


def test_tips_explain_how_to_improve_a_medium_password():
    result = evaluate_password("Sunflower9", "alice")
    assert "Use 12 or more characters." in result["tips"]
    assert "Add symbols, such as ! or #." in result["tips"]


def test_strong_password_has_no_tips():
    result = evaluate_password("Correct-Horse-42", "alice")
    assert result["tips"] == []


def test_common_password_has_a_clear_tip():
    result = evaluate_password("password123", "alice")
    joined = " ".join(result["tips"])
    assert "Avoid common passwords" in joined
    assert "password123" not in joined


# ---------------------------------------------------------------------------
# Server-side rejection and acceptance
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("username", "password", "expected_tip"),
    [
        ("alice", "password123", "Avoid common passwords"),
        ("alice", "P@ssw0rd", "Avoid common passwords"),
        ("alice", "Alice-Str0ng-2026!", "Do not use your username"),
        ("alice", "Aaa1!bbb", "Avoid repeated characters"),
        ("alice", "Abcdefg1!", "Avoid sequences"),
        ("alice", "Sunflower", "Use 12 or more characters."),
    ],
)
def test_weak_passwords_are_rejected_on_the_server(
    app, client, username, password, expected_tip
):
    response = register(client, username=username, password=password)
    body = response.get_data(as_text=True)
    error = response.get_json()["errors"]["password"]

    assert response.status_code == 422
    assert "This password is too weak." in error
    assert expected_tip in error
    assert password not in body
    assert user_rows(app) == []


@pytest.mark.parametrize(
    "password",
    ["Sunflower9", "Correct-Horse-42"],
)
def test_medium_and_strong_passwords_are_accepted(app, client, password):
    response = register(client, username="alice", password=password)

    assert response.status_code == 201
    assert len(user_rows(app)) == 1


# ---------------------------------------------------------------------------
# Public configuration for live feedback
# ---------------------------------------------------------------------------


def test_config_uses_the_same_common_password_list(client):
    response = client.get("/api/config")

    assert response.status_code == 200
    assert response.get_json()["commonPasswords"] == sorted(COMMON_PASSWORDS)
