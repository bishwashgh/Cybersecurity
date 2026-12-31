"""Time-based one-time passwords (TOTP) for two-factor sign-in.

TOTP is the public standard in RFC 6238. Google Authenticator and other
authenticator apps use it. The server and the app share one random secret.
The app shows a new 6-digit code every 30 seconds. The server checks the
code and refuses a code that was already used.

The shared secret is stored encrypted in the database. The key comes from
SECRET_KEY, so a copy of the database alone does not show the secret.
"""

import base64
import hashlib
import hmac
import time

import pyotp
import qrcode
from cryptography.fernet import Fernet, InvalidToken

ISSUER = "AegisID"
PERIOD_SECONDS = 30
DIGITS = 6
# Accept the current step and one step on each side, for small clock drift.
VALID_WINDOW = 1

# A sign-in challenge lasts 5 minutes. A setup secret lasts 10 minutes.
CHALLENGE_TTL_SECONDS = 300
SETUP_TTL_SECONDS = 600
MAX_CHALLENGE_LENGTH = 128


def _fernet(secret_key):
    """Build the Fernet cipher from SECRET_KEY."""

    digest = hashlib.sha256(
        f"{secret_key}:mfa-secret-v1".encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(secret, secret_key):
    """Encrypt a TOTP secret for storage."""

    return _fernet(secret_key).encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(token, secret_key):
    """Return the stored TOTP secret, or None when the token is bad."""

    if not isinstance(token, str) or not token:
        return None
    try:
        return _fernet(secret_key).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return None


def generate_secret():
    """Return a new random base32 secret for one account."""

    return pyotp.random_base32()


def provisioning_uri(secret, username):
    """Return the otpauth:// text that an authenticator app reads."""

    return pyotp.TOTP(
        secret, digits=DIGITS, interval=PERIOD_SECONDS
    ).provisioning_uri(name=username, issuer_name=ISSUER)


def qr_path(uri):
    """Return (SVG path text, grid size) for a QR code of the URI.

    The path uses one unit square per dark module. The browser draws it as
    SVG, so the page needs no image source and no extra library.
    """

    code = qrcode.QRCode(
        border=2,
        box_size=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
    )
    code.add_data(uri)
    code.make(fit=True)
    matrix = code.get_matrix()
    parts = []
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                parts.append(f"M{x} {y}h1v1h-1z")
    return "".join(parts), len(matrix)


def normalize_code(code):
    """Return a clean 6-digit code, or None when the input is not one."""

    if isinstance(code, int) and not isinstance(code, bool):
        code = str(code)
    if not isinstance(code, str):
        return None
    cleaned = "".join(code.split())
    if len(cleaned) != DIGITS or not cleaned.isdigit():
        return None
    return cleaned


def verify_code(secret, code, now=None, last_step=None):
    """Return the time step for a right code, or None.

    ``last_step`` is the last step that the server accepted for this account.
    A code from that step or an older step is refused, so the same code
    cannot work twice.
    """

    cleaned = normalize_code(code)
    if not isinstance(secret, str) or not secret or cleaned is None:
        return None

    now = time.time() if now is None else now
    current_step = int(now // PERIOD_SECONDS)
    totp = pyotp.TOTP(secret, digits=DIGITS, interval=PERIOD_SECONDS)

    matched_step = None
    for step in range(
        current_step - VALID_WINDOW, current_step + VALID_WINDOW + 1
    ):
        expected = totp.at(step * PERIOD_SECONDS)
        if hmac.compare_digest(expected, cleaned):
            matched_step = step
            break

    if matched_step is None:
        return None
    if last_step is not None and matched_step <= last_step:
        return None
    return matched_step


def challenge_hash(token, secret_key):
    """Return a keyed hash of a sign-in challenge token for the database."""

    return hmac.new(
        secret_key.encode("utf-8"),
        f"mfa-challenge:{token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
