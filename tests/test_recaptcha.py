"""Focused tests for the Google reCAPTCHA v3 registration gate."""

import json

from app import recaptcha
from conftest import get_csrf, post_json, verify_last_email

PASSWORD = "Correct-Horse-42"


class FakeResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, limit=-1):
        return self.body if limit < 0 else self.body[:limit]


def fake_siteverify(app, monkeypatch, payload):
    app.config.update(
        RECAPTCHA_SITE_KEY="public-site-key",
        RECAPTCHA_SECRET_KEY="private-secret-key",
    )
    calls = []

    def fake_urlopen(request, timeout=None):
        calls.append(request)
        return FakeResponse(payload)

    monkeypatch.setattr(recaptcha.urllib.request, "urlopen", fake_urlopen)
    return calls


def register_payload(token):
    return {
        "username": "recaptcha_user",
        "email": "recaptcha@example.com",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
        "captcha_token": token,
    }


def test_config_exposes_recaptcha_site_key(app, client):
    app.config.update(
        RECAPTCHA_SITE_KEY="public-site-key",
        RECAPTCHA_SECRET_KEY="private-secret-key",
    )
    data = client.get("/api/config").get_json()
    assert data["recaptchaSiteKey"] == "public-site-key"
    assert data["recaptchaEnabled"] is True


def test_verify_recaptcha_v3_accepts_high_score_and_register_action(app, monkeypatch):
    calls = fake_siteverify(
        app,
        monkeypatch,
        {"success": True, "score": 0.9, "action": "register"},
    )
    with app.app_context():
        assert recaptcha.verify_recaptcha("good-token", remote_ip="127.0.0.1") is True
    assert len(calls) == 1


def test_verify_recaptcha_v3_rejects_low_score(app, monkeypatch):
    fake_siteverify(
        app,
        monkeypatch,
        {"success": True, "score": 0.2, "action": "register"},
    )
    with app.app_context():
        assert recaptcha.verify_recaptcha("low-score-token", remote_ip="127.0.0.1") is False


def test_verify_recaptcha_v3_rejects_wrong_action(app, monkeypatch):
    fake_siteverify(
        app,
        monkeypatch,
        {"success": True, "score": 0.9, "action": "login"},
    )
    with app.app_context():
        assert recaptcha.verify_recaptcha("wrong-action-token", remote_ip="127.0.0.1") is False


def test_verify_recaptcha_v3_rejects_missing_score(app, monkeypatch):
    # A v2 reply has success but no score. The v3 check must reject it.
    fake_siteverify(app, monkeypatch, {"success": True})
    with app.app_context():
        assert recaptcha.verify_recaptcha("v2-token", remote_ip="127.0.0.1") is False


def test_verify_recaptcha_v3_rejects_failed_check(app, monkeypatch):
    fake_siteverify(
        app,
        monkeypatch,
        {
            "success": False,
            "error-codes": ["invalid-input-response"],
            "score": 0.9,
            "action": "register",
        },
    )
    with app.app_context():
        assert recaptcha.verify_recaptcha("bad-token", remote_ip="127.0.0.1") is False


def test_register_uses_google_recaptcha_when_configured(app, client, monkeypatch):
    app.config.update(
        RECAPTCHA_SITE_KEY="public-site-key",
        RECAPTCHA_SECRET_KEY="private-secret-key",
    )
    monkeypatch.setattr(
        "app.api.verify_recaptcha",
        lambda token, remote_ip=None: token == "good-token",
    )
    csrf = get_csrf(client)

    missing = post_json(client, "/api/register", register_payload(""), csrf)
    assert missing.status_code == 422
    assert "human check" in missing.get_json()["errors"]["captcha"].lower()

    bad = post_json(client, "/api/register", register_payload("bad-token"), csrf)
    assert bad.status_code == 422
    assert "human check failed" in bad.get_json()["errors"]["captcha"].lower()

    good = post_json(client, "/api/register", register_payload("good-token"), csrf)
    assert good.status_code == 202, good.get_data(as_text=True)
    assert verify_last_email(client).status_code == 201
