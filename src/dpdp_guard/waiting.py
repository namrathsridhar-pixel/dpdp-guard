"""Repairs that wait: a scan did not find the problem any more, and a second person has not accepted it yet. Such an issue is
not open, and it is not closed either."""

from __future__ import annotations

from . import auth, issues


def of(every: list[dict]) -> list[dict]:
    """The issues that wait, those that somebody marked as repaired first. Else the order of the list stays."""
    return sorted((i for i in every if i["state"] == "checked"), key=lambda i: not i["note"].get("repaired_by"))


def why_not(i: dict, user: dict, alone: bool) -> str:
    """Why this person may not accept this repair, in one line. "": they may. alone: nobody else is there (issues.alone)."""
    if i["note"].get("repaired_by") == issues.member_id(user) and not alone:
        return "You repaired it. Another person has to accept it."
    return "" if auth.can(user, "risk.accept") else "A privacy officer has to accept it."


def for_me(every: list[dict], user: dict) -> list[dict]:
    """What waits for this person, and not only for somebody."""
    rows = of(every) if auth.can(user, "risk.accept") else []
    only = bool(rows) and issues.alone(user.get("org_id", "default"))
    return [i for i in rows if not why_not(i, user, only)]


def rows(every: list[dict], user: dict, names: dict[str, str]) -> list[dict]:
    """The lines of the tab: each issue with who repaired it, and why this person may not accept it. names: {ID: name}."""
    only = issues.alone(user.get("org_id", "default"))
    by = lambda i: i["note"].get("repaired_by") or ""  # noqa: E731
    return [
        {**i, "by": names.get(by(i), "somebody") if by(i) else "", "why_not": why_not(i, user, only)} for i in of(every)
    ]
