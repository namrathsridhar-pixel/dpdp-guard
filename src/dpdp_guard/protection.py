"""Required and observed protection of personal data (rulepack/dictionaries/protection.yaml).

Two questions for each column, answered separately:
  required   what the type needs: tier A (never readable), B (protect) or C (readable only in application tables)
  observed   what the sampled values look like: masked, hashed, encrypted, token, readable or unclear

Only the *shape* of a value is looked at, and only the shape's name and a count leave this module: never the value.
"""

from __future__ import annotations

import base64
import math
import re
from collections import Counter
from urllib.parse import unquote_plus

from . import rulepack

STATES = ("readable", "masked", "hashed", "encrypted", "token", "unclear")
STATE_LABEL = {
    "readable": "Readable",
    "masked": "Masked",
    "hashed": "Hashed",
    "encrypted": "Encrypted",
    "token": "Token",
    "unclear": "Not recognised",
    "none": "No values sampled",
    "unread": "Not read",
}
PROTECTED = ("masked", "hashed", "encrypted", "token")
TIERS = ("C", "B", "A")  # weakest to strictest

_HEX = re.compile(r"(?:0x|\\x)?[0-9a-fA-F]+\Z")
_HASH_LEN = {32, 40, 56, 64, 96, 128}  # MD5, SHA-1, SHA-224/256/384/512
_HASH_PREFIX = re.compile(
    r"\$(?:2[abxy]?|argon2(?:id?|d)|scrypt|pbkdf2[\w-]*|5|6|y)\$|(?:pbkdf2|argon2|bcrypt|scrypt)[_:$]|\{S?SHA\d*\}|(?:sha\d+|md5):",
    re.I,
)
_ENC_PREFIX = re.compile(r"(?:enc[:(_]|encrypted:|vault:v\d+:|gAAAAA|AQICAH|\{AES|aes\w*:|-----BEGIN PGP|\\xc30)", re.I)
_TOKEN = re.compile(
    r"(?:tok|token|tkn|vault|vlt|ref|rk|card|pm|src|cus|psp|pay|cof)[_-](?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{8,}\Z", re.I
)
_UUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\Z")
_MASK = re.compile(r"[*•#●]{2,}|(?<![A-Za-z])[xX]{3,}(?![A-Za-wyzA-WYZ])")
_B64 = re.compile(r"[A-Za-z0-9+/_-]{24,}={0,2}\Z")
LAST4 = re.compile(r"(last|trailing)_?(4|four)|(4|four)_?digits", re.I)


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values()) if n else 0.0


_CODED = re.compile(r"(?<![A-Za-z0-9+/_-])(?:[A-Za-z0-9+/_-]{16,}={0,2})(?![A-Za-z0-9+/_=-])")


def _as_text(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        return ""
    return text if text and all(c.isprintable() or c in "\r\n\t" for c in text) else ""


def _undo(s: str) -> str:
    """One step back from Base64, hex or %20, or "" when the value is none of them."""
    # digits written in hexadecimal are 3x 3x 3x: "323334..." is 234...
    if re.fullmatch(r"(?:0x|\\x)?(?:3\d|20|2d){12,23}", s) or (
        re.fullmatch(r"(?:0x|\\x)?(?:[0-9A-Fa-f]{2}){8,}", s) and not re.fullmatch(r"\d+", s)
    ):
        return _as_text(
            bytes.fromhex(re.sub(r"^(?:0x|\\x)", "", s))
        )  # sixteen random bytes are never all letters and digits
    if re.fullmatch(r"(?:[45]\d){5}(?:3\d){4}[45]\d", s):  # a PAN whose letters happen to need no hexadecimal letter
        return _as_text(bytes.fromhex(s))
    flat = re.sub(r"[\r\n]+", "", s)  # Base64 is often broken into lines
    if 12 <= len(flat) <= 65536 and re.fullmatch(r"[A-Za-z0-9+/_-]+={0,2}", flat):
        try:
            return _as_text(base64.b64decode(flat + "=" * (-len(flat) % 4), altchars=b"-_", validate=True))
        except ValueError:
            return ""
    return unquote_plus(s) if re.search(r"%[0-9A-Fa-f]{2}", s) and len(s) <= 65536 else ""


def readable_encoding(s: str) -> str:
    """The text inside a Base64, hex or %20 value, or "" when it holds none. Anyone can undo them, so they protect nothing.
    Up to three layers, and also a part of a sentence ("Basic dXNlcj...", "data:text/plain;base64,...")."""
    out = ""
    for _ in range(3):
        if not (inner := _undo(out or s)):
            break
        out = inner
    if out or len(s) > 65536:
        return out
    parts = {
        m.group(): t
        for m in _CODED.finditer(s)
        if m.group() != s and (t := _undo(m.group())) and re.search(r"[\s\d@]", t)
    }
    for coded, text in parts.items():
        out = (out or s).replace(coded, " " + text)
    return out


def _has_a_number(s: str) -> bool:
    """Does the value end in a readable PAN, or in a number with the right check digit of a card or an Aadhaar number?"""
    from .validators import luhn_ok, verhoeff_ok

    if re.search(r"(?<![A-Za-z0-9])[A-Za-z]{3}[Pp][A-Za-z]\d{4}[A-Za-z]\)?$", s):
        return True
    # it stands alone after the prefix: a random token such as tok_9f3a...234567890123 can end in digits by chance
    m = re.search(r"(?<![A-Za-z0-9])(\d{4}[ -]?\d{4}[ -]?\d{4}(?:[ -]?\d{1,7})?)\)?$", s)
    d = re.sub(r"\D", "", m.group(1)) if m else ""
    return bool(d) and (verhoeff_ok(d) if len(d) == 12 else luhn_ok(d))


def shape(value, column: str = "", category: str = "") -> str:
    """The protection one value shows by its shape: masked, hashed, encrypted, token, or "" when it shows none.

    "" does not mean readable personal data: only a recogniser (validators.py) decides that."""
    if isinstance(value, bytes | bytearray | memoryview):
        return "encrypted" if len(bytes(value)) >= 16 else ""
    s = str(value if value is not None else "").strip()
    if not s:
        return ""
    if LAST4.search(column or "") and re.fullmatch(r"\d{4}", s):
        return "masked"  # truncated to the last four digits
    # "enc:4111 1111 ..." and "tok_ABCPK1234F" only claim to be protected: the number itself stands there
    claims = not _has_a_number(s)
    if _HASH_PREFIX.match(s) and claims:
        return "hashed"
    if _ENC_PREFIX.match(s) and claims:
        return "encrypted"
    if _UUID.match(s) or (_TOKEN.match(s) and claims):
        return "token"
    if _HEX.match(s) and not s.isdigit():
        n = len(s) - (2 if s[:2] in ("0x", "\\x") else 0)
        if n in _HASH_LEN:
            return "hashed"
        if n >= 32 and n % 2 == 0:
            return "encrypted"
    if len(s) <= 80 and _MASK.search(s):
        return "masked"
    digits = re.sub(r"[\s-]", "", s)
    if category == "CARD" and digits.isdigit() and 13 <= len(digits) <= 19 and not _luhn(digits):
        return "token"  # card-shaped but fails the card checksum: a format-preserving token
    if (
        _B64.match(s)
        and not readable_encoding(s)
        and re.search(r"[a-z]", s)
        and re.search(r"[A-Z]", s)
        # "IntroductionToPython101ForBeginners" is a name, not a cipher text
        and (len(re.findall(r"\d+", s)) >= 2 and _entropy(s) >= 3.7 or re.search(r"[+/=]", s) and _entropy(s) >= 4.5)
    ):
        return "encrypted"
    return ""


def _luhn(digits: str) -> bool:
    from .validators import luhn_ok

    return luhn_ok(digits)


def _data() -> dict:
    return rulepack.load()["protection"]


def types() -> dict:
    """Every data type with its default tier."""
    return _data()["types"]


def default_tier(category: str) -> str:
    """The product's tier for a type; an unknown type counts as C (listed, never failed on its own)."""
    return (types().get(category) or {}).get("tier", "C")


def tighten(category: str, wanted: str | None) -> str:
    """The tier that applies: the organisation's choice when it is stricter than the default, else the default."""
    base = default_tier(category)
    return wanted if wanted in TIERS and TIERS.index(wanted) > TIERS.index(base) else base


def tier(category: str, policy: dict | None = None) -> str:
    """The tier of a type under this organisation's protection policy ({CATEGORY: tier}); it can only be stricter."""
    return tighten(category, (policy or {}).get(category))


def allowed_tiers(category: str) -> list[str]:
    """The tiers an organisation may choose for a type: its default and anything stricter."""
    return list(TIERS[TIERS.index(default_tier(category)) :])


def required_text(category: str, t: str) -> str:
    """What the type needs, in plain words."""
    own = types().get(category) or {}
    return own["required"] if own.get("required") and own.get("tier") == t else _data()["tiers"][t]["required"]


def severity(t: str) -> str:
    """How serious a readable value of this tier is."""
    return _data()["tiers"][t]["severity"]


def tier_label(t: str) -> str:
    """The tier's name on screen."""
    return _data()["tiers"][t]["label"]


def law(category: str) -> list[str]:
    """The legal references for a type: the Act and Rules, and a sector rule where one was read in its official text."""
    own = types().get(category) or {}
    return [*_data()["law"], *([own["sector"]] if own.get("sector") else [])]


def weak(category: str, state: str) -> bool:
    """True when a protection does not meet what the type needs (a hash of an Aadhaar number)."""
    return state in ((types().get(category) or {}).get("weak") or ())


def _words(name: str) -> list[str]:
    split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name or "")
    return [w for w in re.split(r"[^a-z0-9]+", split.lower()) if w]


def _message_copy(words: set[str]) -> bool:
    """True for the system's copies of messages: "api_requests", "email_queue"."""
    d = _data()["message_copies"]
    return bool(words & set(d["channel"])) and bool(words & set(d["record"]))


def _place_words(table: str) -> set[str]:
    """The words of a table name; "smslog" and "apilogs" are two words written as one ("catalog" and "blog" are not)."""
    out = []
    for w in _words(table):
        m = re.fullmatch(r"(\w+?)(logs?)", w)
        out += [m.group(1), m.group(2)] if m and m.group(1) in _data()["glued_to_log"] else [w]
    return set(out)


def place(table: str) -> str:
    """What a table is for: app, log, audit, error or analytics. Whole words only."""
    words = _place_words(table)
    for kind, names in _data()["places"].items():
        if words & set(names):
            return kind
    return "log" if _message_copy(words) else "app"


def place_is_ambiguous(table: str) -> bool:
    """True when only an ordinary business word ("events", "history") made the table look like a log."""
    words, d = _place_words(table), _data()
    named = {w for names in d["places"].values() for w in names} & words
    if not named:
        return _message_copy(words)  # a queue of messages to send holds addresses for a reason: a person decides
    if named <= set(d["ambiguous_places"]):
        return True
    # "audit_log" and "audit_trail" are logs. "warehouse_managers" and "audit_firms" are lists of people and firms
    last = _words(table)[-1]
    people = {x for w in d["proof"]["listed_people"] for x in (w, w + "s", w[:-1] + "ies")}
    return named <= set(d["proof"]["two_meanings"]) and last in people


def place_label(kind: str) -> str:
    """The table's kind on screen."""
    return _data()["place_label"].get(kind, kind)


def dominant(counts: dict) -> str:
    """One state for a column: readable as soon as one value is, else the protection most values show (two in three),
    else unclear."""
    total = sum(counts.values())
    if not total:
        return "none"
    if counts.get("readable"):
        return "readable"
    best = max(PROTECTED, key=lambda s: counts.get(s, 0))
    return best if counts.get(best, 0) * 3 >= total * 2 else "unclear"


def expected_in(category: str, place_kind: str) -> bool:
    """True for a type that may stay readable in this kind of table: an IP address in an access log (Rule 6(1)(c))."""
    return bool((types().get(category) or {}).get("logs_ok")) and place_kind != "analytics"


def readable_by_name(col: dict, place_kind: str, test_copy: bool = False) -> bool:
    """A tier C column known only by its name, whose sampled values are not masked, hashed or encrypted.

    Device identifiers may stay readable in logs: Rule 6(1)(c) asks for logs that let you investigate access."""
    cat = col.get("category")
    if not cat or cat in ("ISSUED_ID", "CHILD") or default_tier(cat) != "C" or not col.get("sampled"):
        return False
    if expected_in(cat, place_kind) and not test_copy:
        return False
    return not col.get("protected") and dominant(col.get("states") or {}) in ("unclear", "readable")


def verdict(
    col: dict, place_kind: str, ambiguous: bool, test_copy: bool, policy: dict, declared: set | None, meta: dict
) -> dict:
    """One plain answer for a column: what it needs, what was seen and the result. Labels only, never a value.

    state: ok (held and protected, or allowed), failed, review or info (a link to a person)."""
    hits = [k for k, v in (col.get("values") or {}).items() if v.get("count")]
    seen = [k for k, n in (col.get("observed") or {}).items() if n]
    strict = lambda ks: max(ks, key=lambda k: TIERS.index(tier(k, policy)))
    main = strict(hits) if hits else col.get("category") or (strict(seen) if seen else None)
    named = col.get("category")
    # a phone number in a diagnosis is no reason to call the diagnosis fine
    beside = bool(
        hits and named and named not in hits and TIERS.index(tier(named, policy)) > TIERS.index(tier(main, policy))
    )
    if beside:
        main = named
    if not main and col.get("possible"):
        maybe = max(col["possible"], key=lambda k: col["possible"][k])
        if maybe == "FILE":
            why = "Images or PDF files are stored here and may be ID scans. The scan never opens them: confirm and declare"
            return {"tier": "", "required": "", "observed": "Stored files", "state": "review", "reason": why}
        if maybe == "IDENTIFIER":  # an unnamed identifier: no type, so no required protection yet
            why = "Nearly every value is different, in a table about people: confirm whether it identifies them"
            return {"tier": "", "required": "", "observed": STATE_LABEL["readable"], "state": "review", "reason": why}
        label = ((meta.get(maybe) or {}).get("label") or maybe).lower()
        return {
            "type": maybe,
            "tier": tier(maybe, policy),
            "required": required_text(maybe, tier(maybe, policy)),
            "observed": STATE_LABEL["readable"],
            "state": "review",
            "reason": f"May contain a {label} in free text: confirm and declare it",
        }
    if not main:
        return {"tier": "", "required": "", "observed": "Link only", "state": "info", "reason": "Points to a person"}
    t = tier(main, policy)
    label = (meta.get(main) or {}).get("label") or main.replace("_", " ").lower()
    looks = dominant(col.get("states") or {})
    if hits:
        looks = "readable"
    elif looks == "unclear" and t == "C":
        looks = "readable"  # a name or address has no format to check: plain text in its column is readable
    by_name = ""
    if main == "CREDENTIAL":
        looks = "unread"
    elif looks == "none" and col.get("protected"):
        by_name = "Not verified"  # a name such as "aadhaar_hash" is a claim
    out = {
        "type": main,
        "tier": t,
        "required": required_text(main, t),
        "observed": by_name or STATE_LABEL[looks],
        "states": {k: n for k, n in (col.get("states") or {}).items() if n},
    }

    def say(state, reason):
        return {**out, "state": state, "reason": reason}

    undeclared = declared is not None and main not in declared and main not in ("CREDENTIAL", "ISSUED_ID")

    def fine(text):
        if undeclared:
            return say("review", f"{label} is not declared in your data register")
        return say("ok", ("Held as declared and " if declared is not None else "Held and ") + text)

    if main == "CREDENTIAL":
        return say("review", "Secrets are never read: confirm they are hashed")
    if beside:
        return say(
            "review", f"{label} by its name, with other readable personal data in it. Confirm how it is protected"
        )
    if looks == "readable":
        sure = bool(hits) and col["values"][main].get("sure", True)
        if t != "C":
            return say("failed" if sure else "review", f"{label} is readable" if sure else f"{label} may be readable")
        if test_copy and main != "ISSUED_ID":
            return say("failed" if sure else "review", "Readable in a non-production copy")
        if place_kind != "app" and not expected_in(main, place_kind) and main != "ISSUED_ID":
            unsure = ambiguous and (not col.get("inside") or place_kind == "log")
            kind = {"log": "a log", "audit": "an audit", "error": "an error", "analytics": "an analytics"}[place_kind]
            return say("failed" if sure and not unsure else "review", f"Readable in {kind} table")
        if main == "DOB" and col.get("minors") and not col.get("guarded"):
            return say(
                "review", f"{col['minors']} of {col['sampled']} sampled are under 18, with no parental-consent record"
            )
        return fine("allowed readable here, with access controls")
    if weak(main, looks) or (looks == "none" and weak(main, "hashed") and "hash" in col.get("name", "").lower()):
        return say(
            "review",
            "A plain hash of a short number can be reversed by trying every number: use a vault token or encryption",
        )
    if looks == "none" or col.get("states", {}).get("unclear"):
        return say("review", "The protection could not be confirmed from the values inspected")
    if looks in PROTECTED:
        return fine("protected")
    if t == "C":
        return fine("listed; no values were sampled")
    return say("review", "No values were sampled" if looks == "none" else "Values do not show how they are protected")
