"""Our own password strength algorithm.

The algorithm uses simple rules that are easy to explain:

* Length: 8-11 characters get 1 point, 12-15 get 2 points, 16+ get 3 points.
* Variety: one point for each of lowercase, uppercase, numbers and symbols.
* Blockers: these always make a password weak, even if the score is high:
  - it is a common password, also with simple letter/number swaps
  - it contains the username
  - it has the same character three times in a row ("aaa")
  - it has three characters in order ("abc", "123", "cba", "321")

The score is 0 to 7. Weak is 0-3 or any blocker. Medium is 4-5. Strong is 6-7.

The same rules are repeated in frontend-react/src/lib/passwordStrength.js for
live feedback. The server always checks again, so editing the page in the
browser cannot bypass the rules.
"""

import re
from string import ascii_lowercase, ascii_uppercase, digits

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_SCORE = 7

# A short teaching list. A real system uses a much larger list, such as the
# top 10,000 leaked passwords.
COMMON_PASSWORDS = frozenset({
    "123456", "12345678", "123456789", "123123", "111111", "000000",
    "654321", "abc123", "qwerty", "qwerty123", "1q2w3e4r", "qazwsx",
    "zaq12wsx", "password", "password1", "passw0rd", "admin", "login",
    "letmein", "welcome", "monkey", "dragon", "football", "iloveyou",
    "sunshine", "princess", "trustno1", "master", "shadow", "superman",
    "batman", "whatever", "changeme", "secret", "test", "guest", "root",
    "default", "freedom", "hello", "charlie", "donald", "starwars",
    "computer", "internet", "samsung", "google", "flower", "lovely",
    "michelle",
})

_LEET_TABLE = str.maketrans({
    "@": "a", "4": "a", "0": "o", "1": "i", "3": "e",
    "$": "s", "5": "s", "7": "t",
})
_TRAILING_JUNK = re.compile(r"[^a-z]+$")


def _leet_normalize(lowered):
    """Undo simple swaps that people use to hide a common password."""

    return lowered.translate(_LEET_TABLE)


def _is_common_password(lowered):
    """Check the password and a simple decoded form against the list."""

    normalized = _leet_normalize(lowered)
    candidates = {lowered, normalized}
    # "password123" and "P@ssw0rd!" should match "password" in the list.
    for candidate in list(candidates):
        base = _TRAILING_JUNK.sub("", candidate)
        if base:
            candidates.add(base)
    return any(candidate in COMMON_PASSWORDS for candidate in candidates)


def find_repeated_run(text):
    """Return the first character repeated three times ('aaa'), or None."""

    for index in range(len(text) - 2):
        if text[index] == text[index + 1] == text[index + 2]:
            return text[index] * 3
    return None


def find_sequential_run(text):
    """Return the first run of three ordered characters ('abc', '321'), or None."""

    lowered = text.lower()
    for index in range(len(lowered) - 2):
        chunk = lowered[index:index + 3]
        if not chunk.isascii():
            continue
        if not (chunk.isalpha() or chunk.isdigit()):
            continue
        first, second, third = ord(chunk[0]), ord(chunk[1]), ord(chunk[2])
        forward = second - first == 1 and third - second == 1
        backward = second - first == -1 and third - second == -1
        if forward or backward:
            return chunk
    return None


def evaluate_password(password, username=""):
    """Return the strength level, score and tips for a password."""

    pw = password if isinstance(password, str) else ""
    username_text = username if isinstance(username, str) else ""
    lowered = pw.lower()
    folded = pw.casefold()
    folded_username = username_text.strip().casefold()

    # Blockers. Each one gives a short, clear tip that the page can show.
    blockers = []
    if len(pw) < MIN_PASSWORD_LENGTH:
        blockers.append(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if pw and _is_common_password(lowered):
        blockers.append(
            "Avoid common passwords, including simple number or symbol swaps."
        )
    if len(folded_username) >= 3 and folded_username in folded:
        blockers.append("Do not use your username in the password.")
    repeated = find_repeated_run(lowered)
    if repeated:
        blockers.append(f"Avoid repeated characters like '{repeated}'.")
    sequential = find_sequential_run(pw)
    if sequential:
        blockers.append(f"Avoid sequences like '{sequential}'.")

    # Length points: 0 to 3.
    if len(pw) >= 16:
        length_points = 3
    elif len(pw) >= 12:
        length_points = 2
    elif len(pw) >= MIN_PASSWORD_LENGTH:
        length_points = 1
    else:
        length_points = 0

    # Variety points: 0 to 4.
    has_lower = any(ch in ascii_lowercase for ch in pw)
    has_upper = any(ch in ascii_uppercase for ch in pw)
    has_digit = any(ch in digits for ch in pw)
    has_other = any((not ch.isascii()) or (not ch.isalnum()) for ch in pw)
    variety_points = sum([has_lower, has_upper, has_digit, has_other])
    score = length_points + variety_points

    # Live tips. Blockers come first because they must be fixed.
    tips = list(blockers)
    if 0 < len(pw) < 12:
        tips.append("Use 12 or more characters.")
    if not has_lower:
        tips.append("Add lowercase letters.")
    if not has_upper:
        tips.append("Add uppercase letters.")
    if not has_digit:
        tips.append("Add numbers.")
    if not has_other:
        tips.append("Add symbols, such as ! or #.")

    if blockers or score <= 3:
        level = "weak"
    elif score <= 5:
        level = "medium"
    else:
        level = "strong"

    return {
        "level": level,
        "score": score,
        "max_score": MAX_SCORE,
        "valid": level != "weak",
        "tips": tips,
    }
