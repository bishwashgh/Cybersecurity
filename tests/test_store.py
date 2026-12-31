"""Tests for the secure online store API."""

from app.db import get_db
from conftest import database_text
from test_api import PASSWORD, get_csrf, login, post_json, register

SHIPPING = {
    "full_name": "Alice Morgan",
    "address_line": "12 Oak Street",
    "city": "Bristol",
    "postal_code": "BS1 4TX",
    "country": "United Kingdom",
}


def product_list(client):
    response = client.get("/api/store/products")
    assert response.status_code == 200
    return response.get_json()["products"]


def product_by_name(client, name):
    for product in product_list(client):
        if product["name"] == name:
            return product
    raise AssertionError(f"product not found: {name}")


def add_to_cart(client, csrf, product_id, quantity=1):
    return post_json(
        client,
        "/api/store/cart",
        {"product_id": product_id, "quantity": quantity},
        csrf,
    )


def place_order(client, csrf, shipping=None):
    payload = dict(SHIPPING)
    if shipping:
        payload.update(shipping)
    return post_json(client, "/api/store/checkout", payload, csrf)


def test_products_are_public_with_server_prices(client):
    products = product_list(client)
    assert len(products) == 6
    for product in products:
        assert set(product) >= {
            "id",
            "name",
            "description",
            "priceCents",
            "stock",
            "available",
        }
        assert product["priceCents"] > 0
        assert product["stock"] >= 0
    assert product_by_name(client, "AegisID Security Key")["priceCents"] == 4900


def test_cart_and_orders_require_sign_in(client):
    assert client.get("/api/store/cart").status_code == 401
    assert client.get("/api/store/orders").status_code == 401
    csrf = get_csrf(client)
    product = product_list(client)[0]
    assert add_to_cart(client, csrf, product["id"]).status_code == 401
    assert place_order(client, csrf).status_code == 401


def test_cart_needs_csrf_and_uses_server_price(client):
    register(client)
    login(client)
    product = product_by_name(client, "Privacy Screen Filter")

    # No CSRF token: refused.
    assert (
        post_json(
            client,
            "/api/store/cart",
            {"product_id": product["id"], "quantity": 1},
        ).status_code
        == 400
    )

    csrf = get_csrf(client)
    # A changed page sends a fake price. The server ignores it.
    response = post_json(
        client,
        "/api/store/cart",
        {
            "product_id": product["id"],
            "quantity": 2,
            "price_cents": 1,
            "total_cents": 1,
        },
        csrf,
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    cart = response.get_json()
    assert cart["count"] == 2
    assert cart["totalCents"] == product["priceCents"] * 2
    assert cart["items"][0]["priceCents"] == product["priceCents"]
    assert cart["items"][0]["lineTotalCents"] == product["priceCents"] * 2

    # Update the quantity and then remove the item.
    updated = add_to_cart(client, csrf, product["id"], 3)
    assert updated.get_json()["totalCents"] == product["priceCents"] * 3
    removed = post_json(
        client, "/api/store/cart/remove", {"product_id": product["id"]}, csrf
    )
    assert removed.status_code == 200
    assert removed.get_json()["items"] == []


def test_cart_input_validation(client):
    register(client)
    login(client)
    csrf = get_csrf(client)
    product = product_by_name(client, "Webcam Cover (3 pack)")  # stock 60

    for quantity in (0, 21, -1, "2", 1.5, True, None):
        response = add_to_cart(client, csrf, product["id"], quantity)
        assert response.status_code == 422, quantity
        assert "quantity" in response.get_json()["errors"]

    for product_id in ("1", "1 OR 1=1", True, 0, None):
        response = post_json(
            client,
            "/api/store/cart",
            {"product_id": product_id, "quantity": 1},
            csrf,
        )
        assert response.status_code == 422, product_id

    assert add_to_cart(client, csrf, 999999, 1).status_code == 404

    # More than the stock is refused with a clear message.
    token = product_by_name(client, "Hardware Security Token")  # stock 12
    too_many = add_to_cart(client, csrf, token["id"], 13)
    assert too_many.status_code == 422
    assert "left in stock" in too_many.get_json()["errors"]["quantity"]


def test_checkout_validation_allowlist(client):
    register(client)
    login(client)
    csrf = get_csrf(client)

    # Empty cart.
    empty = place_order(client, csrf)
    assert empty.status_code == 422
    assert "cart is empty" in empty.get_json()["error"]

    product = product_list(client)[0]
    add_to_cart(client, csrf, product["id"], 1)

    # Missing CSRF token.
    assert post_json(client, "/api/store/checkout", SHIPPING).status_code == 400

    # Bad shipping values are refused, one message per field.
    bad = place_order(
        client,
        csrf,
        {
            "full_name": "<script>alert(1)</script>",
            "address_line": "' OR '1'='1",
            "city": "B",
            "postal_code": "!",
            "country": "",
        },
    )
    assert bad.status_code == 422
    errors = bad.get_json()["errors"]
    assert set(errors) == {
        "full_name",
        "address_line",
        "city",
        "postal_code",
        "country",
    }


def test_checkout_creates_order_and_lowers_stock(client, app):
    register(client)
    login(client)
    csrf = get_csrf(client)
    product = product_by_name(client, "RFID Blocking Wallet")
    starting_stock = product["stock"]
    add_to_cart(client, csrf, product["id"], 2)

    response = place_order(client, csrf)
    assert response.status_code == 201, response.get_data(as_text=True)
    data = response.get_json()
    order_id = data["order"]["id"]
    assert data["order"]["totalCents"] == product["priceCents"] * 2
    assert data["cart"]["items"] == []

    with app.app_context():
        db = get_db()
        order = db.execute(
            "SELECT user_id, total_cents, full_name, city FROM orders WHERE id = %s",
            (order_id,),
        ).fetchone()
        items = db.execute(
            "SELECT product_name, unit_price_cents, quantity FROM order_items "
            "WHERE order_id = %s",
            (order_id,),
        ).fetchall()
        stock = db.execute(
            "SELECT stock FROM products WHERE id = %s", (product["id"],)
        ).fetchone()["stock"]
        cart_count = db.execute(
            "SELECT count(*) AS n FROM cart_items"
        ).fetchone()["n"]
        event = db.execute(
            "SELECT event, username FROM security_events "
            "WHERE event = 'Order placed' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        db.rollback()

    assert order["total_cents"] == product["priceCents"] * 2
    assert order["full_name"] == "Alice Morgan"
    assert order["city"] == "Bristol"
    assert items[0]["product_name"] == product["name"]
    assert items[0]["unit_price_cents"] == product["priceCents"]
    assert items[0]["quantity"] == 2
    assert stock == starting_stock - 2
    assert cart_count == 0
    assert event["event"] == "Order placed"
    assert event["username"] == "alice"
    assert PASSWORD not in database_text(app)

    orders = client.get("/api/store/orders").get_json()["orders"]
    assert len(orders) == 1
    assert orders[0]["id"] == order_id
    assert orders[0]["status"] == "placed"
    assert orders[0]["totalCents"] == product["priceCents"] * 2
    assert orders[0]["items"][0]["name"] == product["name"]
    assert orders[0]["items"][0]["lineTotalCents"] == product["priceCents"] * 2


def test_one_user_cannot_see_or_change_another_cart_or_order(app):
    alice = app.test_client()
    bob = app.test_client()

    register(alice, username="alice")
    login(alice, username="alice")
    register(bob, username="bobby")
    login(bob, username="bobby")

    product = product_list(alice)[0]
    alice_csrf = get_csrf(alice)
    bob_csrf = get_csrf(bob)

    add_to_cart(alice, alice_csrf, product["id"], 2)
    assert place_order(alice, alice_csrf).status_code == 201

    # Bob has an empty cart and no orders.
    assert bob.get("/api/store/cart").get_json()["items"] == []
    assert bob.get("/api/store/orders").get_json()["orders"] == []

    # Bob cannot remove a product from Alice's cart.
    post_json(
        bob,
        "/api/store/cart/remove",
        {"product_id": product["id"]},
        bob_csrf,
    )
    # Alice's order list still holds only her order.
    orders = alice.get("/api/store/orders").get_json()["orders"]
    assert len(orders) == 1
    assert orders[0]["items"][0]["quantity"] == 2


def test_checkout_blocks_oversell(app):
    alice = app.test_client()
    bob = app.test_client()

    register(alice, username="alice")
    login(alice, username="alice")
    register(bob, username="bobby")
    login(bob, username="bobby")

    token = product_by_name(alice, "Hardware Security Token")  # stock 12
    alice_csrf = get_csrf(alice)
    bob_csrf = get_csrf(bob)

    assert add_to_cart(alice, alice_csrf, token["id"], 12).status_code == 200
    assert add_to_cart(bob, bob_csrf, token["id"], 1).status_code == 200

    assert place_order(alice, alice_csrf).status_code == 201

    # Bob now asks for an item that Alice just bought out.
    bob_order = place_order(bob, bob_csrf)
    assert bob_order.status_code == 422
    assert "no longer in stock" in bob_order.get_json()["error"]

    with app.app_context():
        db = get_db()
        stock = db.execute(
            "SELECT stock FROM products WHERE id = %s", (token["id"],)
        ).fetchone()["stock"]
        order_count = db.execute("SELECT count(*) AS n FROM orders").fetchone()["n"]
        db.rollback()
    assert stock == 0
    assert order_count == 1
    assert bob.get("/api/store/orders").get_json()["orders"] == []


def test_checkout_rate_limit(client):
    register(client)
    login(client)
    csrf = get_csrf(client)

    # An empty cart is refused, but each call still uses one rate slot.
    for _ in range(10):
        assert place_order(client, csrf).status_code == 422
    blocked = place_order(client, csrf)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_account_shows_recent_security_events(client):
    register(client)
    login(client)
    cart = client.get("/api/store/cart")
    assert cart.status_code == 200
    account = client.get("/api/account").get_json()
    events = [item["event"] for item in account["recentActivity"]]
    assert "Signed in" in events
