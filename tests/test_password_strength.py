"""Tests for Feature 2: password strength rules, tips and server rejection."""

import json
import re

import pytest

from app.db import get_db
from app.password_strength import (
    COMMON_PASSWORDS,
    evaluate_password,
    find_repeated_run,
    find_sequential_run,
)
from conftest import fetch_registration_form, submit_registration

PASSWORD_CONFIG_RE = re.compile(
    r'<script id="password-config" type="application/json">(.*?)</script>',
    re.DOTALL,
)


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
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client,
        captcha_token=token,
        csrf_token=csrf,
        username=username,
        password=password,
    )
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "This password is too weak." in html
    assert expected_tip in html
    assert password not in html
    assert user_rows(app) == []


@pytest.mark.parametrize(
    "password",
    ["Sunflower9", "Correct-Horse-42"],
)
def test_medium_and_strong_passwords_are_accepted(app, client, password):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client,
        captcha_token=token,
        csrf_token=csrf,
        username="alice",
        password=password,
    )

    assert response.status_code == 302
    assert len(user_rows(app)) == 1


# ---------------------------------------------------------------------------
# Live feedback in the page
# ---------------------------------------------------------------------------

def test_page_has_live_strength_feedback_elements(client):
    response, _captcha_token, _csrf = fetch_registration_form(client)
    html = response.get_data(as_text=True)

    assert 'id="password-strength"' in html
    assert 'id="strength-fill"' in html
    assert 'id="strength-label"' in html
    assert 'id="strength-tips"' in html
    assert "js/password-strength.js" in html


def test_page_config_uses_the_same_common_password_list(client):
    response, _captcha_token, _csrf = fetch_registration_form(client)
    html = response.get_data(as_text=True)
    match = PASSWORD_CONFIG_RE.search(html)

    assert match is not None
    config = json.loads(match.group(1))
    assert config["commonPasswords"] == sorted(COMMON_PASSWORDS)
