"""Focused tests for the environment-based admin dashboard API."""

from app.db import get_db
from conftest import get_csrf, post_json
from test_api import PASSWORD, get_csrf as api_csrf, login, register
from test_store import SHIPPING, add_to_cart, place_order, product_by_name


def admin_login(client, email="admin@example.com", password="Admin-Password-42"):
    csrf = get_csrf(client)
    return post_json(
        client,
        "/api/admin/login",
        {"email": email, "password": password},
        csrf,
    )


def test_admin_api_requires_configured_credentials_and_session(client):
    assert client.get("/api/admin/me").status_code == 503
    assert client.get("/api/admin/users").status_code == 503


def test_admin_login_and_dashboard_features(app, client):
    app.config.update(
        ADMIN_EMAIL="Admin@Example.com",
        ADMIN_PASSWORD="Admin-Password-42",
    )
    assert client.get("/api/admin/users").status_code == 401

    bad = admin_login(client, password="Wrong-Password-99")
    assert bad.status_code == 401

    ok = admin_login(client)
    assert ok.status_code == 200
    assert ok.get_json()["email"] == "Admin@Example.com"

    me = client.get("/api/admin/me")
    assert me.status_code == 200

    summary = client.get("/api/admin/summary")
    assert summary.status_code == 200
    data = summary.get_json()
    assert data["users"] == 0
    assert data["products"] == 6

    # Create, update and delete a product.
    csrf = get_csrf(client)
    created = post_json(
        client,
        "/api/admin/products/save",
        {
            "name": "Admin Test Product",
            "description": "A product made in the admin test.",
            "priceCents": 1234,
            "stock": 4,
        },
        csrf,
    )
    assert created.status_code == 200
    product_id = created.get_json()["id"]

    updated = post_json(
        client,
        "/api/admin/products/save",
        {
            "id": product_id,
            "name": "Admin Test Product",
            "description": "Updated description.",
            "priceCents": 1500,
            "stock": 7,
        },
        csrf,
    )
    assert updated.status_code == 200
    products = client.get("/api/admin/products").get_json()["products"]
    assert any(item["id"] == product_id and item["priceCents"] == 1500 for item in products)

    deleted = post_json(
        client, "/api/admin/products/delete", {"product_id": product_id}, csrf
    )
    assert deleted.status_code == 200

    # Another client registers and orders; admin sees the user/order and can
    # cancel it, restoring product stock.
    user_client = app.test_client()
    register(user_client)
    login(user_client)
    user_csrf = api_csrf(user_client)
    product = product_by_name(user_client, "RFID Blocking Wallet")
    starting_stock = product["stock"]
    add_to_cart(user_client, user_csrf, product["id"], 2)
    placed = place_order(user_client, user_csrf)
    assert placed.status_code == 201
    order_id = placed.get_json()["order"]["id"]

    users = client.get("/api/admin/users?search=alice").get_json()["users"]
    assert len(users) == 1
    user_id = users[0]["id"]
    assert users[0]["orderCount"] == 1
    assert client.get(f"/api/admin/users/{user_id}").status_code == 200

    events = client.get("/api/admin/events?search=Order").get_json()["events"]
    assert any(item["event"] == "Order placed" for item in events)

    cancelled = post_json(
        client,
        "/api/admin/orders/status",
        {"order_id": order_id, "status": "cancelled"},
        csrf,
    )
    assert cancelled.status_code == 200
    with app.app_context():
        stock = get_db().execute(
            "SELECT stock FROM products WHERE id = %s", (product["id"],)
        ).fetchone()["stock"]
    assert stock == starting_stock

    reset = post_json(
        client, "/api/admin/users/reset-mfa", {"user_id": user_id}, csrf
    )
    assert reset.status_code == 200

    removed = post_json(
        client, "/api/admin/users/delete", {"user_id": user_id}, csrf
    )
    assert removed.status_code == 200
    assert client.get("/api/admin/users").get_json()["users"] == []


def test_admin_pending_registration_can_be_deleted(app, client):
    app.config.update(
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD="Admin-Password-42",
    )
    user_client = app.test_client()
    user_csrf = api_csrf(user_client)
    from conftest import new_captcha, TEST_CAPTCHA_CODE

    captcha = new_captcha(user_client, user_csrf, "text")
    pending = post_json(
        user_client,
        "/api/register",
        {
            "username": "pending_user",
            "email": "pending@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
            "captcha_token": captcha["token"],
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        user_csrf,
    )
    assert pending.status_code == 202

    assert admin_login(client).status_code == 200
    rows = client.get("/api/admin/pending").get_json()["pending"]
    assert len(rows) == 1
    csrf = get_csrf(client)
    deleted = post_json(
        client, "/api/admin/pending/delete", {"id": rows[0]["id"]}, csrf
    )
    assert deleted.status_code == 200
    assert client.get("/api/admin/pending").get_json()["pending"] == []
