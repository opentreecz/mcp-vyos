"""Redact known VyOS credentials from config trees and command text.

VyOS exposes secrets in clear text both in the JSON configuration returned by
``/retrieve`` and in the flat ``set ...`` command dump returned by
``show configuration commands``. This module scrubs the well-known secret-bearing
nodes so keys, pre-shared secrets and password hashes do not leak by default.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

# Leaf node names (JSON keys / final CLI token) that carry credentials in VyOS.
_SECRET_FIELDS = {
    "key",
    "password",
    "plaintext-password",
    "encrypted-password",
    "private-key",
    "pre-shared-key",
    "preshared-key",
    "pre-shared-secret",
    "secret",
    "passphrase",
    "private",
    "shared-secret-key",
    "cookie-secret",
    "auth-key",
    "cipher-key",
    "psk",
    "radius-key",
    "token",
    "client-secret",
}
_SECRET_SUFFIXES = ("-password", "-secret", "-key", "_secret", "_key", "-psk")
# Public material that happens to end with a secret suffix but must be kept.
_PUBLIC_FIELDS = {"public-key", "publickey", "public_key", "ssh-public-key"}


def is_secret_field(name: str) -> bool:
    """True when a JSON key or CLI token is known to carry credentials."""
    lowered = name.strip().lower()
    if lowered in _PUBLIC_FIELDS:
        return False
    if lowered in _SECRET_FIELDS:
        return True
    return lowered.endswith(_SECRET_SUFFIXES)


def redact_credentials(value: Any) -> Any:
    """Return a copy with credential-bearing fields replaced; input is not mutated."""
    if isinstance(value, dict):
        out: dict[Any, Any] = {}
        for key, item in value.items():
            if is_secret_field(str(key)):
                out[key] = REDACTED
            else:
                out[key] = redact_credentials(item)
        return out
    if isinstance(value, list):
        return [redact_credentials(item) for item in value]
    return value


# PEM private key blocks.
_KEY_BLOCK = re.compile(
    r"-----BEGIN ([A-Z0-9 ]*PRIVATE KEY)-----.*?-----END \1-----",
    re.DOTALL,
)

# Flat `set ... <secret-node> '<value>'` / `<secret-node> <value>` lines from
# `show configuration commands`, e.g.:
#   set service https api keys id ID key 'SECRET'
#   set interfaces wireguard wg0 private-key 'xxxx'
#   set vpn ipsec ... pre-shared-secret 'yyy'
_SECRET_TOKENS = (
    "key",
    "private-key",
    "pre-shared-key",
    "preshared-key",
    "pre-shared-secret",
    "plaintext-password",
    "encrypted-password",
    "password",
    "passphrase",
    "secret",
    "shared-secret-key",
    "cookie-secret",
    "radius-key",
)
_SET_LINE = re.compile(
    r"(?im)^(\s*(?:set\s+)?.*?\b(?:" + "|".join(_SECRET_TOKENS) + r")\s+)"
    r"('[^']*'|\"[^\"]*\"|\S+)\s*$"
)


def redact_text(text: str) -> str:
    """Redact credentials in VyOS config / command text.

    Covers PEM private keys and flat ``set ... <secret> '<value>'`` lines from
    ``show configuration commands``. Pattern-based: unknown formats are returned
    as-is. ``public-key`` lines are preserved.
    """
    text = _KEY_BLOCK.sub(
        lambda m: f"-----BEGIN {m.group(1)}-----{REDACTED}-----END {m.group(1)}-----",
        text,
    )

    def _line(match: "re.Match[str]") -> str:
        prefix = match.group(1)
        if re.search(r"\bpublic-key\s+$", prefix):
            return match.group(0)
        return f"{prefix}'{REDACTED}'"

    return _SET_LINE.sub(_line, text)
