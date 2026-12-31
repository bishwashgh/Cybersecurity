"""Small fixed-window rate limits, kept in PostgreSQL.

Each key has a window start time and a counter. When the window ends, the
counter starts again from 1. The upsert is one statement, so two requests
cannot lose a count.
"""

import time


def check_rate_limit(connection, key, limit, window_seconds, now=None):
    """Count one request for ``key``. Return True when it is allowed.

    ``key`` is an internal name, such as ``cart:12``. It never holds user
    text, so it is safe to use as a primary key.
    """

    now = time.time() if now is None else now
    window_start = now - window_seconds

    row = connection.execute(
        """
        INSERT INTO request_limits (key, window_start, count)
        VALUES (%s, %s, 1)
        ON CONFLICT (key) DO UPDATE SET
            count = CASE
                WHEN request_limits.window_start <= %s THEN 1
                ELSE request_limits.count + 1
            END,
            window_start = CASE
                WHEN request_limits.window_start <= %s THEN %s
                ELSE request_limits.window_start
            END
        RETURNING count
        """,
        (key, now, window_start, window_start, now),
    ).fetchone()
    connection.commit()
    return row["count"] <= limit
