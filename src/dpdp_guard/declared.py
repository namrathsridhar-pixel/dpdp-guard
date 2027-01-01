"""Reading what people type in the data register and the DPDP questionnaire.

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


_SAME = re.compile(
    r"(?:the )?same(?: (?:as (?:above|before)|here|thing))?|ditto|as (?:above|before)|other|ok(?:ay)?|n\.?a\.?", re.I
)


def says_nothing(text) -> bool:
    """is_nothing() for a text that has to explain something: "same", "as above" and "test test" explain nothing either.
    Answers that are stored already are still read with is_nothing(), so none of them changes its result."""
    t = str(text or "").strip().rstrip(".!")
    empty = lambda x: is_nothing(x) or bool(_SAME.fullmatch(x))
    return empty(t) or all(empty(w.strip(".,;:!")) for w in t.split())


def period_days(text) -> int | None:
    """'3 years after the account closes' -> 1095. A period is one number and one unit. None for anything else, such as
    "as long as needed", "1 year or 8 years" and "30 days after 3 years": nobody can say what those mean in days."""
    t = str(text or "")
    found = _PERIOD.findall(t)
    if len(found) != 1 or len(re.findall(r"\d+", t)) != 1 or re.search(r"\b(?:or|unless|until|as long as)\b", t, re.I):
        return None
    days = int(found[0][0]) * UNITS[found[0][1].lower()]
    return days or None


YEAR_HINT = (
    "Shorter than one year. Rule 8(3) asks you to keep personal data and logs for at least one year for the purposes in the "
    "Seventh Schedule. Ask your lawyer before you delete earlier."
)


def under_a_year(text) -> bool:
    """True for a period that is shorter than the one year of Rule 8(3). Twelve months are one year. False when nobody can
    say how long the period is."""
    days = period_days(text)
    return bool(days) and days < 365 and not re.search(r"\b12\s*[- ]?\s*months?\b", str(text), re.I)


CANNOT_KNOW = "A scan cannot know which use a row belongs to."


def named_limit(use: dict) -> str:
    """ "8 years, for invoices" """
    why = use["purpose"]
    if use.get("law"):
        return f"{use['said']}, because of {why}"
    why = why[:1].lower() + why[1:] if why[1:2].islower() else why
    return use["said"] + (f", for {why}" if why else "")


def longest_said(uses: list[dict]) -> str:
    """Which limit of several uses a scan compares: "Checked against the longest of your 2 limits: 8 years, for
    invoices." "" while fewer than two limits can be checked."""
    own = [u for u in uses if u["days"]]
    return f"Checked against the longest of your {len(own)} limits: {named_limit(own[0])}." if len(own) > 1 else ""


def a_year_ago() -> date:
    now = date.today()
    return now.replace(year=now.year - 1, day=28 if (now.month, now.day) == (2, 29) else now.day)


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
