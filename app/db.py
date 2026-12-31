"""PostgreSQL connection handling and schema setup."""

import psycopg
from psycopg.rows import dict_row

from flask import current_app, g


# Each statement is run in order by init_db(). PostgreSQL can run one
# statement per call, so the schema is a tuple of separate statements.
SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id                  INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        username            TEXT        NOT NULL,
        username_normalized TEXT        NOT NULL UNIQUE,
        password_hash       TEXT        NOT NULL,
        session_version     INTEGER     NOT NULL DEFAULT 0,
        created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # CAPTCHA records live on the server. Only a keyed hash of the answer is
    # stored, plus the PNG image that the browser fetches.
    """
    CREATE TABLE IF NOT EXISTS captchas (
        token       TEXT             PRIMARY KEY,
        kind        TEXT             NOT NULL DEFAULT 'text',
        prompt      TEXT             NOT NULL DEFAULT '',
        answer_hash TEXT             NOT NULL,
        owner_hash  TEXT,
        image_png   BYTEA            NOT NULL,
        piece_png   BYTEA,
        expires_at  DOUBLE PRECISION NOT NULL
    )
    """,
    # Failed sign-in counts live on the server. A row is removed after a
    # successful sign-in. locked_until is a Unix time, or NULL when not locked.
    # There is no foreign key, so unknown usernames are counted in the same way.
    """
    CREATE TABLE IF NOT EXISTS login_attempts (
        username_normalized TEXT             PRIMARY KEY,
        failed_attempts     INTEGER          NOT NULL DEFAULT 0,
        locked_until        DOUBLE PRECISION
    )
    """,
    # Recent password hashes for the reuse rule. Each user keeps at most the
    # newest 5 rows. The newest row matches users.password_hash. Rows are
    # removed with the user. Only Argon2id hashes are stored, never plain
    # passwords.
    """
    CREATE TABLE IF NOT EXISTS password_history (
        id            INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id       INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        password_hash TEXT        NOT NULL,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_password_history_user_id
        ON password_history (user_id, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_captchas_expires_at ON captchas (expires_at)
    """,
)


def get_db():
    """Return the PostgreSQL connection for the current request."""

    if "db" not in g:
        # dict_row lets the code read row["column"], as the pages expect.
        g.db = psycopg.connect(
            current_app.config["DATABASE_URL"], row_factory=dict_row
        )

    return g.db


def close_db(_error=None):
    """Close the request connection. Flask calls this at request end."""

    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db():
    """Create the tables if they do not exist yet."""

    connection = get_db()
    for statement in SCHEMA:
        connection.execute(statement)

    # Older captchas tables have no kind, prompt or piece_png columns.
    connection.execute(
        "ALTER TABLE captchas ADD COLUMN IF NOT EXISTS "
        "kind TEXT NOT NULL DEFAULT 'text'"
    )
    connection.execute(
        "ALTER TABLE captchas ADD COLUMN IF NOT EXISTS "
        "prompt TEXT NOT NULL DEFAULT ''"
    )
    connection.execute(
        "ALTER TABLE captchas ADD COLUMN IF NOT EXISTS piece_png BYTEA"
    )
    # Session binding for CAPTCHA tokens.
    connection.execute(
        "ALTER TABLE captchas ADD COLUMN IF NOT EXISTS owner_hash TEXT"
    )

    # Accounts made before Step 7 have no session_version column. The fixed
    # column name and SQL text here are not built from user input.
    has_session_version = connection.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = current_schema() "
        "AND table_name = 'users' AND column_name = 'session_version'"
    ).fetchone()
    if has_session_version is None:
        connection.execute(
            "ALTER TABLE users "
            "ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0"
        )

    # Accounts made before Step 6 have no history rows. Start each one with
    # its current password hash, so the reuse rule includes that password.
    connection.execute(
        """
        INSERT INTO password_history (user_id, password_hash)
        SELECT id, password_hash FROM users
        WHERE NOT EXISTS (
            SELECT 1 FROM password_history
            WHERE password_history.user_id = users.id
        )
        """
    )
    connection.commit()


def init_app(app):
    """Register database cleanup with the application."""

    app.teardown_appcontext(close_db)
