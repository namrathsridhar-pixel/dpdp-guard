"""When is a match proof? A format alone is not: an order number, a token or the organisation's own helpline looks the same.

One place for all types, used by the sample (database.read_column) and by the search of every row (every_row.judge).
not_personal() removes what is no person's value at all. The other functions give the reason why a person has to look, or
"". A doubt never hides anything: the place stays on the list as Check, with this reason. Words: protection.yaml, "proof"."""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache

from .. import protection, rulepack
from . import worded

# The words that name a type. Whole words, so that "fluid" is no uid, "company" no pan and "cardboard" no card.
WORDS = {
    "AADHAAR": ("aadhaar", "aadhar", "uid"),
    "PHONE": ("phone", "mobile", "contact", "msisdn", "whatsapp"),
    "PAN": ("pan",),
    "CARD": ("card", "creditcard", "debitcard"),
    "PASSPORT": ("passport",),
    "VOTER_ID": ("voter", "epic"),
    "BANK": ("iban", "bank", "account", "acct"),
    "HEALTH": ("abha", "ayushman", "abdm", "ndhm", "healthid"),
}
_TAIL = r"(?:s|no|nos|num|number|nbr|id|card|address)?"  # panno, uidnumber
OFFICIAL = {"PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE"}  # one such number on every row is still a person's


@lru_cache(maxsize=1)
def _data() -> dict:
    return {k: {str(w).lower() for w in v} for k, v in rulepack.load()["protection"]["proof"].items()}


@lru_cache(maxsize=4096)
def words_of(name: str) -> tuple[str, ...]:
    return tuple(protection._words(name or ""))


@lru_cache(maxsize=4096)
def _names(category: str, word: str) -> bool:
    return any(re.fullmatch(w + _TAIL, word) or (len(w) > 4 and w in word) for w in WORDS.get(category, ()))


def in_name(category: str, column: str) -> bool:
    """Does a word of the column's name name this type?"""
    return any(_names(category, w) for w in words_of(column))


def before(category: str, text: str, start: int) -> bool:
    """Does a word right before the number name this type?"""
    near = re.findall(r"[a-z][a-z0-9]*", text[max(0, start - 40) : start].lower().replace("_", " "))
    return any(_names(category, w) for w in near)


# ---------------------------------------------------------------- what is no person's value at all
_ARN = re.compile(r"\barn:aws(?:-[a-z-]+)?:[^:\s]*:[^:\s]*:$", re.I)
_MASK = "*•●#"


def masked(raw: str, text: str, start: int) -> bool:
    """ra****sh@okaxis, 98XXXXXX12@ybl: what is left after the stars still has the form of an address. One star is no mask:
    chat texts write *asha@gmail.com* in bold, and lists put a point before an address."""
    if re.search(r"[*•●#]{2}|X{3}|x{4}", raw):
        return True
    return start > 1 and text[start - 1] in _MASK and text[start - 2] in _MASK


def not_personal(category: str, raw: str, text: str, start: int, end: int) -> bool:
    """A company's PAN (4th letter not P), a published test number, the account number inside a cloud resource name, an
    address behind a mask. s.2(t): personal data is about an individual."""
    if category == "PAN":
        return raw[3:4].upper() != "P"
    d = re.sub(r"\D", "", raw)
    if category == "CARD":  # card networks publish test numbers with long runs: 4111 1111 ..., 4000 0000 ..., 4242 4242
        return bool(re.search(r"(\d)\1{5}|(\d\d)\2{4}|(\d{4})\3{2}", d)) or d in _data()["test_cards"]
    if category == "UPI" and re.search(r"[?&]pa=$", text[:start], re.I):
        return True  # the payment code (QR) of a shop: upi://pay?pa=...
    if category in ("UPI", "EMAIL"):
        return masked(raw, text, start)
    if category != "AADHAAR":
        return False
    cloud = text[end : end + 1] == ":" and bool(_ARN.search(text[max(0, start - 100) : start]))
    return cloud or d in _data()["test_aadhaar"]


def of_a_network(raw: str) -> bool:
    """An address inside a network, a netmask or a version such as 120.0.0.0: never the device of a person."""
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or bool(re.search(r"^255\.|\.0\.0\.0$", raw.strip()))
    )


def of_a_machine(raw: str, text: str, start: int, end: int, column: str = "") -> bool:
    """An e-mail form that belongs to a machine or a team: a message number, git@host:path, sip:4021@..., care@... An
    address in <...> is no sign of it: mail programs write the address of every person that way."""
    local, _, domain = raw.lower().rpartition("@")
    if (
        {"message", "id"} <= set(words_of(column))
        or {"msg", "id"} <= set(words_of(column))
        or "messageid" in words_of(column)
    ):
        return True
    if re.match(r"\s?:[\w/~.-]*[a-z/~]", text[end:], re.I) or re.search(r"(?:sips?|xmpp):(?://)?$", text[:start], re.I):
        return True
    if any(domain == d or domain.endswith("." + d) for d in _data()["machine_domains"]):
        return True
    parts, shared = [p for p in re.split(r"[^a-z]+", local) if p], _data()["shared_mailboxes"]
    return bool(shared & set(parts)) or "".join(parts) in shared or _made_by_a_program(local)


def _made_by_a_program(local: str) -> bool:
    """A long part before the @ with many groups of digits, or only hex. "Mostly digits" alone is no sign: many people use
    their phone number as the name of their mailbox."""
    plain = re.sub(r"[^a-z0-9]", "", local)
    return (len(plain) >= 20 and len(re.findall(r"\d+", local)) >= 3) or bool(re.fullmatch(r"[0-9a-f]{20,}", plain))


# ---------------------------------------------------------------- what makes a person look
STAND_IN = "The name of this column speaks of a token or a reference, and this kind of number has no check digit to tell them apart"
OTHER_CARD = "The name of this column speaks of another kind of card, such as a gift, loyalty or access card"
FEW = "Only a few values stand here, each on many rows, so they may be the organisation's own"
COUNTER = "Many of these codes begin with the same letters, as codes of products and tickets do"
SERIES = (
    "These values follow each other as made-up ones do. If this copy holds made-up data only, a person can confirm it"
)
NAME = "The name of this column does not say that it holds this kind of number"
THING = "This table does not say that it is about people, so the values may belong to a machine, a company or an animal"


def parties() -> set:
    """Words for a company or a part of it: vendor, merchant, branch."""
    return _data()["parties"]


def few_values(counts: dict) -> bool:
    """At most five different values, each on many rows: the own helpline, the shop's UPI ID, one cloud account."""
    rows = counts.values()
    return bool(counts) and len(counts) <= 5 and min(rows) >= 8 and sum(rows) >= 20


def in_series(values) -> bool:
    """user001@test.com, user002@test.com ... or 9000000000, 9000000001 ...: made by a loop."""
    values = [str(v) for v in values]
    if len(values) < 5:
        return False
    if all(re.fullmatch(r"\+?\d+", v) for v in values):
        n = sorted(int(v.lstrip("+")) for v in values)
        return (n[-1] - n[0]) / len(n) < 1000
    bones = [re.sub(r"\d+", "#", v) for v in values]
    most = max(bones.count(b) for b in set(bones[:20]))
    return most >= 0.9 * len(bones) and any("#" in b for b in bones[:3])


def doubt(category: str, column: str, named: bool, counts: dict, inside: bool, test_copy: bool = False) -> str:
    """Why these matches are not proof, or "". counts: the different matches and their rows; inside: they stand in longer
    texts; test_copy: the source is marked as a copy for tests, where made-up data is what we advise."""
    words = set(words_of(column))
    if category == "CARD" and words & _data()["other_cards"]:
        return OTHER_CARD
    if category in ("PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "BANK") and not inside and words & _data()["stand_ins"]:
        return STAND_IN
    if (
        category == "BANK"
        and not inside
        and (words_of(column)[-1:] in (("code",), ("type",)) or {"gl", "ledger"} & words)
    ):
        return NAME
    if category not in OFFICIAL and not named and few_values(counts):
        return FEW
    if category == "PAN" and len(counts) >= 5 and len({str(v)[:5].upper() for v in counts}) < 0.5 * len(counts):
        return COUNTER
    if test_copy and category in ("EMAIL", "PHONE") and in_series(counts):
        return SERIES
    if test_copy and category == "DOB" and len(counts) >= 5 and all(_new_year(str(v)) for v in counts):
        return SERIES  # only the year is left: every date is 1 January
    if test_copy and category == "EMAIL" and sum(map(_hex_name, counts)) >= 0.9 * len(counts) > 0:
        return SERIES
    if not inside and not named and not _name_fits(category, words_of(column)):
        return NAME
    return ""


def _new_year(value: str) -> bool:
    return bool(re.match(r"\d{4}[-/.]?01[-/.]?01(?!\d)", value) or re.match(r"0?1[-/.]0?1[-/.]\d{4}", value))


def _hex_name(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{12,}", str(value).split("@")[0]))


def _name_fits(category: str, words: tuple) -> bool:
    """For a cell that holds only the number, where the type has no check digit: account_no yes, account_opened_ts no."""
    end = list(words)
    while len(end) > 1 and end[-1] in ("no", "nos", "num", "number", "nbr", "id"):
        end.pop()
    if category == "BANK":
        return bool(end) and (
            end[-1] in ("account", "acct", "acc", "accno", "acno", "khata", "iban")
            and not {"gl", "ledger"} & set(words)
        )
    if category == "VOTER_ID":
        return not ("epic" in words and end[-1] != "epic")  # the epic of a planning tool has a key as well
    return True


PEOPLE_FOR = {"DEVICE_ID", "LOCATION"}  # machines have them more often than people


def about_a_thing(category: str, table: str, column: str, columns) -> bool:
    """Does the value belong to a machine, a company or an animal, as far as the names of the table and its columns say?"""
    d = _data()
    names = set(words_of(table)) | {w for c in columns for w in words_of(c)}
    one = names | {w.removesuffix("s") for w in names}
    here = set(words_of(table)) | {w.removesuffix("s") for w in words_of(table)}
    if category in PEOPLE_FOR:  # a name that says nothing is no reason to doubt
        return bool(one & (d["machines"] | d["things"])) and not one & d["people"]
    if category in ("BANK", "UPI"):
        return bool(here & d["parties"]) and not one & d["one_person"]
    if category == "DRIVING_LICENSE":  # DL is Delhi too
        return "dl" in words_of(column) and not one & d["people"]
    if category == "DOB":
        thing = bool(here & (d["things"] | d["parties"]))
        return (thing or "age" in words_of(column)) and not one & d["people"]
    return False


def called_phone(raw: str, column: str, table: str = "") -> bool:
    """For a cell that holds a bare number: +91, a phone word in the name of the column, or the receiver of a message."""
    if raw.strip().startswith("+91"):
        return True
    words, d = set(words_of(column)), _data()
    if words & d["phone_columns"] or any(w.startswith(("phone", "mobile", "msisdn", "whatsapp")) for w in words):
        return True
    if not column.isascii():  # a name in an Indian script: फ़ोन
        name = column.replace("_", " ") + " "
        return worded.says_phone(name, len(name))
    return bool(words & d["receivers"]) and bool(set(words_of(table)) & d["message_tables"])
