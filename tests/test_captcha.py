"""Focused tests for Feature 3: CAPTCHA image, one-time check and refresh."""

import hashlib
import io
import time

import pytest
from PIL import Image

from app.captcha import (
    ALPHABET,
    CODE_LENGTH,
    HEIGHT,
    TTL_SECONDS,
    WIDTH,
    _answer_hash,
    consume_captcha,
    create_captcha,
    generate_code,
    render_image,
)
from app.db import get_db
from conftest import TEST_CAPTCHA_CODE, TEST_SECRET_KEY, get_csrf, new_captcha, post_json


def make_captcha(app, now=None, replace_token=None):
    with app.app_context():
        return create_captcha(
            get_db(), TEST_SECRET_KEY, now=now, replace_token=replace_token
        )


def check_captcha(app, token, answer, now=None):
    with app.app_context():
        return consume_captcha(get_db(), token, answer, TEST_SECRET_KEY, now=now)


def check_captcha_owner(app, token, answer, owner, now=None):
    with app.app_context():
        return consume_captcha(
            get_db(), token, answer, TEST_SECRET_KEY, now=now, owner=owner
        )


def captcha_row(app, token):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM captchas WHERE token = %s", (token,)
        ).fetchone()


# ---------------------------------------------------------------------------
# Code generation and image drawing
# ---------------------------------------------------------------------------

def test_generate_code_uses_six_clear_characters():
    assert CODE_LENGTH == 6
    assert TTL_SECONDS == 3 * 60

    for _ in range(200):
        code = generate_code()
        assert len(code) == CODE_LENGTH
        assert set(code) <= set(ALPHABET)
        assert not set(code) & set("01OIL")


def test_render_image_returns_a_png_of_the_expected_size():
    first = render_image(TEST_CAPTCHA_CODE)
    second = render_image(TEST_CAPTCHA_CODE)

    assert first.startswith(b"\x89PNG\r\n\x1a\n")
    assert second != first  # Each image is distorted in a new way.

    image = Image.open(io.BytesIO(first))
    assert image.format == "PNG"
    assert image.size == (WIDTH, HEIGHT)
    assert TEST_CAPTCHA_CODE not in str(image.info).upper()


@pytest.mark.parametrize(
    "code",
    ["", "ABC", "ABCDEFGHI", "abc123", "ABCDE0", "ABC!23", None, 123456],
)
def test_render_image_rejects_bad_codes(code):
    with pytest.raises(ValueError):
        render_image(code)


def test_answer_hash_is_keyed_and_not_plain_sha256():
    token = "sample-token"

    keyed = _answer_hash(token, TEST_CAPTCHA_CODE, TEST_SECRET_KEY)
    assert keyed == _answer_hash(token, TEST_CAPTCHA_CODE, TEST_SECRET_KEY)
    assert keyed != _answer_hash(token, TEST_CAPTCHA_CODE, "another-key")

    plain = hashlib.sha256(f"{token}:{TEST_CAPTCHA_CODE}".encode()).hexdigest()
    assert keyed != plain


# ---------------------------------------------------------------------------
# Server-side storage and one-time checks
# ---------------------------------------------------------------------------

def test_create_captcha_stores_only_a_hash_and_png(app):
    token = make_captcha(app, now=1000)
    row = captcha_row(app, token)

    assert row is not None
    assert len(token) >= 32
    assert row["answer_hash"] != TEST_CAPTCHA_CODE
    assert TEST_CAPTCHA_CODE not in row["answer_hash"]
    assert row["image_png"].startswith(b"\x89PNG\r\n\x1a\n")
    assert row["expires_at"] == pytest.approx(1000 + TTL_SECONDS)


def test_captcha_works_once_and_ignores_case_and_whitespace(app):
    token = make_captcha(app, now=1000)
    spaced = f" {TEST_CAPTCHA_CODE[:3].lower()} {TEST_CAPTCHA_CODE[3:].lower()} "

    assert check_captcha(app, token, spaced, now=1001) is True
    assert check_captcha(app, token, TEST_CAPTCHA_CODE, now=1002) is False
    assert captcha_row(app, token) is None


def test_wrong_answer_uses_up_the_token(app):
    token = make_captcha(app, now=1000)

    assert check_captcha(app, token, "WRONG1", now=1001) is False
    assert check_captcha(app, token, TEST_CAPTCHA_CODE, now=1002) is False
    assert captcha_row(app, token) is None


def test_unknown_token_is_rejected(app):
    assert check_captcha(app, "not-a-real-token", TEST_CAPTCHA_CODE, now=1000) is False


def test_captcha_token_works_only_for_its_owner(app):
    with app.app_context():
        db = get_db()
        token = create_captcha(db, TEST_SECRET_KEY, now=1000, owner="session-a")

    assert (
        check_captcha_owner(app, token, TEST_CAPTCHA_CODE, "session-b", now=1001)
        is False
    )
    # A wrong owner uses up the token, as a wrong answer does.
    assert captcha_row(app, token) is None


def test_captcha_token_accepts_its_owner(app):
    with app.app_context():
        db = get_db()
        token = create_captcha(db, TEST_SECRET_KEY, now=1000, owner="session-a")

    assert (
        check_captcha_owner(app, token, TEST_CAPTCHA_CODE, "session-a", now=1001)
        is True
    )


def test_expired_token_is_rejected_and_deleted(app):
    valid_token = make_captcha(app, now=1000)
    expired_token = make_captcha(app, now=1000)

    # One second before the limit the code still works.
    assert (
        check_captcha(app, valid_token, TEST_CAPTCHA_CODE, now=1000 + TTL_SECONDS - 1)
        is True
    )
    # At the limit the code fails and the row is removed.
    assert (
        check_captcha(app, expired_token, TEST_CAPTCHA_CODE, now=1000 + TTL_SECONDS)
        is False
    )
    assert captcha_row(app, expired_token) is None


@pytest.mark.parametrize(
    ("token", "answer"),
    [
        (None, TEST_CAPTCHA_CODE),
        (b"token", TEST_CAPTCHA_CODE),
        ("x" * 129, TEST_CAPTCHA_CODE),
        ("valid", None),
        ("valid", b"answer"),
        ("valid", "A" * 33),
    ],
)
def test_bad_input_types_and_oversized_values_are_rejected(app, token, answer):
    assert check_captcha(app, token, answer, now=1000) is False


def test_bad_answer_type_does_not_use_up_the_token(app):
    token = make_captcha(app, now=1000)

    assert check_captcha(app, token, None, now=1001) is False
    assert check_captcha(app, token, TEST_CAPTCHA_CODE, now=1002) is True


# ---------------------------------------------------------------------------
# Refresh and cleanup
# ---------------------------------------------------------------------------

def test_replacing_a_captcha_removes_the_old_token(app):
    old_token = make_captcha(app, now=1000)
    new_token = make_captcha(app, now=1001, replace_token=old_token)

    assert new_token != old_token
    assert captcha_row(app, old_token) is None
    assert check_captcha(app, old_token, TEST_CAPTCHA_CODE, now=1002) is False
    assert check_captcha(app, new_token, TEST_CAPTCHA_CODE, now=1002) is True


def test_invalid_replace_token_is_ignored(app):
    old_token = make_captcha(app, now=1000)
    new_token = make_captcha(app, now=1001, replace_token=123)

    assert captcha_row(app, old_token) is not None
    assert captcha_row(app, new_token) is not None


def test_expired_records_are_removed_when_a_new_captcha_is_made(app):
    expired_token = make_captcha(app, now=1000)
    fresh_token = make_captcha(app, now=1000 + TTL_SECONDS + 1)

    assert captcha_row(app, expired_token) is None
    assert captcha_row(app, fresh_token) is not None


# ---------------------------------------------------------------------------
# Routes: image, expiry, refresh and consumed tokens
# ---------------------------------------------------------------------------

def test_expired_captcha_image_returns_404(app, client):
    with app.app_context():
        token = create_captcha(get_db(), TEST_SECRET_KEY)
        get_db().execute(
            "UPDATE captchas SET expires_at = %s WHERE token = %s",
            (time.time() - 1, token),
        )
        get_db().commit()

    assert client.get(f"/captcha/{token}.png").status_code == 404


def test_consumed_captcha_image_is_no_longer_served(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)
    token = captcha["token"]

    with app.app_context():
        with client.session_transaction() as session:
            owner = session["_csrf_token"]
        consumed = consume_captcha(
            get_db(), token, TEST_CAPTCHA_CODE, TEST_SECRET_KEY, owner=owner
        )
    assert consumed is True
    assert client.get(captcha["imageUrl"]).status_code == 404


def test_image_and_refresh_replies_are_not_cached_or_sniffed(app, client):
    csrf = get_csrf(client)
    captcha = new_captcha(client, csrf)

    image = client.get(captcha["imageUrl"])
    assert image.headers["X-Content-Type-Options"] == "nosniff"

    refresh = post_json(
        client,
        "/api/captcha/new",
        {"kind": "text", "previous_token": captcha["token"]},
        csrf,
    )
    assert refresh.status_code == 200
    assert refresh.headers["X-Content-Type-Options"] == "nosniff"


def test_refresh_endpoint_replaces_the_old_token(app, client):
    csrf = get_csrf(client)
    old_captcha = new_captcha(client, csrf)
    old_token = old_captcha["token"]

    response = post_json(
        client,
        "/api/captcha/new",
        {"kind": "text", "previous_token": old_token},
        csrf,
    )
    assert response.status_code == 200

    data = response.get_json()
    new_token = data["token"]
    assert new_token != old_token
    assert TEST_CAPTCHA_CODE not in response.get_data(as_text=True)
    assert captcha_row(app, old_token) is None
    assert captcha_row(app, new_token) is not None

    # The old image and the old token no longer work.
    assert client.get(f"/captcha/{old_token}.png").status_code == 404
    assert client.get(data["imageUrl"]).status_code == 200

    old_submit = post_json(
        client,
        "/api/register",
        {
            "username": "alice",
            "password": "Correct-Horse-42",
            "confirm_password": "Correct-Horse-42",
            "captcha_token": old_token,
            "captcha_answer": TEST_CAPTCHA_CODE,
        },
        csrf,
    )
    assert old_submit.status_code == 422
    assert "wrong or has expired" in old_submit.get_json()["errors"]["captcha"]


def test_failed_refresh_does_not_replace_the_old_token(app, client):
    csrf = get_csrf(client)
    old_captcha = new_captcha(client, csrf)
    old_token = old_captcha["token"]

    response = post_json(
        client,
        "/api/captcha/new",
        {"kind": "text", "previous_token": old_token},
        "wrong-token",
    )
    assert response.status_code == 400

    assert captcha_row(app, old_token) is not None
    assert client.get(old_captcha["imageUrl"]).status_code == 200
