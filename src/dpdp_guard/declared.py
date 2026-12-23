"""Reading what people type in the data register and the policy profile.

One rule for all of it: what cannot be read with certainty is not read at all. The caller then asks a person, and the words
stay as they were typed."""

from __future__ import annotations

import re
from datetime import date, datetime

UNITS = {"day": 1, "week": 7, "month": 30, "year": 365}
_PERIOD = re.compile(r"(?<![\d.,])(\d{1,4})\s*[- ]?\s*(day|week|month|year)s?\b", re.I)
_NOTHING = re.compile(
    r"(?:n[\s./]*a\.?|not applicable|none(?: yet)?|nil|null|tb[acd]|to be (?:decided|confirmed|done|added)|pending|unknown|"
    r"not (?:known|sure|decided|yet)|test|asdf\w*|qwerty|abc|xyz|x+|([a-z])\1{2,}|[\W_]+)",
    re.I,
)
_DATES = (
    *("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y"),
    *("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"),
)


def is_nothing(text) -> bool:
    """True for an empty answer and for words that stand for one: "n/a", "tbd", "none", "-", "x"."""
    t = str(text or "").strip()
    return not t or bool(_NOTHING.fullmatch(t))


def period_days(text) -> int | None:
    """'3 years after the account closes' -> 1095. A period is one number and one unit. None for anything else, such as
    "as long as needed", "1 year or 8 years" and "30 days after 3 years": nobody can say what those mean in days."""
    t = str(text or "")
    found = _PERIOD.findall(t)
    if len(found) != 1 or len(re.findall(r"\d+", t)) != 1 or re.search(r"\b(?:or|unless|until|as long as)\b", t, re.I):
        return None
    days = int(found[0][0]) * UNITS[found[0][1].lower()]
    return days or None


def read_date(text) -> date | None:
    """A date in one of the usual forms, day before month. None when it cannot be read."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    t = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", t)
    for form in _DATES:
        try:
            return datetime.strptime(t, form).date()
        except ValueError:
            continue
    return None


def in_india(country) -> bool | None:
    """None when no country is given."""
    t = str(country or "").strip().lower().rstrip(".")
    if is_nothing(t):
        return None
    return t in ("india", "in", "ind", "bharat", "republic of india")
