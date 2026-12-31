"""Tests for Google Authenticator (TOTP) two-factor sign-in."""

import time

import pyotp

from app import mfa
from app.db import get_db
from conftest import database_text
from test_api import PASSWORD, get_csrf, login, post_json, register


def fixed_now():
    """Return a fixed time just after the current 30-second step.

    Call it after sign-in. It is less than one minute in the future from the
    session cookie time, so the signed session cookie stays valid.
    """

    return float(((int(time.time()) // 30) + 1) * 30 + 5)


def code_at(secret, now):
    step = int(now // mfa.PERIOD_SECONDS)
    return pyotp.TOTP(secret, digits=mfa.DIGITS, interval=mfa.PERIOD_SECONDS).at(
        step * mfa.PERIOD_SECONDS
    )


def setup_secret(client, csrf):
    response = post_json(client, "/api/mfa/setup", {}, csrf)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def enable_mfa(client, csrf, now=None):
    if now is None:
        now = fixed_now()
    secret = setup_secret(client, csrf)["secret"]
    response = post_json(
        client,
        "/api/mfa/enable",
        {"code": code_at(secret, now)},
        csrf,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return secret


def test_totp_unit_replay_and_window():
    secret = "JBSWY3DPEHPK3PXP"
    now = fixed_now()
    code = code_at(secret, now)

    step = mfa.verify_code(secret, code, now=now)
    assert step == int(now // mfa.PERIOD_SECONDS)
    # The same code cannot work again.
    assert mfa.verify_code(secret, code, now=now, last_step=step) is None
    # A wrong code and a bad format fail.
    assert mfa.verify_code(secret, "000000", now=now) is None
    assert mfa.verify_code(secret, "12ab56", now=now) is None
    assert mfa.verify_code(secret, "12345", now=now) is None
    # One step on each side is accepted.
    previous = pyotp.TOTP(secret).at(step * 30 - 30)
    assert mfa.verify_code(secret, previous, now=now) == step - 1


def test_secret_encryption_round_trip():
    secret = mfa.generate_secret()
    token = mfa.encrypt_secret(secret, "test-secret-key")
    assert secret not in token
    assert mfa.decrypt_secret(token, "test-secret-key") == secret
    assert mfa.decrypt_secret(token, "other-key") is None
    assert mfa.decrypt_secret("not-a-token", "test-secret-key") is None


def test_mfa_setup_requires_sign_in_and_csrf(client):
    csrf = get_csrf(client)
    assert post_json(client, "/api/mfa/setup", {}, csrf).status_code == 401

    register(client)
    login(client)
    csrf = get_csrf(client)
    missing = post_json(client, "/api/mfa/setup", {})
    assert missing.status_code == 400
    assert "session has expired" in missing.get_json()["error"]


def test_mfa_enable_login_flow_and_no_plain_secret_in_database(
    client, app, monkeypatch
):
    register(client)
    login(client)
    csrf = get_csrf(client)

    setup = setup_secret(client, csrf)
    secret = setup["secret"]
    assert setup["otpauthUri"].startswith("otpauth://totp/AegisID:alice?")
    assert "secret=" + secret in setup["otpauthUri"]
    assert setup["qrPath"]
    assert setup["qrSize"] > 0
    assert setup["expiresInSeconds"] == 600

    # The pending secret is encrypted in the database and not in any row text.
    with app.app_context():
        row = get_db().execute(
            "SELECT mfa_enabled, mfa_pending_secret FROM users "
            "WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()
    assert row["mfa_enabled"] is False
    assert row["mfa_pending_secret"] is not None
    assert row["mfa_pending_secret"] != secret
    assert secret not in database_text(app)

    # A wrong code does not turn two-factor sign-in on.
    wrong = post_json(client, "/api/mfa/enable", {"code": "000000"}, csrf)
    assert wrong.status_code == 422
    assert "not correct" in wrong.get_json()["error"]

    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)
    code = code_at(secret, now)
    enabled = post_json(client, "/api/mfa/enable", {"code": code}, csrf)
    assert enabled.status_code == 200
    assert code not in database_text(app)
    assert secret not in database_text(app)

    # The account page now says that two-factor sign-in is on.
    account = client.get("/api/account").get_json()
    assert account["mfaEnabled"] is True
    events = [item["event"] for item in account["recentActivity"]]
    assert "Authenticator turned on" in events

    # Setup again is refused while it is already on.
    again = post_json(client, "/api/mfa/setup", {}, csrf)
    assert again.status_code == 409

    # Sign out, then sign in. The password alone gives no session.
    # The enable step used the code for `now`, so use the next time step.
    login_now = now + 30
    monkeypatch.setattr(time, "time", lambda: login_now)
    login_code = code_at(secret, login_now)
    csrf = get_csrf(client)
    post_json(client, "/api/logout", {}, csrf)
    csrf = get_csrf(client)
    first = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    assert first.status_code == 200
    first_data = first.get_json()
    assert first_data["mfaRequired"] is True
    challenge = first_data["challenge"]
    assert challenge
    assert client.get("/api/account").status_code == 401

    # A wrong authenticator code fails and keeps the user signed out.
    wrong_code = post_json(
        client,
        "/api/login/mfa",
        {"challenge": challenge, "code": "000000"},
        csrf,
    )
    assert wrong_code.status_code == 422
    assert client.get("/api/account").status_code == 401

    # The right code signs the user in.
    good = post_json(
        client, "/api/login/mfa", {"challenge": challenge, "code": login_code}, csrf
    )
    assert good.status_code == 200, good.get_data(as_text=True)
    assert client.get("/api/account").status_code == 200

    # The used challenge token no longer works.
    used = post_json(
        client,
        "/api/login/mfa",
        {"challenge": challenge, "code": login_code},
        csrf,
    )
    assert used.status_code in (400, 401)


def test_mfa_code_replay_is_refused(client, app, monkeypatch):
    register(client)
    login(client)
    csrf = get_csrf(client)

    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)
    secret = enable_mfa(client, csrf, now)
    login_now = now + 30
    code = code_at(secret, login_now)
    monkeypatch.setattr(time, "time", lambda: login_now)

    csrf = get_csrf(client)
    post_json(client, "/api/logout", {}, csrf)

    csrf = get_csrf(client)
    first = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    challenge = first.get_json()["challenge"]
    assert (
        post_json(
            client, "/api/login/mfa", {"challenge": challenge, "code": code}, csrf
        ).status_code
        == 200
    )

    # Sign in again at the same moment. The same code must be refused.
    csrf = get_csrf(client)
    post_json(client, "/api/logout", {}, csrf)
    csrf = get_csrf(client)
    second = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    assert second.get_json()["mfaRequired"] is True
    replay = post_json(
        client,
        "/api/login/mfa",
        {"challenge": second.get_json()["challenge"], "code": code},
        csrf,
    )
    assert replay.status_code == 422
    assert client.get("/api/account").status_code == 401

    # After the time step moves on, a new code works.
    monkeypatch.setattr(time, "time", lambda: login_now + 30)
    new_code = code_at(secret, login_now + 30)
    later = post_json(
        client,
        "/api/login/mfa",
        {"challenge": second.get_json()["challenge"], "code": new_code},
        csrf,
    )
    assert later.status_code == 200
    assert client.get("/api/account").status_code == 200


def test_mfa_challenge_locks_after_five_wrong_codes(client, monkeypatch):
    register(client)
    login(client)
    csrf = get_csrf(client)

    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)
    enable_mfa(client, csrf, now)
    monkeypatch.setattr(time, "time", lambda: now + 30)
    csrf = get_csrf(client)
    post_json(client, "/api/logout", {}, csrf)

    csrf = get_csrf(client)
    first = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    challenge = first.get_json()["challenge"]

    response = None
    for _ in range(5):
        response = post_json(
            client,
            "/api/login/mfa",
            {"challenge": challenge, "code": "000000"},
            csrf,
        )
    assert response.status_code == 429
    assert "Too many wrong codes" in response.get_json()["error"]
    assert client.get("/api/account").status_code == 401


def test_mfa_setup_expires_after_ten_minutes(client, monkeypatch):
    register(client)
    login(client)
    csrf = get_csrf(client)
    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)

    secret = setup_secret(client, csrf)["secret"]
    later = now + 601
    monkeypatch.setattr(time, "time", lambda: later)
    code = code_at(secret, later)
    response = post_json(client, "/api/mfa/enable", {"code": code}, csrf)
    assert response.status_code == 422
    assert "expired" in response.get_json()["error"]


def test_mfa_disable_needs_password_and_code(client, app, monkeypatch):
    register(client)
    login(client)
    csrf = get_csrf(client)

    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)
    secret = enable_mfa(client, csrf, now)
    code = code_at(secret, now)

    wrong_password = post_json(
        client,
        "/api/mfa/disable",
        {"password": "Wrong-Password-99", "code": code},
        csrf,
    )
    assert wrong_password.status_code == 422
    assert wrong_password.get_json()["error"] == "Your password or code is not correct."

    wrong_code = post_json(
        client,
        "/api/mfa/disable",
        {"password": PASSWORD, "code": "000000"},
        csrf,
    )
    assert wrong_code.status_code == 422

    # Still on after the failures.
    assert client.get("/api/account").get_json()["mfaEnabled"] is True

    monkeypatch.setattr(time, "time", lambda: now + 30)
    new_code = code_at(secret, now + 30)
    disabled = post_json(
        client,
        "/api/mfa/disable",
        {"password": PASSWORD, "code": new_code},
        csrf,
    )
    assert disabled.status_code == 200
    assert client.get("/api/account").get_json()["mfaEnabled"] is False

    with app.app_context():
        row = get_db().execute(
            "SELECT mfa_enabled, mfa_secret FROM users "
            "WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()
    assert row["mfa_enabled"] is False
    assert row["mfa_secret"] is None


def test_mfa_cannot_be_skipped_without_authenticator_code(client, app, monkeypatch):
    register(client)
    login(client)
    csrf = get_csrf(client)

    now = fixed_now()
    monkeypatch.setattr(time, "time", lambda: now)
    enable_mfa(client, csrf, now)

    # The removed old form page must not accept a password-only sign-in.
    other = app.test_client()
    assert other.post(
        "/login",
        data={"username": "alice", "password": PASSWORD},
    ).status_code == 404

    other_csrf = get_csrf(other)
    response = post_json(
        other,
        "/api/login",
        {"username": "alice", "password": PASSWORD},
        other_csrf,
    )
    assert response.status_code == 200
    assert response.get_json()["mfaRequired"] is True
    assert other.get("/api/account").status_code == 401
