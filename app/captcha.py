"""Server-side CAPTCHA challenges: text, image pick and swipe puzzle.

The browser receives public values only: a random token, one or two PNG images
and a short prompt. The answer is never put in HTML, JSON or a cookie. The
server stores a keyed hash of the answer, so a copy of the database alone does
not reveal it.

Each token works once. It is deleted when it is checked, even when the answer
is wrong. A token also expires after three minutes. When the user asks for a
new challenge, the old token is removed so only the newest challenge works.

Kinds:
- ``text``: a distorted 6-character code in one image. The user types it.
- ``image``: a 2x2 grid of shapes with labels A to D. The user picks the cell
  that shows the shape named in the prompt.
- ``swipe``: a picture with a dark square hole and a separate puzzle piece.
  The user drags a slider until the piece fills the hole. The slider position
  is the answer, and a small pixel tolerance lets a human finish by eye.
"""

import hashlib
import hmac
import io
import math
import os
import re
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

# Image-pick CAPTCHA.
IMAGE_WIDTH = 280
IMAGE_HEIGHT = 280
IMAGE_SHAPES = ("star", "triangle", "circle", "square", "diamond", "cross")

# Swipe-puzzle CAPTCHA.
SWIPE_WIDTH = 280
SWIPE_HEIGHT = 160
SWIPE_PIECE_SIZE = 56
SWIPE_PIECE_Y = 48
SWIPE_MAX_SLIDE = SWIPE_WIDTH - SWIPE_PIECE_SIZE
SWIPE_TOLERANCE = 4

CAPTCHA_KINDS = ("text", "image", "swipe")
DEFAULT_KIND = "text"
PROMPT_TEXT = "Type the 6 characters shown in the image."
PROMPT_SWIPE = "Slide the puzzle piece into the hole."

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
    """Ignore case and all spaces when checking a typed answer."""

    return "".join(answer.split()).upper()


def _answer_hash(token, answer, secret_key):
    """Make a keyed hash. A plain SHA-256 of a short answer is easy to guess."""

    message = f"{token}:{answer}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _save_png(image):
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


# ---------------------------------------------------------------------------
# Text CAPTCHA
# ---------------------------------------------------------------------------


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

    # A soft vertical gradient makes the background less flat than one colour.
    top_colour = (rng.randint(238, 250), rng.randint(240, 251), rng.randint(244, 254))
    bottom_colour = (rng.randint(212, 230), rng.randint(218, 236), rng.randint(228, 244))
    image = Image.new("RGB", (WIDTH, HEIGHT), top_colour)
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        ratio = y / max(1, HEIGHT - 1)
        row_colour = tuple(
            int(top_colour[channel] + (bottom_colour[channel] - top_colour[channel]) * ratio)
            for channel in range(3)
        )
        draw.line((0, y, WIDTH, y), fill=row_colour)

    # Coloured dots make simple character cutting harder.
    for _ in range(190):
        x = rng.randint(0, WIDTH - 1)
        y = rng.randint(0, HEIGHT - 1)
        radius = rng.randint(1, 2)
        shade = rng.randint(150, 215)
        colour = (shade, shade, min(255, shade + rng.randint(0, 25)))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour)

    # Two light waves sit behind the text.
    for _ in range(2):
        _draw_curved_line(draw, rng, rng.choice((1, 2)))

    tile_width, tile_height = 48, 64
    margin = 12
    step = (WIDTH - 2 * margin) / len(code)

    for index, character in enumerate(code):
        # Draw one character on a transparent tile so it can be turned, sheared
        # and moved alone. A different font size and angle for each letter add
        # more noise for OCR tools while a person can still read the code.
        tile = Image.new("RGBA", (tile_width, tile_height), (0, 0, 0, 0))
        tile_draw = ImageDraw.Draw(tile)
        font = _load_font(rng.randint(26, 36))
        ink = (rng.randint(8, 62), rng.randint(8, 62), rng.randint(20, 92), 255)
        tile_draw.text(
            (tile_width / 2, tile_height / 2),
            character,
            font=font,
            fill=ink,
            anchor="mm",
        )

        turned = tile.rotate(
            rng.uniform(-31, 31),
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
        # A small slant makes each glyph shape different.
        shear = rng.uniform(-0.20, 0.20)
        width, height = turned.size
        turned = turned.transform(
            (width, height),
            Image.Transform.AFFINE,
            (1, shear, -shear * height / 2, 0, 1, 0),
            resample=Image.Resampling.BICUBIC,
            fillcolor=(0, 0, 0, 0),
        )
        centre_x = margin + index * step + step / 2 + rng.uniform(-3, 3)
        centre_y = HEIGHT / 2 + rng.uniform(-8, 8)
        left = int(round(centre_x - turned.width / 2))
        top = int(round(centre_y - turned.height / 2))
        image.paste(turned, (left, top), turned)

    # Three more waves cross the text but leave most strokes readable.
    for _ in range(3):
        _draw_curved_line(draw, rng, rng.choice((1, 2)))

    # Small outlined arcs cross the letters and break clean edges.
    for _ in range(7):
        x = rng.randint(0, WIDTH)
        y = rng.randint(0, HEIGHT)
        radius = rng.randint(6, 20)
        shade = rng.randint(90, 160)
        colour = (shade, shade, min(255, shade + rng.randint(0, 30)))
        start = rng.randint(0, 180)
        draw.arc(
            (x - radius, y - radius, x + radius, y + radius),
            start,
            start + rng.randint(100, 240),
            fill=colour,
            width=rng.choice((1, 2)),
        )

    # A few light dots over the text add noise without hiding the letters.
    for _ in range(95):
        x = rng.randint(0, WIDTH - 1)
        y = rng.randint(0, HEIGHT - 1)
        radius = 1
        shade = rng.randint(135, 205)
        colour = (shade, shade, min(255, shade + rng.randint(0, 25)))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour)

    return _save_png(image)


# ---------------------------------------------------------------------------
# Image-pick CAPTCHA
# ---------------------------------------------------------------------------


def _draw_shape(draw, shape, centre_x, centre_y, size, colour):
    """Draw one filled shape on a cell of the image-pick CAPTCHA."""

    half = size / 2
    x0, y0 = centre_x - half, centre_y - half
    x1, y1 = centre_x + half, centre_y + half

    if shape == "circle":
        draw.ellipse((x0, y0, x1, y1), fill=colour)
    elif shape == "square":
        draw.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=colour)
    elif shape == "triangle":
        draw.polygon(
            [(centre_x, y0), (x1, y1), (x0, y1)], fill=colour
        )
    elif shape == "diamond":
        draw.polygon(
            [(centre_x, y0), (x1, centre_y), (centre_x, y1), (x0, centre_y)],
            fill=colour,
        )
    elif shape == "cross":
        arm = size * 0.34
        draw.rectangle(
            (centre_x - arm / 2, y0, centre_x + arm / 2, y1), fill=colour
        )
        draw.rectangle(
            (x0, centre_y - arm / 2, x1, centre_y + arm / 2), fill=colour
        )
    else:  # star
        points = []
        outer = half
        inner = half * 0.45
        for index in range(10):
            radius = outer if index % 2 == 0 else inner
            angle = -math.pi / 2 + index * math.pi / 5
            points.append(
                (
                    centre_x + radius * math.cos(angle),
                    centre_y + radius * math.sin(angle),
                )
            )
        draw.polygon(points, fill=colour)


def render_image_challenge(rng=None):
    """Draw a 2x2 grid of shapes and return (answer_cell, png, prompt)."""

    rng = rng or secrets.SystemRandom()
    cell = 120
    gap = 10
    origins = (
        (10, 10),            # A: top left
        (10 + cell + gap, 10),  # B: top right
        (10, 10 + cell + gap),  # C: bottom left
        (10 + cell + gap, 10 + cell + gap),  # D: bottom right
    )
    labels = ("A", "B", "C", "D")
    shapes = rng.sample(IMAGE_SHAPES, 4)
    target_index = rng.randrange(4)
    target_shape = shapes[target_index]
    answer = labels[target_index]

    background = (rng.randint(236, 246), rng.randint(240, 248), rng.randint(244, 252))
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), background)
    draw = ImageDraw.Draw(image)
    label_font = _load_font(20)

    palette = (
        (28, 78, 216),
        (13, 148, 136),
        (192, 38, 211),
        (217, 70, 40),
        (22, 163, 74),
        (180, 83, 9),
    )
    for index, (left, top) in enumerate(origins):
        shade = rng.randint(248, 255)
        draw.rounded_rectangle(
            (left, top, left + cell, top + cell),
            radius=14,
            fill=(shade, shade, shade),
            outline=(196, 208, 222),
            width=2,
        )
        draw.text(
            (left + 10, top + 8),
            labels[index],
            font=label_font,
            fill=(70, 86, 104),
        )
        # A few small marks in each cell add noise.
        for _ in range(10):
            dx = rng.randint(14, cell - 14)
            dy = rng.randint(14, cell - 14)
            radius = rng.randint(1, 2)
            mark = rng.randint(150, 200)
            draw.ellipse(
                (left + dx - radius, top + dy - radius, left + dx + radius, top + dy + radius),
                fill=(mark, mark, min(255, mark + 20)),
            )

        # Draw the shape on its own layer and turn it a little, so a simple
        # shape matcher does not see the same upright drawing every time.
        colour = palette[rng.randrange(len(palette))]
        layer = Image.new("RGBA", (cell, cell), (0, 0, 0, 0))
        layer_draw = ImageDraw.Draw(layer)
        _draw_shape(
            layer_draw,
            shapes[index],
            cell / 2,
            cell / 2 + 8,
            70,
            colour + (255,),
        )
        turned = layer.rotate(
            rng.uniform(-24, 24),
            resample=Image.Resampling.BICUBIC,
            expand=False,
        )
        image.paste(turned, (left, top), turned)

    prompt = f"Which cell shows the {target_shape}?"
    return answer, _save_png(image), prompt


def generate_image_challenge():
    """Return (answer_cell, png, prompt). Tests can replace this."""

    return render_image_challenge()


# ---------------------------------------------------------------------------
# Swipe-puzzle CAPTCHA
# ---------------------------------------------------------------------------


def render_swipe_challenge(rng=None):
    """Draw a picture with a hole and a piece. Return (target_x, bg, piece, prompt)."""

    rng = rng or secrets.SystemRandom()
    width, height, size, hole_y = (
        SWIPE_WIDTH,
        SWIPE_HEIGHT,
        SWIPE_PIECE_SIZE,
        SWIPE_PIECE_Y,
    )

    # A soft vertical gradient with random coloured marks gives the eye
    # enough detail to line the piece up with the hole.
    top = (rng.randint(225, 245), rng.randint(235, 250), rng.randint(245, 255))
    bottom = (rng.randint(150, 190), rng.randint(185, 220), rng.randint(215, 245))
    base = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(base)
    for y in range(height):
        ratio = y / max(1, height - 1)
        colour = tuple(
            int(top[channel] + (bottom[channel] - top[channel]) * ratio)
            for channel in range(3)
        )
        draw.line((0, y, width, y), fill=colour)

    for _ in range(10):
        cx = rng.randint(0, width)
        cy = rng.randint(0, height)
        radius = rng.randint(10, 34)
        colour = (
            rng.randint(40, 120),
            rng.randint(90, 170),
            rng.randint(150, 230),
        )
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=colour)

    for _ in range(4):
        x = rng.randint(0, width)
        draw.line(
            (x, 0, rng.randint(0, width), height),
            fill=(rng.randint(30, 80), rng.randint(50, 110), rng.randint(90, 160)),
            width=rng.randint(2, 5),
        )

    # Outlined boxes add detail that is not part of the puzzle piece.
    for _ in range(6):
        rx = rng.randint(0, width - 44)
        ry = rng.randint(0, height - 28)
        box_colour = (
            rng.randint(60, 140),
            rng.randint(90, 180),
            rng.randint(150, 230),
        )
        draw.rectangle(
            (rx, ry, rx + rng.randint(16, 40), ry + rng.randint(10, 24)),
            outline=box_colour,
            width=rng.randint(1, 2),
        )

    paper = ImageDraw.Draw(base)
    for _ in range(90):
        px = rng.randint(0, width - 1)
        py = rng.randint(0, height - 1)
        paper.point((px, py), fill=(255, 255, 255))

    target_x = rng.randint(80, SWIPE_MAX_SLIDE - 24)
    piece = base.crop((target_x, hole_y, target_x + size, hole_y + size))
    piece_png = _save_png(piece)

    # Cut the dark hole after the piece has been copied.
    draw.rectangle(
        (target_x, hole_y, target_x + size - 1, hole_y + size - 1),
        fill=(18, 28, 48),
    )
    draw.rectangle(
        (target_x - 1, hole_y - 1, target_x + size, hole_y + size),
        outline=(255, 255, 255),
        width=1,
    )
    return target_x, _save_png(base), piece_png, PROMPT_SWIPE


def generate_swipe_challenge():
    """Return (answer_x_text, background_png, piece_png, prompt)."""

    target_x, background, piece, prompt = render_swipe_challenge()
    return str(target_x), background, piece, prompt


# ---------------------------------------------------------------------------
# Storage and checks
# ---------------------------------------------------------------------------


def _canonical_answer(kind, answer):
    if kind == "swipe":
        return str(int(answer))
    return _normalize_answer(answer)


def _owner_hash(owner, secret_key):
    """Keyed hash of the session value that owns a CAPTCHA, or None."""

    if not isinstance(owner, str) or not owner:
        return None
    return _answer_hash("captcha-owner", owner, secret_key)


def create_captcha(
    db,
    secret_key,
    now=None,
    replace_token=None,
    kind=DEFAULT_KIND,
    owner=None,
):
    """Save a new CAPTCHA and return its public token.

    ``kind`` is one of ``text``, ``image`` or ``swipe``. When ``replace_token``
    is a valid token string, that old record is removed in the same
    transaction. The refresh button uses this so only the newest challenge
    works. When ``owner`` is given, only that session can use the challenge.
    """

    if kind not in CAPTCHA_KINDS:
        raise ValueError("Unknown CAPTCHA kind.")

    now = time.time() if now is None else now

    # Build the new record first. If drawing fails, the old CAPTCHA is kept.
    token = secrets.token_urlsafe(24)

    try:
        if kind == "text":
            code = generate_code()
            answer = _normalize_answer(code)
            image_png = render_image(code)
            piece_png = None
            prompt = PROMPT_TEXT
        elif kind == "image":
            answer, image_png, prompt = generate_image_challenge()
            answer = _normalize_answer(answer)
            piece_png = None
        else:
            answer, image_png, piece_png, prompt = generate_swipe_challenge()
            answer = _canonical_answer(kind, answer)
    except ValueError:
        raise

    answer_hash = _answer_hash(token, answer, secret_key)

    # Remove expired records and, when asked, the previous challenge's record.
    db.execute("DELETE FROM captchas WHERE expires_at <= %s", (now,))
    if isinstance(replace_token, str) and 0 < len(replace_token) <= MAX_TOKEN_LENGTH:
        db.execute("DELETE FROM captchas WHERE token = %s", (replace_token,))

    # Parameter markers (%s) keep values out of the SQL text.
    db.execute(
        "INSERT INTO captchas "
        "(token, answer_hash, owner_hash, image_png, piece_png, kind, prompt, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (
            token,
            answer_hash,
            _owner_hash(owner, secret_key),
            image_png,
            piece_png,
            kind,
            prompt,
            now + TTL_SECONDS,
        ),
    )
    db.commit()
    return token


def consume_captcha(db, token, answer, secret_key, now=None, owner=None):
    """Check and delete a CAPTCHA in one step. Return True only when valid.

    A token made with ``owner`` is accepted only with the same owner value.
    A wrong owner uses up the token, as a wrong answer does.
    """

    if not isinstance(token, str) or not isinstance(answer, str):
        return False
    if not token or len(token) > MAX_TOKEN_LENGTH or len(answer) > MAX_ANSWER_LENGTH:
        return False

    now = time.time() if now is None else now

    # DELETE ... RETURNING removes the row before the answer is checked. Two
    # requests cannot both use the same token, and a wrong guess uses it up.
    row = db.execute(
        "DELETE FROM captchas WHERE token = %s "
        "RETURNING answer_hash, owner_hash, expires_at, kind",
        (token,),
    ).fetchone()
    db.commit()

    if row is None or row["expires_at"] <= now:
        return False

    # The challenge belongs to the session that asked for it.
    stored_owner = row.get("owner_hash")
    if stored_owner is not None:
        expected_owner = _owner_hash(owner, secret_key)
        if expected_owner is None or not hmac.compare_digest(stored_owner, expected_owner):
            return False

    kind = row.get("kind") or DEFAULT_KIND

    if kind == "swipe":
        cleaned = answer.strip()
        if re.fullmatch(r"\d{1,4}", cleaned) is None:
            return False
        value = int(cleaned)
        if not 0 <= value <= SWIPE_MAX_SLIDE:
            return False
        # The user drags by eye, so accept the target and nearby positions.
        for offset in range(-SWIPE_TOLERANCE, SWIPE_TOLERANCE + 1):
            candidate = value + offset
            if not 0 <= candidate <= SWIPE_MAX_SLIDE:
                continue
            expected = _answer_hash(token, str(candidate), secret_key)
            if hmac.compare_digest(row["answer_hash"], expected):
                return True
        return False

    expected = _answer_hash(token, _normalize_answer(answer), secret_key)
    return hmac.compare_digest(row["answer_hash"], expected)
