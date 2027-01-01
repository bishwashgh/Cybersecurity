"""Tests for email verification before account creation."""

import base64
import json
import time

import pytest
from flask import Flask

from app import emails as emails_module
from app.db import get_db
from conftest import (
    TEST_CAPTCHA_CODE,
    get_csrf,
    last_verification_token,
    new_captcha,
    post_json,
    verify_last_email,
)

PASSWORD = "Correct-Horse-42"


def start_registration(
    client,
    username="alice",
    email="alice@example.com",
    password=PASSWORD,
    captcha_answer=TEST_CAPTCHA_CODE,
):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    return post_json(
        client,
        "/api/register",
        {
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": password,
            "captcha_token": captcha["token"],
            "captcha_answer": captcha_answer,
        },
        csrf,
    )


def table_rows(app, table):
    with app.app_context():
        return get_db().execute(
            f"SELECT * FROM {table} ORDER BY id"
        ).fetchall()


def test_registration_sends_link_and_waits_for_verification(app, client):
    response = start_registration(client)

    assert response.status_code == 202
    assert "verification link" in response.get_json()["message"]
    assert table_rows(app, "users") == []
    pending = table_rows(app, "email_verifications")
    assert len(pending) == 1
    assert pending[0]["email"] == "alice@example.com"

    outbox = app.config["TEST_OUTBOX"]
    assert len(outbox) == 1
    assert outbox[0]["to"] == "alice@example.com"
    assert outbox[0]["verify_url"].startswith(
        "http://localhost:5173/verify-email?token="
    )
    token = last_verification_token(client)
    assert token not in pending[0]["token_hash"]
    assert token not in str(pending[0])

    csrf = get_csrf(client)
    verified = post_json(client, "/api/verify-email", {"token": token}, csrf)
    assert verified.status_code == 201, verified.get_data(as_text=True)
    assert verified.get_json()["username"] == "alice"

    users = table_rows(app, "users")
    assert len(users) == 1
    assert users[0]["username"] == "alice"
    assert users[0]["email"] == "alice@example.com"
    assert users[0]["password_hash"].startswith("$argon2id$")
    assert table_rows(app, "email_verifications") == []
    assert len(table_rows(app, "password_history")) == 1

    # The link is single use.
    reused = post_json(client, "/api/verify-email", {"token": token}, csrf)
    assert reused.status_code == 422
    assert len(table_rows(app, "users")) == 1


@pytest.mark.parametrize(
    "email",
    ["", "not-an-email", "alice@", "alice@example", "@example.com"],
)
def test_email_is_required_and_must_be_valid(app, client, email):
    response = start_registration(client, email=email)

    assert response.status_code == 422
    assert "email" in response.get_json()["errors"]
    assert table_rows(app, "email_verifications") == []
    assert app.config["TEST_OUTBOX"] == []


def test_pending_registration_can_be_started_again(app, client):
    first = start_registration(client)
    assert first.status_code == 202
    old_token = last_verification_token(client)

    second = start_registration(client)

    assert second.status_code == 202
    assert "errors" not in second.get_json()
    pending = table_rows(app, "email_verifications")
    assert len(pending) == 1
    assert pending[0]["username"] == "alice"
    assert len(app.config["TEST_OUTBOX"]) == 2
    new_token = last_verification_token(client)
    assert new_token != old_token

    old = post_json(
        client, "/api/verify-email", {"token": old_token}, get_csrf(client)
    )
    assert old.status_code == 422
    new = post_json(
        client, "/api/verify-email", {"token": new_token}, get_csrf(client)
    )
    assert new.status_code == 201
    assert len(table_rows(app, "users")) == 1


@pytest.mark.parametrize(
    ("username", "email"),
    [
        ("bob", "alice@example.com"),
        ("alice", "bob@example.com"),
        ("ALICE", "ALICE@EXAMPLE.COM"),
    ],
)
def test_pending_username_or_email_is_not_rejected(app, client, username, email):
    assert start_registration(client).status_code == 202
    old_token = last_verification_token(client)

    second = start_registration(client, username=username, email=email)

    assert second.status_code == 202
    assert "errors" not in second.get_json()
    pending = table_rows(app, "email_verifications")
    assert len(pending) == 1
    assert pending[0]["username"] == username
    assert pending[0]["email"] == email
    assert len(app.config["TEST_OUTBOX"]) == 2

    old = post_json(
        client, "/api/verify-email", {"token": old_token}, get_csrf(client)
    )
    assert old.status_code == 422
    assert verify_last_email(client).status_code == 201
    assert table_rows(app, "users")[0]["username"] == username


def test_verified_email_is_still_rejected(app, client):
    assert start_registration(client).status_code == 202
    assert verify_last_email(client).status_code == 201

    second = start_registration(client, username="bob", email="alice@example.com")

    assert second.status_code == 422
    assert "already in use" in second.get_json()["errors"]["email"]
    assert len(table_rows(app, "users")) == 1


def test_invalid_and_expired_tokens_do_not_create_an_account(app, client):
    bad = post_json(client, "/api/verify-email", {"token": "wrong"}, get_csrf(client))
    assert bad.status_code == 422
    assert table_rows(app, "users") == []

    assert start_registration(client).status_code == 202
    token = last_verification_token(client)
    with app.app_context():
        connection = get_db()
        connection.execute(
            "UPDATE email_verifications SET expires_at = %s",
            (time.time() - 1,),
        )
        connection.commit()

    expired = post_json(
        client, "/api/verify-email", {"token": token}, get_csrf(client)
    )
    assert expired.status_code == 422
    assert "expired" in expired.get_json()["error"]
    assert table_rows(app, "users") == []
    assert table_rows(app, "email_verifications") == []


def test_resend_creates_a_new_link_and_old_link_stops_working(app, client):
    assert start_registration(client).status_code == 202
    old_token = last_verification_token(client)
    csrf = get_csrf(client)

    resent = post_json(
        client,
        "/api/resend-verification",
        {"email": "alice@example.com"},
        csrf,
    )
    assert resent.status_code == 200
    assert len(app.config["TEST_OUTBOX"]) == 2
    new_token = last_verification_token(client)
    assert new_token != old_token

    old = post_json(client, "/api/verify-email", {"token": old_token}, csrf)
    assert old.status_code == 422

    new = post_json(client, "/api/verify-email", {"token": new_token}, csrf)
    assert new.status_code == 201
    assert len(table_rows(app, "users")) == 1


def test_resend_for_unknown_email_gives_the_same_reply_and_sends_nothing(
    app, client
):
    response = post_json(
        client,
        "/api/resend-verification",
        {"email": "nobody@example.com"},
        get_csrf(client),
    )

    assert response.status_code == 200
    assert app.config["TEST_OUTBOX"] == []


def test_failed_email_send_leaves_no_pending_account(app, client, monkeypatch):
    def fail(*_args, **_kwargs):
        raise emails_module.EmailError("service down")

    monkeypatch.setattr(emails_module, "send_verification_email", fail)

    response = start_registration(client)

    assert response.status_code == 503
    assert "Could not send" in response.get_json()["error"]
    assert table_rows(app, "email_verifications") == []
    assert table_rows(app, "users") == []


def capture_brevo_request(monkeypatch, email_from):
    captured = {}

    class FakeReply:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def fake_urlopen(request, timeout=0):
        captured["url"] = request.full_url
        captured["headers"] = {
            key.lower(): value for key, value in request.header_items()
        }
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeReply()

    monkeypatch.setattr(emails_module.urllib.request, "urlopen", fake_urlopen)
    test_app = Flask("email-test")
    test_app.config.update(
        BREVO_API_KEY="xkeysib-test",
        EMAIL_FROM=email_from,
        FRONTEND_URL="https://example.com",
    )
    with test_app.app_context():
        emails_module.send_verification_email(
            "user@gmail.com",
            "alice",
            "https://example.com/verify-email?token=abc",
        )
    return captured


def test_brevo_request_uses_api_key_and_sender(monkeypatch):
    captured = capture_brevo_request(
        monkeypatch, "AegisID <no-reply@bishwasghimire.com.np>"
    )

    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["headers"]["api-key"] == "xkeysib-test"
    assert captured["payload"]["sender"] == {
        "name": "AegisID",
        "email": "no-reply@bishwasghimire.com.np",
    }
    assert captured["payload"]["to"] == [{"email": "user@gmail.com"}]
    assert "htmlContent" in captured["payload"]
    assert "textContent" in captured["payload"]
    assert "https://example.com/verify-email?token=abc" in captured["payload"][
        "textContent"
    ]
    assert (
        '<img src="cid:aegisid-email-logo.png" alt="AegisID"'
        in captured["payload"]["htmlContent"]
    )
    attachment = captured["payload"]["attachment"][0]
    assert attachment["name"] == "aegisid-email-logo.png"
    assert base64.b64decode(attachment["content"]).startswith(b"\x89PNG")


def test_brevo_replaces_free_email_sender_with_authenticated_domain(monkeypatch):
    captured = capture_brevo_request(monkeypatch, "AegisID <sender@gmail.com>")

    assert captured["payload"]["sender"] == {
        "name": "AegisID",
        "email": "no-reply@bishwasghimire.com.np",
    }


def test_verify_and_resend_need_a_valid_csrf_token(app, client):
    assert start_registration(client).status_code == 202
    token = last_verification_token(client)

    verify = post_json(client, "/api/verify-email", {"token": token}, "wrong")
    assert verify.status_code == 400
    resend = post_json(
        client,
        "/api/resend-verification",
        {"email": "alice@example.com"},
        "wrong",
    )
    assert resend.status_code == 400
    assert table_rows(app, "users") == []
    assert len(app.config["TEST_OUTBOX"]) == 1
