"""Focused tests for the Google reCAPTCHA registration gate."""

from conftest import get_csrf, post_json, verify_last_email

PASSWORD = "Correct-Horse-42"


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
