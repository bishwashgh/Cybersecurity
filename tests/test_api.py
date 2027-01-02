"""Tests for the JSON API used by the separate frontend service."""

from app import captcha as captcha_module
from app.db import get_db
from conftest import (
    TEST_CAPTCHA_CODE,
    last_verification_code,
    verify_last_email,
)

PASSWORD = "Correct-Horse-42"
NEW_PASSWORD = "Silver-River-84"


def get_csrf(client):
    response = client.get("/api/csrf")
    assert response.status_code == 200
    token = response.get_json()["csrfToken"]
    assert token
    return token


def new_captcha(client, csrf, kind="text", previous_token=None):
    response = client.post(
        "/api/captcha/new",
        headers={"X-CSRF-Token": csrf},
        json={"kind": kind, "previous_token": previous_token},
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def post_json(client, path, payload, csrf=None):
    headers = {}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(path, headers=headers, json=payload)


def register(client, username="alice", password=PASSWORD):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    response = post_json(
        client,
        "/api/register",
        {
            "username": username,
            "email": f"{username}@example.com",
            "password": password,
            "confirm_password": password,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf,
    )
    assert response.status_code == 202, response.get_data(as_text=True)
    verify = post_json(
        client,
        "/api/verify-email",
        {"email": f"{username}@example.com", "code": last_verification_code(client)},
        get_csrf(client),
    )
    assert verify.status_code == 201, verify.get_data(as_text=True)
    return verify


def login(client, username="alice", password=PASSWORD):
    csrf = get_csrf(client)
    response = post_json(
        client,
        "/api/login",
        {"username": username, "password": password},
        csrf,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    return response


def test_config_is_public_and_lists_captcha_kinds_and_swipe_sizes(client):
    response = client.get("/api/config")

    assert response.status_code == 200
    data = response.get_json()
    assert data["captchaKinds"] == ["text", "image", "swipe"]
    assert data["maxAttempts"] == 5
    assert data["swipe"]["maxSlide"] == 224
    assert "password" in data["commonPasswords"]


def test_api_cors_allows_the_frontend_origin_only(client, app):
    app.config.update(FRONTEND_ORIGIN="https://frontend.example")

    allowed = client.get(
        "/api/csrf", headers={"Origin": "https://frontend.example"}
    )
    assert allowed.headers["Access-Control-Allow-Origin"] == "https://frontend.example"
    assert allowed.headers["Access-Control-Allow-Credentials"] == "true"
    assert "Origin" in allowed.headers.get("Vary", "")

    other = client.get("/api/csrf", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in other.headers
    assert "Origin" in other.headers.get("Vary", "")

    plain = client.get("/api/csrf")
    assert "Access-Control-Allow-Origin" not in plain.headers

    preflight = client.options(
        "/api/captcha/new",
        headers={
            "Origin": "https://frontend.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["Access-Control-Allow-Origin"] == "https://frontend.example"
    assert preflight.headers["Access-Control-Allow-Credentials"] == "true"
    assert "POST" in preflight.headers["Access-Control-Allow-Methods"]
    assert "X-CSRF-Token" in preflight.headers["Access-Control-Allow-Headers"]


def test_api_cors_allows_custom_frontend_domain(client, app):
    app.config.update(FRONTEND_ORIGIN="https://secure-register-frontend.onrender.com")
    origin = "https://aegisid.bishwasghimire.com.np"

    allowed = client.get("/api/csrf", headers={"Origin": origin})
    assert allowed.headers["Access-Control-Allow-Origin"] == origin
    assert allowed.headers["Access-Control-Allow-Credentials"] == "true"

    preflight = client.options(
        "/api/register",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["Access-Control-Allow-Origin"] == origin


def test_csrf_endpoint_sets_a_session_cookie_and_token(client):
    response = client.get("/api/csrf")

    assert response.status_code == 200
    token = response.get_json()["csrfToken"]
    assert len(token) >= 32
    assert "secure_register_session=" in response.headers.get("Set-Cookie", "")
    assert "no-store" in response.headers["Cache-Control"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_captcha_new_needs_csrf_and_returns_public_fields_only(client):
    missing = client.post("/api/captcha/new", json={"kind": "text"})
    assert missing.status_code == 400
    assert "session has expired" in missing.get_json()["error"]

    csrf = get_csrf(client)
    response = client.post(
        "/api/captcha/new", headers={"X-CSRF-Token": csrf}, json={"kind": "text"}
    )
    data = response.get_json()

    assert response.status_code == 200
    assert data["kind"] == "text"
    assert data["imageUrl"] == f"/captcha/{data['token']}.png"
    assert data["pieceUrl"] is None
    assert "prompt" in data
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)


def test_register_api_creates_an_account_and_rejects_reuse(client, app):
    response = register(client)

    assert response.get_json()["username"] == "alice"
    with app.app_context():
        row = get_db().execute(
            "SELECT username, username_normalized, password_hash FROM users "
            "WHERE username_normalized = %s",
            ("alice",),
        ).fetchone()
    assert row["username"] == "alice"
    assert row["password_hash"].startswith("$argon2id$")
    assert PASSWORD not in row["password_hash"]

    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    duplicate = post_json(
        client,
        "/api/register",
        {
            "username": "alice",
            "email": "alice2@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf,
    )
    assert duplicate.status_code == 422
    assert "already taken" in duplicate.get_json()["errors"]["username"]


def test_register_api_rejects_captcha_from_another_session(app):
    first = app.test_client()
    second = app.test_client()
    csrf_first = get_csrf(first)
    captcha = new_captcha(first, csrf_first, "text")
    csrf_second = get_csrf(second)

    response = post_json(
        second,
        "/api/register",
        {
            "username": "alice",
            "email": "alice@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf_second,
    )

    assert response.status_code == 422
    assert "wrong or has expired" in response.get_json()["errors"]["captcha"]


def test_register_api_requires_csrf_and_does_not_use_up_captcha_on_bad_csrf(client, app):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")

    bad = post_json(
        client,
        "/api/register",
        {
            "username": "alice",
            "email": "alice@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        "wrong-csrf",
    )
    assert bad.status_code == 400

    good = post_json(
        client,
        "/api/register",
        {
            "username": "alice",
            "email": "alice@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf,
    )
    assert good.status_code == 202
    assert verify_last_email(client).status_code == 201


def test_register_api_rejects_wrong_captcha_and_uses_it_up(client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")

    payload = {
        "username": "alice",
        "email": "alice@example.com",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
        "captcha_token": captcha["token"],
        "captcha_answer": "WRONG1",
    }
    first = post_json(client, "/api/register", payload, csrf)
    assert first.status_code == 422
    assert "wrong or has expired" in first.get_json()["errors"]["captcha"]

    payload["captcha_answer"] = TEST_CAPTCHA_CODE
    second = post_json(client, "/api/register", payload, csrf)
    assert second.status_code == 422
    assert "wrong or has expired" in second.get_json()["errors"]["captcha"]


def test_register_api_image_captcha(client, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_image_challenge",
        lambda: ("B", b"\x89PNG\r\n\x1a\nimage", "Which cell shows the star?"),
    )
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "image")
    assert captcha["kind"] == "image"
    assert captcha["prompt"] == "Which cell shows the star?"
    assert client.get(captcha["imageUrl"]).status_code == 200

    response = post_json(
        client,
        "/api/register",
        {
            "username": "carol",
            "email": "carol@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": "b",
        },
        csrf,
    )
    assert response.status_code == 202
    assert verify_last_email(client).status_code == 201


def test_register_api_swipe_captcha_serves_piece_and_accepts_near_position(
    client, monkeypatch
):
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("120", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "swipe")
    assert captcha["kind"] == "swipe"
    assert captcha["pieceUrl"].endswith("/piece.png")
    assert captcha["maxSlide"] == 224
    assert client.get(captcha["imageUrl"]).status_code == 200
    assert client.get(captcha["pieceUrl"]).status_code == 200

    response = post_json(
        client,
        "/api/register",
        {
            "username": "dave",
            "email": "dave@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": "124",
        },
        csrf,
    )
    assert response.status_code == 202
    assert verify_last_email(client).status_code == 201


def test_register_api_returns_field_errors(client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf, "text")
    response = post_json(
        client,
        "/api/register",
        {
            "username": "a",
            "email": "not-an-email",
            "password": "short",
            "confirm_password": "other",
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf,
    )

    assert response.status_code == 422
    errors = response.get_json()["errors"]
    assert "username" in errors
    assert "email" in errors
    assert "password" in errors
    assert "confirm_password" in errors


def test_login_account_and_logout_flow(client):
    register(client)
    assert client.get("/api/account").status_code == 401

    login_response = login(client)
    assert login_response.get_json()["username"] == "alice"

    account = client.get("/api/account")
    assert account.status_code == 200
    data = account.get_json()
    assert data["username"] == "alice"
    assert data["createdAt"].endswith("Z")
    assert len(data["createdAt"]) == 20

    csrf = get_csrf(client)
    logout = post_json(client, "/api/logout", {}, csrf)
    assert logout.status_code == 200
    assert client.get("/api/account").status_code == 401


def test_login_lock_after_five_failures(client):
    register(client)
    csrf = get_csrf(client)
    for _ in range(5):
        response = post_json(
            client,
            "/api/login",
            {"username": "alice", "password": "Wrong-Password-99"},
            csrf,
        )
    assert response.status_code == 429
    assert "Too many failed attempts" in response.get_json()["error"]
    assert int(response.headers["Retry-After"]) > 0

    locked = post_json(
        client,
        "/api/login",
        {"username": "alice", "password": PASSWORD},
        csrf,
    )
    assert locked.status_code == 429


def test_change_password_api_rules_and_success(client):
    register(client)
    login(client)
    csrf = get_csrf(client)

    wrong_current = post_json(
        client,
        "/api/change-password",
        {
            "current_password": "Not-The-Password-1",
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
        csrf,
    )
    assert wrong_current.status_code == 422
    assert "not correct" in wrong_current.get_json()["errors"]["current_password"]

    reuse = post_json(
        client,
        "/api/change-password",
        {
            "current_password": PASSWORD,
            "new_password": PASSWORD,
            "confirm_password": PASSWORD,
        },
        csrf,
    )
    assert reuse.status_code == 422
    assert "last 5 passwords" in reuse.get_json()["errors"]["new_password"]

    changed = post_json(
        client,
        "/api/change-password",
        {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
        csrf,
    )
    assert changed.status_code == 200
    assert client.get("/api/account").status_code == 200

    csrf = get_csrf(client)
    post_json(client, "/api/logout", {}, csrf)
    csrf = get_csrf(client)
    old_login = post_json(
        client, "/api/login", {"username": "alice", "password": PASSWORD}, csrf
    )
    assert old_login.status_code == 401

    new_login = post_json(
        client,
        "/api/login",
        {"username": "alice", "password": NEW_PASSWORD},
        csrf,
    )
    assert new_login.status_code == 200


def test_change_password_needs_a_signed_in_session(client):
    csrf = get_csrf(client)
    response = post_json(
        client,
        "/api/change-password",
        {
            "current_password": PASSWORD,
            "new_password": NEW_PASSWORD,
            "confirm_password": NEW_PASSWORD,
        },
        csrf,
    )
    assert response.status_code == 401


def test_unknown_api_route_returns_json_404(client):
    response = client.get("/api/no-such-route")

    assert response.status_code == 404
    assert response.mimetype == "application/json"
    assert "error" in response.get_json()
