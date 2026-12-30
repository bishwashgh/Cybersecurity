"""Server-side image CAPTCHA.

The browser receives two public values: a random token and a PNG image. The
answer is never put in HTML, JSON or a cookie. The server stores a keyed hash
of the answer, so a copy of the database alone does not reveal the code.

Each token works once. It is deleted when it is checked, even when the answer
is wrong. A token also expires after three minutes. When the user asks for a
new code, the old token is removed so only the newest image works.
"""

import hashlib
import hmac
import io
import math
import os
import secrets
import time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

# No 0/O, 1/I/L: these letters are easy to confuse in a distorted image.
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
TTL_SECONDS = 180
WIDTH = 240
HEIGHT = 80
MIN_CODE_LENGTH = 4
MAX_CODE_LENGTH = 8
MAX_TOKEN_LENGTH = 128
MAX_ANSWER_LENGTH = 32

_FONT_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf",
)


def generate_code(length=CODE_LENGTH):
    """Return a random code. Tests replace this with a known code."""

    return "".join(secrets.choice(ALPHABET) for _ in range(length))


@lru_cache(maxsize=8)
def _load_font(size):
    """Load a bold font, with a Pillow fallback when no system font exists."""

    for path in _FONT_PATHS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Older Pillow versions do not accept a size.
        return ImageFont.load_default()


def _normalize_answer(answer):
    """Ignore case and all spaces when checking a typed CAPTCHA code."""

    return "".join(answer.split()).upper()


def _answer_hash(token, answer, secret_key):
    """Make a keyed hash. A plain SHA-256 of a short code is easy to guess."""

    message = f"{token}:{answer}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _draw_curved_line(draw, rng, width):
    """Draw one thin wave across the image to break up clean letter edges."""

    amplitude = rng.uniform(5, 13)
    frequency = rng.uniform(1.0, 2.2)
    phase = rng.uniform(0, 2 * math.pi)
    centre_y = rng.randint(16, HEIGHT - 16)

    points = []
    for x in range(0, WIDTH + 1, 6):
        y = centre_y + amplitude * math.sin(
            frequency * 2 * math.pi * x / WIDTH + phase
        )
        points.append((x, int(round(y))))

    shade = rng.randint(95, 155)
    colour = (shade, shade, min(255, shade + rng.randint(0, 30)))
    draw.line(points, fill=colour, width=width)


def render_image(code):
    """Draw the code as a PNG with shifts, turns, noise and curved lines.

    The code is checked first so this function cannot be used with empty text
    or characters that the CAPTCHA alphabet does not allow.
    """

    if (
        not isinstance(code, str)
        or not MIN_CODE_LENGTH <= len(code) <= MAX_CODE_LENGTH
        or any(character not in ALPHABET for character in code)
    ):
        raise ValueError("CAPTCHA code must use 4 to 8 allowed characters.")

    rng = secrets.SystemRandom()
    image = Image.new(
        "RGB",
        (WIDTH, HEIGHT),
        (rng.randint(238, 250), rng.randint(240, 250), rng.randint(242, 252)),
    )
    draw = ImageDraw.Draw(image)

    # Coloured dots make simple character cutting harder.
    for _ in range(140):
        x = rng.randint(0, WIDTH - 1)
        y = rng.randint(0, HEIGHT - 1)
        radius = rng.randint(1, 2)
        shade = rng.randint(165, 220)
        colour = (shade, shade, min(255, shade + rng.randint(0, 20)))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour)

    # One light wave sits behind the text.
    _draw_curved_line(draw, rng, 1)

    tile_width, tile_height = 48, 64
    margin = 12
    step = (WIDTH - 2 * margin) / len(code)

    for index, character in enumerate(code):
        # Draw one character on a transparent tile so it can be turned and
        # moved alone. A different font size for each letter adds more noise.
        tile = Image.new("RGBA", (tile_width, tile_height), (0, 0, 0, 0))
        tile_draw = ImageDraw.Draw(tile)
        font = _load_font(rng.randint(29, 35))
        ink = (rng.randint(10, 70), rng.randint(10, 70), rng.randint(25, 100), 255)
        tile_draw.text(
            (tile_width / 2, tile_height / 2),
            character,
            font=font,
            fill=ink,
            anchor="mm",
        )

        turned = tile.rotate(
            rng.uniform(-24, 24),
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
        centre_x = margin + index * step + step / 2 + rng.uniform(-2.5, 2.5)
        centre_y = HEIGHT / 2 + rng.uniform(-7, 7)
        left = int(round(centre_x - turned.width / 2))
        top = int(round(centre_y - turned.height / 2))
        image.paste(turned, (left, top), turned)

    # Two more thin waves cross the text but leave most strokes readable.
    for _ in range(2):
        _draw_curved_line(draw, rng, rng.choice((1, 2)))

    # A few light dots over the text add noise without hiding the letters.
    for _ in range(60):
        x = rng.randint(0, WIDTH - 1)
        y = rng.randint(0, HEIGHT - 1)
        radius = 1
        shade = rng.randint(150, 210)
        colour = (shade, shade, min(255, shade + rng.randint(0, 25)))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour)

    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def create_captcha(db, secret_key, now=None, replace_token=None):
    """Save a new CAPTCHA and return its public token.

    When ``replace_token`` is a valid token string, that old record is removed
    in the same transaction. The refresh button uses this so only the newest
    image works.
    """

    now = time.time() if now is None else now

    # Build the new record first. If drawing fails, the old CAPTCHA is kept.
    token = secrets.token_urlsafe(24)
    code = generate_code()
    answer_hash = _answer_hash(token, code, secret_key)
    image_png = render_image(code)

    # Remove expired records and, when asked, the previous image's record.
    db.execute("DELETE FROM captchas WHERE expires_at <= %s", (now,))
    if isinstance(replace_token, str) and 0 < len(replace_token) <= MAX_TOKEN_LENGTH:
        db.execute("DELETE FROM captchas WHERE token = %s", (replace_token,))

    # Parameter markers (%s) keep values out of the SQL text.
    db.execute(
        "INSERT INTO captchas (token, answer_hash, image_png, expires_at) VALUES (%s, %s, %s, %s)",
        (token, answer_hash, image_png, now + TTL_SECONDS),
    )
    db.commit()
    return token


def consume_captcha(db, token, answer, secret_key, now=None):
    """Check and delete a CAPTCHA in one step. Return True only when valid."""

    if not isinstance(token, str) or not isinstance(answer, str):
        return False
    if not token or len(token) > MAX_TOKEN_LENGTH or len(answer) > MAX_ANSWER_LENGTH:
        return False

    now = time.time() if now is None else now

    # DELETE ... RETURNING removes the row before the answer is checked. Two
    # requests cannot both use the same token, and a wrong guess uses it up.
    row = db.execute(
        "DELETE FROM captchas WHERE token = %s RETURNING answer_hash, expires_at",
        (token,),
    ).fetchone()
    db.commit()

    if row is None or row["expires_at"] <= now:
        return False

    expected = _answer_hash(token, _normalize_answer(answer), secret_key)
    return hmac.compare_digest(row["answer_hash"], expected)
