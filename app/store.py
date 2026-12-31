"""Small online store API with server-side security checks.

Rules that the store keeps:

* Prices and stock always come from the products table. The browser never
  sends a price, so a changed page cannot change what an item costs.
* A cart and an order belong to one signed-in user. Every read and write
  filters by the user id from the signed session.
* Checkout runs in one transaction and locks the product rows. Two buyers
  cannot both take the last item.
* POST calls need the CSRF token. All SQL uses parameter markers. Input uses
  an allowlist. Store actions have rate limits.
"""

import re
import time
from datetime import timezone

from flask import Blueprint, jsonify, request

from . import db
from .api import _body, _csrf_error, _csrf_ok, _current_user, _text
from .rate_limit import check_rate_limit
from .security_events import log_event

store_bp = Blueprint("store", __name__, url_prefix="/api/store")

MAX_CART_QUANTITY = 20

# Allowlists for the shipping fields. Each value must match its pattern.
_SHIPPING_RULES = (
    (
        "full_name",
        re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,79}\Z"),
        "Enter your full name with letters and spaces (3 to 80 characters).",
    ),
    (
        "address_line",
        re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,'\-#/]{3,119}\Z"),
        "Enter a street address of 4 to 120 letters, numbers or simple marks.",
    ),
    (
        "city",
        re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,59}\Z"),
        "Enter a city name with letters and spaces.",
    ),
    (
        "postal_code",
        re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-]{1,11}\Z"),
        "Enter a postal code of 3 to 12 letters, numbers, spaces or hyphens.",
    ),
    (
        "country",
        re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,59}\Z"),
        "Enter a country name with letters and spaces.",
    ),
)

_MESSAGE_TOO_MANY = "Too many requests. Wait a moment and try again."


def _too_many():
    response = jsonify(error=_MESSAGE_TOO_MANY)
    response.status_code = 429
    response.headers["Retry-After"] = "60"
    return response


def _product_payload(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "priceCents": row["price_cents"],
        "stock": row["stock"],
        "available": row["stock"] > 0,
    }


def _cart_payload(connection, user_id):
    """Return the signed-in user's cart. Totals are computed on the server."""

    rows = connection.execute(
        "SELECT c.product_id AS id, c.quantity, p.name, p.description, "
        "p.price_cents, p.stock "
        "FROM cart_items c JOIN products p ON p.id = c.product_id "
        "WHERE c.user_id = %s ORDER BY c.id",
        (user_id,),
    ).fetchall()

    items = []
    total_cents = 0
    count = 0
    for row in rows:
        line_total = row["price_cents"] * row["quantity"]
        total_cents += line_total
        count += row["quantity"]
        items.append(
            {
                "productId": row["id"],
                "name": row["name"],
                "description": row["description"],
                "priceCents": row["price_cents"],
                "quantity": row["quantity"],
                "stock": row["stock"],
                "lineTotalCents": line_total,
            }
        )

    return {"items": items, "totalCents": total_cents, "count": count}


def _whole_number(value):
    """Return a plain integer, or None for booleans, text and decimals."""

    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


@store_bp.get("/products")
def products():
    """Return the product list. It is public and safe to cache briefly."""

    rows = db.get_db().execute(
        "SELECT id, name, description, price_cents, stock "
        "FROM products ORDER BY id"
    ).fetchall()
    response = jsonify(products=[_product_payload(row) for row in rows])
    response.headers["Cache-Control"] = "no-store"
    return response


@store_bp.get("/cart")
def get_cart():
    """Return the signed-in user's cart."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to use your cart."), 401
    return jsonify(_cart_payload(connection, user["id"]))


@store_bp.post("/cart")
def set_cart_item():
    """Add a product or set its quantity in the cart."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to use your cart."), 401
    if not _csrf_ok():
        return _csrf_error()

    if not check_rate_limit(connection, f"cart:{user['id']}", 60, 60):
        return _too_many()

    data = _body()
    product_id = _whole_number(data.get("product_id"))
    quantity = _whole_number(data.get("quantity"))
    if product_id is None or product_id < 1:
        return jsonify(error="That product is not available."), 422
    if quantity is None or not 1 <= quantity <= MAX_CART_QUANTITY:
        return (
            jsonify(
                errors={
                    "quantity": (
                        f"Choose a quantity from 1 to {MAX_CART_QUANTITY}."
                    )
                }
            ),
            422,
        )

    product = connection.execute(
        "SELECT id, stock FROM products WHERE id = %s", (product_id,)
    ).fetchone()
    if product is None:
        return jsonify(error="That product is not available."), 404
    if quantity > product["stock"]:
        return (
            jsonify(
                errors={
                    "quantity": f"Only {product['stock']} left in stock."
                }
            ),
            422,
        )

    # The unique pair makes this an update when the item is already there.
    connection.execute(
        "INSERT INTO cart_items (user_id, product_id, quantity) "
        "VALUES (%s, %s, %s) "
        "ON CONFLICT (user_id, product_id) DO UPDATE SET "
        "quantity = EXCLUDED.quantity, updated_at = now()",
        (user["id"], product_id, quantity),
    )
    connection.commit()
    return jsonify(_cart_payload(connection, user["id"]))


@store_bp.post("/cart/remove")
def remove_cart_item():
    """Remove one product from the signed-in user's cart."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to use your cart."), 401
    if not _csrf_ok():
        return _csrf_error()

    product_id = _whole_number(_body().get("product_id"))
    if product_id is None or product_id < 1:
        return jsonify(error="That product is not available."), 422

    # The user id in the WHERE clause stops removal from another cart.
    connection.execute(
        "DELETE FROM cart_items WHERE user_id = %s AND product_id = %s",
        (user["id"], product_id),
    )
    connection.commit()
    return jsonify(_cart_payload(connection, user["id"]))


@store_bp.post("/checkout")
def checkout():
    """Check the shipping form, then place the order in one transaction."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to place an order."), 401
    if not _csrf_ok():
        return _csrf_error()

    if not check_rate_limit(connection, f"checkout:{user['id']}", 10, 300):
        return _too_many()

    data = _body()
    shipping = {}
    errors = {}
    for field, pattern, message in _SHIPPING_RULES:
        value = _text(data, field).strip()
        if pattern.fullmatch(value) is None:
            errors[field] = message
        else:
            shipping[field] = value
    if errors:
        return jsonify(errors=errors), 422

    cart_rows = connection.execute(
        "SELECT product_id, quantity FROM cart_items "
        "WHERE user_id = %s ORDER BY product_id",
        (user["id"],),
    ).fetchall()
    if not cart_rows:
        return (
            jsonify(error="Your cart is empty. Add a product before you check out."),
            422,
        )

    product_ids = [row["product_id"] for row in cart_rows]
    # Lock the product rows until the commit. Another checkout that wants the
    # same products waits, then sees the new stock value.
    product_rows = connection.execute(
        "SELECT id, name, price_cents, stock FROM products "
        "WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
        (product_ids,),
    ).fetchall()
    product_by_id = {row["id"]: row for row in product_rows}

    order_lines = []
    total_cents = 0
    for row in cart_rows:
        product = product_by_id.get(row["product_id"])
        if product is None or product["stock"] < row["quantity"]:
            connection.rollback()
            return (
                jsonify(
                    error=(
                        "Some items are no longer in stock. "
                        "Update your cart and try again."
                    )
                ),
                422,
            )
        line_total = product["price_cents"] * row["quantity"]
        total_cents += line_total
        order_lines.append(
            (
                product["id"],
                product["name"],
                product["price_cents"],
                row["quantity"],
            )
        )

    order_row = connection.execute(
        "INSERT INTO orders "
        "(user_id, total_cents, full_name, address_line, city, postal_code, country) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            user["id"],
            total_cents,
            shipping["full_name"],
            shipping["address_line"],
            shipping["city"],
            shipping["postal_code"],
            shipping["country"],
        ),
    ).fetchone()
    order_id = order_row["id"]

    for product_id, name, price_cents, quantity in order_lines:
        connection.execute(
            "INSERT INTO order_items "
            "(order_id, product_id, product_name, unit_price_cents, quantity) "
            "VALUES (%s, %s, %s, %s, %s)",
            (order_id, product_id, name, price_cents, quantity),
        )
        connection.execute(
            "UPDATE products SET stock = stock - %s WHERE id = %s",
            (quantity, product_id),
        )

    connection.execute(
        "DELETE FROM cart_items WHERE user_id = %s", (user["id"],)
    )
    log_event(
        connection,
        "Order placed",
        user_id=user["id"],
        username=user["username"],
        detail=f"Order #{order_id}, {len(order_lines)} line(s)",
    )
    connection.commit()

    return (
        jsonify(
            message=f"Order #{order_id} placed. Thank you.",
            order={
                "id": order_id,
                "totalCents": total_cents,
                "status": "placed",
            },
            cart={"items": [], "totalCents": 0, "count": 0},
        ),
        201,
    )


@store_bp.get("/orders")
def orders():
    """Return the signed-in user's own orders, newest first."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to see your orders."), 401

    order_rows = connection.execute(
        "SELECT id, total_cents, status, created_at FROM orders "
        "WHERE user_id = %s ORDER BY id DESC",
        (user["id"],),
    ).fetchall()
    if not order_rows:
        return jsonify(orders=[])

    order_ids = [row["id"] for row in order_rows]
    item_rows = connection.execute(
        "SELECT order_id, product_name, unit_price_cents, quantity "
        "FROM order_items WHERE order_id = ANY(%s) ORDER BY id",
        (order_ids,),
    ).fetchall()

    items_by_order = {}
    for row in item_rows:
        items_by_order.setdefault(row["order_id"], []).append(
            {
                "name": row["product_name"],
                "unitPriceCents": row["unit_price_cents"],
                "quantity": row["quantity"],
                "lineTotalCents": row["unit_price_cents"] * row["quantity"],
            }
        )

    return jsonify(
        orders=[
            {
                "id": row["id"],
                "totalCents": row["total_cents"],
                "status": row["status"],
                "createdAt": row["created_at"].astimezone(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "items": items_by_order.get(row["id"], []),
            }
            for row in order_rows
        ]
    )
