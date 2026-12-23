"""The scan record: what each scan found at that time, and the life of every gap.

One entry is written when a scan ends and is never changed afterwards. Reports are shown with today's register, policy
answers and reviewer decisions; the record is not, so it can answer "what did you know, and when". Entries hold check
names, results, counts and up to three places (a file and line, a page, a table and column), never a value.

A gap is one check on one source. Its life is worked out from the entries, never stored:

    open       a scan saw it (clear evidence, or a warning sign to check)
    fixed      a later complete scan, at least as deep as any that saw it, checked it again and it passed
    came back  it was fixed before and a scan saw it again

A quick scan, a scan that ran out of time or a check that was left out never closes a gap.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from . import file_source, findings, points, rulepack, storage

VERSION = 1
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
    "unchecked": "Open, not checked since",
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
    own = [i for i in report.get("register_checks") or [] if not i["rule_id"].startswith("POL-")]
    for i in [*points._technical(report), *own]:
        state = STATE.get(i["outcome"], "untested")
        if i.get("found") and state == "check":
            state = "found"  # the control is in the code: no gap, and not passed either
        row: dict[str, Any] = {"s": state}
        if state in OPEN:
            where = _places(report, i["rule_id"])
            row |= {"v": i["severity"], "n": len(where), "w": where[:3]}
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
    }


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
    out = []
    for r in sorted(done, key=lambda r: r.get("created_at") or 0):
        if r["id"] in have:
            who = r.get("initiator") or ""
            out.append(have[r["id"]] | {"id": r["id"], "at": r.get("created_at") or 0, "by": who, "target": target(r)})
    return out


def target(row: dict) -> str:
    """Scans of the same thing share a record: a saved source, or one person's external checks of one address."""
    if row.get("source_id"):
        return "source:" + row["source_id"]
    if file_source.is_upload(row.get("db_label")):  # two uploads with the same name can hold different files
        return "upload|" + str(row.get("id") or "")
    who = row.get("initiated_by") or row.get("initiator") or ""
    return "|".join(["once", who, row.get("site_url") or "", row.get("repo_url") or "", row.get("db_label") or ""])


# ---------------------------------------------------------------- the life of a gap
def _lost(report: dict) -> bool:
    """True when a page the scan asked for did not open: what it held may still be there. A broken link does not count."""
    pages = ((report.get("website") or {}).get("observations") or {}).get("pages") or []
    return any(
        not p.get("ok") and p.get("error_kind") != "not_html" and p.get("status") not in (404, 410) for p in pages
    )


def _closes(gap: dict, e: dict) -> bool:
    """A pass closes a gap only when this scan would have seen it: complete, and as deep as the scans that did."""
    return e["state"] == "complete" and not e["short"] and DEPTH.get(e["mode"], 1) >= gap["depth"]


def gaps(history: list[dict]) -> list[dict]:
    """Every gap in the entries of one target (oldest first), newest first: when it was first and last seen, and how
    it ended. A gap that came back is a new line that says so."""
    out: list[dict] = []
    for rid in dict.fromkeys(r for e in history for r in e["results"]):
        now, before = None, 0
        for e in history:
            seen = e["results"].get(rid) or {"s": "untested"}
            if seen["s"] in OPEN:
                if now is None:
                    now = {"rule_id": rid, "first": e, "status": "open", "times": before, "depth": 0, "scans": 0}
                    out.append(now)
                now |= {"last": e, "kind": seen["s"], "severity": seen.get("v") or "", "where": seen.get("w") or []}
                now |= {
                    "places": seen.get("n") or 0,
                    "status": "open",
                    "depth": max(now["depth"], DEPTH.get(e["mode"], 1)),
                }
                now["scans"] += 1
            elif now is None:
                continue
            elif seen["s"] == "decided":
                now["status"] = "decided"
            elif seen["s"] == "found" and _closes(now, e):  # neither fixed nor open: a person confirms it
                now |= {"status": "found", "end": e, "days": _days(now["first"]["at"], e["at"])}
                now = None
            elif seen["s"] in ("pass", "na") and _closes(now, e):
                how = "gone" if seen["s"] == "na" else "changed" if e["pack"] != now["last"]["pack"] else "fixed"
                now |= {"status": how, "end": e, "days": _days(now["first"]["at"], e["at"])}
                now, before = None, before + 1
            elif now["status"] == "open":
                now["status"] = "unchecked"
    return sorted(out, key=lambda g: (g.get("end") or g["last"])["at"], reverse=True)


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


# ---------------------------------------------------------------- words and the file for an auditor
def gap_words(rid: str, kind: str) -> str:
    """The plain name of a gap: a warning sign never gets the words of a clear failure."""
    w = findings.words()["rules"].get(rid) or {}
    unsure = (w.get("maybe") or {}).get("gap") if kind == "check" else None
    return unsure or w.get("gap") or (rulepack.load()["rules"].get(rid) or {}).get("title") or rid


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
        + ["Scan that confirmed the fix"]
    )
    for g in rows:
        law = findings.law(g["rule_id"], g.get("ref") or ())
        end = g.get("end") if g["status"] != "found" else None  # found is not fixed: a person still confirms it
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
        ]
        w.writerow([cell(x) for x in line])
    return out.getvalue()
