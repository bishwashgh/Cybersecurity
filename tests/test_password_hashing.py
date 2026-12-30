"""Tests for Feature 4: Argon2id password hashing."""

import logging

import pytest
from argon2 import PasswordHasher, Type

from app.db import get_db
from app.passwords import (
    HASH_LENGTH,
    MEMORY_COST_KIB,
    PARALLELISM,
    SALT_LENGTH,
    TIME_COST,
    hash_password,
    needs_rehash,
    verify_password,
)
from conftest import fetch_registration_form, submit_registration

PASSWORD = "Correct-Horse-42"


# ---------------------------------------------------------------------------
# The hash format and its settings
# ---------------------------------------------------------------------------

def test_hash_uses_argon2id_with_expected_parameters():
    stored = hash_password(PASSWORD)

    assert stored.startswith("$argon2id$v=19$")
    assert f"m={MEMORY_COST_KIB},t={TIME_COST},p={PARALLELISM}" in stored


def test_standard_argon2_library_can_verify_our_hash():
    """The stored text follows the standard format, not a private format."""

    stored = hash_password(PASSWORD)
    hasher = PasswordHasher(
        time_cost=TIME_COST,
        memory_cost=MEMORY_COST_KIB,
        parallelism=PARALLELISM,
        hash_len=HASH_LENGTH,
        salt_len=SALT_LENGTH,
        type=Type.ID,
    )

    assert hasher.verify(stored, PASSWORD)


def test_each_hash_uses_a_new_random_salt():
    first = hash_password(PASSWORD)
    second = hash_password(PASSWORD)

    assert first != second
    assert verify_password(first, PASSWORD)
    assert verify_password(second, PASSWORD)


def test_hash_contains_no_plain_password_and_is_not_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        stored = hash_password(PASSWORD)

    assert PASSWORD not in stored
    assert PASSWORD not in caplog.text


# ---------------------------------------------------------------------------
# Checking a password
# ---------------------------------------------------------------------------

def test_verify_accepts_the_right_password_and_rejects_a_wrong_one():
    stored = hash_password(PASSWORD)

    assert verify_password(stored, PASSWORD) is True
    assert verify_password(stored, "Wrong-Password-99") is False


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "not-a-hash",
        "$argon2id$broken",
        PASSWORD,
        # The temporary Werkzeug scrypt hash from Steps 1-3 is not Argon2id.
        "scrypt:32768:8:1$salt$hash",
    ],
)
def test_bad_or_non_argon2id_hashes_return_false_without_error(stored):
    assert verify_password(stored, PASSWORD) is False


@pytest.mark.parametrize("stored", [None, 123, b"bytes"])
def test_non_string_hash_returns_false(stored):
    assert verify_password(stored, PASSWORD) is False


@pytest.mark.parametrize("password", [None, 123, b"bytes"])
def test_non_string_password_returns_false(password):
    assert verify_password(hash_password(PASSWORD), password) is False


def test_hash_password_refuses_empty_or_non_string_input():
    with pytest.raises(TypeError):
        hash_password("")
    with pytest.raises(TypeError):
        hash_password(None)


# ---------------------------------------------------------------------------
# Future settings upgrades
# ---------------------------------------------------------------------------

def test_old_or_weak_settings_need_a_rehash():
    old_hash = PasswordHasher(
        time_cost=1,
        memory_cost=8192,
        parallelism=1,
        hash_len=16,
        salt_len=8,
        type=Type.ID,
    ).hash(PASSWORD)

    assert needs_rehash(old_hash) is True
    assert needs_rehash(hash_password(PASSWORD)) is False
    assert needs_rehash("not-a-hash") is False
    assert needs_rehash(None) is False


# ---------------------------------------------------------------------------
# Registration stores an Argon2id hash
# ---------------------------------------------------------------------------

def test_registration_stores_an_argon2id_hash(app, client):
    _response, token, csrf = fetch_registration_form(client)

    response = submit_registration(
        client, captcha_token=token, csrf_token=csrf, password=PASSWORD
    )

    assert response.status_code == 302
    with app.app_context():
        row = get_db().execute(
            "SELECT password_hash FROM users WHERE username = %s", ("alice",)
        ).fetchone()

    stored = row["password_hash"]
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored
    assert PasswordHasher().verify(stored, PASSWORD)
    assert verify_password(stored, PASSWORD)
    assert verify_password(stored, "Wrong-Password-99") is False
