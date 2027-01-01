"""The scan record: what each scan found at that time, and the life of every gap.

One entry is written when a scan ends and is never changed afterwards. Reports are shown with today's register, policy
answers and reviewer decisions; the record is not, so it can answer "what did you know, and when". Entries hold check
names, results, counts and places (a file and line, a page, a table and column), never a value.

A gap is one check on one source. Its life is worked out from the entries, never stored:

    open       a scan saw it (clear evidence, or a warning sign to check)
    fixed      a later complete scan, at least as deep as any that saw it, checked it again and it passed
    came back  it was fixed before and a scan saw it again

A quick scan, a scan that ran out of time or a check that was left out never closes a gap. And in a database or in files
it closes only when every place where it was open was read again (specs/17): a table that is not listed any more may be
deleted, or this account may have lost the right to see it. So such a gap is

    unchecked  a place was not read again: it may still be there
    gone       a place is known to be deleted, by the list of the database or by a person. Never counted as fixed

A scan reads only a sample of a large table. A gap about numbers with a known form closes there all the same when the
database searched every row for exactly the types that were found, and nothing was left (scanners/repaired.py).
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Any

from . import dates, file_source, findings, places_files, points, rulepack, storage

VERSION = 2  # 2: every place of an open check, and what was read of every table
PLACES = 2_000  # places of one check that an entry keeps; with more, everything must be read again
COLUMNS = 20_000  # columns of all tables together; a table over the limit is listed without its columns
BY_FORM = ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004")  # numbers with a form: the database can search every row for them
DEPTH = {"quick": 0, "standard": 1, "deep": 2}
STATE = {
    "Failed": "fix",
    "Needs Review": "check",
    "Passed": "pass",
    "Not Applicable": "na",
    "Excluded": "decided",
    "Not Tested": "untested",
    "Error": "untested",
}
OPEN = ("fix", "check")
STATUS = {
    "open": "Open",
    "unchecked": "Not checked again",
    "decided": "Decided: not an issue",
    "fixed": "Fixed",
    "gone": "No longer applies",
    "changed": "Passed after the check changed",
    "found": "Control found, please confirm",
}

FORMS = {
    *("AADHAAR", "PAN", "CARD", "HEALTH", "UPI", "BANK", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "PHONE", "EMAIL")
}  # types whose numbers have a form (repaired.shapes)
# What a person should do about a gap that no scan can prove to be repaired in a large table
CANNOT_PROVE = {
    "DB-SEC-002": "The name of the column says that it needs protection, and a scan reads only some rows of a large table. "
    "Ask the person who looks after this database to confirm that every row is encrypted, masked or a token, and keep the "
    "answer with your records.",
    "DB-UID-001": "The column still has the name of an Aadhaar Virtual ID, and its values do not show whether they are one. "
    "Ask the person who looks after this database to confirm that they were deleted. Then remove or rename the column.",
    "DB-INV-003": "Names and facts in a text have no form that a search could look for. Someone who knows this table should "
    "look at the column and say in the Data map what it holds.",
    "DB-SEC-006": "The rights of this table can no longer be seen with this account. Ask the person who looks after the database.",
    "DB-SEC-005": "A scan reads only some of the texts, and a private detail can be written in many ways. Someone who knows "
    "the messages should read the templates again.",
    "": "What was found there has no form that a search of every row could look for. Someone who knows this table should look "
    "at it.",
}
STILL_LEFT = (
    "Every row was searched, and some values may still be of this type, or look like it. Repair the rest and scan again. If "
    "they are only reference numbers, someone who knows this table should confirm it."
)
NOT_SEARCHED = (
    "Only some rows of this table were read, and the search through every row was not possible or did not finish. Scan again "
    "when the database is less busy, or choose In-depth. For SQL Server, Oracle, MongoDB and columns with binary data we have no such search: ask "
    "the person who looks after the database to count what is left."
)


# ---------------------------------------------------------------- one entry per scan
def entry(report: dict) -> dict:
    """What a scan found, in a few kilobytes: {rule: state, severity, how many places, where}."""
    meta = report.get("meta") or {}
    results: dict[str, dict] = {}
    looked = looked_at(report)
    own = [i for i in report.get("register_checks") or [] if not i["rule_id"].startswith("POL-")]
    for i in [*points._technical(report), *own]:
        state = STATE.get(i["outcome"], "untested")
        if i.get("found") and state == "check":
            state = "found"  # the control is in the code: no gap, and not passed either
        row: dict[str, Any] = {"s": state}
        if state in OPEN:
            where = _places(report, i["rule_id"])
            row |= {"v": i["severity"], "n": len(where), "w": where[:3]}
            if looked and bound(i["rule_id"]):
                pairs, all_known = _pairs(report, i, looked)
                row |= {"p": pairs[:PLACES]} | ({} if all_known and len(pairs) <= PLACES else {"more": True})
                if i["rule_id"] in BY_FORM:
                    row["t"] = types_of(report, i["rule_id"], looked, pairs[:PLACES])
        results[i["rule_id"]] = row
    stats, scope = report.get("stats") or {}, _scope(report)
    read = {
        "pages": scope.get("inspected"),
        "files": (stats.get("repo") or {}).get("files_scanned"),
        "tables": (stats.get("database") or {}).get("tables_scanned"),
    }
    return {
        "v": VERSION,
        "mode": meta.get("scan_mode") or "standard",
        "state": meta.get("run_state") or "complete",
        "short": bool(
            scope.get("time_cut") or _lost(report)
        ),  # some pages were not read, so a pass here closes nothing
        "pack": report.get("rulepack_version") or "",
        "tool": meta.get("tool_version") or "",
        "read": {k: v for k, v in read.items() if v},
        "results": results,
        **({"looked": looked} if looked else {}),
    }


# ---------------------------------------------------------------- what was read of a database or of files
def looked_at(report: dict) -> dict | None:
    """What a scan can say about every table: {"all": the list is known to be whole, "tables": {name: its columns, or
    None when there were too many to keep}, "unread", "empty", "part": names}. Files stand under their own path, because
    a table of files can get the name of another file. None when no database and no files were read."""
    db = (report.get("inventory") or {}).get("database") or {}
    seen = db.get("looked")
    if seen is None:
        return None
    at = {t: x["at"] for t, x in places_files.by_table(report).items()}
    tables: dict[str, list | None] = {}
    room = COLUMNS
    for c in db.get("columns") or []:
        cols = tables.setdefault(at.get(c["table"], c["table"]), [])
        room -= 1
        if room < 0:
            tables[at.get(c["table"], c["table"])] = None
        elif cols is not None:
            cols.append(c["column"])
    out = {"all": seen["all"], "tables": tables}
    for k in ("unread", "empty", "part"):
        out[k] = sorted(at.get(t, t) for t in seen[k])
    status, off = (
        (report.get("meta") or {}).get("target_status") or {},
        (report.get("meta") or {}).get("left_out") or (),
    )
    if "held" in seen and all(v["state"] == "complete" for k, v in status.items() if k not in ("database", "files")):
        held = {rid: tables for rid, tables in seen["held"].items() if rid not in off}
        held["REG-001"] = [*seen["part"], *seen["unread"]]
        out["held"] = {rid: sorted(at.get(t, t) for t in tables_) for rid, tables_ in held.items()}
    for t in {*out["unread"], *out["empty"], *out["part"]} - set(tables):
        tables[t] = None
    if seen.get("sampled"):
        out["sampled"] = sorted(at.get(t, t) for t in seen["sampled"])
    if proof := {at.get(t, t): v for t, v in (seen.get("proof") or {}).items() if tables.get(at.get(t, t)) is not None}:
        out["proof"] = {t: _short(v) for t, v in proof.items()}
    if at:
        out["names"] = at  # the names that older entries hold
    return out


def _short(proof: dict) -> dict:
    """The proof of one table for an entry: {"rows": searched, "none": [[types, columns]], "left": {column: types}}. Most
    columns were searched for the same types, so these are written once."""
    same: dict[tuple, list] = {}
    for column, types in proof["none"].items():
        same.setdefault(tuple(types), []).append(column)
    out = {"rows": proof["rows"], "none": [[list(t), c] for t, c in same.items()]}
    return out | ({"left": proof["left"]} if proof["left"] else {})


def types_of(report: dict, rid: str, looked: dict, pairs: list) -> list[dict]:
    """For each place of an open check: {column: the types that were found there by their values}. Empty when something else
    was the reason, such as a name in a text: then no search can show that it is repaired."""
    found: dict[str, dict] = {}
    names = _names(looked)
    columns = {
        names.get(f"{t['name']}.{c['name']}", (t["name"], c["name"])): c
        for t in report["inventory"]["database"].get("tables") or []
        for c in t.get("columns") or []
    }
    wanted: dict[tuple, set] = {}
    for f in report.get("findings") or []:
        if f.get("rule_id") == rid:
            e = f.get("evidence") or {}
            for x in [*(e.get("where") or []), *(e.get("more_places") or [])]:
                if x in names:
                    wanted.setdefault(names[x], set()).update(e.get("categories") or ["?"])
    out = []
    for table, column in map(tuple, pairs):
        kinds = wanted.get((table, column)) or {"?"}
        found = {
            c: sorted(kinds & {k for k, v in (x.get("values") or {}).items() if v})
            for (t, c), x in columns.items()
            if t == table and column in ("", c)
        }
        found = {c: k for c, k in found.items() if k}
        out.append(found if {k for ks in found.values() for k in ks} == kinds else {})
    return out


def _proof(e: dict, place: tuple, types: dict | None) -> list[dict] | None:
    """What shows that nothing is left at a place although only a sample was read: one line for each column and type, with
    the rows searched. None without a search of every row for each of these types."""
    table, _column = _place(e, place)
    seen = (e["looked"].get("proof") or {}).get(table)
    if not seen or not types:
        return None
    gone = {c: kinds for kinds, columns in seen["none"] for c in columns}
    if any(not kinds or set(kinds) - set(gone.get(c, ())) for c, kinds in types.items()):
        return None
    return [
        {"table": table, "column": c, "type": k, "rows": seen["rows"], "found": 0}
        for c in sorted(types)
        for k in types[c]
    ]


def with_types(history: list[dict]) -> None:
    """Entries of older versions do not say which types were at a place. Their kept reports do. Asked only when a later scan
    has a proof to compare with."""
    last = next((n for n in range(len(history) - 1, 0, -1) if (history[n].get("looked") or {}).get("proof")), 0)
    for e in history[:last]:
        rows = {r: x for r, x in e["results"].items() if r in BY_FORM and x.get("p") and "t" not in x}
        if not rows or not e.get("looked"):
            continue
        report = (storage.get_scan(e["id"]) or {}).get("report")
        if isinstance(report, dict) and ((report.get("inventory") or {}).get("database") or {}).get("tables"):
            for rid, x in rows.items():
                x["t"] = types_of(report, rid, e["looked"], x["p"])


def bound(rid: str) -> bool:
    """Checks that speak about places in a database or in files. The others speak about the register or a website."""
    return rid.startswith("DB-") or rid == "REG-001"


def _names(looked: dict) -> dict[str, tuple[str, str]]:
    """{the way a result writes a place: (table, column)}"""
    said = {at: t for t, at in (looked.get("names") or {}).items()}
    out = {}
    for t, cols in looked["tables"].items():
        old = said.get(t, t)
        out[old] = (t, "")
        out |= {f"{old}.{c}": (t, c) for c in cols or ()}
    return out


def _pairs(report: dict, item: dict, looked: dict) -> tuple[list[list[str]], bool]:
    """Every place of an open check as [table, column], and whether these are all of them."""
    names, whole = _names(looked), True
    if item["rule_id"] == "REG-001":
        want = {k for d in item.get("declare") or [] for k in d["key"].split("|")}
        said = [
            f"{t['name']}.{c['name']}"
            for t in report["inventory"]["database"].get("tables") or []
            for c in t.get("columns") or []
            if {c.get("category"), *(c.get("values") or {})} & want
        ]
    else:
        said = []
        for f in report.get("findings") or []:
            if f.get("rule_id") == item["rule_id"]:
                e = f.get("evidence") or {}
                here = [*(e.get("where") or []), *(e.get("more_places") or [])]
                said += here
                whole = whole and bool(here)
    pairs = [names.get(x) for x in dict.fromkeys(said)]
    return [list(p) for p in pairs if p], whole and all(pairs) and bool(pairs)


def _state(e: dict, place: tuple) -> str:
    """What this scan can say about a place: "read", "unread" (it is there, but its rows were not read or not all),
    "gone" (the database lists every table, and it is not there) or "missing" (it may be deleted, or hidden from us)."""
    looked = e["looked"]
    table, column = _place(e, place)
    lost = "gone" if looked["all"] else "missing"
    if any(table in looked[k] for k in ("unread", "empty", "part")):
        return "unread"
    if table not in looked["tables"]:
        return lost
    cols = looked["tables"][table]
    if cols is None:
        return "unread"
    return "read" if not column or column in cols else lost


def _still(e: dict, place: tuple, types: dict | None) -> bool:
    """True when the search of every row says that a number of these types may still be there. It reads more ways of writing
    than the check does (a number without its last digit, for example), so it has the last word, also in a small table."""
    seen = ((e.get("looked") or {}).get("proof") or {}).get(_place(e, place)[0]) or {}
    return any(set(kinds) & set((seen.get("left") or {}).get(c) or ()) for c, kinds in (types or {}).items())


def _clear(rid: str, e: dict, place: tuple, types: dict | None) -> bool:
    """True when this check saw everything of a place that it read: the whole table, or every row of it for these types."""
    if _still(e, place, types):
        return False
    held = _held(rid, e)
    return held is not None and (_place(e, place)[0] not in held or bool(_proof(e, place, types)))


def _place(e: dict, place: tuple) -> tuple[str, str]:
    """The table and column of a place. An older entry kept the words only."""
    return place if place[0] is not None else _names(e["looked"]).get(place[1]) or _split(place[1])


def _split(said: str) -> tuple[str, str]:
    table, dot, column = said.rpartition(".")
    return (table, column) if dot else (said, "")


def _needed(e: dict, rid: str) -> set[tuple]:
    """The places that must be read again before the gap of this scan can close."""
    seen = e["results"][rid]
    if not bound(rid):
        return set()
    if "looked" not in e:
        return {(None, x) for x in seen.get("w") or []}
    here = {tuple(p) for p in seen.get("p") or []}
    if seen.get("more"):  # not every place is known: then every column of every table counts
        tables = e["looked"]["tables"]
        if not here:
            return {(t, "") for t in tables}
        return here | {(t, c) for t, cols in tables.items() for c in (cols if cols else [""])}
    return here


def lost(before: list[dict], now: dict) -> dict | None:
    """The tables of earlier scans that were not there this time: {"tables", "earlier": some were missing before}. A
    check that passed says nothing about them. Once the database is known to list every table it is said once; a person's
    answer ends it too."""
    known = [e for e in before if e.get("looked")]
    if not known or not now.get("looked"):
        return None
    here, last = set(now["looked"]["tables"]), set(known[-1]["looked"]["tables"])
    away: set = set()
    for e in known:
        away = (away | set(e["looked"]["tables"])) - {
            a["table"] for a in e.get("said") or [] if a["said"] == "deleted" and not a["column"]
        }
    if now["looked"]["all"]:
        away &= last
    tables = sorted(away - here)
    return {"tables": tables, "earlier": not set(tables) <= last} if tables else None


def _scope(report):
    return ((report.get("website") or {}).get("observations") or {}).get("scope") or {}


def _places(report, rid) -> list[str]:
    out = []
    for f in report.get("findings") or []:
        if f.get("rule_id") != rid:
            continue
        e = f.get("evidence") or {}
        if isinstance(e.get("where"), list):
            out += e["where"]
        elif e.get("file"):
            out.append(e["file"] + (f":{e['line']}" if e.get("line") else ""))
        elif e.get("table"):
            out.append(e["table"] + (f".{e['column']}" if e.get("column") else ""))
        elif e.get("url"):
            out.append(e["url"])
    for i in (((report.get("website") or {}).get("rules") or {}).get(rid) or {}).get("instances") or []:
        if i.get("outcome") in ("Failed", "Needs Review") and i.get("page"):
            out.append(i["page"])
    return [str(x)[:200] for x in dict.fromkeys(out)]


def save(scan_id: str, report: dict, late: bool = False):
    """Write the entry of a finished scan, once. late: built afterwards from the stored report."""
    storage.record_add(scan_id, entry(report) | ({"late": True} if late else {}))


def entries(rows: list[dict]) -> list[dict]:
    """The record of these scan rows, oldest first. Scans from before the record existed are added from their stored
    report, which is kept as it was scanned."""
    done = [r for r in rows if r.get("status") == "done"]
    have = storage.record_get([r["id"] for r in done])
    for r in done:
        if r["id"] not in have:
            full = storage.get_scan(r["id"])
            if isinstance((full or {}).get("report"), dict):
                save(r["id"], full["report"], late=True)
    have = storage.record_get([r["id"] for r in done])
    said = storage.missing_said([r["id"] for r in done])
    out = []
    for r in sorted(done, key=lambda r: r.get("created_at") or 0):
        if r["id"] in have:
            who = r.get("initiator") or ""
            more = {"said": said[r["id"]]} if r["id"] in said else {}
            e = have[r["id"]] | {"id": r["id"], "at": r.get("created_at") or 0, "by": who, "target": target(r)}
            out.append(e | more)
    lives: dict[str, list] = {}
    for e in out:
        lives.setdefault(e["target"], []).append(e)
    for seen in lives.values():
        with_types(seen)
    return out


def target(row: dict) -> str:
    """Scans of the same thing share a record: a saved source, or one person's external checks of one address."""
    if row.get("source_id"):
        return "source:" + row["source_id"]
    if file_source.is_upload(row.get("db_label")):  # two uploads with the same name can hold different files
        return "upload|" + str(row.get("id") or "")
    who = row.get("initiated_by") or row.get("initiator") or ""
    parts = ["once", who, row.get("site_url") or "", row.get("repo_url") or "", row.get("db_label") or ""]
    try:  # another branch is other code: it has its own record
        kept = json.loads(row.get("config_version") or "{}")
        chose = kept.get("branch") or ("hidden " + str(row.get("id")) if kept.get("branch_hidden") else "")
    except (ValueError, AttributeError):
        chose = ""
    return "|".join(parts + ([chose] if chose and row.get("repo_url") else []))


# ---------------------------------------------------------------- the life of a gap
def _lost(report: dict) -> bool:
    """True when a page the scan asked for did not open: what it held may still be there. A broken link does not count."""
    pages = ((report.get("website") or {}).get("observations") or {}).get("pages") or []
    return any(
        not p.get("ok") and p.get("error_kind") != "not_html" and p.get("status") not in (404, 410) for p in pages
    )


def _closes(gap: dict, e: dict) -> bool:
    """A pass closes a gap only when this scan would have seen it: complete, and as deep as the scans that did. When only
    some tables were not read completely, each table is decided by itself (see _here)."""
    whole = e["state"] == "complete" or _held(gap["rule_id"], e) is not None
    return whole and not e["short"] and DEPTH.get(e["mode"], 1) >= gap["depth"]


def _held(rid: str, e: dict) -> set | None:
    """The tables that this check did not see completely, when nothing else is missing in this scan. None: not known, or
    something else went wrong."""
    held = (e.get("looked") or {}).get("held", {}).get(rid)
    return None if held is None or rid not in e["results"] else set(held)


def _here(gap: dict, e: dict, again: dict) -> bool:
    """True when every place of this gap was read completely and the check found nothing there. The check itself is not
    passed then, because of another table."""
    return bool(again) and all(_clear(gap["rule_id"], e, p, gap["types"].get(p)) for p in again)


def _fewer(gap: dict, e: dict) -> bool:
    """True when one of the two entries kept no names of tables, and this scan read fewer tables than the last that saw
    the gap: then the place may be one of those that are not there."""
    before, now = gap["last"], e
    if not bound(gap["rule_id"]) or ("looked" in before and "looked" in now):
        return False
    known = before["results"][gap["rule_id"]]
    if "looked" in now and 0 < known.get("n", 0) <= len(known.get("w") or ()):
        return False  # every place is known by its words, and those are looked up
    return (now["read"].get("tables") or 0) < (before["read"].get("tables") or 0)


def _again(gap: dict, e: dict, answers: dict) -> dict:
    """{place: read, unread, gone or missing} for every place where the gap was open. A person's answer that a table was
    deleted counts as gone."""
    if "looked" not in e:
        return {}
    out = {}
    for place in gap["need"]:
        state = _state(e, place)
        if state == "missing" and _answer(place, answers).get("said") == "deleted":
            state = "gone"
        out[place] = state
    return out


def _answer(place: tuple, answers: dict) -> dict:
    table, column = _split(place[1]) if place[0] is None else place
    return answers.get((table, "")) or answers.get((table, column)) or {}


def _missing(e: dict, again: dict, answers: dict) -> list[dict]:
    """What a person is asked about: a whole table once, and a column when its table is there."""
    out = {}
    for place, state in again.items():
        if state == "missing":
            table, column = _split(place[1]) if place[0] is None else place
            if table not in e["looked"]["tables"]:
                column = ""
            out[(table, column)] = {"table": table, "column": column} | (
                {"said": a["said"], "who": a["who"], "on": a["at"], "scan": a.get("scan")}
                if (a := _answer(place, answers))
                else {}
            )
    return [out[k] for k in sorted(out)]


def gaps(history: list[dict]) -> list[dict]:
    """Every gap in the entries of one target (oldest first), newest first: when it was first and last seen, and how
    it ended. A gap that came back is a new line that says so."""
    out: list[dict] = []
    said = _answers(history)
    for rid in dict.fromkeys(r for e in history for r in e["results"]):
        now, before, asleep = None, 0, None
        for n, e in enumerate(history):
            seen = e["results"].get(rid) or {"s": "untested"}
            if asleep and _is_back(asleep, e):  # what was gone is there again: the same gap goes on
                now, asleep = asleep, None
                now |= {"status": "unchecked", "need": now["need"] | now["gone"], "gone": set()}
                for k in ("end", "days", "by"):
                    now.pop(k, None)
            if seen["s"] in OPEN:
                old = None
                if now is not None and _moved_on(now, e, seen, said[n]):
                    old, to = now, _same_type(now, e)
                    old |= {"status": _how(old, e), "end": e, "days": _days(old["first"]["at"], e["at"]), "missing": []}
                    old |= {"proof": _proofs(old, e, old["need"])} | ({"moved": to} if to else {})
                    now = None
                if now is None:
                    asleep = None
                    now = {"rule_id": rid, "first": e, "status": "open", "times": before, "depth": 0, "scans": 0}
                    now |= {"need": set(), "gone": set(), "types": {}, "proof": []}
                    if old:
                        before += 1  # from now on: if the old place is bad again, that came back
                        if old.get("moved"):
                            now["from"] = [".".join(filter(None, _place(e, p))) for p in sorted(old["need"], key=str)]
                    out.append(now)
                _open(now, e, seen, said[n])
                continue
            if now is None:
                continue
            again = _again(now, e, said[n])
            now["missing"] = _missing(e, again, said[n])
            if seen["s"] == "decided":
                now["status"] = "decided"
            elif seen["s"] == "found" and _closes(now, e):  # neither fixed nor open: a person confirms it
                now |= {"status": "found", "end": e, "days": _days(now["first"]["at"], e["at"])}
                now = None
            elif how := _ended(now, e, seen["s"], again):
                now |= {"status": how, "end": e, "days": _days(now["first"]["at"], e["at"])}
                now["gone"] |= {p for p, state in again.items() if state == "gone"}
                now["proof"] = _proofs(now, e, now["need"]) if how in ("fixed", "changed") else []
                if by := next((a for p in sorted(now["gone"], key=str) if (a := _answer(p, said[n]))), None):
                    now["by"] = by
                if now["gone"]:
                    asleep = now
                else:
                    before += 1
                now = None
            elif now["status"] == "open":
                now["status"] = "unchecked"
            if now is not None and now["status"] == "unchecked":
                now["why"] = _why(now, e, again)
    return sorted(out, key=lambda g: (g.get("end") or g["last"])["at"], reverse=True)


def _open(gap: dict, e: dict, seen: dict, answers: dict) -> None:
    """A scan sees the gap. Places that it read and does not name are fine now; the others stay in the list."""
    if "looked" in e and _closes(gap, e) and not seen.get("more"):
        again = _again(gap, e, answers)
        held = _held(gap["rule_id"], e) or ()
        fine = {p for p, s in again.items() if s == "read" and _clear(gap["rule_id"], e, p, gap["types"].get(p))}
        gap["proof"] = _proofs(gap, e, fine)
        gap["need"] = {
            p for p, s in again.items() if s in ("missing", "unread") or (_place(e, p)[0] in held and p not in fine)
        }
        gap["gone"] |= {p for p, state in again.items() if state == "gone"}
    elif "looked" not in e:
        gap["need"] = set()  # as older versions did: only the last scan counts
    gap["need"] |= _needed(e, gap["rule_id"])
    for place, types in _types(e, gap["rule_id"]).items():
        gap["types"][place] = _both(gap["types"].get(place), types)
    gap |= {"last": e, "kind": seen["s"], "severity": seen.get("v") or "", "where": seen.get("w") or []}
    gap |= {"places": seen.get("n") or 0, "status": "open", "missing": []}
    gap |= {"depth": max(gap["depth"], DEPTH.get(e["mode"], 1))}
    gap["scans"] += 1


def _types(e: dict, rid: str) -> dict:
    seen = e["results"][rid]
    return {tuple(p): t for p, t in zip(seen.get("p") or [], seen.get("t") or [], strict=False)}


def _both(a: dict | None, b: dict) -> dict:
    """The types of two scans at one place. Not known in one of them is not known at all."""
    if a is None or not (a and b):
        return b if a is None else {}
    return {c: sorted({*a.get(c, ()), *b.get(c, ())}) for c in {*a, *b}}


def _proofs(gap: dict, e: dict, places) -> list[dict]:
    """The proof of all these places, with that of places that an earlier scan of this gap found repaired."""
    if "looked" not in e:
        return []
    now = [line for p in sorted(places, key=str) for line in _proof(e, p, gap["types"].get(p)) or []]
    same = {(x["table"], x["column"], x["type"]) for x in now}
    return [x for x in gap.get("proof") or [] if (x["table"], x["column"], x["type"]) not in same] + now


def _moved_on(gap: dict, e: dict, seen: dict, answers: dict) -> bool:
    """True when every place of the gap was read again and is fine now, and the check found something at other places only:
    the old gap is fixed, and a new one begins."""
    if "looked" not in e or not gap["need"] or gap["gone"] or seen.get("more") or not seen.get("p"):
        return False
    if not _closes(gap, e) or _fewer(gap, e) or {tuple(p) for p in seen["p"]} & {_place(e, p) for p in gap["need"]}:
        return False
    again = _again(gap, e, answers)
    return set(again.values()) == {"read"} and _here(gap, e, again)


def _same_type(gap: dict, e: dict) -> list[str]:
    """The new places that hold a type of the old gap."""
    kinds = lambda types: {k for ks in types.values() for k in ks}  # noqa: E731
    old = {k for types in gap["types"].values() for k in kinds(types)}
    return [".".join(filter(None, p)) for p, types in _types(e, gap["rule_id"]).items() if kinds(types) & old]


def _ended(gap: dict, e: dict, s: str, again: dict) -> str:
    """How the gap ended with this scan: fixed, changed or gone. Empty while it may still be there."""
    if not _closes(gap, e) or _fewer(gap, e) or any(x in ("missing", "unread") for x in again.values()):
        return ""
    if any(x == "read" and _still(e, p, gap["types"].get(p)) for p, x in again.items()):
        return ""
    if e["state"] != "complete" or s not in ("pass", "na"):  # not passed for everything: what about these places?
        if set(again.values()) != {"gone"} and (s not in ("pass", "untested") or not _here(gap, e, again)):
            return ""
        s = "pass"
    if s == "na" or gap["gone"] or "gone" in again.values():
        return "gone"
    return _how(gap, e)


def _how(gap: dict, e: dict) -> str:
    return "changed" if e["pack"] != gap["last"]["pack"] else "fixed"


def _why(gap: dict, e: dict, again: dict) -> str:
    """Why a gap whose places were all read stays open: "left" (a number of its type may still be there), "search" (every
    row must be searched, and that was not done) or "person" (no search can show it). Empty for every other reason."""
    if set(again.values()) != {"read"}:
        return ""
    if gap["rule_id"] in CANNOT_PROVE:
        return "person"
    if gap["rule_id"] not in BY_FORM or _held(gap["rule_id"], e) is None or DEPTH.get(e["mode"], 1) < gap["depth"]:
        return ""
    open_ = [p for p in again if not _clear(gap["rule_id"], e, p, gap["types"].get(p))]
    if not open_ or not {_place(e, p)[0] for p in open_} & set(e["looked"].get("sampled") or ()):
        return ""
    if any(not (types := gap["types"].get(p)) or {k for ks in types.values() for k in ks} - FORMS for p in open_):
        return "person"
    seen = e["looked"].get("proof") or {}
    left = [c for p in open_ for c in gap["types"][p] if c in (seen.get(_place(e, p)[0]) or {}).get("left", {})]
    return "left" if left else "search"


def _answers(history: list[dict]) -> list[dict]:
    """For each scan, what people said about places that were not there. An answer counts for that absence only: when the
    place is listed again it is void, and the next time it is asked again."""
    out, now = [], {}
    for e in history:
        if "looked" in e:
            now = {p: a for p, a in now.items() if _state(e, p) in ("missing", "gone")}
        now = now | {(a["table"], a["column"]): a for a in e.get("said") or []}
        out.append(now)
    return out


def _is_back(gap: dict, e: dict) -> bool:
    return "looked" in e and any(_state(e, p) in ("read", "unread") for p in gap["gone"])


def _days(a: float, b: float) -> int:
    return max(0, round((b - a) / 86400))


def changes(history: list[dict]) -> dict[str, dict]:
    """{scan id: what it found then, and what was new or fixed since the scan before}."""
    out: dict[str, dict] = {}
    known = gaps(history)
    for n, e in enumerate(history):
        count = lambda *s, e=e: sum(r["s"] in s for r in e["results"].values())
        out[e["id"]] = {
            "fix": count("fix"),
            "check": count("check"),
            "found": count("found"),
            "passed": count("pass"),
            "untested": count("untested"),
            "new": [g["rule_id"] for g in known if g["first"] is e] if n else [],
            "back": [g["rule_id"] for g in known if g["first"] is e and g["times"]],
            "fixed": [g["rule_id"] for g in known if g.get("end") is e and g["status"] == "fixed"],
            "now_found": [g["rule_id"] for g in known if g.get("end") is e and g["status"] == "found"],
            "first": n == 0,
            "checks_changed": bool(n) and history[n - 1]["pack"] != e["pack"],
            "late": bool(e.get("late")),
            "read": e["read"],
            "lost": (lost(history[:n], e) or {}).get("tables", []) if n and e.get("looked") else [],
        }
    return out


def strip(history: list[dict], rid: str, last: int = 12) -> list[dict]:
    """The result of one check in the latest scans, oldest first, for a small row of squares."""
    return [
        {"id": e["id"], "at": e["at"], "s": (e["results"].get(rid) or {"s": "untested"})["s"]} for e in history[-last:]
    ]


def seen_since(history: list[dict], scan_id: str) -> dict[str, dict]:
    """For the gaps open in one scan: {rule: first seen, in how many scans, came back}, as known at that scan."""
    upto = []
    for e in history:
        upto.append(e)
        if e["id"] == scan_id:
            break
    else:
        return {}
    return {
        g["rule_id"]: {
            "at": g["first"]["at"],
            "scans": g["scans"],
            "back": bool(g["times"]),
            "new": len(upto) > 1 and g["first"] is upto[-1],  # the first scan has nothing to compare with
        }
        for g in gaps(upto)
        if g["status"] == "open" and g["last"] is upto[-1]
    }


def totals(all_gaps: list[dict]) -> dict:
    """The figures above the list. The usual time to fix is the median, so one very old gap does not distort it."""
    fixed = sorted(g["days"] for g in all_gaps if g["status"] == "fixed")
    middle = fixed[len(fixed) // 2] if fixed else None
    still = [g for g in all_gaps if g["status"] in ("open", "unchecked")]
    return {
        "open": len(still),
        "open_fix": sum(g["kind"] == "fix" for g in still),
        "fixed": len(fixed),
        "back": sum(g["times"] > 0 for g in all_gaps),
        "days": middle,
    }


def not_there(before: list[dict], report: dict) -> dict | None:
    """lost() for a result that has no entry yet. When the last scan is from before entries kept names, its stored report
    gives them."""
    history = list(before)
    if history and not history[-1].get("looked"):
        old = storage.get_scan(history[-1]["id"])
        columns = (((old or {}).get("report") or {}).get("inventory") or {}).get("database", {}).get("columns") or []
        if columns:
            at = {t: x["at"] for t, x in places_files.by_table(old["report"]).items()}
            history[-1] = history[-1] | {"looked": {"tables": {at.get(c["table"], c["table"]): [] for c in columns}}}
    return lost(history, {"looked": looked_at(report)})


def new_tables(before: list[dict], report: dict) -> list[str]:
    """The tables that were read now and that the scan before did not list at all. Not for files: an upload has others
    every time, and a folder names its files in the result."""
    now = looked_at(report)
    last = next((e["looked"] for e in reversed(before) if e.get("looked")), None)
    if not now or not last or now.get("names") or last.get("names"):
        return []
    db = (report.get("inventory") or {}).get("database") or {}
    known = {*last["tables"], *last.get("unread", ()), *last.get("empty", ()), *last.get("part", ())}
    return sorted(set(now["tables"]) - known - {*now["unread"]}) if db.get("looked") else []


def seen_whole(first: dict, second: dict, rid: str, place: str) -> bool:
    """For one place that a second look found nothing at: did it see enough to call it fixed? The same rule as in History:
    the whole table was read, or every row was searched for the types that the first result found."""
    looked = looked_at(second)
    if not looked:
        return True
    e = {"looked": looked, "results": {rid: {}}, "mode": "standard"}
    where = _place(e, (None, place))
    if where[0] not in looked.get("sampled", ()):
        return True
    if rid not in BY_FORM:
        held = _held(rid, e)
        return held is not None and where[0] not in held
    before = looked_at(first)
    if not before:
        return False
    at = _place({"looked": before}, (None, place))
    pairs = _pairs(first, {"rule_id": rid}, before)[0]
    types = {tuple(p): t for p, t in zip(pairs, types_of(first, rid, before, pairs), strict=True)}
    return _clear(rid, e, where, types.get(at) or types.get((at[0], "")))


def read_again(report: dict, place: str, kind: str = "") -> str:
    """What a result can say about a place of an earlier one, as the result writes it (dealers.aadhaar_number): "read",
    "unread", "gone" or "missing". "read" when the result is from before this was kept. kind: a type that was found there
    before and is not named now: "sampled" when only some rows were read and nothing proves that it is gone from all."""
    if not (looked := looked_at(report)):
        return "read"
    e = {"looked": looked}
    state, (table, column) = _state(e, (None, place)), _place(e, (None, place))
    if state == "read" and kind in FORMS and column and table in looked.get("sampled", ()):
        return "read" if _proof(e, (table, column), {column: [kind]}) else "sampled"
    return state


# ---------------------------------------------------------------- words and the file for an auditor
def gap_words(rid: str, kind: str) -> str:
    """The plain name of a gap: a warning sign never gets the words of a clear failure."""
    w = findings.words()["rules"].get(rid) or {}
    unsure = (w.get("maybe") or {}).get("gap") if kind == "check" else None
    return unsure or w.get("gap") or (rulepack.load()["rules"].get(rid) or {}).get("title") or rid


def place(m: dict) -> str:
    return m["table"] + (f".{m['column']}" if m["column"] else "")


def answer_words(gap: dict) -> str:
    """What a person said about a table that was not there any more, in one sentence. Empty without an answer."""
    if a := gap.get("by"):
        what = f"the column {a['column']}" if a["column"] else "this table"
        return f"{a['who']} said on {dates.day(a['at'])} that {what} was deleted on purpose."
    return " ".join(
        f"{m['who']} said on {dates.day(m['on'])} that we lost the right to read {place(m)}."
        for m in gap.get("missing") or []
        if m.get("said") == "lost"
    )


def proof_words(gap: dict) -> str:
    """How we know that a gap in a large table is fixed, in one sentence. Empty when the whole table was read."""
    lines = [
        f"{x['table']}.{x['column']}: {x['rows']:,} rows searched for {type_name(x['type'])}, {x['found']} found"
        for x in (gap.get("proof") or [])[:3]
    ]
    more = len(gap.get("proof") or []) - len(lines)
    return "; ".join(lines) + (f"; and {more} more" if more > 0 else "")


def type_name(key: str) -> str:
    label = (rulepack.load()["pii"]["categories"].get(key) or {}).get("label") or key.replace("_", " ").lower()
    return label if label[1:2].isupper() else label[:1].lower() + label[1:] if key != "AADHAAR" else label


def moved_words(gap: dict) -> str:
    """The same type of data is at another place now, or came from one."""
    names = lambda places: ", ".join(places[:3]) + (f" and {len(places) - 3} more" if len(places) > 3 else "")  # noqa: E731
    if gap.get("moved"):
        return f"The same type of data is now in {names(gap['moved'])}. That is a new gap."
    if gap.get("from"):
        return f"Until this scan the same type of data was in {names(gap['from'])}. It is fixed there, and this place is new."
    return ""


def what_to_do(gap: dict) -> str:
    """What a person should do about a gap that a scan cannot close by itself. Empty when a scan can, or when a table was
    not there: then the page asks what happened."""
    why = gap.get("why") if gap["status"] == "unchecked" else ""
    if why == "person":
        return CANNOT_PROVE.get(gap["rule_id"]) or CANNOT_PROVE[""]
    return {"left": STILL_LEFT, "search": NOT_SEARCHED}.get(why or "", "")


def day(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%d %b %Y")


def cell(v) -> str:
    """Text for a spreadsheet: a name that starts like a formula is kept as text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


class writer:
    """A csv.writer that never lets a value of a scan or of a form start a formula."""

    def __init__(self, out):
        self._w = csv.writer(out)

    def writerow(self, row):
        self._w.writerow([cell(v) for v in row])

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)


def gaps_csv(rows: list[dict]) -> str:
    """One line per gap. rows: gaps with "source" added."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        ["Gap", "Kind", "Severity", "Source", "Status", "First seen", "Last seen", "Seen in scans", "Fixed on"]
        + ["Days to fix", "Came back", "Places when last seen", "Where", "Law", "Check", "First scan", "Last scan"]
        + ["Scan that confirmed the fix", "Not there any more", "Said by a person"]
        + ["How we know that it is fixed", "Moved", "What to do"]
    )
    for g in rows:
        law = findings.law(g["rule_id"], g.get("ref") or ())
        # found is not fixed: a person still confirms it. And what is gone was never repaired
        end = g.get("end") if g["status"] in ("fixed", "changed") else None
        line = [
            gap_words(g["rule_id"], g["kind"]),
            "To fix" if g["kind"] == "fix" else "To check",
            g["severity"].title(),
            g["source"],
            STATUS[g["status"]],
            day(g["first"]["at"]),
            day(g["last"]["at"]),
            g["scans"],
            day(end["at"]) if end else "",
            g["days"] if end else "",
            "Yes" if g["times"] else "",
            g["places"] or "",
            "; ".join(g["where"]),
            law["name"] if law else "",
            g["rule_id"],
            g["first"]["id"],
            g["last"]["id"],
            end["id"] if end else "",
            "; ".join(place(m) for m in g.get("missing") or []),
            answer_words(g),
            proof_words(g) if end else "",
            moved_words(g),
            what_to_do(g),
        ]
        w.writerow([cell(x) for x in line])
    return out.getvalue()


def scans_csv(rows: list[dict]) -> str:
    """One line per scan. rows: scan rows with "then" (changes) added."""
    from . import modes

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        ["Date and time", "Source", "Type", "Run by", "Mode", "Result", "To fix", "To check", "Passed", "Not checked"]
        + [
            "New since the scan before",
            "Fixed since the scan before",
            "Came back",
            "Controls found, to confirm",
            "Looked at",
            "Checks changed",
            "Scan",
            "Tables that were not there",
        ]
    )
    names = lambda ids: "; ".join(gap_words(r, "fix") for r in ids)
    for r in rows:
        t = r.get("then") or {}
        line = [
            datetime.fromtimestamp(r["created_at"]).strftime("%Y-%m-%d %H:%M"),
            r.get("source_name") or r["name"],
            {"website": "Website", "repo": "Code", "database": "Database", "files": "Files"}.get(
                r["kind"], "Website and code"
            ),
            r.get("initiator") or "",
            modes.label(r.get("scan_mode"), r["kind"]),
            {"done": "Finished", "error": "Could not finish"}.get(r["status"], "Running"),
            *([t["fix"], t["check"], t["passed"], t["untested"]] if t else ["", "", "", ""]),
            names(t.get("new") or []),
            names(t.get("fixed") or []),
            names(t.get("back") or []),
            t.get("found") or "",
            ", ".join(f"{n} {k}" for k, n in (t.get("read") or {}).items()),
            "Yes" if t.get("checks_changed") else "",
            r["id"],
            "; ".join(t.get("lost") or []),
        ]
        w.writerow([cell(x) for x in line])
    return out.getvalue()
