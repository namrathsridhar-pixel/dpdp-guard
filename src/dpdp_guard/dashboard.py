"""Home dashboard: where each source stands and what to do next.

Every figure on the home page comes from here and links to the place that explains it. Organisation figures use
only organisation scans the person may see; public checks ("just check it") are listed separately and never counted
(specs/06-points.md). Nothing here stores or shows values: only counts, rule ids, titles and target names.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from datetime import date, datetime
from urllib.parse import urlparse

from . import file_source, places_files, rulepack

CRITICAL = {"BLOCKER", "CRITICAL"}
ISSUE_GROUPS = (("critical", CRITICAL), ("major", {"MAJOR"}), ("minor", {"MINOR"}))


def areas_and_issues(p: dict) -> dict:
    """v3 summary of one scan (points.compute result): areas met out of the 10 DPDP areas, and open issues by severity.

    An open issue is a failed check (never a review item or an unchecked one). Counts only, never values.
    """
    from .criteria import CRITERIA

    then = p.get("then")  # an older report: the numbers of its day, and no areas, because the checks have changed
    fixes = then["failed"] if then else [i for i in p.get("todo") or [] if i.get("state") == "fix"]
    issues = {k: sum(1 for i in fixes if (i.get("severity") or "MINOR") in sevs) for k, sevs in ISSUE_GROUPS}
    return {
        "older": bool(then),
        "areas_met": None if then else (p.get("criteria") or {}).get("met", 0),
        "areas_answered": None if then else (p.get("criteria") or {}).get("answered", 0),  # by your answers, not Met
        "areas_total": (p.get("criteria") or {}).get("total", 0),  # the areas this scan can test, not all 10
        "areas_scope": len(CRITERIA),
        "issues": issues,
        "issues_total": sum(issues.values()),
        "checks_clear": then["clear"] if then else p.get("conclusive") or 0,  # a clear Passed or Failed result
        "checks_known": then["known"] if then else p.get("known") or 0,
        "checks_review": then["review"] if then else sum(1 for i in p.get("todo") or [] if i.get("state") == "review"),
    }


def areas_line(h: dict) -> str:
    """ "Areas met: 6 of 8, 1 answered": an area that only your answers speak for is never counted as met."""
    more = f", {h['areas_answered']} answered" if h.get("areas_answered") else ""
    return f"Areas met: {h['areas_met']} of {h['areas_total']}{more}"


def issue_line(h: dict) -> str:
    """ "N issues to fix: a critical, b major, c minor" (v3 headline)."""
    n, i = h["issues_total"], h["issues"]
    return f"{n} issue{'s' if n != 1 else ''} to fix: {i['critical']} critical, {i['major']} major, {i['minor']} minor"


SEV_RANK = {"BLOCKER": 0, "CRITICAL": 0, "MAJOR": 1, "MINOR": 2, "INFO": 3}
LEVELS = ("Critical attention", "High risk", "Needs improvement", "Limited assessment", "Good", "Strong")


def ago(ts: float | None, now: float | None = None) -> str:
    """'just now', '5 min ago', '3 h ago', 'yesterday', '4 days ago', then the date."""
    if not ts:
        return ""
    s = max(0, (now or time.time()) - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2 * 86400:
        return "yesterday"
    if s < 7 * 86400:
        return f"{int(s // 86400)} days ago"
    return datetime.fromtimestamp(ts).strftime("%d %b %Y")


def kind(s: dict) -> str:
    """Source kind of a scan row: 'website', 'repo', 'database' or 'files'."""
    site, repo, db = s.get("site_url"), s.get("repo_url"), s.get("db_label")
    if sum(map(bool, (site, repo, db))) > 1:
        return "mixed"
    if file_source.is_files(db):
        return "files"
    return "website" if site else ("repo" if repo else ("database" if db else "mixed"))


def repository(url: str) -> str:
    """owner/repo for the two public services; with the server for a company's own one."""
    return re.sub(r"^https://((github|gitlab)\.com/)?", "", url).rstrip("/").removesuffix(".git").rstrip("/")


def name(s: dict) -> str:
    """Short, readable target name: host (and path) for websites, owner/repo for code, the label for databases."""
    parts = []
    if s.get("site_url"):
        u = urlparse(s["site_url"] if "://" in s["site_url"] else "https://" + s["site_url"])
        path = (u.path or "").rstrip("/")
        parts.append((u.netloc or u.path).lower().removeprefix("www.") + (path if path and u.netloc else ""))
    if s.get("repo_url"):
        parts.append(repository(s["repo_url"]))
    if s.get("db_label"):
        parts.append(file_source.said(s["db_label"]))
    return " + ".join(parts) or s.get("label") or "Scan"


def deadlines(today: date | None = None) -> list[dict]:
    """When the DPDP Rules start to apply (Rule 1), with the number of legal requirements in the rule pack for each date."""
    today = today or date.today()
    by_day = Counter(o.get("effective") for o in rulepack.load()["obligations"] if o.get("effective"))
    return [
        {
            "date": d,
            "label": date.fromisoformat(d).strftime("%d %b %Y"),
            "duties": n,
            "days": (date.fromisoformat(d) - today).days,
        }
        for d, n in sorted(by_day.items())
    ]


def next_deadline(today: date | None = None) -> dict | None:
    """The upcoming date that brings the most requirements into force (13 May 2027 for most of the Act)."""
    ahead = [d for d in deadlines(today) if d["days"] >= 0]
    return max(ahead, key=lambda d: d["duties"]) if ahead else None


def _key(s: dict) -> tuple:
    public = s.get("scan_type") == "public"
    owner = (s.get("initiated_by") or s.get("initiator") or "") if public else ""
    return (public, owner, s.get("repo_url") or "", s.get("site_url") or "", s.get("db_label") or "")


def build(scans: list[dict], points_of, load, progress=None, sources=(), runnable=(), now: float | None = None) -> dict:
    """scans: rows the person may see, newest first (storage.list_scans + auth.can_view_scan).
    points_of(report) -> points.compute result with live decisions; load(scan_id) -> full scan row.
    sources: registered sources the person may see; runnable: ids of those they may run."""
    now = now or time.time()
    groups: dict[tuple, list[dict]] = {}
    for s in scans:
        s["kind"], s["name"], s["when"] = kind(s), name(s), ago(s.get("created_at"), now)
        s["public"] = s.get("scan_type") == "public"
        s["upload"] = file_source.is_upload(s.get("db_label"))  # its files are gone: it cannot run again
        s["date"] = datetime.fromtimestamp(s["created_at"]).strftime("%d %b %Y %H:%M") if s.get("created_at") else ""
        groups.setdefault(_key(s), []).append(s)

    runnable = set(runnable)
    rows, quick, seen_sources = [], [], set()
    for key, runs in groups.items():
        done = [r for r in runs if r["status"] == "done"]
        latest = runs[0]
        row = {
            "name": latest["name"],
            "kind": latest["kind"],
            "public": key[0],
            "upload": latest["upload"],
            "runs": len(runs),
            "source_id": next((r.get("source_id") for r in runs if r.get("source_id")), None),
            "running": latest if latest["status"] not in ("done", "error") else None,
            "failed": latest if latest["status"] == "error" else None,
            "scan": None,
        }
        if row["running"] and progress:
            row["running"]["pct"] = progress(load(latest["id"]))
        if done:
            cur = load(done[0]["id"])
            p = points_of(cur["report"] or {})
            meta = (cur["report"] or {}).get("meta", {})
            row.update(
                scan=done[0],
                id=done[0]["id"],
                when=done[0]["when"],
                date=done[0]["date"],
                p=p,
                score=p["score"],
                level=p["level"],
                to_fix=len(p["then"]["failed"]) if p.get("then") else p["to_fix"],
                to_review=p["then"]["review"] if p.get("then") else p["to_review"],
                not_checked=p["not_checked"],
                reason=p["reason"],
                critical=areas_and_issues(p)["issues"]["critical"],
                coverage=p["coverage"],
                conclusive=p["conclusive"],
                known=p["known"],
                gate=p["gate"],
                provisional=p["provisional"],
                mode=p["mode"],
                partial=meta.get("run_state") not in (None, "complete"),
                delta=None,
                prev_when=None,
                unread=places_files.unread_short(cur["report"]),
                **areas_and_issues(p),
            )
            comparison = (cur["report"] or {}).get("comparison") or {}
            baseline = comparison.get("previous_score")
            if (
                len(done) > 1
                and comparison.get("comparable")
                and comparison.get("previous_id") == done[1]["id"]
                and p["score"] is not None
                and baseline is not None
                and comparison.get("score_delta") == p["score"] - baseline
            ):
                row.update(delta=comparison["score_delta"], prev_when=done[1]["when"])
        if row["source_id"]:
            seen_sources.add(row["source_id"])
            src_name = next((x["name"] for x in sources if x["id"] == row["source_id"]), None)
            if src_name:  # people know a source by the name they gave it; the target is shown underneath
                row["target"], row["name"] = row["name"], src_name
            row["can_run"] = row["source_id"] in runnable
        (quick if key[0] else rows).append(row)

    for src in sources:  # registered sources that have never been scanned still belong on the list
        if src["id"] not in seen_sources:
            rows.append(
                {
                    "name": src["name"],
                    "kind": {"repo": "repo"}.get(src["kind"], src["kind"]),
                    "public": False,
                    "source_id": src["id"],
                    "target": file_source.said(src.get("target")),
                    "scan": None,
                    "running": None,
                    "failed": None,
                    "never": True,
                    "can_run": src["id"] in runnable and src.get("enabled", True),
                }
            )

    off = {src["id"] for src in sources if not src.get("enabled", True)}
    for r in rows:  # a switched-off source stays listed, but says so (it is left out of DPDP readiness)
        r["off"] = bool(r.get("source_id")) and r["source_id"] in off
    scored = [r for r in rows if r.get("scan")]
    # Worst first: open Critical issues, then the lowest score; never-scanned sources last.
    rows.sort(
        key=lambda r: (
            not r.get("scan"),
            -(r.get("critical") or 0),
            r["score"] if r.get("score") is not None else 101,
            r["name"],
        )
    )
    quick.sort(key=lambda r: -(r["scan"] or r["running"] or r["failed"] or {}).get("created_at", 0))

    rules = rulepack.load()["rules"]
    agg: dict[tuple, dict] = {}
    for r in scored:
        for i in r["p"]["todo"]:
            if i["state"] not in ("fix", "review"):
                continue
            a = agg.setdefault(
                (i["state"], i["rule_id"]),
                {
                    "state": i["state"],
                    "rule_id": i["rule_id"],
                    "severity": i.get("severity") or "MINOR",
                    "title": i["issue"],
                    "observed": i["title"],
                    "section": i["section"],
                    "ref": rules.get(i["rule_id"], {}).get("ref") or [],
                    "sources": [],
                },
            )
            if SEV_RANK.get(i.get("severity"), 9) < SEV_RANK.get(a["severity"], 9):
                a["severity"] = i["severity"]
            a["sources"].append({"name": r["name"], "scan_id": r["id"], "points": i["points"]})
    issues = sorted(
        agg.values(),
        key=lambda a: (
            a["state"] != "fix",
            SEV_RANK.get(a["severity"], 9),
            -len(a["sources"]),
            -max(s["points"] for s in a["sources"]),
            a["title"],
        ),
    )
    for a in issues:  # one source: name it by what was seen there; several: by the check
        if a["state"] == "review" and len(a["sources"]) == 1:
            a["title"] = a["observed"]

    levels = Counter(r["level"] or ("Limited assessment" if r["p"].get("limited") else "No score") for r in scored)
    paper = next((r["p"]["paperwork"] for r in scored if r["p"]["paperwork"]["total"]), None)
    worst = scored[0] if scored else None
    return {
        "sources": rows,
        "quick": quick,
        "issues": issues,
        "scored": len(scored),
        "worst": worst,
        "fix": [a for a in issues if a["state"] == "fix"],
        "review": [a for a in issues if a["state"] == "review"],
        "levels": {k: levels.get(k, 0) for k in (*LEVELS, "No score")},
        "to_fix": sum(r["to_fix"] for r in scored),
        "to_review": sum(r["to_review"] for r in scored),
        "critical": sum(r["critical"] for r in scored),
        "not_checked": sum(r["not_checked"] for r in scored),
        "paperwork": paper,
        "deadline": next_deadline(),
        "deadlines": deadlines(),
        "running": [s for s in scans if s["status"] not in ("done", "error")],
    }
