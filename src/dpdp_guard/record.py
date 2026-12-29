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
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Any

from . import file_source, findings, places_files, points, rulepack, storage

VERSION = 2  # 2: every place of an open check, and what was read of every table
PLACES = 2_000  # places of one check that an entry keeps; with more, everything must be read again
COLUMNS = 20_000  # columns of all tables together; a table over the limit is listed without its columns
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
    if at:
        out["names"] = at  # the names that older entries hold
    return out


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
    held = _held(gap["rule_id"], e)
    return held is not None and bool(again) and not any(_place(e, p)[0] in held for p in again)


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
                if now is None:
                    asleep = None
                    now = {"rule_id": rid, "first": e, "status": "open", "times": before, "depth": 0, "scans": 0}
                    now |= {"need": set(), "gone": set()}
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
                if by := next((a for p in sorted(now["gone"], key=str) if (a := _answer(p, said[n]))), None):
                    now["by"] = by
                if now["gone"]:
                    asleep = now
                else:
                    before += 1
                now = None
            elif now["status"] == "open":
                now["status"] = "unchecked"
    return sorted(out, key=lambda g: (g.get("end") or g["last"])["at"], reverse=True)


def _open(gap: dict, e: dict, seen: dict, answers: dict) -> None:
    """A scan sees the gap. Places that it read and does not name are fine now; the others stay in the list."""
    if "looked" in e and _closes(gap, e) and not seen.get("more"):
        again = _again(gap, e, answers)
        held = _held(gap["rule_id"], e) or ()
        gap["need"] = {p for p, s in again.items() if s in ("missing", "unread") or _place(e, p)[0] in held}
        gap["gone"] |= {p for p, state in again.items() if state == "gone"}
    elif "looked" not in e:
        gap["need"] = set()  # as older versions did: only the last scan counts
    gap["need"] |= _needed(e, gap["rule_id"])
    gap |= {"last": e, "kind": seen["s"], "severity": seen.get("v") or "", "where": seen.get("w") or []}
    gap |= {"places": seen.get("n") or 0, "status": "open", "missing": []}
    gap |= {"depth": max(gap["depth"], DEPTH.get(e["mode"], 1))}
    gap["scans"] += 1


def _ended(gap: dict, e: dict, s: str, again: dict) -> str:
    """How the gap ended with this scan: fixed, changed or gone. Empty while it may still be there."""
    if not _closes(gap, e) or _fewer(gap, e) or any(x in ("missing", "unread") for x in again.values()):
        return ""
    if e["state"] != "complete" or s not in ("pass", "na"):  # not passed for everything: what about these places?
        if set(again.values()) != {"gone"} and (s not in ("pass", "untested") or not _here(gap, e, again)):
            return ""
        s = "pass"
    if s == "na" or gap["gone"] or "gone" in again.values():
        return "gone"
    return "changed" if e["pack"] != gap["last"]["pack"] else "fixed"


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


def read_again(report: dict, place: str) -> str:
    """What a result can say about a place of an earlier one, as the result writes it (dealers.aadhaar_number): "read",
    "unread", "gone" or "missing". "read" when the result is from before this was kept."""
    looked = looked_at(report)
    return _state({"looked": looked}, (None, place)) if looked else "read"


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
        return f"{a['who']} said on {day(a['at'])} that {what} was deleted on purpose."
    return " ".join(
        f"{m['who']} said on {day(m['on'])} that we lost the right to read {place(m)}."
        for m in gap.get("missing") or []
        if m.get("said") == "lost"
    )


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
