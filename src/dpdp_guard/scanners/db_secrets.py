"""Columns that hold sign-in secrets, told by their names. No query ever touches them, so whether they are well protected
stays open: the check says so and never passes on a name such as "password_hash"."""

from __future__ import annotations

import re
from functools import lru_cache

from .repo import split_ident

_SURE = re.compile(r"passw|passwd|pwd|passphrase|secret|api_?key|private_?key")
_CODES = {"pin", "mpin", "tpin", "userpin", "loginpin", "salt"}
_SIGN_IN = set(
    "auth oauth session refresh access csrf xsrf jwt bearer reset login signin device push fcm api bot remember activation "
    "invite invitation confirm confirmation verify verification magic webhook unsubscribe recovery".split()
)
_OWNER = {"user", "customer", "client", "account", "admin", "member", "app", "id", "value", "key"}
_DERIVED = ("token", "tokens", "hash", "hashes")


@lru_cache(maxsize=50_000)
def is_secret(column: str, category: str | None = None) -> bool:
    """True for a password, PIN, one-time code, key or sign-in token.

    category: the personal-data type the name shows. "card_token" and "kyc_token" name a protected copy of something else,
    and a name is only a claim: those are read, so a "token" that holds real numbers is found."""
    words = split_ident(re.sub(r"[^A-Za-z0-9]+", "_", column or ""))
    if _SURE.search("_".join(words)) or any(w.endswith("otp") for w in words):
        return True
    if any(w in _CODES and words[i + 1 : i + 2] != ["code"] for i, w in enumerate(words)):
        return True
    derived = [w for w in words if w.endswith(_DERIVED)]
    if not derived:
        return False
    rest = {w for w in words if w not in _DERIVED} | {w[: -len(d)] for w in derived for d in _DERIVED if w.endswith(d)}
    rest = {w for w in rest if w}
    if rest & _SIGN_IN or category == "CREDENTIAL":
        return True
    return not category and rest <= _OWNER  # "token", "user_token": nothing says what else it could be
