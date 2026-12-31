"""CAPTCHA image routes for the React frontend service.

The JSON API creates challenges under ``/api/captcha/new``. Its replies point
to these two image addresses, which the frontend service forwards to this
service. The answer hash is never sent to the browser.
"""

import time

from flask import Blueprint, abort, make_response

from .captcha import MAX_TOKEN_LENGTH
from .db import get_db

captcha_bp = Blueprint("captcha", __name__)


@captcha_bp.route("/captcha/<token>.png")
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


@captcha_bp.route("/captcha/<token>/piece.png")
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
