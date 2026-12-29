"""Which tables of a database a person chose. What is left out is named in the result, never read and never passed.

Kept in the settings of a source: {"out": [names], "known": [names] or None}. known is kept only when new tables are not
wanted: then a table that was not there at that time is left out too."""

from __future__ import annotations

MOST = 20_000  # names


def clean(out, known=None, new: bool = True) -> dict:
    names = lambda x: sorted({str(n) for n in x or [] if n})  # noqa: E731
    if max(len(names(out)), len(names(known))) > MOST:  # a list that is cut would read a table that was left out
        raise ValueError("There are too many tables to keep a choice for each. Give the account fewer tables instead")
    return {"out": names(out), "known": None if new else names(known)}


def empty(choice: dict | None) -> bool:
    return not choice or (not choice.get("out") and choice.get("known") is None)


def leaves_out(choice: dict | None):
    """A function that says whether this choice leaves a table out."""
    if empty(choice):
        return lambda name: False
    out, known = set(choice.get("out") or ()), choice.get("known")
    here = None if known is None else set(known)
    return lambda name: name in out or (here is not None and name not in here)


def new(choice: dict, left: list[str]) -> list[str]:
    """The tables that were left out only because they came later, and new ones are not wanted."""
    out = set(choice.get("out") or ())
    return [n for n in left if n not in out]


def words(left: list[str], most: int = 10) -> str:
    """What every sentence about the tables that were read has to add."""
    if not left:
        return ""
    shown = ", ".join(left[:most]) + (f" and {len(left) - most} more" if len(left) > most else "")
    them = "this table" if len(left) == 1 else "these tables"
    return f"Left out by you: {shown}. This says nothing about {them}"
