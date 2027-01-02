"""What activities, vendors and notices have in common: a mark of what the person saw, and a history.

Every save is one line in the history with the whole record before and after it, in types, names and dates. A value of a
person never gets into it, because no field takes one (ownwords.text_fault)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from . import storage

KINDS = ("activity", "vendor", "notice", "policy")


def mark(content: Mapping | None) -> str:
    """A short mark of a record as it stands. A form sends it back, so nobody saves over a change they have not seen."""
    return storage.version(dict(content)) if content else ""


def text(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def load(v: str | None, otherwise: Any) -> Any:
    try:
        return json.loads(v) if v else otherwise
    except ValueError:
        return otherwise


def changed(conn, kind: str, item: str, was: dict | None, became: dict | None, actor: str, org_id: str) -> None:
    """A line in the history and one in the audit log, inside storage.together()."""
    keep = lambda v: text(v) if v else None  # noqa: E731
    conn.execute(
        "INSERT INTO records_history(org_id, kind, item, was, became, changed_by, changed_at) VALUES(?,?,?,?,?,?,?)",
        (org_id, kind, item, keep(was), keep(became), actor, time.time()),
    )
    what = "delete" if not became else "change" if was else "add"
    storage.audit_put(conn, actor, f"{kind}.{what}", item, str((became or was or {}).get("name") or "")[:120])


def history(kind: str, item: str = "", org_id: str = "default", limit: int = 30) -> list[dict]:
    """Changes, the newest first: {item, was, became, by, at}. was is None for a new record, became for a deleted one."""
    sql, args = "SELECT * FROM records_history WHERE org_id=? AND kind=?", [org_id, kind]
    if item:
        sql, args = sql + " AND item=?", [*args, item]
    rows = storage._all(sql + " ORDER BY changed_at DESC, id DESC LIMIT ?", (*args, limit))
    return [
        {
            "item": r["item"],
            "was": load(r["was"], None),
            "became": load(r["became"], None),
            "by": r["changed_by"],
            "at": r["changed_at"],
        }
        for r in rows
    ]


def changes(h: dict, told: Callable[[dict], dict[str, str]]) -> list[dict]:
    """What one change was about: [{"name", "old", "new"}]. told: a whole record as {name of a fact: its words}."""
    if not h["was"] or not h["became"]:
        return []
    old, new = told(h["was"]), told(h["became"])
    return [{"name": k, "old": old[k] or "nothing", "new": new[k] or "nothing"} for k in new if old[k] != new[k]]


def write(conn, table: str, row: dict) -> None:
    """One whole row. The names of the table and of its columns come from this program, never from a form."""
    marks = ",".join("?" * len(row))
    conn.execute(f"INSERT OR REPLACE INTO {table}({', '.join(row)}) VALUES({marks})", list(row.values()))
