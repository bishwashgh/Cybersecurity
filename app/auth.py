"""Account routes: registration, sign-in, logout, password change, CAPTCHA."""

import time
from datetime import timezone

import psycopg
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .captcha import (
    CAPTCHA_KINDS,
    DEFAULT_KIND,
    MAX_TOKEN_LENGTH,
    consume_captcha,
    create_captcha,
)
from .db import get_db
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

auth_bp = Blueprint("auth", __name__)

# One message for a wrong password, an unknown name and a bad name format.
# This does not tell an attacker which usernames have accounts.
INVALID_LOGIN_MESSAGE = "Incorrect username or password."

# A real Argon2id hash used when the username does not exist. Checking a
# password against it takes about the same time as a real check.
_DUMMY_PASSWORD_HASH = hash_password("Not-A-Real-Password-7x!")


def _secret_key():
    return current_app.config["SECRET_KEY"]


def _render_register_page(errors=None, username=""):
    """Show the form with a fresh CAPTCHA. Passwords are never sent back."""

    token = create_captcha(get_db(), _secret_key(), owner=get_csrf_token())
    return render_template(
        "register.html",
        captcha_token=token,
        errors=errors or {},
        username=username or "",
        # The browser needs the same common-password list for live feedback.
        # The server still runs the full check on submit.
        password_config={"commonPasswords": sorted(COMMON_PASSWORDS)},
    )


def _render_login_page(errors=None, username=""):
    """Show the sign-in form. The password is never sent back."""

    return render_template(
        "login.html",
        errors=errors or {},
        username=username or "",
        max_attempts=max_failed_attempts(),
        lockout_text=format_wait(lockout_seconds()),
    )


def _render_change_password_page(errors=None, username=""):
    """Show the password change form. Passwords are never sent back."""

    return render_template(
        "change_password.html",
        errors=errors or {},
        username=username or "",
        # The browser needs the same common-password list for live feedback.
        password_config={"commonPasswords": sorted(COMMON_PASSWORDS)},
    )


def _session_user():
    """Return the signed-in user row, or None when the session is not valid."""

    user_id = session.get("user_id")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        return None

    user = get_db().execute(
        "SELECT id, username, password_hash, created_at, session_version "
        "FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if user is None:
        session.clear()
        return None

    # A password change raises the stored version. Other sessions still hold
    # the old value and stop working here.
    if session.get("session_version") != user["session_version"]:
        session.clear()
        return None
    return user


def _login_error_page(message, username, status=200, retry_after=None):
    """Show one form-level sign-in error with the chosen status code."""

    page = make_response(_render_login_page({"form": message}, username), status)
    if retry_after is not None:
        page.headers["Retry-After"] = str(retry_after)
    return page


def _locked_page(username, seconds):
    """Show the temporary-lock message with HTTP 429 Too Many Requests."""

    message = f"Too many failed attempts. Try again in {format_wait(seconds)}."
    return _login_error_page(message, username, 429, seconds)


@auth_bp.route("/")
def home():
    """Send guests to the new start page and signed-in users to the account page."""

    if session.get("user_id"):
        return redirect(url_for("ui.account"))
    return redirect(url_for("ui.home"))


@auth_bp.route("/register", methods=["GET"])
def register():
    """Show an empty registration form."""

    return _render_register_page()


@auth_bp.route("/register", methods=["POST"])
def register_submit():
    """Check the form, then create the account or show clear errors."""

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")
    captcha_token = request.form.get("captcha_token", "")
    captcha_answer = request.form.get("captcha_answer", "")
    csrf_token = request.form.get("csrf_token", "")

    # 1. A form from another site must not create an account.
    if not csrf_is_valid(csrf_token):
        errors = {"form": "Your session has expired. Please submit the form again."}
        return _render_register_page(errors, username), 400

    # 2. Check the CAPTCHA on the server. The token is used up here.
    if not consume_captcha(
        get_db(),
        captcha_token,
        captcha_answer,
        _secret_key(),
        owner=get_csrf_token(),
    ):
        errors = {"captcha": "That CAPTCHA was wrong or has expired. Enter the new code."}
        return _render_register_page(errors, username)

    # 3. Apply the server-side input rules.
    errors = validate_registration(username, password, confirm_password)
    if errors:
        return _render_register_page(errors, username)

    clean_username = username.strip()
    normalized_username = clean_username.casefold()
    db = get_db()

    # 4. Give a clear message for a duplicate name. Checking first keeps the
    #    common case friendly; the UNIQUE constraint still stops races.
    existing = db.execute(
        "SELECT 1 FROM users WHERE username_normalized = %s",
        (normalized_username,),
    ).fetchone()
    if existing is not None:
        errors = {"username": "That username is already taken. Choose another one."}
        return _render_register_page(errors, username)

    # Hash with Argon2id. Each hash has its own random salt, and the plain
    # password is never written to the database or to a log.
    password_hash = hash_password(password)

    try:
        row = db.execute(
            "INSERT INTO users (username, username_normalized, password_hash) "
            "VALUES (%s, %s, %s) RETURNING id",
            (clean_username, normalized_username, password_hash),
        ).fetchone()
        # The current password is the first entry in the reuse history.
        remember_password(db, row["id"], password_hash)
        db.commit()
    except psycopg.errors.UniqueViolation:
        # Another request may have taken the name between the check and insert.
        db.rollback()
        errors = {"username": "That username is already taken. Choose another one."}
        return _render_register_page(errors, username)

    flash(f"Account created. Welcome, {clean_username}!", "success")
    return redirect(url_for("auth.registered"))


@auth_bp.route("/registered")
def registered():
    """Success page with a link to the sign-in form."""

    return render_template("registered.html")


@auth_bp.route("/login", methods=["GET"])
def login():
    """Show the sign-in form, or go to the account page when signed in."""

    if session.get("user_id"):
        return redirect(url_for("auth.account"))
    return _render_login_page()


@auth_bp.route("/login", methods=["POST"])
def login_submit():
    """Check the name and password, with a temporary lock after 5 failures."""

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    csrf_token = request.form.get("csrf_token", "")

    # 1. A form from another site must not sign the user in.
    if not csrf_is_valid(csrf_token):
        errors = {"form": "Your session has expired. Please submit the form again."}
        return _render_login_page(errors, username), 400

    # 2. Empty fields get clear, separate messages. They are not counted as
    #    failed attempts, because no password was checked.
    errors = {}
    if not isinstance(username, str) or not username.strip():
        errors["username"] = "Enter your username."
    if not isinstance(password, str) or password == "":
        errors["password"] = "Enter your password."
    if errors:
        return _render_login_page(errors, username)

    clean_username = username.strip()
    if USERNAME_PATTERN.fullmatch(clean_username) is None:
        return _login_error_page(INVALID_LOGIN_MESSAGE, clean_username)

    username_key = clean_username.casefold()
    db = get_db()
    now = time.time()

    # 3. A locked username cannot sign in, even with the right password.
    #    Extra tries during the lock do not extend it.
    seconds_left = lock_seconds_left(db, username_key, now)
    if seconds_left:
        return _locked_page(clean_username, seconds_left)

    user = db.execute(
        "SELECT id, username, password_hash, session_version, mfa_enabled "
        "FROM users WHERE username_normalized = %s",
        (username_key,),
    ).fetchone()

    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LENGTH:
        password_ok = False
    elif user is None:
        # Check a dummy hash so the reply time does not show whether the
        # username exists.
        verify_password(_DUMMY_PASSWORD_HASH, password)
        password_ok = False
    else:
        password_ok = verify_password(user["password_hash"], password)

    # 4. A failed try is counted for real and unknown usernames alike.
    if not password_ok:
        locked_for = record_failed_attempt(db, username_key, now)
        db.commit()
        if locked_for:
            return _locked_page(clean_username, locked_for)
        return _login_error_page(INVALID_LOGIN_MESSAGE, clean_username)

    # 4b. Two-factor accounts must finish sign-in on the main site, which
    #     asks for the authenticator code. This old page must not start a
    #     session with the password alone.
    if user["mfa_enabled"]:
        clear_failed_attempts(db, username_key)
        db.commit()
        return _login_error_page(
            "This account uses an authenticator code. Sign in on the main site.",
            clean_username,
        )

    # 5. Correct password: upgrade an old hash when needed, clear the failed
    #    counter and start a fresh session. Clearing the old session stops an
    #    attacker from reusing a session value that was set before sign-in.
    if needs_rehash(user["password_hash"]):
        new_hash = hash_password(password)
        db.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (new_hash, user["id"]),
        )
        # The password did not change, so update its history row instead of
        # adding a second entry for the same password.
        replace_current_hash(db, user["id"], user["password_hash"], new_hash)
    clear_failed_attempts(db, username_key)
    db.commit()

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["session_version"] = user["session_version"]
    session.permanent = True
    flash("Signed in. Welcome back!", "success")
    return redirect(url_for("auth.account"))


@auth_bp.route("/account")
def account():
    """Show the signed-in user's page. Guests go to the sign-in form."""

    user = _session_user()
    if user is None:
        flash("Sign in to see your account.", "error")
        return redirect(url_for("auth.login"))

    return render_template(
        "account.html",
        username=user["username"],
        # Show the stored time as a short UTC text value, such as
        # 2026-12-30T14:32:00Z. The page shows only the date part.
        created_at=user["created_at"].astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    )


@auth_bp.route("/account/change-password", methods=["GET"])
def change_password():
    """Show the password change form to a signed-in user."""

    user = _session_user()
    if user is None:
        flash("Sign in to change your password.", "error")
        return redirect(url_for("auth.login"))
    return _render_change_password_page(username=user["username"])


@auth_bp.route("/account/change-password", methods=["POST"])
def change_password_submit():
    """Check the current password and reuse rule, then save the new hash."""

    user = _session_user()
    if user is None:
        flash("Sign in to change your password.", "error")
        return redirect(url_for("auth.login"))

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")
    csrf_token = request.form.get("csrf_token", "")

    if not csrf_is_valid(csrf_token):
        errors = {"form": "Your session has expired. Please submit the form again."}
        return _render_change_password_page(errors, user["username"]), 400

    # 1. The new password must pass the same strength rules as registration.
    errors = validate_password_change(
        user["username"], current_password, new_password, confirm_password
    )
    if errors:
        return _render_change_password_page(errors, user["username"])

    # 2. The user must prove that they know the current password.
    if not verify_password(user["password_hash"], current_password):
        errors = {"current_password": "Your current password is not correct."}
        return _render_change_password_page(errors, user["username"])

    # 3. The new password must not match the current password or the last 5.
    db = get_db()
    if is_recent_password(db, user["id"], user["password_hash"], new_password):
        errors = {
            "new_password": (
                "Choose a password you have not used in your last 5 passwords."
            )
        }
        return _render_change_password_page(errors, user["username"])

    # 4. Save the new hash and update the history in one transaction. The
    #    session version goes up so other signed-in sessions stop working.
    new_hash = hash_password(new_password)
    new_version = user["session_version"] + 1
    db.execute(
        "UPDATE users SET password_hash = %s, session_version = %s WHERE id = %s",
        (new_hash, new_version, user["id"]),
    )
    record_password_change(db, user["id"], user["password_hash"], new_hash)
    db.commit()

    # Keep this session signed in with the new version.
    session["session_version"] = new_version

    flash(
        "Password changed. Use your new password the next time you sign in.",
        "success",
    )
    return redirect(url_for("auth.account"))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """End the session. POST plus CSRF stops another site logging the user out."""

    if not csrf_is_valid(request.form.get("csrf_token", "")):
        abort(
            400,
            description="Your session has expired. Reload the account page and try again.",
        )

    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/captcha/new", methods=["POST"])
def new_captcha():
    """Create a new CAPTCHA for the refresh button and return public data."""

    if not csrf_is_valid(request.headers.get("X-CSRF-Token", "")):
        response = jsonify(error="Your session has expired. Reload the page.")
        response.status_code = 400
        response.headers["Cache-Control"] = "no-store"
        return response

    payload = request.get_json(silent=True)
    previous_token = payload.get("previous_token") if isinstance(payload, dict) else None
    kind = payload.get("kind", DEFAULT_KIND) if isinstance(payload, dict) else DEFAULT_KIND
    if kind not in CAPTCHA_KINDS:
        response = jsonify(error="Unknown CAPTCHA type.")
        response.status_code = 400
        response.headers["Cache-Control"] = "no-store"
        return response

    token = create_captcha(
        get_db(),
        _secret_key(),
        replace_token=previous_token,
        kind=kind,
        owner=get_csrf_token(),
    )
    # The server-rendered page still uses the simple text challenge, so this
    # legacy reply keeps its first fields. The JSON API sends the full payload.
    response = jsonify(
        token=token,
        image_url=url_for("auth.captcha_image", token=token),
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@auth_bp.route("/captcha/<token>.png")
def captcha_image(token):
    """Serve the stored PNG. The answer hash is never sent to the browser."""

    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        abort(404)

    row = get_db().execute(
        "SELECT image_png, expires_at FROM captchas WHERE token = %s",
        (token,),
    ).fetchone()

    if row is None or row["expires_at"] <= time.time():
        abort(404)

    response = make_response(row["image_png"])
    response.headers["Content-Type"] = "image/png"
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@auth_bp.route("/captcha/<token>/piece.png")
def captcha_piece(token):
    """Serve the separate puzzle piece for a swipe challenge."""

    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LENGTH:
        abort(404)

    row = get_db().execute(
        "SELECT piece_png, expires_at FROM captchas WHERE token = %s",
        (token,),
    ).fetchone()

    if row is None or row["piece_png"] is None or row["expires_at"] <= time.time():
        abort(404)

    response = make_response(row["piece_png"])
    response.headers["Content-Type"] = "image/png"
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
