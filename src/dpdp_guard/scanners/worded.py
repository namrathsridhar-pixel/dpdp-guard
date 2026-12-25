"""Numbers that a word names: "passport no. M1234567", "membership no. 88213", "सदस्य क्रमांक ८८२१३".

A passport number is one letter and seven digits, like many an order code: its form proves nothing. The nearest word does.
Words and their languages: rulepack/dictionaries/id_words.yaml. In memory only; a value is never kept."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from .. import rulepack

OFFICIAL = ("PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "BANK")  # word and exact format: these may fail a check
PERSON_ID = "PERSON_ID"  # any other number of one person: listed only
BEFORE, AFTER = 9, 6  # words between the word that names a number and the number
_SEP = r"[ \-/.]?"
_FORMAT = {
    "PASSPORT": re.compile(r"[A-Z] ?[1-9]\d{6}"),
    "VOTER_ID": re.compile(r"[A-Z]{3}[ /-]?\d{7}"),
    "DRIVING_LICENSE": re.compile(rf"([A-Z]{{2}}){_SEP}\d{{2}}{_SEP}(?:19|20)\d{{2}}{_SEP}\d{{7}}"),
    "BANK": re.compile(r"\d{9,18}|\d{4}(?: \d{4}){2,3}(?: \d{1,3})?"),
}
_ANY = re.compile(  # the longest forms first; a value never begins or ends inside a longer one
    r"(?<![A-Z0-9@_/\-])(?<!\d\.)(?:"
    + "|".join(
        _FORMAT[k].pattern.replace("(", "(?:").replace("(?:?:", "(?:")
        for k in ("DRIVING_LICENSE", "VOTER_ID", "PASSPORT", "BANK")
    )
    + r"|[A-Z0-9]{1,6}(?:[/\-][A-Z0-9]{1,12}){1,4}|[A-Z]{0,5}\d{3,16}[A-Z]?|[A-Z0-9]{5,16})(?![A-Z0-9@]|[/\-.,]\d)"
)
_WORD = re.compile(r"a/c|[a-z][a-z'\-]*|[\u0600-\u06FF]+|[\u0900-\u0DFF][\u0900-\u0DFF\u200c\u200d]*|[#₹]", re.I)
_DATE = re.compile(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}|(?:19|20)\d{2}-\d{2,4}")
_MONEY = re.compile(r"(?:₹|\brs\.?|\binr)\s*$", re.I)


@lru_cache(maxsize=1)
def _data() -> dict:
    raw = rulepack.load()["id_words"]
    says: dict[str, str] = {}
    for group in raw["thing"]:
        says |= {str(w).lower(): "thing" for w in group}
    for group in raw["amount"]:
        says |= {str(w).lower(): "amount" for w in group}
    for group in raw["person"]:
        says |= {str(w).lower(): PERSON_ID for w in group}
    for kind, words in raw["official"].items():
        says |= {str(w).lower(): kind for w in words}
    local = sorted((w for w in says if not w.isascii()), key=len, reverse=True)
    return {
        "says": says,
        "local": {c: [w for w in local if w[0] == c] for c in {w[0] for w in local}},
        "own": {str(w).lower() for w in raw["own_number"]},
        "bank": {str(w).lower() for w in raw["bank"] if str(w).isascii()},
        "bank_local": tuple(str(w) for w in raw["bank"] if not str(w).isascii()),
        "no_licence": {str(w).lower() for w in raw["no_licence"]},
        "near_only": {str(w).lower() for w in raw["near_only"]},
        "no_bank": {str(w).lower() for w in raw["no_bank"]},
        "marker": {str(w).lower() for w in raw["marker"]},
        "marker_local": tuple(str(w) for w in raw["marker"] if not str(w).isascii()),
        "phone": {str(w).lower() for w in raw["phone"]["words"] if str(w).isascii()},
        "phone_local": tuple(str(w) for w in raw["phone"]["words"] if not str(w).isascii()),
        "between": {str(w).lower() for w in raw["phone"]["between"]},
        "sending": {str(w).lower() for w in raw["phone"]["sending"]},
        "toward": {str(w).lower() for w in raw["phone"]["toward"]},
    }


_DIGIT = "[0123456789०१२३४५६७८९০১২৩৪৫৬৭৮৯૦૧૨૩૪૫૬૭૮૯੦੧੨੩੪੫੬੭੮੯୦୧୨୩୪୫୬୭୮୯௦௧௨௩௪௫௬௭௮௯౦౧౨౩౪౫౬౭౮౯೦೧೨೩೪೫೬೭೮೯൦൧൨൩൪൫൬൭൮൯٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹]"


@lru_cache(maxsize=1)
def in_database() -> tuple[str, str, str]:
    """(digits, forms, words): a row can hold an official number that a word names only when it matches all three. The
    database searches with them, the cheapest first: seven digits in a row are rare, and the long list of words is slow.
    find() decides. Three ways to write a Latin word, because a database may compare letter by
    letter."""
    words = {str(w) for ws in rulepack.load()["id_words"]["official"].values() for w in ws}
    ways = {x for w in words for x in ((w, w.upper(), w.capitalize()) if w.isascii() else (w,))}
    n = _DIGIT
    forms = f"[A-Za-z]{{0,2}}[A-Za-z] ?{n}{{7}}|{n}{{9,18}}|{n}{{4}} {n}{{4}} {n}{{1,4}}|{n}{{2}}[ ./-]?{n}{{4}}[ ./-]?{n}{{7}}"
    latin = "|".join(sorted(re.escape(w).replace("\\'", "'") for w in ways if w.isascii()))
    local = "|".join(sorted(w for w in ways if not w.isascii()))
    alone = "[^A-Za-z0-9]"  # a random code such as 4dl81f07 holds the letters of a word, but not the word
    return (
        f"{n}{{7}}|{n}{{4}} {n}{{4}}",
        f"(^|{alone}|[A-Z]{{2}})({forms})({alone}|$)",
        f"(^|{alone})({latin})([^A-Za-z]|$)|{local}",
    )


def names() -> list[str]:
    """The words alone, for a database that compares without regard to capitals."""
    return sorted({str(w) for ws in rulepack.load()["id_words"]["official"].values() for w in ws if len(str(w)) > 1})


def in_short_patterns() -> tuple[list[str], list[str]]:
    """The words in patterns of at most 512 bytes, for Oracle: those in Latin letters, and those in other scripts."""
    from . import dialects

    ways = sorted({x for w in names() if w.isascii() for x in (w, w.upper(), w.capitalize())})
    latin = dialects.chunks(ways, "(^|[^A-Za-z0-9])", "([^A-Za-z]|$)")
    return latin, dialects.chunks([w for w in names() if not w.isascii()], "", "")


def _plain(text: str) -> str:
    """The digits of every script as 0-9, letter for letter, so that places in the text stay the same."""
    if text.isascii():
        return text
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)


def _says(word: str) -> str:
    """What a word names: a type, PERSON_ID, "thing", or ""."""
    d = _data()
    if word.isascii():
        return d["says"].get(word) or ""
    return next((d["says"][w] for w in d["local"].get(word[0], ()) if word.startswith(w)), "")


def another_account(before: str) -> bool:
    """Does the word before "account" say that it is no bank account: the account of a cloud, of a power company?"""
    last = re.search(r"([a-z]+)\s*$", before.lower())
    return bool(last) and last[1] in _data()["no_bank"]


def _is_marker(word: str) -> bool:
    d = _data()
    return word in d["marker"] or (not word.isascii() and word.startswith(d["marker_local"]))


_HALL = ("hall", "हॉल", "हाॅल", "ஹால்", "హాల్", "ಹಾಲ್", "হল")  # a hall ticket belongs to one candidate


def _speaks_of_a_bank(words: list) -> bool:
    d = _data()
    return any(w in d["bank"] or (not w.isascii() and w.startswith(d["bank_local"])) for w, _, _ in words)


def _named_by(words: list, at: int, kinds: set, small: bool = False) -> str:
    """The type that the nearest telling word gives to the number after words[at - 1]. A number in the exact form of an
    official one keeps looking past "holder" or "member": in "licence holder KA01 ..." the licence is meant."""
    marked, person, close = False, "", True
    exact = bool(kinds & {"PASSPORT", "VOTER_ID", "DRIVING_LICENSE"})
    for back in range(1, BEFORE + 1):
        if at - back < 0:
            break
        w = words[at - back][0]
        marked |= _is_marker(w)
        says = _says(w)
        if says == "thing" and w in _data()["near_only"] and not close:
            continue  # "NEFT ref no. 4021" names the transfer; "NEFT to 5010..." does not name that number
        close &= _is_marker(w)
        if says == "DRIVING_LICENSE" and at - back and words[at - back - 1][0] in _data()["no_licence"]:
            says = "thing"
        if says == "thing" and at - back and words[at - back - 1][0] in _HALL:
            says = PERSON_ID
        if says == "BANK" and at - back and words[at - back - 1][0] in _data()["no_bank"]:
            says = PERSON_ID  # the account of a power company or a cloud: listed, never a bank account
        if says == "thing" and "DRIVING_LICENSE" in kinds and back > 1:
            continue  # state, year and seven digits: a gate or a guard in between changes nothing
        if not says or (says == "amount" and exact):
            continue
        says = "thing" if says == "amount" else says
        if says in OFFICIAL and says not in kinds:
            if says == "BANK":
                return "thing"
            continue  # "driving licence of the member no. 8821"
        if says == PERSON_ID and not (marked or w in _data()["own"]) and (back > 1 or small):
            continue  # "the patient waited in 2041", "total patients 250": a person is named, a number is not
        if says == PERSON_ID and len(kinds) > 1:
            person = person or says
            continue
        return person if says == "thing" and person else says
    for on in range(AFTER):
        if at + on >= len(words):
            break
        w = words[at + on][0]
        says = _says(w)
        if says == "thing" or (says == "amount" and not exact):
            return person or "thing"
        if person and says == "BANK":
            continue  # the word before the number is nearer to the truth than the one after it
        if says in kinds and (says in OFFICIAL or (at + on + 1 < len(words) and _is_marker(words[at + on + 1][0]))):
            return says
    return person


def is_receiver(text: str, start: int) -> bool:
    """Does the text say that something was sent to this number: "OTP sent to 98..."? Then it belongs to a person, also when
    the same one stands on every row. "Questions? Call 98..." is the helpline of the organisation."""
    d = _data()
    words = [m.group().lower() for m in _WORD.finditer(_plain(text[max(0, start - 60) : start]))][-6:]
    return bool(words) and words[-1] in d["toward"] and bool(d["sending"] & set(words))


def says_phone(text: str, start: int) -> bool:
    """Does the text call the number at this place a phone number? The country code does, or the nearest word before it:
    "OTP sent to 98...", but not "mobile order 98...". With "to" or "on" right before it, up to two other words may stand
    between ("call the venue on 98..."), but none that names a thing."""
    before = text[:start]
    if re.match(r"\+\s?91", text[start:]) or re.search(r"\+\s?91[ -]?$", before):
        return True
    d = _data()
    words = [m.group().lower() for m in _WORD.finditer(before[-80:])][::-1]
    others = 2 if words and words[0] in d["toward"] else 0
    for w in words:
        if w in d["phone"] or (not w.isascii() and w.startswith(d["phone_local"])):
            return True
        if w in d["between"] or (not w.isascii() and w.startswith(d["marker_local"])):
            continue
        if not others or _says(w) or _is_marker(w):
            return False
        others -= 1
    return False


_ASKS = re.compile(  # "ring me on 71...", "call karo 71...", "my number is 71...", "Ph. 71..."
    r"(?:\b(?:ring|text|reach|reached|call|called|phone|contact)(?:\s+(?!order|ticket|bill|item|target)[\w']+){1,3}\s+(?:on|at|to)"
    r"|\b(?:call|phone|whatsapp|sms|contact)\s+(?:kar|karo|kare|karen|karein|karna|kijiye|kariye)"
    r"|\b(?:my|mera|meri)\s+(?:number|no\.?)(?:\s+is)?|(?:मेरा|मेरी)\s+(?:नंबर|नम्बर)|\bph(?:\s*no)?\.?)\s*[:\-]?\s*(?:\+91[ -]?)?$",
    re.I,
)
_THEN_CALL = re.compile(r"\s*(?:par|pe|पर|पे)\s+(?:call|phone|fon|whatsapp|sms|कॉल|फोन|फ़ोन)", re.I)


def says_landline(text: str, start: int, end: int) -> bool:
    """The same for a number that is no mobile number for the phone library. A few more ways to say it, also after the
    number ("71... par call karna"), because such a number is only listed. "is order 71... par call karna" is no phone."""
    if says_phone(text, start) or _ASKS.search(text[max(0, start - 80) : start]):
        return True
    word = re.search(r"([^\s:]+)\s*$", text[:start])
    return bool(_THEN_CALL.match(text[end:])) and not (word and _says(word[1].lower()))


def find(text: str) -> list[tuple[str, str, int, int]]:
    """[(type, value, start, end)] for every number that a word names."""
    if not text or not re.search(r"\d{3}", plain := _plain(text)):
        return []
    from ..validators import DL_STATES, UUID

    upper, out = plain.upper(), []
    if len(upper) != len(plain):
        return []  # a letter that grows in upper case: places would no longer match
    words = [  # not the letters of a number: the DL of DL12 2019... is Delhi, not a driving licence
        (m.group().lower(), m.start(), m.end())
        for m in _WORD.finditer(plain)
        if not plain[m.end() : m.end() + 1].isdigit() and not plain[max(0, m.start() - 1) : m.start()].isdigit()
    ]
    # "B3456789" at the start of a UUID has the form of a passport number, and is none. Same length: places still match.
    for m in _ANY.finditer(UUID.sub(lambda u: "-" * len(u.group()), upper)):
        raw, s, e = m.group(), m.start(), m.end()
        if sum(c.isdigit() for c in raw) < 3 or _DATE.fullmatch(raw) or _MONEY.search(plain[:s]):
            continue
        kinds = {k for k, rx in _FORMAT.items() if rx.fullmatch(raw)}
        if "DRIVING_LICENSE" in kinds and raw[:2] not in DL_STATES:
            kinds.discard("DRIVING_LICENSE")
        around = [w for w in words if w[2] <= s or w[1] >= e]  # not the letters of the number itself
        at = sum(w[2] <= s for w in around)
        named = _named_by(around, at, kinds | {PERSON_ID}, raw.isdigit() and len(raw) < 5)
        if not named and (own := re.match(r"[A-Z]+(?=[/\-]?\d)", raw)) and _says(own.group().lower()) == PERSON_ID:
            named = PERSON_ID  # EMP/0512, UHID12345: the word is part of the number
        if (
            not named
            and "BANK" in kinds
            and len(raw) > 10
            and around[at - 1 : at]
            and around[at - 1][0] in ("to", "into", "from")
        ):
            named = "BANK" if _speaks_of_a_bank(words) else ""
            if named:
                out.append((PERSON_ID, text[s:e], s, e))  # "NEFT to 5010... done": perhaps an account, so it is listed
            continue
        if named == "BANK" and not _speaks_of_a_bank(words):
            named = PERSON_ID  # an account of the power company, or of a shop: listed, never a bank account
        if named in OFFICIAL and named in kinds:
            out.append((named, text[s:e], s, e))
        elif named == PERSON_ID and not (
            re.fullmatch(r"(?:19|20)\d{2}", raw) and not _is_marker(around[at - 1][0] if at else "")
        ):
            out.append((PERSON_ID, text[s:e], s, e))
    return out
