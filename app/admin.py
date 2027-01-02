"""Admin JSON API for the AegisID site.

Admin credentials come from environment variables, never from the database:

    ADMIN_EMAIL
    ADMIN_PASSWORD

The admin session is separate from the normal user account session. All
write routes need the same CSRF token as the rest of the API.
"""

import hmac
from datetime import timezone
from functools import wraps

import psycopg
from flask import Blueprint, current_app, jsonify, request, session

from . import db
from .api import _body, _csrf_error, _csrf_ok, _text, _too_many
from .rate_limit import check_rate_limit
from .security_events import log_event

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")

ORDER_STATUSES = ("placed", "processing", "shipped", "delivered", "cancelled")


def _configured_admin():
    email = (current_app.config.get("ADMIN_EMAIL") or "").strip()
    password = current_app.config.get("ADMIN_PASSWORD") or ""
    return email, password


def _current_admin():
    """Return the signed-in admin email, or None."""

    configured_email, configured_password = _configured_admin()
    if not configured_email or not configured_password:
        return None
    if session.get("admin_authenticated") is not True:
        return None
    saved_email = session.get("admin_email")
    if not isinstance(saved_email, str):
        return None
    if not hmac.compare_digest(
        saved_email.casefold(), configured_email.casefold()
    ):
        return None
    return configured_email


def _admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        configured_email, configured_password = _configured_admin()
        if not configured_email or not configured_password:
            return (
                jsonify(
                    error=(
                        "Admin login is not configured. Set ADMIN_EMAIL and "
                        "ADMIN_PASSWORD on the server."
                    )
                ),
                503,
            )
        if _current_admin() is None:
            return jsonify(error="Admin sign in is required."), 401
        return view(*args, **kwargs)

    return wrapped


def _timestamp(value):
    if value is None:
        return ""
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _whole_number(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _positive_id(data, key):
    value = _whole_number(data.get(key))
    if value is None or value < 1:
        return None
    return value


def _order_items(connection, order_ids):
    if not order_ids:
        return {}
    rows = connection.execute(
        "SELECT order_id, product_name, unit_price_cents, quantity "
        "FROM order_items WHERE order_id = ANY(%s) ORDER BY id",
        (order_ids,),
    ).fetchall()
    items = {}
    for row in rows:
        items.setdefault(row["order_id"], []).append(
            {
                "name": row["product_name"],
                "unitPriceCents": row["unit_price_cents"],
                "quantity": row["quantity"],
                "lineTotalCents": row["unit_price_cents"] * row["quantity"],
            }
        )
    return items


# ---------------------------------------------------------------------------
# Admin session
# ---------------------------------------------------------------------------


@admin_bp.get("/me")
def admin_me():
    configured_email, configured_password = _configured_admin()
    if not configured_email or not configured_password:
        return (
            jsonify(
                error=(
                    "Admin login is not configured. Set ADMIN_EMAIL and "
                    "ADMIN_PASSWORD on the server."
                )
            ),
            503,
        )
    email = _current_admin()
    if email is None:
        return jsonify(error="Admin sign in is required."), 401
    return jsonify(email=email)


@admin_bp.post("/login")
def admin_login():
    if not _csrf_ok():
        return _csrf_error()

    configured_email, configured_password = _configured_admin()
    if not configured_email or not configured_password:
        return (
            jsonify(
                error=(
                    "Admin login is not configured. Set ADMIN_EMAIL and "
                    "ADMIN_PASSWORD on the server."
                )
            ),
            503,
        )

    connection = db.get_db()
    remote = (request.remote_addr or "unknown")[:80]
    if not check_rate_limit(connection, f"admin-login:{remote}", 10, 300):
        return _too_many()

    data = _body()
    email = _text(data, "email").strip()
    password = _text(data, "password")
    email_ok = hmac.compare_digest(
        email.casefold(), configured_email.casefold()
    )
    password_ok = hmac.compare_digest(password, configured_password)
    if not email_ok or not password_ok:
        log_event(
            connection,
            "Failed admin sign-in",
            username=email[:80],
            detail="Wrong email or password",
        )
        connection.commit()
        return jsonify(error="Incorrect admin email or password."), 401

    log_event(
        connection,
        "Admin signed in",
        username=configured_email,
        detail="Environment admin account",
    )
    connection.commit()
    session.clear()
    session["admin_authenticated"] = True
    session["admin_email"] = configured_email
    session.permanent = True
    response = jsonify(
        message="Admin signed in.", email=configured_email
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@admin_bp.post("/logout")
def admin_logout():
    if not _csrf_ok():
        return _csrf_error()
    if _current_admin() is not None:
        session.pop("admin_authenticated", None)
        session.pop("admin_email", None)
        session.modified = True
    return jsonify(message="Admin signed out.")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


@admin_bp.get("/summary")
@_admin_required
def summary():
    connection = db.get_db()
    counts = connection.execute(
        "SELECT "
        "(SELECT count(*) FROM users) AS users, "
        "(SELECT count(*) FROM email_verifications) AS pending, "
        "(SELECT count(*) FROM orders) AS orders, "
        "(SELECT COALESCE(sum(total_cents), 0) FROM orders "
        " WHERE status <> 'cancelled') AS revenue_cents, "
        "(SELECT count(*) FROM products) AS products, "
        "(SELECT count(*) FROM products WHERE stock < 5) AS low_stock, "
        "(SELECT count(*) FROM security_events) AS events"
    ).fetchone()

    order_rows = connection.execute(
        "SELECT o.id, o.total_cents, o.status, o.created_at, "
        "COALESCE(u.username, '') AS username "
        "FROM orders o LEFT JOIN users u ON u.id = o.user_id "
        "ORDER BY o.id DESC LIMIT 5"
    ).fetchall()
    event_rows = connection.execute(
        "SELECT e.id, e.username, e.event, e.detail, e.created_at "
        "FROM security_events e ORDER BY e.id DESC LIMIT 10"
    ).fetchall()

    return jsonify(
        users=counts["users"],
        pendingVerifications=counts["pending"],
        orders=counts["orders"],
        revenueCents=counts["revenue_cents"],
        products=counts["products"],
        lowStock=counts["low_stock"],
        securityEvents=counts["events"],
        recentOrders=[
            {
                "id": row["id"],
                "username": row["username"],
                "totalCents": row["total_cents"],
                "status": row["status"],
                "createdAt": _timestamp(row["created_at"]),
            }
            for row in order_rows
        ],
        recentEvents=[
            {
                "id": row["id"],
                "username": row["username"],
                "event": row["event"],
                "detail": row["detail"],
                "at": _timestamp(row["created_at"]),
            }
            for row in event_rows
        ],
    )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


@admin_bp.get("/users")
@_admin_required
def users():
    connection = db.get_db()
    search = (request.args.get("search") or "").strip()[:80]
    params = []
    where = ""
    if search:
        where = (
            "WHERE u.username ILIKE %s OR "
            "COALESCE(u.email, '') ILIKE %s"
        )
        params = [f"%{search}%", f"%{search}%"]
    rows = connection.execute(
        "SELECT u.id, u.username, u.email, u.mfa_enabled, u.created_at, "
        "(SELECT count(*) FROM orders o WHERE o.user_id = u.id) AS order_count "
        "FROM users u " + where + " ORDER BY u.id DESC LIMIT 200",
        params,
    ).fetchall()
    return jsonify(
        users=[
            {
                "id": row["id"],
                "username": row["username"],
                "email": row["email"] or "",
                "mfaEnabled": bool(row["mfa_enabled"]),
                "orderCount": row["order_count"],
                "createdAt": _timestamp(row["created_at"]),
            }
            for row in rows
        ]
    )


@admin_bp.get("/users/<int:user_id>")
@_admin_required
def user_detail(user_id):
    connection = db.get_db()
    row = connection.execute(
        "SELECT id, username, email, mfa_enabled, created_at "
        "FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if row is None:
        return jsonify(error="That user does not exist."), 404

    orders = connection.execute(
        "SELECT id, total_cents, status, created_at FROM orders "
        "WHERE user_id = %s ORDER BY id DESC LIMIT 100",
        (user_id,),
    ).fetchall()
    events = connection.execute(
        "SELECT event, detail, created_at FROM security_events "
        "WHERE user_id = %s ORDER BY id DESC LIMIT 50",
        (user_id,),
    ).fetchall()
    return jsonify(
        user={
            "id": row["id"],
            "username": row["username"],
            "email": row["email"] or "",
            "mfaEnabled": bool(row["mfa_enabled"]),
            "createdAt": _timestamp(row["created_at"]),
        },
        orders=[
            {
                "id": order["id"],
                "totalCents": order["total_cents"],
                "status": order["status"],
                "createdAt": _timestamp(order["created_at"]),
            }
            for order in orders
        ],
        events=[
            {
                "event": event["event"],
                "detail": event["detail"],
                "at": _timestamp(event["created_at"]),
            }
            for event in events
        ],
    )


@admin_bp.post("/users/delete")
@_admin_required
def delete_user():
    if not _csrf_ok():
        return _csrf_error()
    user_id = _positive_id(_body(), "user_id")
    if user_id is None:
        return jsonify(error="Choose a valid user."), 422
    connection = db.get_db()
    row = connection.execute(
        "SELECT username FROM users WHERE id = %s", (user_id,)
    ).fetchone()
    if row is None:
        return jsonify(error="That user does not exist."), 404
    connection.execute("DELETE FROM users WHERE id = %s", (user_id,))
    log_event(
        connection,
        "Admin deleted user",
        username=row["username"],
        detail=f"User id {user_id}",
    )
    connection.commit()
    return jsonify(message=f"User {row['username']} was deleted.")


@admin_bp.post("/users/reset-mfa")
@_admin_required
def reset_user_mfa():
    if not _csrf_ok():
        return _csrf_error()
    user_id = _positive_id(_body(), "user_id")
    if user_id is None:
        return jsonify(error="Choose a valid user."), 422
    connection = db.get_db()
    row = connection.execute(
        "SELECT username FROM users WHERE id = %s", (user_id,)
    ).fetchone()
    if row is None:
        return jsonify(error="That user does not exist."), 404
    connection.execute(
        "UPDATE users SET mfa_enabled = FALSE, mfa_secret = NULL, "
        "mfa_last_step = NULL, mfa_pending_secret = NULL, "
        "mfa_pending_expires = NULL, session_version = session_version + 1 "
        "WHERE id = %s",
        (user_id,),
    )
    log_event(
        connection,
        "Admin reset MFA",
        username=row["username"],
        detail=f"User id {user_id}",
    )
    connection.commit()
    return jsonify(message=f"Two-factor sign-in was reset for {row['username']}.")


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


def _product_row(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "priceCents": row["price_cents"],
        "stock": row["stock"],
        "available": row["stock"] > 0,
    }


@admin_bp.get("/products")
@_admin_required
def admin_products():
    rows = db.get_db().execute(
        "SELECT id, name, description, price_cents, stock "
        "FROM products ORDER BY id"
    ).fetchall()
    return jsonify(products=[_product_row(row) for row in rows])


@admin_bp.post("/products/save")
@_admin_required
def save_product():
    if not _csrf_ok():
        return _csrf_error()
    data = _body()
    product_id = data.get("id")
    if product_id is not None:
        product_id = _whole_number(product_id)
        if product_id is None or product_id < 1:
            return jsonify(error="Choose a valid product."), 422

    name = _text(data, "name").strip()
    description = _text(data, "description").strip()
    price_cents = _whole_number(data.get("priceCents"))
    stock = _whole_number(data.get("stock"))
    errors = {}
    if not 1 <= len(name) <= 100:
        errors["name"] = "Enter a product name of 1 to 100 characters."
    if not 1 <= len(description) <= 500:
        errors["description"] = "Enter a description of 1 to 500 characters."
    if price_cents is None or not 1 <= price_cents <= 100000000:
        errors["priceCents"] = "Enter a price in cents from 1 to 100000000."
    if stock is None or not 0 <= stock <= 1000000:
        errors["stock"] = "Enter a stock value from 0 to 1000000."
    if errors:
        return jsonify(errors=errors), 422

    connection = db.get_db()
    try:
        if product_id is None:
            row = connection.execute(
                "INSERT INTO products (name, description, price_cents, stock) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (name, description, price_cents, stock),
            ).fetchone()
            detail = "Created"
        else:
            row = connection.execute(
                "UPDATE products SET name = %s, description = %s, "
                "price_cents = %s, stock = %s WHERE id = %s RETURNING id",
                (name, description, price_cents, stock, product_id),
            ).fetchone()
            if row is None:
                connection.rollback()
                return jsonify(error="That product does not exist."), 404
            detail = "Updated"
    except psycopg.errors.UniqueViolation:
        connection.rollback()
        return jsonify(errors={"name": "A product with that name already exists."}), 422

    log_event(
        connection,
        "Admin saved product",
        username=_current_admin() or "",
        detail=f"{detail} product id {row['id']}",
    )
    connection.commit()
    return jsonify(message="Product saved.", id=row["id"])


@admin_bp.post("/products/delete")
@_admin_required
def delete_product():
    if not _csrf_ok():
        return _csrf_error()
    product_id = _positive_id(_body(), "product_id")
    if product_id is None:
        return jsonify(error="Choose a valid product."), 422
    connection = db.get_db()
    row = connection.execute(
        "SELECT name FROM products WHERE id = %s", (product_id,)
    ).fetchone()
    if row is None:
        return jsonify(error="That product does not exist."), 404
    connection.execute("DELETE FROM products WHERE id = %s", (product_id,))
    log_event(
        connection,
        "Admin deleted product",
        username=_current_admin() or "",
        detail=f"Product id {product_id}",
    )
    connection.commit()
    return jsonify(message=f"Product {row['name']} was deleted.")


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


@admin_bp.get("/orders")
@_admin_required
def admin_orders():
    connection = db.get_db()
    rows = connection.execute(
        "SELECT o.id, o.user_id, o.total_cents, o.status, o.created_at, "
        "o.full_name, o.address_line, o.city, o.postal_code, o.country, "
        "COALESCE(u.username, '') AS username, "
        "COALESCE(u.email, '') AS email "
        "FROM orders o LEFT JOIN users u ON u.id = o.user_id "
        "ORDER BY o.id DESC LIMIT 200"
    ).fetchall()
    items = _order_items(connection, [row["id"] for row in rows])
    return jsonify(
        orders=[
            {
                "id": row["id"],
                "userId": row["user_id"],
                "username": row["username"],
                "email": row["email"],
                "totalCents": row["total_cents"],
                "status": row["status"],
                "createdAt": _timestamp(row["created_at"]),
                "shipping": {
                    "fullName": row["full_name"],
                    "addressLine": row["address_line"],
                    "city": row["city"],
                    "postalCode": row["postal_code"],
                    "country": row["country"],
                },
                "items": items.get(row["id"], []),
            }
            for row in rows
        ]
    )


@admin_bp.post("/orders/status")
@_admin_required
def update_order_status():
    if not _csrf_ok():
        return _csrf_error()
    data = _body()
    order_id = _positive_id(data, "order_id")
    status = _text(data, "status").strip().lower()
    if order_id is None:
        return jsonify(error="Choose a valid order."), 422
    if status not in ORDER_STATUSES:
        return jsonify(error="Choose a valid order status."), 422

    connection = db.get_db()
    row = connection.execute(
        "SELECT id, status, user_id FROM orders WHERE id = %s FOR UPDATE",
        (order_id,),
    ).fetchone()
    if row is None:
        connection.rollback()
        return jsonify(error="That order does not exist."), 404
    old_status = row["status"]
    if old_status == status:
        connection.rollback()
        return jsonify(message=f"Order #{order_id} is already {status}.")

    item_rows = connection.execute(
        "SELECT product_id, quantity FROM order_items "
        "WHERE order_id = %s AND product_id IS NOT NULL",
        (order_id,),
    ).fetchall()

    if old_status != "cancelled" and status == "cancelled":
        for item in item_rows:
            connection.execute(
                "UPDATE products SET stock = stock + %s WHERE id = %s",
                (item["quantity"], item["product_id"]),
            )
    elif old_status == "cancelled" and status != "cancelled":
        for item in item_rows:
            product = connection.execute(
                "SELECT stock FROM products WHERE id = %s FOR UPDATE",
                (item["product_id"],),
            ).fetchone()
            if product is None or product["stock"] < item["quantity"]:
                connection.rollback()
                return (
                    jsonify(
                        error=(
                            "Not enough stock to reopen this cancelled order. "
                            "Update the product stock first."
                        )
                    ),
                    422,
                )
        for item in item_rows:
            connection.execute(
                "UPDATE products SET stock = stock - %s WHERE id = %s",
                (item["quantity"], item["product_id"]),
            )

    connection.execute(
        "UPDATE orders SET status = %s WHERE id = %s", (status, order_id)
    )
    log_event(
        connection,
        "Admin changed order status",
        user_id=row["user_id"],
        username=_current_admin() or "",
        detail=f"Order #{order_id}: {old_status} -> {status}",
    )
    connection.commit()
    return jsonify(
        message=f"Order #{order_id} status changed to {status}.",
        status=status,
    )


# ---------------------------------------------------------------------------
# Security events and pending registrations
# ---------------------------------------------------------------------------


@admin_bp.get("/events")
@_admin_required
def admin_events():
    connection = db.get_db()
    search = (request.args.get("search") or "").strip()[:80]
    params = []
    where = ""
    if search:
        where = (
            "WHERE e.username ILIKE %s OR e.event ILIKE %s "
            "OR e.detail ILIKE %s"
        )
        params = [f"%{search}%", f"%{search}%", f"%{search}%"]
    rows = connection.execute(
        "SELECT e.id, e.user_id, e.username, e.event, e.detail, e.created_at "
        "FROM security_events e " + where + " ORDER BY e.id DESC LIMIT 250",
        params,
    ).fetchall()
    return jsonify(
        events=[
            {
                "id": row["id"],
                "userId": row["user_id"],
                "username": row["username"],
                "event": row["event"],
                "detail": row["detail"],
                "at": _timestamp(row["created_at"]),
            }
            for row in rows
        ]
    )


@admin_bp.get("/pending")
@_admin_required
def pending_registrations():
    rows = db.get_db().execute(
        "SELECT id, username, email, expires_at, created_at "
        "FROM email_verifications ORDER BY id DESC LIMIT 200"
    ).fetchall()
    return jsonify(
        pending=[
            {
                "id": row["id"],
                "username": row["username"],
                "email": row["email"],
                "expiresAt": row["expires_at"],
                "createdAt": _timestamp(row["created_at"]),
            }
            for row in rows
        ]
    )


@admin_bp.post("/pending/delete")
@_admin_required
def delete_pending():
    if not _csrf_ok():
        return _csrf_error()
    pending_id = _positive_id(_body(), "id")
    if pending_id is None:
        return jsonify(error="Choose a valid pending registration."), 422
    connection = db.get_db()
    row = connection.execute(
        "SELECT username FROM email_verifications WHERE id = %s",
        (pending_id,),
    ).fetchone()
    if row is None:
        return jsonify(error="That pending registration does not exist."), 404
    connection.execute(
        "DELETE FROM email_verifications WHERE id = %s", (pending_id,)
    )
    log_event(
        connection,
        "Admin deleted pending registration",
        username=row["username"],
        detail=f"Pending id {pending_id}",
    )
    connection.commit()
    return jsonify(message="Pending registration deleted.")
