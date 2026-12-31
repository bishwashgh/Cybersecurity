"""JSON API for the separate frontend service.

Every route returns JSON. The browser talks to the frontend service, and the
frontend forwards these calls to this service. A signed session cookie works
exactly as it does for the server-rendered pages. POST routes need the CSRF
token in the ``X-CSRF-Token`` header. The token comes from ``GET /api/csrf``.
"""

import time
from datetime import timezone

import psycopg
from flask import Blueprint, current_app, jsonify, request, session

from . import db
from .captcha import (
    CAPTCHA_KINDS,
    DEFAULT_KIND,
    HEIGHT,
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    SWIPE_HEIGHT,
    SWIPE_MAX_SLIDE,
    SWIPE_PIECE_SIZE,
    SWIPE_PIECE_Y,
    SWIPE_WIDTH,
    WIDTH,
    consume_captcha,
    create_captcha,
)
from .login_lock import (
    clear_failed_attempts,
    format_wait,
    lock_seconds_left,
    lockout_seconds,
    max_failed_attempts,
    record_failed_attempt,
)
from .passwords import hash_password, needs_rehash, verify_password
from .password_history import (
    is_recent_password,
    record_password_change,
    remember_password,
    replace_current_hash,
)
from .password_strength import COMMON_PASSWORDS, MAX_PASSWORD_LENGTH
from .security import csrf_is_valid, get_csrf_token
from .validation import (
    USERNAME_PATTERN,
    validate_password_change,
    validate_registration,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")

INVALID_LOGIN_MESSAGE = "Incorrect username or password."
SESSION_EXPIRED_MESSAGE = "Your session has expired. Reload the page and try again."

# A real Argon2id hash used when the username does not exist, so the reply
# time does not show whether an account exists.
_DUMMY_PASSWORD_HASH = hash_password("Not-A-Real-Password-7x!")


def _secret_key():
    return current_app.config["SECRET_KEY"]


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _text(data, key):
    value = data.get(key, "")
    return value if isinstance(value, str) else ""


def _csrf_ok():
    return csrf_is_valid(request.headers.get("X-CSRF-Token", ""))


def _csrf_error():
    response = jsonify(error=SESSION_EXPIRED_MESSAGE)
    response.status_code = 400
    return response


def _current_user(db_connection):
    """Return the signed-in user row, or None when the session is not valid."""

    user_id = session.get("user_id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        return None

    user = db_connection.execute(
        "SELECT id, username, password_hash, created_at, session_version "
        "FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if user is None:
        session.clear()
        return None

    if session.get("session_version") != user["session_version"]:
        session.clear()
        return None
    return user


def _account_payload(user):
    return {
        "username": user["username"],
        "createdAt": user["created_at"].astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }


def _captcha_payload(token, row):
    kind = row["kind"]
    if kind == "image":
        width, height = IMAGE_WIDTH, IMAGE_HEIGHT
    elif kind == "swipe":
        width, height = SWIPE_WIDTH, SWIPE_HEIGHT
    else:
        width, height = WIDTH, HEIGHT

    return {
        "token": token,
        "kind": kind,
        "prompt": row["prompt"],
        "imageUrl": f"/captcha/{token}.png",
        "pieceUrl": f"/captcha/{token}/piece.png" if kind == "swipe" else None,
        "width": width,
        "height": height,
        "pieceSize": SWIPE_PIECE_SIZE if kind == "swipe" else None,
        "pieceY": SWIPE_PIECE_Y if kind == "swipe" else None,
        "maxSlide": SWIPE_MAX_SLIDE if kind == "swipe" else None,
    }


@api_bp.get("/csrf")
def csrf_token():
    """Return this session's CSRF token and create the session cookie."""

    return jsonify(csrfToken=get_csrf_token())


@api_bp.get("/config")
def public_config():
    """Public settings the frontend needs: password list and CAPTCHA details."""

    return jsonify(
        commonPasswords=sorted(COMMON_PASSWORDS),
        maxAttempts=max_failed_attempts(),
        lockoutText=format_wait(lockout_seconds()),
        captchaKinds=list(CAPTCHA_KINDS),
        swipe={
            "width": SWIPE_WIDTH,
            "height": SWIPE_HEIGHT,
            "pieceSize": SWIPE_PIECE_SIZE,
            "pieceY": SWIPE_PIECE_Y,
            "maxSlide": SWIPE_MAX_SLIDE,
        },
    )


@api_bp.post("/captcha/new")
def new_captcha():
    """Create a fresh text, image-pick or swipe-puzzle CAPTCHA."""

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    previous_token = data.get("previous_token")
    kind = data.get("kind", DEFAULT_KIND)
    if kind not in CAPTCHA_KINDS:
        return jsonify(error="Unknown CAPTCHA type."), 400

    connection = db.get_db()
    try:
        token = create_captcha(
            connection,
            _secret_key(),
            replace_token=previous_token if isinstance(previous_token, str) else None,
            kind=kind,
            owner=get_csrf_token(),
        )
    except ValueError:
        return jsonify(error="Unknown CAPTCHA type."), 400

    row = connection.execute(
        "SELECT kind, prompt FROM captchas WHERE token = %s", (token,)
    ).fetchone()
    response = jsonify(_captcha_payload(token, row))
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.post("/register")
def register():
    """Check the form and the CAPTCHA, then create the account."""

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    username = _text(data, "username")
    password = _text(data, "password")
    confirm_password = _text(data, "confirm_password")
    captcha_token = _text(data, "captcha_token")
    captcha_answer = _text(data, "captcha_answer")

    # 1. Check the CAPTCHA on the server. Even a wrong answer uses it up.
    if not consume_captcha(
        db.get_db(),
        captcha_token,
        captcha_answer,
        _secret_key(),
        owner=get_csrf_token(),
    ):
        return (
            jsonify(
                errors={
                    "captcha": (
                        "That CAPTCHA was wrong or has expired. "
                        "Solve the new challenge."
                    )
                }
            ),
            422,
        )

    # 2. Apply the server-side input rules.
    errors = validate_registration(username, password, confirm_password)
    if errors:
        return jsonify(errors=errors), 422

    clean_username = username.strip()
    normalized_username = clean_username.casefold()
    connection = db.get_db()

    existing = connection.execute(
        "SELECT 1 FROM users WHERE username_normalized = %s",
        (normalized_username,),
    ).fetchone()
    if existing is not None:
        return (
            jsonify(
                errors={
                    "username": "That username is already taken. Choose another one."
                }
            ),
            422,
        )

    password_hash = hash_password(password)
    try:
        row = connection.execute(
            "INSERT INTO users (username, username_normalized, password_hash) "
            "VALUES (%s, %s, %s) RETURNING id",
            (clean_username, normalized_username, password_hash),
        ).fetchone()
        remember_password(connection, row["id"], password_hash)
        connection.commit()
    except psycopg.errors.UniqueViolation:
        connection.rollback()
        return (
            jsonify(
                errors={
                    "username": "That username is already taken. Choose another one."
                }
            ),
            422,
        )

    return (
        jsonify(
            message=f"Account created. Welcome, {clean_username}!",
            username=clean_username,
        ),
        201,
    )


@api_bp.post("/login")
def login():
    """Sign in, with a temporary lock after the configured failed tries."""

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    username = _text(data, "username")
    password = _text(data, "password")

    errors = {}
    if not username.strip():
        errors["username"] = "Enter your username."
    if password == "":
        errors["password"] = "Enter your password."
    if errors:
        return jsonify(errors=errors), 422

    clean_username = username.strip()
    if USERNAME_PATTERN.fullmatch(clean_username) is None:
        return jsonify(error=INVALID_LOGIN_MESSAGE), 401

    username_key = clean_username.casefold()
    connection = db.get_db()
    now = time.time()

    seconds_left = lock_seconds_left(connection, username_key, now)
    if seconds_left:
        response = jsonify(
            error=(
                "Too many failed attempts. "
                f"Try again in {format_wait(seconds_left)}."
            ),
            retryAfter=seconds_left,
        )
        response.status_code = 429
        response.headers["Retry-After"] = str(seconds_left)
        return response

    user = connection.execute(
        "SELECT id, username, password_hash, session_version FROM users "
        "WHERE username_normalized = %s",
        (username_key,),
    ).fetchone()

    if len(password) > MAX_PASSWORD_LENGTH:
        password_ok = False
    elif user is None:
        verify_password(_DUMMY_PASSWORD_HASH, password)
        password_ok = False
    else:
        password_ok = verify_password(user["password_hash"], password)

    if not password_ok:
        locked_for = record_failed_attempt(connection, username_key, now)
        connection.commit()
        if locked_for:
            response = jsonify(
                error=(
                    "Too many failed attempts. "
                    f"Try again in {format_wait(locked_for)}."
                ),
                retryAfter=locked_for,
            )
            response.status_code = 429
            response.headers["Retry-After"] = str(locked_for)
            return response
        return jsonify(error=INVALID_LOGIN_MESSAGE), 401

    if needs_rehash(user["password_hash"]):
        new_hash = hash_password(password)
        connection.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (new_hash, user["id"]),
        )
        replace_current_hash(connection, user["id"], user["password_hash"], new_hash)
    clear_failed_attempts(connection, username_key)
    connection.commit()

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["session_version"] = user["session_version"]
    session.permanent = True
    return jsonify(message="Signed in. Welcome back!", username=user["username"])


@api_bp.post("/logout")
def logout():
    """End the session. POST plus CSRF stops another site logging the user out."""

    if not _csrf_ok():
        return _csrf_error()
    session.clear()
    return jsonify(message="You have signed out.")


@api_bp.get("/account")
def account():
    """Return the signed-in user, or 401 when the session is not valid."""

    user = _current_user(db.get_db())
    if user is None:
        return jsonify(error="Sign in to see your account."), 401
    return jsonify(_account_payload(user))


@api_bp.post("/change-password")
def change_password():
    """Check the current password and reuse rule, then save the new hash."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to change your password."), 401
    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    current_password = _text(data, "current_password")
    new_password = _text(data, "new_password")
    confirm_password = _text(data, "confirm_password")

    errors = validate_password_change(
        user["username"], current_password, new_password, confirm_password
    )
    if errors:
        return jsonify(errors=errors), 422

    if not verify_password(user["password_hash"], current_password):
        return (
            jsonify(errors={"current_password": "Your current password is not correct."}),
            422,
        )

    if is_recent_password(
        connection, user["id"], user["password_hash"], new_password
    ):
        return (
            jsonify(
                errors={
                    "new_password": (
                        "Choose a password you have not used in your last 5 passwords."
                    )
                }
            ),
            422,
        )

    new_hash = hash_password(new_password)
    new_version = user["session_version"] + 1
    connection.execute(
        "UPDATE users SET password_hash = %s, session_version = %s WHERE id = %s",
        (new_hash, new_version, user["id"]),
    )
    record_password_change(connection, user["id"], user["password_hash"], new_hash)
    connection.commit()

    session["session_version"] = new_version
    return jsonify(
        message="Password changed. Use your new password the next time you sign in."
    )
