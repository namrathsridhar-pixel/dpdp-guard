"""Identifier detection with standard open-source components (FR-2.3).

- Presidio Analyzer (MIT): Aadhaar (Verhoeff), PAN, credit card (Luhn), GSTIN, passport, voter ID,
  vehicle registration and email recognisers. Pattern, checksum and context-word based; no ML model:
  spaCy is used only as a blank tokenizer.
- phonenumbers (Apache-2.0, Google libphonenumber): Indian mobile numbers.
- tldextract (BSD-3) is forced to its bundled Public Suffix List snapshot: no network access at runtime.
"""

import re
from functools import lru_cache

import phonenumbers
import tldextract
import tldextract.tldextract as _tld

# Offline, reproducible domain parsing (Presidio's email recogniser calls tldextract.extract)
_tld.TLD_EXTRACTOR = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
tldextract.extract = _tld.TLD_EXTRACTOR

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
# Cheap pre-filter: only lines that could hold an identifier go to Presidio (most code lines do not)
_MAYBE = re.compile(
    r"\d[\d\s.\-]{5,}\d|@|[A-Za-z]{3,5}\d{4}|\b[A-Z]\d{7}\b|\b\d{2}[A-Z]{5}\d{4}|[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}"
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
        InGstinRecognizer,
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
        InGstinRecognizer,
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


def _indian_recognizers():
    """Presidio pattern recognisers for Indian identifiers it does not ship: each with a strict pattern, a validation
    step where the format allows one, and context words. Inventory only (see INVENTORY_ONLY)."""
    from presidio_analyzer import Pattern, PatternRecognizer

    class Upi(PatternRecognizer):
        def validate_result(self, pattern_text):
            return pattern_text.rsplit("@", 1)[-1].lower() in UPI_HANDLES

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
        Upi(
            supported_entity="IN_UPI",
            patterns=[Pattern("upi", r"\b[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z]{2,32}\b", 0.6)],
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
    for m in phonenumbers.PhoneNumberMatcher(text, "IN"):
        if phonenumbers.number_type(m.number) in (
            phonenumbers.PhoneNumberType.MOBILE,
            phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE,
        ):
            yield m.start, m.end, m.raw_string


def placeholder(value: str) -> bool:
    """Synthetic placeholders: one repeated digit (9999999999) or a plain ascending/descending run (1234567890)."""
    d = re.sub(r"\D", "", value or "")
    if len(d) < 6:
        return False
    return len(set(d)) == 1 or d in "01234567890123456789" or d in "98765432109876543210"


def _glued(text: str, s: int) -> bool:
    """A number that continues another token (ORD-9876543210, INV#123..., ref_98...) is a reference, not an identifier."""
    return s > 0 and (text[s - 1].isalnum() or text[s - 1] in "-_#/")


def detect(text: str, context: list[str] | None = None):
    """Yield (category, raw_value, start, end) for every identifier found, highest-confidence first.

    context: words from where the value was found (a column or field name, split into words). Presidio raises the
    score of a match whose context words appear, the way a person reads a value in light of its column."""
    if not text or not _MAYBE.search(text):
        return
    cfg = _cfg()
    min_score = cfg.get("min_score", {})
    taken = []
    hits = []
    ctx = set(context or ())
    for r in _analyzer().analyze(text, language="en", context=context or None):
        cat = PRESIDIO_TO_CAT.get(r.entity_type)
        span = text[r.start : r.end]
        if r.entity_type == "CREDIT_CARD":
            d = re.sub(r"\D", "", span)
            if len(d) == 15 and not d.startswith(
                ("34", "37")
            ):  # 15-digit cards are Amex only: else an IMEI or a reference
                continue
        if (
            r.entity_type == "IP_ADDRESS"
            and span.strip() != text.strip()
            and not ctx & {"ip", "host", "client", "remote"}
        ):
            continue  # "version 1.2.3.4" is not a device identifier
        if cat and r.score >= min_score.get(cat, 0.5):
            hits.append((r.score, cat, r.start, r.end))
    for s, e, _raw in _phones(text):
        hits.append((0.9, "PHONE", s, e))
    for _score, cat, s, e in sorted(hits, key=lambda h: (-h[0], h[2])):
        if any(s < te and e > ts for ts, te in taken):  # overlapping match: keep the stronger one
            continue
        if cat in ("PHONE", "AADHAAR", "CARD") and (placeholder(text[s:e]) or _glued(text, s)):
            continue
        taken.append((s, e))
        yield cat, text[s:e], s, e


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
    for cat, v, _, _ in detect(text, context):
        if cat in allowed and v not in seen:
            seen.add(v)
            yield cat, v
