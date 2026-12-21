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
}
DEFAULT_CFG = {
    "report": ["AADHAAR", "PAN", "CARD", "PHONE", "PASSPORT", "VOTER_ID"],
    "mask_only": ["GSTIN", "VEHICLE_REG", "EMAIL"],
    "min_score": {},
}
# Cheap pre-filter: only lines that could hold an identifier go to Presidio (most code lines do not)
_MAYBE = re.compile(r"\d[\d\s.\-]{5,}\d|@|[A-Za-z]{3,5}\d{4}|\b[A-Z]\d{7}\b|\b\d{2}[A-Z]{5}\d{4}")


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
        InAadhaarRecognizer,
        InGstinRecognizer,
        InPanRecognizer,
        InPassportRecognizer,
        InVehicleRegistrationRecognizer,
        InVoterRecognizer,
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
    return AnalyzerEngine(nlp_engine=engine, registry=reg, supported_languages=["en"])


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


def detect(text: str):
    """Yield (category, raw_value, start, end) for every identifier found, highest-confidence first."""
    if not text or not _MAYBE.search(text):
        return
    cfg = _cfg()
    min_score = cfg.get("min_score", {})
    taken = []
    hits = []
    for r in _analyzer().analyze(text, language="en"):
        cat = PRESIDIO_TO_CAT.get(r.entity_type)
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


def find_identifiers(text: str, include_mask_only: bool = False):
    """Yield (category, raw_value). By default only the categories reported as findings."""
    cfg = _cfg()
    allowed = set(cfg["report"]) | (set(cfg["mask_only"]) if include_mask_only else set())
    seen = set()
    for cat, v, _, _ in detect(text):
        if cat in allowed and v not in seen:
            seen.add(v)
            yield cat, v
