"""Tests for the image-pick and swipe-puzzle CAPTCHA types."""

import io

import pytest
from PIL import Image

from app import captcha as captcha_module
from app.captcha import (
    CAPTCHA_KINDS,
    IMAGE_HEIGHT,
    IMAGE_WIDTH,
    SWIPE_HEIGHT,
    SWIPE_MAX_SLIDE,
    SWIPE_PIECE_SIZE,
    SWIPE_TOLERANCE,
    SWIPE_WIDTH,
    consume_captcha,
    create_captcha,
    render_image_challenge,
    render_swipe_challenge,
)
from app.db import get_db
from conftest import TEST_SECRET_KEY, TEST_CAPTCHA_CODE, fetch_registration_form


def make_captcha(app, kind, now=None):
    with app.app_context():
        return create_captcha(get_db(), TEST_SECRET_KEY, now=now, kind=kind)


def check_captcha(app, token, answer, now=None):
    with app.app_context():
        return consume_captcha(get_db(), token, answer, TEST_SECRET_KEY, now=now)


def captcha_row(app, token):
    with app.app_context():
        return get_db().execute(
            "SELECT * FROM captchas WHERE token = %s", (token,)
        ).fetchone()


def test_captcha_kinds_are_text_image_and_swipe():
    assert CAPTCHA_KINDS == ("text", "image", "swipe")
    assert set(CAPTCHA_KINDS) == {"text", "image", "swipe"}


def test_unknown_kind_is_rejected(app):
    with app.app_context():
        with pytest.raises(ValueError):
            create_captcha(get_db(), TEST_SECRET_KEY, kind="video")


def test_text_kind_is_still_the_default(app):
    with app.app_context():
        token = create_captcha(get_db(), TEST_SECRET_KEY)
        row = get_db().execute(
            "SELECT kind, prompt FROM captchas WHERE token = %s", (token,)
        ).fetchone()

    assert row["kind"] == "text"
    assert "characters" in row["prompt"].lower()
    assert check_captcha(app, token, TEST_CAPTCHA_CODE) is True


def test_image_challenge_draws_four_cells_and_asks_for_a_shape():
    for _ in range(10):
        answer, png, prompt = render_image_challenge()
        assert answer in ("A", "B", "C", "D")
        assert prompt.startswith("Which cell shows the ")
        assert prompt.endswith("?")
        image = Image.open(io.BytesIO(png))
        assert image.format == "PNG"
        assert image.size == (IMAGE_WIDTH, IMAGE_HEIGHT)


def test_image_captcha_checks_the_cell_letter(app, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_image_challenge",
        lambda: ("C", b"\x89PNG\r\n\x1a\nimage", "Which cell shows the star?"),
    )
    token = make_captcha(app, "image")
    row = captcha_row(app, token)

    assert row["kind"] == "image"
    assert row["piece_png"] is None
    assert check_captcha(app, token, " c ") is True


def test_image_captcha_rejects_a_wrong_cell_and_uses_the_token(app, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_image_challenge",
        lambda: ("B", b"\x89PNG\r\n\x1a\nimage", "Which cell shows the star?"),
    )
    token = make_captcha(app, "image")

    assert check_captcha(app, token, "A") is False
    assert check_captcha(app, token, "B") is False
    assert captcha_row(app, token) is None


def test_swipe_challenge_draws_background_and_piece():
    for _ in range(10):
        target_x, background, piece, prompt = render_swipe_challenge()
        assert 0 < target_x <= SWIPE_MAX_SLIDE
        assert "hole" in prompt.lower()
        background_image = Image.open(io.BytesIO(background))
        piece_image = Image.open(io.BytesIO(piece))
        assert background_image.size == (SWIPE_WIDTH, SWIPE_HEIGHT)
        assert piece_image.size == (SWIPE_PIECE_SIZE, SWIPE_PIECE_SIZE)


def test_swipe_captcha_accepts_the_target_and_nearby_positions(app, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("120", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    token = make_captcha(app, "swipe")
    row = captcha_row(app, token)

    assert row["kind"] == "swipe"
    assert row["piece_png"].startswith(b"\x89PNG")
    assert check_captcha(app, token, str(120 + SWIPE_TOLERANCE)) is True


def test_swipe_captcha_rejects_far_or_bad_answers(app, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("120", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    for bad_answer in ("100", f"{120 + SWIPE_TOLERANCE + 1}", "abc", "-5", "9999"):
        token = make_captcha(app, "swipe")
        assert check_captcha(app, token, bad_answer) is False
        assert captcha_row(app, token) is None


def test_swipe_token_works_once(app, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("90", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    token = make_captcha(app, "swipe")

    assert check_captcha(app, token, "92") is True
    assert check_captcha(app, token, "90") is False


def test_piece_route_serves_only_swipe_captchas(app, client, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("90", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    swipe_token = make_captcha(app, "swipe")
    text_token = make_captcha(app, "text")

    assert client.get(f"/captcha/{swipe_token}/piece.png").status_code == 200
    assert client.get(f"/captcha/{text_token}/piece.png").status_code == 404
    assert client.get("/captcha/not-a-token/piece.png").status_code == 404


def test_refresh_endpoint_can_create_image_and_swipe_kinds(app, client, monkeypatch):
    monkeypatch.setattr(
        captcha_module,
        "generate_image_challenge",
        lambda: ("D", b"\x89PNG\r\n\x1a\nimage", "Which cell shows the circle?"),
    )
    monkeypatch.setattr(
        captcha_module,
        "generate_swipe_challenge",
        lambda: ("90", b"\x89PNG\r\n\x1a\nbg", b"\x89PNG\r\n\x1a\npiece", "Slide the puzzle piece into the hole."),
    )
    _response, _token, csrf = fetch_registration_form(client)

    for kind in ("image", "swipe"):
        response = client.post(
            "/captcha/new",
            headers={"X-CSRF-Token": csrf},
            json={"kind": kind},
        )
        assert response.status_code == 200
        data = response.get_json()
        assert set(data) == {"token", "image_url"}
        with app.app_context():
            row = get_db().execute(
                "SELECT kind FROM captchas WHERE token = %s", (data["token"],)
            ).fetchone()
        assert row["kind"] == kind

    bad = client.post(
        "/captcha/new",
        headers={"X-CSRF-Token": csrf},
        json={"kind": "video"},
    )
    assert bad.status_code == 400
