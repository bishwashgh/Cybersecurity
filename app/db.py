"""PostgreSQL connection handling and schema setup."""

import threading

import psycopg
from psycopg.rows import dict_row

from flask import current_app, g

# One open connection per worker thread. Opening a new PostgreSQL connection
# for every request is slow, because of the network round trips and TLS
# handshake. Each request still gets a clean transaction: close_db() rolls
# it back at the end.
_local = threading.local()


# Each statement is run in order by init_db(). PostgreSQL can run one
# statement per call, so the schema is a tuple of separate statements.
SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id                  INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        username            TEXT        NOT NULL,
        username_normalized TEXT        NOT NULL UNIQUE,
        email               TEXT,
        email_normalized    TEXT,
        password_hash       TEXT        NOT NULL,
        session_version     INTEGER     NOT NULL DEFAULT 0,
        mfa_enabled         BOOLEAN     NOT NULL DEFAULT FALSE,
        mfa_secret          TEXT,
        mfa_pending_secret  TEXT,
        mfa_pending_expires DOUBLE PRECISION,
        mfa_last_step       BIGINT,
        created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # A new account waits here until the user enters the 6-digit code from
    # the verification email. The code is stored as a keyed hash only. The row
    # is deleted when the account is created or the code expires.
    """
    CREATE TABLE IF NOT EXISTS email_verifications (
        id                  INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        username            TEXT        NOT NULL,
        username_normalized TEXT        NOT NULL UNIQUE,
        email               TEXT        NOT NULL,
        email_normalized    TEXT        NOT NULL UNIQUE,
        password_hash       TEXT        NOT NULL,
        token_hash          TEXT        NOT NULL UNIQUE,
        expires_at          DOUBLE PRECISION NOT NULL,
        created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_email_verifications_expires_at
        ON email_verifications (expires_at)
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
    # Two-factor sign-in. After a right password, a short challenge waits for
    # the 6-digit authenticator code. Only a keyed hash of the challenge token
    # is stored, as with CAPTCHA tokens.
    """
    CREATE TABLE IF NOT EXISTS mfa_challenges (
        token_hash      TEXT             PRIMARY KEY,
        user_id         INTEGER          NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        failed_attempts INTEGER          NOT NULL DEFAULT 0,
        expires_at      DOUBLE PRECISION NOT NULL
    )
    """,
    # Products for the small online store. Prices are whole cents, so money
    # never uses floating point. Stock can never go below zero.
    """
    CREATE TABLE IF NOT EXISTS products (
        id          INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        name        TEXT        NOT NULL UNIQUE,
        description TEXT        NOT NULL,
        price_cents INTEGER     NOT NULL CHECK (price_cents > 0),
        stock       INTEGER     NOT NULL DEFAULT 0 CHECK (stock >= 0),
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # Each cart row belongs to one user. The unique pair stops duplicate rows
    # for the same product.
    """
    CREATE TABLE IF NOT EXISTS cart_items (
        id         INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id    INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        product_id INTEGER     NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        quantity   INTEGER     NOT NULL CHECK (quantity >= 1 AND quantity <= 20),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (user_id, product_id)
    )
    """,
    # An order keeps the name and price of each item at the time of purchase.
    # The total comes from the server, never from the browser.
    """
    CREATE TABLE IF NOT EXISTS orders (
        id           INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id      INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        total_cents  INTEGER     NOT NULL CHECK (total_cents > 0),
        full_name    TEXT        NOT NULL,
        address_line TEXT        NOT NULL,
        city         TEXT        NOT NULL,
        postal_code  TEXT        NOT NULL,
        country      TEXT        NOT NULL,
        status       TEXT        NOT NULL DEFAULT 'placed',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS order_items (
        id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        order_id         INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        product_id       INTEGER REFERENCES products(id) ON DELETE SET NULL,
        product_name     TEXT    NOT NULL,
        unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
        quantity         INTEGER NOT NULL CHECK (quantity >= 1)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders (user_id, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items (order_id)
    """,
    # Accounting: a short record of security events. Passwords, codes and
    # TOTP secrets are never written here.
    """
    CREATE TABLE IF NOT EXISTS security_events (
        id         INTEGER     GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        user_id    INTEGER     REFERENCES users(id) ON DELETE SET NULL,
        username   TEXT        NOT NULL DEFAULT '',
        event      TEXT        NOT NULL,
        detail     TEXT        NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_security_events_user_id
        ON security_events (user_id, id DESC)
    """,
    # Simple fixed-window counters for rate limits, keyed by an internal name
    # such as "cart:12".
    """
    CREATE TABLE IF NOT EXISTS request_limits (
        key          TEXT             PRIMARY KEY,
        window_start DOUBLE PRECISION NOT NULL,
        count        INTEGER          NOT NULL
    )
    """,
    # Small product list for the store demo. Static starter data.
    """
    INSERT INTO products (name, description, price_cents, stock) VALUES
        ('AegisID Security Key', 'A USB key that adds a second proof when a site supports security keys.', 4900, 25),
        ('Hardware Security Token', 'A small token that shows a new one-time code for two-factor sign-in.', 5900, 12),
        ('Encrypted USB Drive 32GB', 'A 32 GB USB drive with built-in AES-256 encryption.', 3499, 18),
        ('Privacy Screen Filter', 'A film that narrows the screen view for laptop users.', 1999, 40),
        ('RFID Blocking Wallet', 'A slim wallet with a layer that shields contactless cards.', 2499, 30),
        ('Webcam Cover (3 pack)', 'Three sliding covers for laptop cameras.', 899, 60)
    ON CONFLICT (name) DO NOTHING
    """,
)


def _connect(url):
    # dict_row lets the code read row["column"], as the pages expect.
    return psycopg.connect(url, row_factory=dict_row)


def get_db():
    """Return the PostgreSQL connection for the current request."""

    if "db" not in g:
        url = current_app.config["DATABASE_URL"]
        connection = getattr(_local, "connection", None)
        if connection is not None and (
            connection.closed or getattr(_local, "url", None) != url
        ):
            try:
                connection.close()
            except psycopg.Error:
                pass
            connection = None
        if connection is None:
            connection = _connect(url)
            _local.connection = connection
            _local.url = url
        g.db = connection

    return g.db


def close_db(_error=None):
    """End the request transaction but keep the connection open for reuse."""

    connection = g.pop("db", None)
    if connection is None:
        return
    if connection.closed:
        if getattr(_local, "connection", None) is connection:
            _local.connection = None
        return
    try:
        connection.rollback()
    except psycopg.Error:
        # A broken connection is closed and dropped. The next request opens a
        # fresh one in get_db().
        try:
            connection.close()
        except psycopg.Error:
            pass
        if getattr(_local, "connection", None) is connection:
            _local.connection = None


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

    # Accounts made before two-factor support have no MFA columns.
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
        "mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE"
    )
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_secret TEXT"
    )
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_pending_secret TEXT"
    )
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
        "mfa_pending_expires DOUBLE PRECISION"
    )
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_last_step BIGINT"
    )

    # Accounts made before email verification have no email columns.
    connection.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT")
    connection.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_normalized TEXT"
    )
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_normalized "
        "ON users (email_normalized) WHERE email_normalized IS NOT NULL"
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
