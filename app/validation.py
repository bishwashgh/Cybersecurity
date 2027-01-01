"""Server-side input rules.

Browser checks improve the user experience, but a user can bypass them. These
rules always run on the server and return short, plain messages per field.
"""

import re

from .password_strength import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    evaluate_password,
)

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}\Z")
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+\Z"
)
MAX_EMAIL_LENGTH = 254


def validate_username(username):
    """Return an error message for a bad username, or None when it is valid."""

    if not isinstance(username, str) or not username.strip():
        return "Enter a username."
    username = username.strip()
    if len(username) < 3:
        return "Username must be at least 3 characters."
    if len(username) > 20:
        return "Username must be 20 characters or fewer."
    if not USERNAME_PATTERN.fullmatch(username):
        return "Use only letters, numbers and underscores in the username."
    return None


def validate_email(email):
    """Return an error message for a bad email address, or None."""

    if not isinstance(email, str) or not email.strip():
        return "Enter your email address."
    email = email.strip()
    if len(email) > MAX_EMAIL_LENGTH:
        return f"Email must be {MAX_EMAIL_LENGTH} characters or fewer."
    if not EMAIL_PATTERN.fullmatch(email):
        return "Enter a valid email address."
    return None


def _password_policy_error(password, username, empty_message):
    """Return one clear error for a weak or bad-length password, or None."""

    if not isinstance(password, str) or password == "":
        return empty_message
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be {MAX_PASSWORD_LENGTH} characters or fewer."

    result = evaluate_password(
        password, username if isinstance(username, str) else ""
    )
    if not result["valid"]:
        reason = result["tips"][0] if result["tips"] else "Use a stronger password."
        return f"This password is too weak. {reason}"
    return None


def validate_registration(username, email, password, confirm_password):
    """Check all registration fields and return a dictionary of errors.

    The length range is checked first so the message is clear. Then the
    password strength rules run on the server. Even if someone changes the
    page in the browser, weak passwords are still rejected here.
    """

    errors = {}

    username_error = validate_username(username)
    if username_error:
        errors["username"] = username_error

    email_error = validate_email(email)
    if email_error:
        errors["email"] = email_error

    password_error = _password_policy_error(
        password, username, "Enter a password."
    )
    if password_error:
        errors["password"] = password_error

    if not isinstance(confirm_password, str) or confirm_password == "":
        errors["confirm_password"] = "Enter your password again."
    elif isinstance(password, str) and confirm_password != password:
        errors["confirm_password"] = "The passwords do not match."

    return errors


def validate_password_change(
    username, current_password, new_password, confirm_password
):
    """Check the password change form before any password hash is checked."""

    errors = {}

    if not isinstance(current_password, str) or current_password == "":
        errors["current_password"] = "Enter your current password."
    elif len(current_password) > MAX_PASSWORD_LENGTH:
        # No stored password can be this long, so reject it before hashing.
        errors["current_password"] = "Your current password is not correct."

    new_password_error = _password_policy_error(
        new_password, username, "Enter a new password."
    )
    if new_password_error:
        errors["new_password"] = new_password_error

    if not isinstance(confirm_password, str) or confirm_password == "":
        errors["confirm_password"] = "Enter your new password again."
    elif isinstance(new_password, str) and confirm_password != new_password:
        errors["confirm_password"] = "The passwords do not match."

    return errors
