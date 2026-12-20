"""Organisation policy used by scans (brief §9).

What the organisation declares is compared with what scans find. This module turns declarations into the small,
value-free inputs the scanners need (retention periods in days per category, confirmed consent-to-processing links).
"""
from __future__ import annotations

import re

from . import storage

UNITS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30, "year": 365, "years": 365}
RETENTION = re.compile(r"(\d{1,4})\s*(days?|weeks?|months?|years?)\b", re.I)


def retention_days(text: str | None) -> int | None:
    """'3 years after the account closes' -> 1095. None when the period is not a plain number of days, weeks, months
    or years (e.g. 'as long as needed'): such a period cannot be checked and is reported by REG-002/POL checks."""
    m = RETENTION.search(text or "")
    if not m:
        return None
    return int(m.group(1)) * UNITS[m.group(2).lower()]


def declared_retention(rows) -> dict[str, int]:
    out = {}
    for r in rows or []:
        days = retention_days(r.get("retention"))
        if days:
            out[r["category"]] = max(days, out.get(r["category"], 0))
    return out


def database_policy(src: dict, org_id: str = "default") -> dict:
    """Inputs for the database scan of one saved connection (organisation scans only)."""
    settings = (src or {}).get("settings") or {}
    links = [l for l in settings.get("consent_links") or [] if isinstance(l, dict)]
    return {"retention_days": declared_retention(storage.register_rows(org_id)), "consent_links": links[:10]}
