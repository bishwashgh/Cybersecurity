"""Failed sign-in tracking and temporary locks.

The counter lives in PostgreSQL, so a restart does not clear a lock. It is keyed
by the normalized username, not by a user row. Unknown usernames are counted
the same way, so the lock does not reveal whether an account exists.
"""

import math
import time

from flask import current_app

DEFAULT_MAX_FAILED_ATTEMPTS = 5
DEFAULT_LOCKOUT_SECONDS = 15 * 60


def max_failed_attempts():
    """Return how many failed tries are allowed before a lock."""

    return int(
        current_app.config.get(
            "LOGIN_MAX_FAILED_ATTEMPTS", DEFAULT_MAX_FAILED_ATTEMPTS
        )
    )


def lockout_seconds():
    """Return how long one lock lasts, in seconds."""

    return int(
        current_app.config.get("LOGIN_LOCKOUT_SECONDS", DEFAULT_LOCKOUT_SECONDS)
    )


def lock_seconds_left(db, username_normalized, now=None):
    """Return whole seconds left on an active lock, or 0 when not locked."""

    now = time.time() if now is None else now
    row = db.execute(
        "SELECT locked_until FROM login_attempts WHERE username_normalized = %s",
        (username_normalized,),
    ).fetchone()
    if row is None or row["locked_until"] is None:
        return 0

    remaining = row["locked_until"] - now
    if remaining <= 0:
        return 0
    return math.ceil(remaining)


def record_failed_attempt(db, username_normalized, now=None):
    """Add one failed try and return whole seconds locked, or 0.

    When an old lock has run out, the counter starts again from zero. The
    caller commits the database change.
    """

    now = time.time() if now is None else now
    row = db.execute(
        "SELECT failed_attempts, locked_until FROM login_attempts "
        "WHERE username_normalized = %s",
        (username_normalized,),
    ).fetchone()

    previous = row["failed_attempts"] if row is not None else 0
    if (
        row is not None
        and row["locked_until"] is not None
        and row["locked_until"] <= now
    ):
        previous = 0

    failed = previous + 1
    locked_for = 0
    locked_until = None
    if failed >= max_failed_attempts():
        locked_for = lockout_seconds()
        locked_until = now + locked_for

    db.execute(
        """
        INSERT INTO login_attempts (username_normalized, failed_attempts, locked_until)
        VALUES (%s, %s, %s)
        ON CONFLICT(username_normalized) DO UPDATE SET
            failed_attempts = excluded.failed_attempts,
            locked_until = excluded.locked_until
        """,
        (username_normalized, failed, locked_until),
    )
    return locked_for


def clear_failed_attempts(db, username_normalized):
    """Remove the counter after a successful sign-in."""

    db.execute(
        "DELETE FROM login_attempts WHERE username_normalized = %s",
        (username_normalized,),
    )


def format_wait(seconds):
    """Turn a wait in seconds into short text such as '15 minutes'."""

    minutes = max(1, math.ceil(seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return f"{minutes} {unit}"
