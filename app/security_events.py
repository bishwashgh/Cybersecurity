"""Accounting: a short record of security events.

The record says what happened and when. It never holds a password, a
CAPTCHA answer, an authenticator code or a TOTP secret.
"""

from datetime import timezone

MAX_USERNAME_LENGTH = 80
MAX_EVENT_LENGTH = 60
MAX_DETAIL_LENGTH = 200


def log_event(connection, event, user_id=None, username="", detail=""):
    """Insert one security event. Call it before the route commits."""

    connection.execute(
        "INSERT INTO security_events (user_id, username, event, detail) "
        "VALUES (%s, %s, %s, %s)",
        (
            user_id,
            str(username or "")[:MAX_USERNAME_LENGTH],
            str(event or "")[:MAX_EVENT_LENGTH],
            str(detail or "")[:MAX_DETAIL_LENGTH],
        ),
    )


def recent_events(connection, user_id, limit=5):
    """Return the newest events for one user as small dictionaries."""

    rows = connection.execute(
        "SELECT event, detail, created_at FROM security_events "
        "WHERE user_id = %s ORDER BY id DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()

    return [
        {
            "event": row["event"],
            "detail": row["detail"],
            "at": row["created_at"].astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
        }
        for row in rows
    ]
