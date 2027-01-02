"""The audit log: numbered lines, each with a seal over itself and over the line before it.

Somebody who changes, removes or adds a line in the database breaks the chain, and the page Audit log says at which line. The
seal is made with the key of this server (DPDP_SECRET_KEY, or the file secret-key). So a copy of the database alone is not
enough to write a new chain. Somebody who has the database and the key can do it: then only an evidence pack from before
helps, because each pack names the last line and its seal.

A line that was written with another key cannot be checked. That is said so, and it is never called a change."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

from . import vault

COLUMNS = ("no", "at", "actor", "action", "target", "detail", "org_id")


def _key(conn) -> bytes:
    """A key for this one use. The folder is the one of the open database."""
    file = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    key = vault.key(Path(file).parent if file else None)
    return hmac.new(key, b"dpdp-guard audit log", hashlib.sha256).digest()


def _name(key: bytes) -> str:
    """Which key it was, without saying anything about it."""
    return hmac.new(key, b"name", hashlib.sha256).hexdigest()[:8]


def _seal(key: bytes, before: str, line) -> str:
    text = json.dumps([before, *(line[c] for c in COLUMNS)], ensure_ascii=False, separators=(",", ":"))
    return hmac.new(key, text.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()


def put(conn, actor, action, target, detail="", org_id="default", at: float | None = None) -> None:
    """One line, in the same save as the change that it tells. The caller commits."""
    conn.execute("UPDATE audit_head SET no=no WHERE id=1")  # from here on no other program can write a line in between
    head = conn.execute("SELECT no, seal FROM audit_head WHERE id=1").fetchone()
    line = {
        "no": head[0] + 1,
        "at": time.time() if at is None else at,
        "actor": str(actor or "anonymous"),
        "action": str(action),
        "target": str(target or ""),
        "detail": str(detail or "")[:500],
        "org_id": org_id,
    }
    key = _key(conn)
    seal = _seal(key, head[1], line)
    conn.execute(
        f"INSERT INTO audit({', '.join(COLUMNS)}, seal, key) VALUES(?,?,?,?,?,?,?,?,?)",
        (*(line[c] for c in COLUMNS), seal, _name(key)),
    )
    conn.execute("UPDATE audit_head SET no=?, seal=? WHERE id=1", (line["no"], seal))


def start(conn) -> None:
    """The step of the database: the lines that are there get their number and their seal. Safe to run twice."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(audit)")}
    for column in ("no INTEGER", "seal TEXT", "key TEXT"):
        if column.split()[0] not in have:
            conn.execute(f"ALTER TABLE audit ADD COLUMN {column}")
    conn.execute("CREATE TABLE IF NOT EXISTS audit_head(id INTEGER PRIMARY KEY CHECK (id=1), no INTEGER, seal TEXT)")
    if conn.execute("SELECT 1 FROM audit_head").fetchone():
        return
    key, before, n = _key(conn), "", 0
    rows = conn.execute("SELECT rowid, at, actor, action, target, detail, org_id FROM audit ORDER BY rowid").fetchall()
    for n, r in enumerate(rows, 1):
        before = _seal(key, before, dict(zip(COLUMNS, (n, *tuple(r)[1:]), strict=True)))
        conn.execute("UPDATE audit SET no=?, seal=?, key=? WHERE rowid=?", (n, before, _name(key), r[0]))
    conn.execute("INSERT INTO audit_head VALUES(1,?,?)", (n, before))
    conn.execute("CREATE UNIQUE INDEX audit_no ON audit(no)")
    for what in ("UPDATE", "DELETE"):  # no fault of ours can change a line by accident
        conn.execute(
            f"CREATE TRIGGER audit_no_{what.lower()} BEFORE {what} ON audit "
            "BEGIN SELECT RAISE(ABORT, 'the audit log is only added to'); END"
        )
    if n:
        put(conn, "system", "audit.sealed", "", f"{n} earlier lines were numbered and sealed at the update")


def check(conn) -> dict:
    """{ok, lines, last, seal, problems, other_key}. problems: what is wrong, in words, with the number of the line."""
    key, problems, other, before, n = _key(conn), [], 0, "", 0
    mine = _name(key)
    for r in conn.execute(f"SELECT {', '.join(COLUMNS)}, seal, key FROM audit ORDER BY no, rowid"):
        r = dict(r)
        if r["no"] is None:
            problems.append("A line without a number was added")
            continue
        if r["no"] != n + 1:
            gone = r["no"] - n - 1
            problems.append(
                f"Line {r['no']} is there twice"
                if gone < 0
                else f"Line {n + 1} is missing"
                if gone == 1
                else f"Lines {n + 1} to {r['no'] - 1} are missing"
            )
        elif r["key"] != mine:
            other += 1
        elif not hmac.compare_digest(_seal(key, before, r), r["seal"] or ""):
            problems.append(f"Line {r['no']} was changed")
        n, before = r["no"], r["seal"] or ""
    head = conn.execute("SELECT no, seal FROM audit_head WHERE id=1").fetchone()
    if head and head[0] > n:
        problems.append(f"The last {head[0] - n} lines are missing" if head[0] - n > 1 else "The last line is missing")
    elif not head or (head[0], head[1]) != (n, before):
        problems.append("The end of the log does not fit")
    return {"ok": not problems, "lines": n, "last": n, "seal": before, "problems": problems, "other_key": other}
