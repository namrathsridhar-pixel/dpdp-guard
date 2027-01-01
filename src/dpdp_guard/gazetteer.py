"""Names and addresses in free text, noticed with a small offline list (rulepack/dictionaries/gazetteer.yaml).

No AI and no network. A hit asks a person to look; it is never proof. The text itself never leaves this module."""

from __future__ import annotations

import re
from functools import lru_cache

from . import rulepack
from .scanners.repo import split_ident

_WORD = re.compile(r"[A-Za-z]+")
_PIN = re.compile(r"(?<![\d-])[1-9]\d{2}\s?\d{3}(?![\d-])")
_HOUSE = re.compile(r"\b(?:house|flat|plot|door|h\.?)\s*+(?:number|no|#)?+\.?+\s*+[:#-]?+\s*+\w*\d|\b[sdwc]/o\b", re.I)


@lru_cache(maxsize=1)
def _lists() -> dict[str, frozenset]:
    return {k: frozenset(str(x) for x in v) for k, v in rulepack.load()["gazetteer"].items()}


def reads_as_place_or_thing(column: str, table: str = "") -> bool:
    """True for columns about products, branches or organisations, where a name is not a person's."""
    words = {w.rstrip("s") for w in split_ident(column or "")} | {w.rstrip("s") for w in split_ident(table or "")[-1:]}
    return bool(words & {w.rstrip("s") for w in _lists()["skip_columns"]})


def has_name(text: str) -> bool:
    """A title or a known first name followed by a known surname, written as a name."""
    g = _lists()
    words = [(m.group(), m.start(), m.end()) for m in _WORD.finditer(text[:2000])]
    whole = len(words) <= 4  # a cell that holds little else may be all capitals or all lower case
    for i, (w, _s, e) in enumerate(words[:-1]):
        nxt, ns, ne = words[i + 1]
        if text[e:ns].strip(" .") or not (whole or nxt[0].isupper()):
            continue
        low, after = nxt.lower(), words[i + 2][0].lower() if i + 2 < len(words) else ""
        if after in g["not_a_person"]:
            continue
        if w.lower() in g["titles"] and (low in g["first_names"] or low in g["surnames"]):
            return True
        if w.lower() not in g["first_names"] or not (whole or w[0].isupper()) or w.lower() == low:
            continue
        if low in g["surnames"]:
            return True
        if i + 2 < len(words) and after in g["surnames"] and not text[ne : words[i + 2][1]].strip(" ."):
            if (len(nxt) == 1 or low in g["first_names"]) and (whole or words[i + 2][0][0].isupper()):
                return True  # "Ravi K Sharma", "Anil Kumar Verma"
    return False


def has_address(text: str) -> bool:
    """A PIN code or a house number together with a place or street word."""
    pin, house = bool(_PIN.search(text[:2000])), bool(_HOUSE.search(text[:2000]))
    if not (pin or house):
        return False  # most cells: no need to look for streets and places
    g, low = _lists(), text[:2000].lower()
    words = set(_WORD.findall(low))
    street = bool(words & g["address_words"])
    place = bool(words & g["cities"]) or any(s in low for s in g["states"])
    return (pin and place) or (house and (place or street)) or (pin and street and "," in text)


def has_health(text: str) -> bool:
    """A word that states a fact about someone's health ("has diabetes", "on insulin")."""
    return bool(_lists()["health_words"] & set(_WORD.findall(text[:20_000].lower())))
