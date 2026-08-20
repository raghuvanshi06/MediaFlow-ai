"""ULID generation.

Sortable by creation time, URL-safe, 26 characters, needs no coordination.
Implemented directly rather than pulling in a dependency for ~30 lines.
"""

from __future__ import annotations

import secrets
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32
_TIME_LEN = 10
_RANDOM_LEN = 16
ULID_LENGTH = _TIME_LEN + _RANDOM_LEN


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        value, remainder = divmod(value, 32)
        chars.append(_ALPHABET[remainder])
    return "".join(reversed(chars))


def new_id() -> str:
    """Return a fresh ULID: 48-bit millisecond timestamp + 80 random bits."""
    timestamp = int(time.time() * 1000)
    return _encode(timestamp, _TIME_LEN) + _encode(secrets.randbits(80), _RANDOM_LEN)


def is_valid(value: str) -> bool:
    return len(value) == ULID_LENGTH and all(char in _ALPHABET for char in value)
