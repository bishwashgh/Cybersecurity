"""JSON API for the separate frontend service.

Every route returns JSON. The browser talks to the frontend service, and the
frontend forwards these calls to this service. A signed session cookie works
exactly as it does for the server-rendered pages. POST routes need the CSRF
token in the ``X-CSRF-Token`` header. The token comes from ``GET /api/csrf``.
"""

import hmac
import secrets
import time
from datetime import timezone

import psycopg
from flask import Blueprint, current_app, jsonify, request, session

from . import db, emails, mfa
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
from .passwords import (
    hash_password,
    needs_rehash,
    verify_dummy_password,
    verify_password,
)
from .password_history import (
    is_recent_password,
    record_password_change,
    remember_password,
    replace_current_hash,
)
from .password_strength import COMMON_PASSWORDS, MAX_PASSWORD_LENGTH
from .rate_limit import check_rate_limit
from .recaptcha import recaptcha_configured, verify_recaptcha
from .security import csrf_is_valid, get_csrf_token
from .security_events import log_event, recent_events
from .validation import (
    USERNAME_PATTERN,
    validate_email,
    validate_password_change,
    validate_registration,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")

INVALID_LOGIN_MESSAGE = "Incorrect username or password."
SESSION_EXPIRED_MESSAGE = "Your session has expired. Reload the page and try again."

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
        "SELECT id, username, email, password_hash, created_at, session_version, "
        "mfa_enabled, mfa_secret, mfa_pending_secret, mfa_pending_expires, "
        "mfa_last_step FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if user is None:
        session.clear()
        return None

    if session.get("session_version") != user["session_version"]:
        session.clear()
        return None
    return user


def _account_payload(user, activity=None):
    return {
        "username": user["username"],
        "email": user["email"] or "",
        "createdAt": user["created_at"].astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "mfaEnabled": bool(user["mfa_enabled"]),
        "recentActivity": activity or [],
    }


def _too_many():
    """Return the shared rate-limit reply with HTTP 429."""

    response = jsonify(error="Too many requests. Wait a moment and try again.")
    response.status_code = 429
    response.headers["Retry-After"] = "60"
    return response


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
        recaptchaSiteKey=(current_app.config.get("RECAPTCHA_SITE_KEY") or "").strip(),
        recaptchaEnabled=recaptcha_configured(),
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
    """Check the form and CAPTCHA, then send a verification code.

    No account is created yet. The account is created only when the user
    enters the code from the email.
    """

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    username = _text(data, "username")
    email = _text(data, "email")
    password = _text(data, "password")
    confirm_password = _text(data, "confirm_password")
    captcha_token = _text(data, "captcha_token") or _text(
        data, "recaptcha_token"
    )
    captcha_answer = _text(data, "captcha_answer")

    # 1. Check the human verification on the server. When Google reCAPTCHA
    # keys are configured, verify that token with Google. Without keys (local
    # development and the old test suite), keep the built-in fallback.
    if recaptcha_configured():
        if not captcha_token:
            return (
                jsonify(
                    errors={
                        "captcha": "Complete the human check before you continue."
                    }
                ),
                422,
            )
        if not verify_recaptcha(captcha_token, request.remote_addr):
            return (
                jsonify(
                    errors={
                        "captcha": (
                            "The human check failed. Complete it again and "
                            "try again."
                        )
                    }
                ),
                422,
            )
    elif not consume_captcha(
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
    errors = validate_registration(username, email, password, confirm_password)
    if errors:
        return jsonify(errors=errors), 422

    clean_username = username.strip()
    normalized_username = clean_username.casefold()
    clean_email = email.strip()
    normalized_email = clean_email.casefold()
    connection = db.get_db()

    duplicate_errors = {}
    username_taken = connection.execute(
        "SELECT 1 FROM users WHERE username_normalized = %s",
        (normalized_username,),
    ).fetchone()
    if username_taken is not None:
        duplicate_errors["username"] = (
            "That username is already taken. Choose another one."
        )
    email_taken = connection.execute(
        "SELECT 1 FROM users WHERE email_normalized = %s",
        (normalized_email,),
    ).fetchone()
    if email_taken is not None:
        duplicate_errors["email"] = (
            "That email address is already in use. Use another one."
        )
    if duplicate_errors:
        return jsonify(errors=duplicate_errors), 422

    password_hash = hash_password(password)
    code = emails.generate_verification_code()
    now = time.time()
    try:
        connection.execute(
            "DELETE FROM email_verifications WHERE expires_at <= %s", (now,)
        )
        connection.execute(
            "DELETE FROM email_verifications "
            "WHERE username_normalized = %s OR email_normalized = %s",
            (normalized_username, normalized_email),
        )
        connection.execute(
            "INSERT INTO email_verifications ("
            "username, username_normalized, email, email_normalized, "
            "password_hash, token_hash, expires_at"
            ") VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                clean_username,
                normalized_username,
                clean_email,
                normalized_email,
                password_hash,
                emails.verification_code_hash(
                    normalized_email, code, _secret_key()
                ),
                now + emails.VERIFICATION_TTL_SECONDS,
            ),
        )
    except psycopg.errors.UniqueViolation:
        connection.rollback()
        return (
            jsonify(
                errors={
                    "username": (
                        "That username or email is already in use. "
                        "Choose another one."
                    )
                }
            ),
            422,
        )

    try:
        emails.send_verification_email(clean_email, clean_username, code)
    except emails.EmailError as error:
        connection.rollback()
        return (
            jsonify(
                error=(
                    f"Could not send the verification email. {error} "
                    "Try again in a moment."
                )
            ),
            503,
        )

    log_event(
        connection,
        "Verification code sent",
        username=clean_username,
    )
    connection.commit()
    response = jsonify(
        message=(
            f"Check {clean_email} for the 6-digit verification code. "
            "Enter the code to create your account."
        ),
        email=clean_email,
    )
    response.status_code = 202
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.post("/verify-email")
def verify_email():
    """Create the account when the emailed 6-digit code is valid."""

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    email = _text(data, "email")
    code = _text(data, "code").strip()
    email_error = validate_email(email)
    if email_error:
        return jsonify(errors={"email": email_error}), 422
    if len(code) != 6 or not code.isdigit():
        return jsonify(errors={"code": "Enter the 6-digit code."}), 422

    clean_email = email.strip()
    normalized_email = clean_email.casefold()
    connection = db.get_db()
    now = time.time()
    limit_key = emails.verification_code_hash(
        normalized_email, "verify-limit", _secret_key()
    )
    if not check_rate_limit(
        connection, f"verify-email:{limit_key}", 10, 600, now
    ):
        return _too_many()

    row = connection.execute(
        "SELECT id, username, username_normalized, email, "
        "email_normalized, password_hash, token_hash, expires_at "
        "FROM email_verifications WHERE email_normalized = %s",
        (normalized_email,),
    ).fetchone()
    expected = emails.verification_code_hash(
        normalized_email, code, _secret_key()
    )
    if row is None or not hmac.compare_digest(row["token_hash"], expected):
        return (
            jsonify(
                error=(
                    "That code is not correct or was already used. "
                    "Check the email and try again."
                )
            ),
            422,
        )
    if row["expires_at"] <= now:
        connection.execute(
            "DELETE FROM email_verifications WHERE id = %s", (row["id"],)
        )
        connection.commit()
        return (
            jsonify(
                error=(
                    "This verification code has expired. "
                    "Request a new code."
                )
            ),
            422,
        )

    username_taken = connection.execute(
        "SELECT 1 FROM users WHERE username_normalized = %s "
        "OR email_normalized = %s LIMIT 1",
        (row["username_normalized"], row["email_normalized"]),
    ).fetchone()
    if username_taken is not None:
        connection.execute(
            "DELETE FROM email_verifications WHERE id = %s", (row["id"],)
        )
        connection.commit()
        return (
            jsonify(
                error=(
                    "That username or email address is already in use. "
                    "Choose another one."
                )
            ),
            422,
        )

    try:
        user = connection.execute(
            "INSERT INTO users ("
            "username, username_normalized, email, email_normalized, password_hash"
            ") VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (
                row["username"],
                row["username_normalized"],
                row["email"],
                row["email_normalized"],
                row["password_hash"],
            ),
        ).fetchone()
        remember_password(connection, user["id"], row["password_hash"])
        log_event(
            connection,
            "Account created",
            user_id=user["id"],
            username=row["username"],
            detail="Email verified",
        )
        connection.execute(
            "DELETE FROM email_verifications WHERE id = %s", (row["id"],)
        )
        connection.commit()
    except psycopg.errors.UniqueViolation:
        connection.rollback()
        return (
            jsonify(
                error=(
                    "That username or email address is already in use. "
                    "Choose another one."
                )
            ),
            422,
        )

    return (
        jsonify(
            message=f"Account created. Welcome, {row['username']}!",
            username=row["username"],
            email=row["email"],
        ),
        201,
    )


@api_bp.post("/resend-verification")
def resend_verification():
    """Send a new verification code for a pending registration."""

    if not _csrf_ok():
        return _csrf_error()

    email = _text(_body(), "email")
    email_error = validate_email(email)
    if email_error:
        return jsonify(errors={"email": email_error}), 422

    clean_email = email.strip()
    normalized_email = clean_email.casefold()
    connection = db.get_db()
    now = time.time()
    limit_key = emails.verification_code_hash(
        normalized_email, "resend-limit", _secret_key()
    )
    if not check_rate_limit(
        connection, f"resend-verification:{limit_key}", 3, 600, now
    ):
        return _too_many()

    row = connection.execute(
        "SELECT id, username FROM email_verifications "
        "WHERE email_normalized = %s",
        (normalized_email,),
    ).fetchone()
    message = (
        "If that email has a pending account, we sent a new verification code."
    )
    if row is None:
        return jsonify(message=message)

    code = emails.generate_verification_code()
    connection.execute(
        "UPDATE email_verifications SET token_hash = %s, expires_at = %s "
        "WHERE id = %s",
        (
            emails.verification_code_hash(
                normalized_email, code, _secret_key()
            ),
            now + emails.VERIFICATION_TTL_SECONDS,
            row["id"],
        ),
    )
    try:
        emails.send_verification_email(clean_email, row["username"], code)
    except emails.EmailError as error:
        connection.rollback()
        return (
            jsonify(
                error=(
                    f"Could not send the verification email. {error} "
                    "Try again in a moment."
                )
            ),
            503,
        )
    connection.commit()
    return jsonify(message=message)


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
        "SELECT id, username, password_hash, session_version, mfa_enabled "
        "FROM users WHERE username_normalized = %s",
        (username_key,),
    ).fetchone()

    if len(password) > MAX_PASSWORD_LENGTH:
        password_ok = False
    elif user is None:
        verify_dummy_password(password)
        password_ok = False
    else:
        password_ok = verify_password(user["password_hash"], password)

    if not password_ok:
        locked_for = record_failed_attempt(connection, username_key, now)
        log_event(
            connection,
            "Failed sign-in",
            user_id=user["id"] if user is not None else None,
            username=clean_username,
            detail=(
                "Wrong password; account locked for "
                f"{format_wait(locked_for)}"
                if locked_for
                else "Wrong password"
            ),
        )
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

    # Step two for accounts with two-factor sign-in. The password was right,
    # but no session starts until the authenticator code is also right.
    if user["mfa_enabled"]:
        challenge = secrets.token_urlsafe(32)
        connection.execute(
            "DELETE FROM mfa_challenges WHERE expires_at <= %s", (now,)
        )
        connection.execute(
            "INSERT INTO mfa_challenges (token_hash, user_id, expires_at) "
            "VALUES (%s, %s, %s)",
            (
                mfa.challenge_hash(challenge, _secret_key()),
                user["id"],
                now + mfa.CHALLENGE_TTL_SECONDS,
            ),
        )
        connection.commit()
        response = jsonify(
            mfaRequired=True,
            challenge=challenge,
            message="Enter the 6-digit code from your authenticator app.",
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    log_event(
        connection,
        "Signed in",
        user_id=user["id"],
        username=user["username"],
        detail="Password",
    )
    connection.commit()

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["session_version"] = user["session_version"]
    session.permanent = True
    return jsonify(message="Signed in. Welcome back!", username=user["username"])


@api_bp.post("/login/mfa")
def login_mfa():
    """Finish sign-in with the 6-digit code from an authenticator app."""

    if not _csrf_ok():
        return _csrf_error()

    data = _body()
    challenge = _text(data, "challenge")
    code = _text(data, "code")
    if (
        not challenge
        or len(challenge) > mfa.MAX_CHALLENGE_LENGTH
        or mfa.normalize_code(code) is None
    ):
        return (
            jsonify(
                error=("Enter the 6-digit code from your authenticator app.")
            ),
            422,
        )

    connection = db.get_db()
    now = time.time()
    token_hash = mfa.challenge_hash(challenge, _secret_key())
    row = connection.execute(
        "SELECT c.user_id, c.failed_attempts, c.expires_at, "
        "u.username, u.username_normalized, u.session_version, "
        "u.mfa_enabled, u.mfa_secret, u.mfa_last_step "
        "FROM mfa_challenges c JOIN users u ON u.id = c.user_id "
        "WHERE c.token_hash = %s",
        (token_hash,),
    ).fetchone()

    # Fail-safe default: no row, a used row or an expired row means no entry.
    if row is None:
        return (
            jsonify(error="That sign-in attempt is no longer valid. Sign in again."),
            401,
        )
    if row["expires_at"] <= now:
        connection.execute(
            "DELETE FROM mfa_challenges WHERE token_hash = %s", (token_hash,)
        )
        connection.commit()
        return (
            jsonify(error="That sign-in attempt expired. Sign in again."),
            401,
        )
    if not row["mfa_enabled"]:
        connection.execute(
            "DELETE FROM mfa_challenges WHERE token_hash = %s", (token_hash,)
        )
        connection.commit()
        return jsonify(error="Sign in again."), 401

    if not check_rate_limit(
        connection, f"mfa-login:{row['username_normalized']}", 15, 300, now
    ):
        return _too_many()

    if row["failed_attempts"] >= 5:
        connection.execute(
            "DELETE FROM mfa_challenges WHERE token_hash = %s", (token_hash,)
        )
        log_event(
            connection,
            "Failed sign-in",
            user_id=row["user_id"],
            username=row["username"],
            detail="Too many wrong authenticator codes",
        )
        connection.commit()
        return jsonify(error="Too many wrong codes. Sign in again."), 429

    secret = mfa.decrypt_secret(row["mfa_secret"], _secret_key())
    step = (
        mfa.verify_code(secret, code, now=now, last_step=row["mfa_last_step"])
        if secret
        else None
    )
    if step is None:
        failed = row["failed_attempts"] + 1
        if failed >= 5:
            connection.execute(
                "DELETE FROM mfa_challenges WHERE token_hash = %s",
                (token_hash,),
            )
        else:
            connection.execute(
                "UPDATE mfa_challenges SET failed_attempts = %s "
                "WHERE token_hash = %s",
                (failed, token_hash),
            )
        log_event(
            connection,
            "Failed sign-in",
            user_id=row["user_id"],
            username=row["username"],
            detail="Wrong authenticator code",
        )
        connection.commit()
        if failed >= 5:
            return jsonify(error="Too many wrong codes. Sign in again."), 429
        return (
            jsonify(
                error=("That code is not correct. Check the code and try again.")
            ),
            422,
        )

    # The challenge is single use. Save the accepted time step so the same
    # code cannot work again. Then start the session.
    connection.execute(
        "DELETE FROM mfa_challenges WHERE token_hash = %s", (token_hash,)
    )
    connection.execute(
        "UPDATE users SET mfa_last_step = %s WHERE id = %s",
        (step, row["user_id"]),
    )
    clear_failed_attempts(connection, row["username_normalized"])
    log_event(
        connection,
        "Signed in",
        user_id=row["user_id"],
        username=row["username"],
        detail="Password and authenticator code",
    )
    connection.commit()

    session.clear()
    session["user_id"] = row["user_id"]
    session["username"] = row["username"]
    session["session_version"] = row["session_version"]
    session.permanent = True
    return jsonify(message="Signed in. Welcome back!", username=row["username"])


@api_bp.post("/logout")
def logout():
    """End the session. POST plus CSRF stops another site logging the user out."""

    if not _csrf_ok():
        return _csrf_error()
    connection = db.get_db()
    user = _current_user(connection)
    if user is not None:
        log_event(
            connection,
            "Signed out",
            user_id=user["id"],
            username=user["username"],
        )
        connection.commit()
    session.clear()
    return jsonify(message="You have signed out.")


@api_bp.get("/account")
def account():
    """Return the signed-in user, or 401 when the session is not valid."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return jsonify(error="Sign in to see your account."), 401
    return jsonify(
        _account_payload(user, recent_events(connection, user["id"]))
    )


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
    log_event(
        connection,
        "Password changed",
        user_id=user["id"],
        username=user["username"],
        detail="Other sessions signed out",
    )
    connection.commit()

    session["session_version"] = new_version
    return jsonify(
        message="Password changed. Use your new password the next time you sign in."
    )


@api_bp.post("/mfa/setup")
def mfa_setup():
    """Make a new authenticator secret and QR code for a signed-in user."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return (
            jsonify(error="Sign in to set up two-factor sign-in."),
            401,
        )
    if not _csrf_ok():
        return _csrf_error()
    if not check_rate_limit(connection, f"mfa-setup:{user['id']}", 10, 300):
        return _too_many()
    if user["mfa_enabled"]:
        return (
            jsonify(
                error="Authenticator sign-in is already on for this account."
            ),
            409,
        )

    secret = mfa.generate_secret()
    uri = mfa.provisioning_uri(secret, user["username"])
    path, size = mfa.qr_path(uri)
    now = time.time()
    connection.execute(
        "UPDATE users SET mfa_pending_secret = %s, mfa_pending_expires = %s "
        "WHERE id = %s",
        (
            mfa.encrypt_secret(secret, _secret_key()),
            now + mfa.SETUP_TTL_SECONDS,
            user["id"],
        ),
    )
    connection.commit()
    response = jsonify(
        secret=secret,
        otpauthUri=uri,
        qrPath=path,
        qrSize=size,
        expiresInSeconds=mfa.SETUP_TTL_SECONDS,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.post("/mfa/enable")
def mfa_enable():
    """Turn on two-factor sign-in after the user proves the app works."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return (
            jsonify(error="Sign in to set up two-factor sign-in."),
            401,
        )
    if not _csrf_ok():
        return _csrf_error()
    if not check_rate_limit(connection, f"mfa-enable:{user['id']}", 10, 300):
        return _too_many()
    if user["mfa_enabled"]:
        return (
            jsonify(
                error="Authenticator sign-in is already on for this account."
            ),
            409,
        )

    pending = user["mfa_pending_secret"]
    expires = user["mfa_pending_expires"]
    if not pending or expires is None or expires <= time.time():
        return (
            jsonify(
                error="Your setup expired. Start the setup again to get a new code."
            ),
            422,
        )

    secret = mfa.decrypt_secret(pending, _secret_key())
    step = (
        mfa.verify_code(secret, _text(_body(), "code")) if secret else None
    )
    if step is None:
        return (
            jsonify(
                error=(
                    "That code is not correct. Check the time on your phone "
                    "and try again."
                )
            ),
            422,
        )

    connection.execute(
        "UPDATE users SET mfa_enabled = TRUE, mfa_secret = %s, "
        "mfa_last_step = %s, mfa_pending_secret = NULL, "
        "mfa_pending_expires = NULL WHERE id = %s",
        (
            mfa.encrypt_secret(secret, _secret_key()),
            step,
            user["id"],
        ),
    )
    log_event(
        connection,
        "Authenticator turned on",
        user_id=user["id"],
        username=user["username"],
        detail="Google Authenticator compatible code",
    )
    connection.commit()
    return jsonify(
        message=(
            "Two-factor sign-in is on. Use Google Authenticator the next "
            "time you sign in."
        )
    )


@api_bp.post("/mfa/disable")
def mfa_disable():
    """Turn off two-factor sign-in. The user must give the password and code."""

    connection = db.get_db()
    user = _current_user(connection)
    if user is None:
        return (
            jsonify(error="Sign in to change two-factor sign-in."),
            401,
        )
    if not _csrf_ok():
        return _csrf_error()
    if not check_rate_limit(connection, f"mfa-disable:{user['id']}", 10, 300):
        return _too_many()
    if not user["mfa_enabled"]:
        return (
            jsonify(
                error="Authenticator sign-in is not on for this account."
            ),
            409,
        )

    data = _body()
    password = _text(data, "password")
    code = _text(data, "code")
    if password == "" or mfa.normalize_code(code) is None:
        return (
            jsonify(error="Enter your password and the 6-digit code."),
            422,
        )

    # One generic message for either wrong value, so the reply does not show
    # which one was wrong.
    password_ok = (
        len(password) <= MAX_PASSWORD_LENGTH
        and verify_password(user["password_hash"], password)
    )
    secret = mfa.decrypt_secret(user["mfa_secret"], _secret_key())
    step = (
        mfa.verify_code(secret, code, last_step=user["mfa_last_step"])
        if password_ok and secret
        else None
    )
    if not password_ok or step is None:
        log_event(
            connection,
            "Failed authenticator change",
            user_id=user["id"],
            username=user["username"],
            detail="Wrong password or code",
        )
        connection.commit()
        return (
            jsonify(error="Your password or code is not correct."),
            422,
        )

    connection.execute(
        "UPDATE users SET mfa_enabled = FALSE, mfa_secret = NULL, "
        "mfa_last_step = NULL, mfa_pending_secret = NULL, "
        "mfa_pending_expires = NULL WHERE id = %s",
        (user["id"],),
    )
    log_event(
        connection,
        "Authenticator turned off",
        user_id=user["id"],
        username=user["username"],
    )
    connection.commit()
    return jsonify(message="Two-factor sign-in is off.")
