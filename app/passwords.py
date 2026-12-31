"""Argon2id password hashing.

Argon2id is the recommended password hash for new systems. It is slow and
needs a lot of memory on purpose, so guessing many passwords is expensive.
The library makes a new random salt for each password and stores the salt and
the settings inside the returned text. The plain password is never stored.
"""

import threading

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# OWASP-style settings for a teaching prototype: 64 MiB memory, 3 passes and
# 4 lanes. The hash text records these values, so they can be raised later.
TIME_COST = 3
MEMORY_COST_KIB = 65536
PARALLELISM = 4
HASH_LENGTH = 32
SALT_LENGTH = 16

_HASHER = PasswordHasher(
    time_cost=TIME_COST,
    memory_cost=MEMORY_COST_KIB,
    parallelism=PARALLELISM,
    hash_len=HASH_LENGTH,
    salt_len=SALT_LENGTH,
    type=Type.ID,
)


def hash_password(password):
    """Return an Argon2id hash string for a plain password."""

    if not isinstance(password, str) or password == "":
        raise TypeError("Password must be a non-empty string.")
    return _HASHER.hash(password)


def verify_password(password_hash, password):
    """Return True when the password matches the stored Argon2id hash.

    A bad or unknown hash format returns False instead of an error. This keeps
    the login code simple and avoids leaking why a check failed.
    """

    if not isinstance(password_hash, str) or not isinstance(password, str):
        return False
    try:
        return _HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


# Made on the first wrong-username sign-in, not at start-up, so the web
# service boots quickly. A real Argon2id hash keeps the reply time equal.
_dummy_hash = None
_dummy_lock = threading.Lock()


def verify_dummy_password(password):
    """Check a password against a dummy hash to hide unknown usernames."""

    global _dummy_hash
    if _dummy_hash is None:
        with _dummy_lock:
            if _dummy_hash is None:
                _dummy_hash = hash_password("Not-A-Real-Password-7x!")
    return verify_password(_dummy_hash, password)


def needs_rehash(password_hash):
    """Return True when a stored hash uses old or weaker settings.

    The login flow can call this after a correct password and save a fresh
    hash. Unknown hash formats return False.
    """

    if not isinstance(password_hash, str):
        return False
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False
