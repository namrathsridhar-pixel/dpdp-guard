"""Identifier detection with standard open-source components (FR-2.3).

- Presidio Analyzer (MIT): Aadhaar (Verhoeff), PAN, credit card (Luhn), GSTIN, passport, voter ID,
  vehicle registration and email recognisers. Pattern, checksum and context-word based; no ML model:
  spaCy is used only as a blank tokenizer.
- phonenumbers (Apache-2.0, Google libphonenumber): Indian mobile numbers.
- tldextract (BSD-3) is forced to its bundled Public Suffix List snapshot: no network access at runtime.
"""

import logging
import re
from functools import lru_cache

import phonenumbers
import tldextract
import tldextract.tldextract as _tld

# Offline, reproducible domain parsing (Presidio's email recogniser calls tldextract.extract)
_tld.TLD_EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
tldextract.extract = _tld.TLD_EXTRACTOR

# Presidio writes the words around a match, and a bank number it cannot check, to its log: values of the scanned data
logging.getLogger("presidio-analyzer").setLevel(logging.CRITICAL)

PRESIDIO_TO_CAT = {
    "IN_AADHAAR": "AADHAAR",
    "IN_PAN": "PAN",
    "CREDIT_CARD": "CARD",
    "IN_GSTIN": "GSTIN",
    "IN_PASSPORT": "PASSPORT",
    "IN_VOTER": "VOTER_ID",
    "IN_VEHICLE_REGISTRATION": "VEHICLE_REG",
    "EMAIL_ADDRESS": "EMAIL",
    # v4: more personal data recognised by value. Inventory only (masked in evidence, never a failed check on their
    # own) until the accuracy benchmark proves each one.
    "IP_ADDRESS": "DEVICE_ID",
    "MAC_ADDRESS": "DEVICE_ID",
    "IBAN_CODE": "BANK",
    "IN_UPI": "UPI",
    "IN_IFSC": "BANK",
    "IN_DRIVING_LICENCE": "DRIVING_LICENSE",
    "IN_ABHA": "HEALTH",
    "IMEI": "DEVICE_ID",
    "GEO_COORDINATES": "LOCATION",
}
UUID = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}(?![0-9a-f])", re.I)
INVENTORY_ONLY = {"DEVICE_ID", "BANK", "UPI", "DRIVING_LICENSE", "HEALTH", "LOCATION"}
UPI_HANDLES = {
    "okaxis",
    "okhdfcbank",
    "okicici",
    "oksbi",
    "ybl",
    "ibl",
    "axl",
    "paytm",
    "apl",
    "upi",
    "ptyes",
    "ptsbi",
    "pthdfc",
    "ptaxis",
    "waicici",
    "wahdfcbank",
    "waaxis",
    "wasbi",
    "jupiteraxis",
    "fbl",
    "kotak",
    "icici",
    "hdfcbank",
    "sbi",
    "axisbank",
    "yesbank",
    "idfcbank",
    "indus",
    "pnb",
    "barodampay",
    "freecharge",
    "ikwik",
    "airtel",
    "jio",
    "slice",
    "timecosmos",
    "abfspay",
    "postbank",
    "naviaxis",
    "superyes",
    "kmbl",
    "aubank",
}
DL_STATES = set(
    "AN AP AR AS BR CH CG DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TN TR TS UK UP WB".split()
)
DEFAULT_CFG = {
    "report": ["AADHAAR", "PAN", "CARD", "PHONE", "PASSPORT", "VOTER_ID"],
    "mask_only": ["GSTIN", "VEHICLE_REG", "EMAIL"],
    "min_score": {},
}
# What must be true besides the format. A type listed here with context words is certain only when one of them appears in
# the column name or just before the value: "KA01 20190012345" is a driving licence in dl_number and an invoice in invoice_no.
CONTEXT = {
    "IN_DRIVING_LICENCE": {"licence", "license", "licences", "dl", "driving"},
    "IN_ABHA": {"abha", "abdm", "ayushman", "ndhm"},
    "IMEI": {"imei", "meid", "handset"},
    "GEO_COORDINATES": {
        "lat",
        "lng",
        "latitude",
        "longitude",
        "location",
        "gps",
        "geo",
        "coordinates",
        "latlng",
        "latlong",
    },
    "IP_ADDRESS": {"ip", "ips", "ipaddress", "ipv4", "ipv6", "host", "remote"},
}
VERSION_WORDS = {"version", "ver", "build", "release", "firmware", "clause", "section", "rule", "upgraded", "chapter"}
# Mailboxes that belong to an organisation, not to a person, and domains reserved for examples (RFC 2606).
ROLE_MAILBOX = re.compile(
    r"(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|support|info|help|helpdesk|admin|administrator|root|postmaster|webmaster|"
    r"mailer-daemon|abuse|security|sales|contact|billing|accounts|alerts?|notifications?|notify|system|git|hr|careers|"
    r"team|office|service|grievance|privacy|dpo|jobs|feedback|newsletter|marketing)\d*@",
    re.I,
)
EXAMPLE_DOMAIN = re.compile(
    r"@(?:[\w-]+\.)*(?:example\.(?:com|net|org)|[\w-]+\.(?:example|test|invalid|localhost))$", re.I
)
# Cheap pre-filter: only lines that could hold an identifier go to Presidio (most code lines do not)
_MAYBE = re.compile(
    r"\d[\d\s.\-]{5,}\d|@|[A-Za-z]{3,5}\d{4}|\b[A-Z]\d{7}\b|\b\d{2}[A-Z]{5}\d{4}|[0-9A-Fa-f]{2}([:-])[0-9A-Fa-f]{2}(?:\1[0-9A-Fa-f]{2}){4}"
    r"|[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{0,4}){3,7}|\d{1,3}(?:\.\d{1,3}){3}"
)


def _cfg() -> dict:
    try:
        from . import rulepack

        return {**DEFAULT_CFG, **(rulepack.load()["patterns"].get("identifiers") or {})}
    except Exception:
        return DEFAULT_CFG


@lru_cache(maxsize=1)
def _analyzer():
    import spacy
    from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
    from presidio_analyzer.nlp_engine import SpacyNlpEngine
    from presidio_analyzer.predefined_recognizers import (
        CreditCardRecognizer,
        EmailRecognizer,
        IbanRecognizer,
        InAadhaarRecognizer,
        InPanRecognizer,
        InPassportRecognizer,
        InVehicleRegistrationRecognizer,
        InVoterRecognizer,
        IpRecognizer,
        MacAddressRecognizer,
    )
    from spacy.language import Language

    if "dpdp_lower_lemma" not in Language.factories:

        @Language.component("dpdp_lower_lemma")
        def _lower_lemma(doc):  # lets Presidio's context words ("passport", "pan") match without a model
            for t in doc:
                t.lemma_ = t.lower_
            return doc

    class TokenizerOnly(SpacyNlpEngine):
        """Blank spaCy pipeline: tokenisation only, nothing to download, deterministic."""

        def __init__(self):
            super().__init__(models=[{"lang_code": "en", "model_name": "blank"}])

        def load(self):
            nlp = spacy.blank("en")
            nlp.add_pipe("dpdp_lower_lemma")
            self.nlp = {"en": nlp}

    engine = TokenizerOnly()
    engine.load()
    reg = RecognizerRegistry(supported_languages=["en"])
    for rec in (
        IpRecognizer,
        MacAddressRecognizer,
        IbanRecognizer,
        InAadhaarRecognizer,
        InPanRecognizer,
        CreditCardRecognizer,
        InPassportRecognizer,
        InVoterRecognizer,
        InVehicleRegistrationRecognizer,
        EmailRecognizer,
    ):
        reg.add_recognizer(rec(supported_language="en"))
    for rec in _indian_recognizers():
        reg.add_recognizer(rec)
    return AnalyzerEngine(nlp_engine=engine, registry=reg, supported_languages=["en"])


def luhn_ok(digits: str) -> bool:
    """The card and IMEI checksum (Luhn)."""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def verhoeff_ok(digits: str) -> bool:
    """The Aadhaar checksum (Verhoeff), as Presidio checks it."""
    from presidio_analyzer.predefined_recognizers import InAadhaarRecognizer

    return len(digits) == 12 and bool(InAadhaarRecognizer._is_verhoeff_number(int(digits)))


GST_STATES = {*(f"{n:02}" for n in range(1, 39)), "97", "99"}  # 38: Ladakh, 97: other territory, 99: the centre
_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_ok(value: str) -> bool:
    """A GST number: state, PAN, number of the registration, Z, and a check character over the other fourteen (each second
    one counts double, and the two digits of the product in base 36 are added)."""
    v = value.upper()
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", v) or v[:2] not in GST_STATES:
        return False
    total = sum(sum(divmod(_BASE36.index(c) * (1 + i % 2), 36)) for i, c in enumerate(v[:14]))
    return v[14] == _BASE36[-total % 36]


def _indian_recognizers():
    """Presidio pattern recognisers for Indian identifiers it does not ship: each with a strict pattern, a validation
    step where the format allows one, and context words. Inventory only (see INVENTORY_ONLY)."""
    from presidio_analyzer import Pattern, PatternRecognizer

    class Upi(PatternRecognizer):
        def validate_result(self, pattern_text):
            return pattern_text.rsplit("@", 1)[-1].lower() in UPI_HANDLES

    class Gstin(PatternRecognizer):
        def validate_result(self, pattern_text):
            return gstin_ok(pattern_text)

    class Dl(PatternRecognizer):
        def validate_result(self, pattern_text):
            return pattern_text[:2].upper() in DL_STATES

    class Imei(PatternRecognizer):
        def validate_result(self, pattern_text):
            d = re.sub(r"\D", "", pattern_text)
            return len(d) == 15 and luhn_ok(d) and len(set(d)) > 3

    class Geo(PatternRecognizer):
        def validate_result(self, pattern_text):
            try:
                lat, lon = (float(x) for x in re.split(r",\s*", pattern_text.strip()))
            except ValueError:
                return False
            return -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0)

    return [
        Gstin(  # our own: the one of Presidio accepts any last character and does not know Ladakh
            supported_entity="IN_GSTIN",
            patterns=[Pattern("gstin", r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", 0.6)],
            context=["gstin", "gst"],
        ),
        Upi(
            supported_entity="IN_UPI",
            patterns=[Pattern("upi", r"\b[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}\b(?![.\-]?\w)", 0.6)],
            context=["upi", "vpa", "payment", "pay"],
        ),
        PatternRecognizer(
            supported_entity="IN_IFSC",
            patterns=[Pattern("ifsc", r"\b[A-Z]{4}0[A-Z0-9]{6}\b", 0.6)],
            context=["ifsc", "bank", "branch", "account"],
        ),
        Dl(
            supported_entity="IN_DRIVING_LICENCE",
            patterns=[Pattern("dl", r"\b[A-Z]{2}[ -]?\d{2}[ -]?(?:19[5-9]\d|20[0-4]\d)[ -]?\d{7}\b", 0.6)],
            context=["licence", "license", "dl", "driving"],
        ),
        PatternRecognizer(
            supported_entity="IN_ABHA",
            patterns=[
                Pattern("abha-formatted", r"\b\d{2}-\d{4}-\d{4}-\d{4}\b", 0.6),
                Pattern("abha-bare", r"\b\d{14}\b", 0.2),
            ],
            context=["abha", "health", "ayushman", "health_id"],
        ),
        Imei(
            supported_entity="IMEI",
            patterns=[Pattern("imei", r"\b\d{15}\b", 0.3)],
            context=["imei", "device", "handset"],
        ),
        Geo(
            supported_entity="GEO_COORDINATES",
            patterns=[Pattern("latlon", r"-?\b\d{1,2}\.\d{4,7},\s?-?\d{1,3}\.\d{4,7}\b", 0.3)],
            context=["lat", "latitude", "lng", "longitude", "location", "gps", "geo"],
        ),
    ]


def _phones(text: str):
    """(start, end, entity). A mobile number speaks for itself. The library calls the rest a landline, also new series of
    mobile numbers, and one in three order numbers has the same form: only a word for a phone beside it, or +91, tells."""
    from .scanners.worded import says_landline

    kind = phonenumbers.PhoneNumberType
    for m in phonenumbers.PhoneNumberMatcher(text, "IN"):
        if phonenumbers.number_type(m.number) in (kind.MOBILE, kind.FIXED_LINE_OR_MOBILE):
            yield m.start, m.end, "PHONE"
        elif (
            m.number.country_code == 91
            and phonenumbers.number_type(m.number) == kind.FIXED_LINE
            and says_landline(text, m.start, m.end)
        ):
            yield m.start, m.end, LANDLINE


_ACCOUNT = re.compile(
    r"(?:\ba/?c\b|\bacct\b|\baccount\b|\bkhata\b)\s*+(?:number|num|no|sankhya)?+\s*+[.#:=-]*+\s*+(\d{9,18})(?![\d-])",
    re.I,
)
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_BANK_WORDS = {"bank", "ifsc", "beneficiary", "neft", "rtgs", "imps", "khata"}


def _accounts(text: str, ctx: set[str]):
    """Bank account numbers: 9 to 18 digits with no checksum, so only where the words around them say so. A cell needs an
    account column and a bank word (or an IFSC column in the same table); in text the number must follow "account" or
    "A/c" and the text must name a bank or show an IFSC."""
    bare = text.strip()
    if ctx & {"account", "acct", "acc", "khata"} and ctx & _BANK_WORDS and re.fullmatch(r"\d{9,18}", bare):
        yield text.index(bare), text.index(bare) + len(bare)
        return
    from .scanners.worded import another_account

    for m in _ACCOUNT.finditer(text):
        if another_account(text[: m.start()]):
            continue  # "AWS account 4470..., paid by bank transfer"
        if _IFSC.search(text) or _BANK_WORDS & set(re.findall(r"[a-z]+", text.lower())):
            yield m.start(1), m.end(1)


def placeholder(value: str) -> bool:
    """Synthetic placeholders: one repeated digit (9999999999) or a plain ascending/descending run (1234567890)."""
    d = re.sub(r"\D", "", value or "")
    if len(d) < 6:
        return False
    return len(set(d)) == 1 or d in "01234567890123456789" or d in "98765432109876543210"


def _glued(text: str, s: int) -> bool:
    """A number that continues another token (ORD-9876543210, INV#123..., ref_98...) is a reference, not an identifier."""
    return s > 0 and (text[s - 1].isalnum() or text[s - 1] in "-_#/")


_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)


def _inside_a_number(cat: str, text: str, s: int, e: int) -> bool:
    """0.3137254901960784, a UUID or the drawing of an icon ("1.23-.4567"): digits of something longer, not a number of a
    person. "+91.98765.01234" and "98765 01234-Ravi" stay what they are."""
    if text[s - 1 : s] == "." and (cat == "CARD" or text[max(0, s - 2) : s - 1].isdigit()):
        return True
    if re.match(r"\.\d|e[-+]?\d", text[e : e + 3], re.I) or "-." in text[s:e]:
        return True
    first = max(0, s - 40)
    return any(first + m.start() <= s and e <= first + m.end() for m in _UUID.finditer(text[first : e + 40]))


def _certain(entity: str, text: str, s: int, e: int, ctx: set[str]) -> bool:
    """Whether a match is certain enough to make a check fail, beyond its format and checksum."""
    if entity == LANDLINE:
        return False  # often the number of an office: listed, never proof
    raw = text[s:e]
    near = ctx | set(re.findall(r"[a-z][a-z0-9]*", text[max(0, s - 40) : s].lower()))
    if entity == "IP_ADDRESS":
        if near & VERSION_WORDS or re.fullmatch(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){7}", raw):
            return False  # a software version, or eight byte pairs: a key fingerprint that also reads as IPv6
        octets = [int(x) for x in re.findall(r"\d+", raw)] if ":" not in raw else [255]
        return bool(near & CONTEXT[entity]) or (raw.strip() == text.strip() and max(octets) > 63)
    if entity == "IN_ABHA":
        if re.fullmatch(r"20\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{6}", raw.strip()):
            return False  # 20260105093000: a date and time written in one go
        return bool(near & CONTEXT[entity]) or {"health", "id"} <= ctx
    if entity in CONTEXT:
        return bool(near & CONTEXT[entity])
    if entity == "MAC_ADDRESS":  # not a slice of a longer fingerprint, and not a run of clock or date parts
        around = (text[max(0, s - 1) : s], text[e : e + 1])
        return not set(around) & {":", "-"} and (bool(re.search(r"[A-Fa-f]", raw)) or "mac" in near)
    if entity == "EMAIL_ADDRESS":
        return not ROLE_MAILBOX.match(raw) and not EXAMPLE_DOMAIN.search(raw)
    return True


LANDLINE = "IN_LANDLINE"  # a phone number that is no mobile number for the library
_SIGNS = re.compile(r"(?:(?!\s)[\W_]){64,}")


def _calm(signs: re.Match) -> str:
    """The inside of a long row of signs as spaces, for spaCy: it takes one sign after the other off a word and looks at the
    rest again each time, so 60,000 "=" would take it a quarter of an hour. Nothing changes its place."""
    row = signs[0]
    return row[:20] + " " * (len(row) - 40) + row[-20:]


def detect(text: str, context: list[str] | None = None):
    """Yield (category, raw_value, start, end) for every identifier found, highest-confidence first."""
    for hit in detect_all(text, context):
        yield hit[:4]


def detect_all(text: str, context: list[str] | None = None):
    """Yield (category, raw_value, start, end, entity, certain) for every identifier found, highest-confidence first.

    certain: the match may count as proof. Everything else is still masked in every output, and listed at most.

    context: words from where the value was found (a column or field name, split into words). Presidio raises the
    score of a match whose context words appear, the way a person reads a value in light of its column."""
    if not text or not _MAYBE.search(text):
        return
    cfg = _cfg()
    min_score = cfg.get("min_score", {})
    taken = []
    hits = []
    ctx = set(context or ())
    for r in _analyzer().analyze(_SIGNS.sub(_calm, text), language="en", context=context or None):
        cat = PRESIDIO_TO_CAT.get(r.entity_type)
        span = text[r.start : r.end]
        if r.entity_type == "CREDIT_CARD":
            d = re.sub(r"\D", "", span)
            if len(d) == 15 and not d.startswith(
                ("34", "37")
            ):  # 15-digit cards are Amex only: else an IMEI or a reference
                continue
            if d.startswith("1") or (len(d) == 14 and not re.match(r"3(?:0[0-5]|[689])", d)):
                continue  # no payment card starts with 1, and only Diners Club issues 14 digits
        if (
            r.entity_type == "IP_ADDRESS"
            and span.strip() != text.strip()
            and not (ctx | set(re.findall(r"[a-z]+\d?", text[max(0, r.start - 40) : r.start].lower())))
            & CONTEXT["IP_ADDRESS"]
        ):
            continue  # "version 1.2.3.4" is not a device identifier
        if cat == "PASSPORT" and any(u.start() <= r.start < u.end() for u in UUID.finditer(text)):
            continue  # "b3456789" at the start of a UUID has the form of a passport number, and is none
        if cat and r.score >= min_score.get(cat, 0.5):
            hits.append((r.score, cat, r.start, r.end, r.entity_type))
    for s, e, entity in _phones(text):
        hits.append((0.9 if entity == "PHONE" else 0.4, "PHONE", s, e, entity))
    for s, e in _accounts(text, ctx):  # the words around it decide, so it wins over a checksum passed by luck
        hits.append((1.1, "BANK", s, e, "IN_BANK_ACCOUNT"))
    for _score, cat, s, e, entity in sorted(hits, key=lambda h: (-h[0], h[2], h[2] - h[3])):
        if any(s < te and e > ts for ts, te in taken):  # overlapping match: keep the stronger one
            continue
        if (cat in ("PHONE", "AADHAAR", "CARD") or entity == "IN_BANK_ACCOUNT") and (
            placeholder(text[s:e]) or _glued(text, s) or _inside_a_number(cat, text, s, e)
        ):
            continue
        taken.append((s, e))
        yield cat, text[s:e], s, e, entity, _certain(entity, text, s, e, ctx)


def proven_entities() -> set[str]:
    """Entities that may make a database check fail: the reported types, and each newer type that raised no false alarm
    on its look-alikes (bench/entity_corpus.py). The rest is inventory."""
    return {e for e, c in PRESIDIO_TO_CAT.items() if c in reported_categories()} | {
        "PHONE",
        *(_cfg().get("proven") or ()),
    }


# Listed when found in source code. Addresses of servers, mailboxes and map points are settings there, not people.
IN_CODE = {"IN_UPI", "IN_DRIVING_LICENCE", "IN_ABHA", "IMEI", "IBAN_CODE", "IN_BANK_ACCOUNT"}


def in_code_line(line: str, names) -> tuple[list[tuple[str, str]], list[str]]:
    """Identifiers written into a line of code: (reported [(category, value)], listed [category]).

    names: the variable and field names on the line; they give a value its meaning, as a column name does."""
    if not line or not _MAYBE.search(line):
        return [], []
    ctx = [w for n in list(names)[:20] for w in context_words(n)]
    report, listed, seen = reported_categories(), [], []
    for cat, raw, _s, _e, entity, certain in detect_all(line, ctx):
        if entity == LANDLINE:
            continue  # the code scan has its own rule for these
        if cat in report:
            if (cat, raw) not in seen:
                seen.append((cat, raw))
        elif entity in IN_CODE and certain:
            listed.append(cat)
    return seen, listed


def reported_categories() -> set[str]:
    """Categories whose readable values are findings (the rule pack's report list). Everything else is inventory."""
    return set(_cfg()["report"])


def context_words(name: str) -> list[str]:
    """A column or field name as context words: customer_pan_no -> ["customer", "pan", "no"]."""
    return [w for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name or "").lower()) if len(w) > 1]


def find_identifiers(text: str, include_mask_only: bool = False, context: list[str] | None = None):
    """Yield (category, raw_value). By default only the categories reported as findings."""
    cfg = _cfg()
    allowed = set(cfg["report"]) | (set(cfg["mask_only"]) | INVENTORY_ONLY if include_mask_only else set())
    seen = set()
    for cat, v, _s, _e, entity, _certain in detect_all(text, context):
        if entity == LANDLINE and not include_mask_only:
            continue  # hidden in every text, but no finding
        if cat in allowed and v not in seen:
            seen.add(v)
            yield cat, v
