"""Three facts that help to plan the repair of an issue: does the law ask for it, how much work is it, and how many people
does it touch. Used by every list, page and download, so that they always say the same (SPEC 5, point 12)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

SIZES = ("Small", "Medium", "Large")
LAW, PRACTICE = "Required by law", "Good practice"


@lru_cache(maxsize=1)
def words() -> dict:
    return yaml.safe_load((Path(__file__).parent / "work.yaml").read_text(encoding="utf-8"))


def effort(rule: str, in_file: bool = False) -> dict:
    """{"size", "why", "rank"}. in_file: the issue is in a file that somebody chose, not in a database."""
    w = words()
    size, why = (w["files"].get(rule) if in_file else None) or w["effort"].get(rule) or ("", "")
    return {"size": size, "why": why, "rank": SIZES.index(size) if size in SIZES else len(SIZES)}


def basis(rule: str, refs=()) -> dict:
    """Whether the law asks for it: {"required", "label", "short", "name", "note"}. short: the provision for a table, or
    "Good practice"."""
    from . import findings

    w = words()
    said = None if rule in w["practice"] else findings.law(rule, refs)
    if other := w["other_law"].get(rule):
        return {"required": True, "label": LAW, "short": "Another law", "name": other, "note": ""}
    if not said:
        return {
            "required": False,
            "label": PRACTICE,
            "short": PRACTICE,
            "name": "",
            "note": w["practice"].get(rule, ""),
        }
    return {"required": True, "label": LAW, "short": said["short"], "name": said["name"], "note": ""}


def about(rule: str, refs=(), in_file: bool = False, people: int = 0) -> dict:
    """The facts of one issue, for its page and its line in a list."""
    b = basis(rule, refs)
    return {"law": b["short"], "basis": b, "effort": effort(rule, in_file), "people": people or 0}


def weight(i: dict) -> tuple:
    """The last two parts of the order: more people first, then what is less work."""
    return -(i.get("people") or 0), (i.get("effort") or {}).get("rank", len(SIZES))
