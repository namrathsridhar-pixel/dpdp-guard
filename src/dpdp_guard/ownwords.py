"""Own words beside the fixed answers: "Other, please explain", a note and a link.

A text is never judged and never converted. It keeps a result at "Needs review" until somebody chooses a fixed answer. What
is refused before it is saved: a text that says nothing, one that is too long, and one that holds a personal value. A
refused value is never repeated: not in the message, not on the page, not in a log."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit

from .declared import says_nothing

OTHER = "other"  # what a form sends; an own answer is stored as an empty answer with the text beside it
LABEL = "Other, please explain"
SAID = "Explained by you"  # before each own text in a result, a report and an export
MIN, MAX, MANY = 10, 300, 10
LOOKED_AT = 5000  # a longer text is refused without a look inside, and never sent back
EXPLAIN = "Please explain in a few words."
TOO_LONG = f"At most {MAX} characters. Please shorten your text."
LINK = "Write a link that starts with http:// or https://"
LINK_KEY = "This link holds a password or a key. Write the link without it."

NUMBERS = {  # refused in every text field
    "AADHAAR": "Aadhaar number",
    "PAN": "PAN",
    "CARD": "card number",
    "PASSPORT": "passport number",
    "VOTER_ID": "voter ID number",
    "BANK": "bank account number",
}
CONTACTS = {  # refused in own words too; a name or an address of work belongs in an owner field
    "EMAIL": "email address",
    "PHONE": "phone number",
    "UPI": "UPI ID",
    "DRIVING_LICENSE": "driving licence number",
    "HEALTH": "health ID number",
}
_JOINED = {
    "AADHAAR",
    "PAN",
    "CARD",
}  # these have a checksum or a fixed form, so they are found inside a link or a reference
_KEYS = re.compile(r"(?:access_?|auth_?|id_?)?token|api_?key|password|passwd|pwd|secret|sig|(?:x-amz-)?signature", re.I)


def personal(text, strict: bool = True) -> str:
    """The kind of personal value a text holds ("Aadhaar number"), or "". strict: for own words, where a phone number or an
    email address has no place either and a number is also found inside a reference or a link."""
    from . import validators

    t = _plain(str(text or ""))
    wanted = {**NUMBERS, **CONTACTS} if strict else NUMBERS
    for cat, _value, _start, _end, entity, certain in validators.detect_all(t):
        if certain and cat in wanted and entity != "IN_IFSC":  # the code of a bank's branch is not a person's
            return wanted[cat]
    if strict:
        apart = re.sub(r"[^\w\s]+|_+", " ", t)
        for cat, *_, certain in validators.detect_all(apart) if apart != t else ():
            if certain and cat in _JOINED:
                return wanted[cat]
    return ""


def _plain(text: str) -> str:
    """Digits of every script as 0 to 9, without invisible characters."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        digit = unicodedata.decimal(ch, None)
        if digit is not None:
            out.append(str(digit))
        elif unicodedata.category(ch) != "Cf":
            out.append(ch)
    return "".join(out)


def refused(kind: str) -> str:
    what = {"email address": "address", "UPI ID": "ID"}.get(kind, "number")
    return f"This looks like a real {kind}. Please write what it is, not the {what}."


def holds_value(why: str) -> bool:
    """True when a text was refused for a personal value or a key in it: it must not be shown again."""
    return why == LINK_KEY or why.startswith("This looks like a real ")


def text_fault(text, size: int = MAX, strict: bool = True) -> str:
    """What is wrong with a text that may also stay empty, or ""."""
    t = str(text or "").strip()
    if len(t) <= LOOKED_AT and (kind := personal(t, strict)):
        return refused(kind)
    return f"At most {size} characters. Please shorten your text." if len(t) > size else ""


def fault(text) -> str:
    """What is wrong with the text of "Other, please explain", or ""."""
    t = str(text or "").strip()
    if wrong := text_fault(t):
        return wrong
    words = {w.lower() for w in t.split()}
    return EXPLAIN if len(t) < MIN or len(words) < 2 or says_nothing(t) else ""


def entries_fault(texts: list[str]) -> str:
    """The same for a list of short own entries, such as "Job applicants": one word is enough there."""
    if not texts:
        return EXPLAIN
    if len(texts) > MANY:
        return f"At most {MANY} entries of your own."
    for t in texts:
        if wrong := text_fault(t) or (EXPLAIN if says_nothing(t) else ""):
            return wrong
    return ""


def opens(link) -> bool:
    """True for a stored link that a page may show as a link."""
    return bool(re.match(r"https?://[^\s\"'<>]+$", str(link or ""), re.I))


def link_fault(link) -> str:
    """What is wrong with a link to a proof, or "". Only the address is kept: it is never opened by DPDP Guard."""
    t = str(link or "").strip()
    if not t:
        return ""
    if len(t) > LOOKED_AT:
        return TOO_LONG
    if kind := personal(unquote(t)):  # first, whatever else is wrong: a value like this is never sent back to the page
        return refused(kind)
    try:
        at = urlsplit(t)
        host, key = at.hostname, at.username or at.password
    except ValueError:
        return LINK
    if key is not None or any(_KEYS.fullmatch(k) for k, _ in parse_qsl(at.query, keep_blank_values=True)):
        return LINK_KEY
    if at.scheme.lower() not in ("http", "https") or not host or re.search(r"[\s\x00-\x1f\x7f<>\"\\]", t):
        return LINK
    return TOO_LONG if len(t) > MAX else ""


# ---------------------------------------------------------------- "Did you mean Signed?"
# Only these words, read exactly as they stand. Everything else is the person's own answer.
MEANT = {
    "Yes": ("yes", "yes we do", "we do", "yes always", "yes it is", "yes they do", "yes it does", "yes this is in place", "in place"),
    "No": ("no", "no we do not", "we do not", "no it is not", "no it does not", "not yet", "never", "not in place"),
    "Not sure": ("not sure", "unsure", "we are not sure", "i am not sure", "i do not know", "we do not know"),
    "Signed": ("signed", "yes signed", "signed contract", "contract signed", "contract is signed", "the contract is signed", "we have a signed contract"),
    "In negotiation": ("in negotiation", "negotiating", "under negotiation", "being negotiated", "the contract is being negotiated"),
    "No contract": ("no contract", "without contract", "without a contract", "there is no contract", "we have no contract"),
    "handles": ("processor", "data processor", "only handles data for us", "handles data for us"),
    "own": ("data fiduciary", "own data fiduciary", "decides about the data itself", "decides itself"),
    "none": ("no", "never", "no they cannot", "not allowed"),
    "managed": ("yes and we control the device or the app", "yes with control", "only managed devices", "only controlled devices"),
    "open": ("yes", "yes without control", "yes they can"),
    "unsure": ("not sure", "unsure", "we do not know", "i do not know"),
    "token": ("digilocker", "digilocker token", "through digilocker", "virtual token", "a virtual token"),
}  # fmt: skip


def meant(text, choices, labels=None) -> str:
    """The fixed choice that a text simply repeats, or "". Never applied by itself: the page asks "Did you mean Signed?"."""
    from . import register

    said = _words(text)
    if not said:
        return ""
    for choice in choices:
        if said in (_words(choice), _words((labels or {}).get(choice, ""))) or said in MEANT.get(choice, ()):
            return choice
    basis = register._basis(str(text))
    return basis if basis in choices else ""


def _words(text) -> str:
    t = re.sub(r"n['’]t\b", " not", str(text or "").lower())
    return " ".join(re.findall(r"\w+", t))
