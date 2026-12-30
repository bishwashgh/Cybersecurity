"""Recent password history for the reuse rule.

Only Argon2id hashes are stored, never plain passwords. Each user keeps at
most the last 5 hashes, newest first. The newest hash matches the current
password in the users table. The current password counts as one of the 5.
"""

from .passwords import verify_password

PASSWORD_HISTORY_LIMIT = 5


def get_recent_hashes(db, user_id, current_hash=None, limit=PASSWORD_HISTORY_LIMIT):
    """Return up to ``limit`` recent hashes, newest first.

    ``current_hash`` is added at the front when an older account has no
    matching history row yet. The result never contains more than ``limit``
    entries.
    """

    rows = db.execute(
        "SELECT password_hash FROM password_history "
        "WHERE user_id = %s ORDER BY id DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    hashes = [row["password_hash"] for row in rows]

    if current_hash is not None and current_hash not in hashes:
        hashes.insert(0, current_hash)

    return hashes[:limit]


def is_recent_password(db, user_id, current_hash, password, limit=PASSWORD_HISTORY_LIMIT):
    """Return True when the password matches the current or a recent hash."""

    return any(
        verify_password(stored_hash, password)
        for stored_hash in get_recent_hashes(db, user_id, current_hash, limit)
    )


def _trim_history(db, user_id, limit=PASSWORD_HISTORY_LIMIT):
    """Keep only the newest ``limit`` history rows for one user."""

    db.execute(
        """
        DELETE FROM password_history
        WHERE user_id = %s
          AND id NOT IN (
              SELECT id FROM password_history
              WHERE user_id = %s
              ORDER BY id DESC
              LIMIT %s
          )
        """,
        (user_id, user_id, limit),
    )


def remember_password(db, user_id, password_hash, limit=PASSWORD_HISTORY_LIMIT):
    """Add a hash to the history and drop rows older than the limit.

    The caller commits the database change.
    """

    db.execute(
        "INSERT INTO password_history (user_id, password_hash) VALUES (%s, %s)",
        (user_id, password_hash),
    )
    _trim_history(db, user_id, limit)


def record_password_change(db, user_id, old_hash, new_hash, limit=PASSWORD_HISTORY_LIMIT):
    """Save a new password hash and keep the old hash in the history.

    Accounts made before this feature may have no history row. In that case
    the old current hash is added before the new hash.
    """

    old_saved = db.execute(
        "SELECT 1 FROM password_history "
        "WHERE user_id = %s AND password_hash = %s",
        (user_id, old_hash),
    ).fetchone()
    if old_saved is None:
        db.execute(
            "INSERT INTO password_history (user_id, password_hash) VALUES (%s, %s)",
            (user_id, old_hash),
        )

    remember_password(db, user_id, new_hash, limit)


def replace_current_hash(db, user_id, old_hash, new_hash, limit=PASSWORD_HISTORY_LIMIT):
    """Update the history row when sign-in upgrades the current hash.

    The password is the same, so the number of history entries does not
    change. If an older account has no history yet, start it with the new
    hash.
    """

    cursor = db.execute(
        "UPDATE password_history SET password_hash = %s "
        "WHERE user_id = %s AND password_hash = %s",
        (new_hash, user_id, old_hash),
    )
    if cursor.rowcount == 0:
        remember_password(db, user_id, new_hash, limit)
