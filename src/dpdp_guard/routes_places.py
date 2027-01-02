"""The places of a result: one page for each, who fixes it and by when, a second look at one table or file, and two lists
to take away (the plan of work and the column list). Names, counts and kinds only."""

from __future__ import annotations

import re

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, file_source, modes, places, places_files, record, result, storage

router = APIRouter()
AGAIN_SECONDS = 45


def plan_of(row: dict, org: str) -> dict:
    """What people added to a result: owners and dates, and second looks."""
    names = [u.get("name") for u in storage.list_users(org) if u.get("status", "active") == "active"]
    return {
        "work": storage.work_list(record.target(row), org),
        "again": storage.place_checks(row["id"], org),
        "people_names": sorted({n for n in names if n and "@" not in n}),
    }


def _open(request: Request, scan_id: str, perm: str = ""):
    """(user, scan, reviewed report) for a finished scan of this organisation that the person may see."""
    from . import app

    user = app._user(request)
    row = storage.get_scan(scan_id)
    if perm and not (row and row.get("source_id") and auth.can_source(user, perm, row["source_id"])):
        app._need(request, perm)
    row = app._done(scan_id, request)
    if perm and row.get("org_id", "default") != (user or {}).get("org_id", "default"):
        raise HTTPException(404, "Scan not found")
    return user, row, app._reviewed(row)


@router.get("/scan/{scan_id}/place/{key:path}")
def place_page(request: Request, scan_id: str, key: str):
    """The older page of one location: its issue says the same today."""
    from . import app, routes_systems

    row = app._done(scan_id, request)
    return RedirectResponse(routes_systems.issue_of(request, row, place=key), status_code=303)


@router.post("/scan/{scan_id}/place/work")
def save_work(request: Request, scan_id: str, group: str = Form(...), owner: str = Form(""), due: str = Form("")):
    """Who fixes a table or a file, and by when."""
    from datetime import date

    user, row, report = _open(request, scan_id, "work.assign")
    from .report import places_of

    screen = places_of(report, scan_id)
    if not screen or group not in {p["group"] for p in screen["places"]}:
        raise HTTPException(400, "Choose a table, a file or a part of the site on the fix list")
    owner = " ".join(owner.split())[:80]
    if ("@" in owner and not re.fullmatch(r"@[\w.-]+/[\w.-]+", owner)) or re.search(r"\d{6,}", owner):
        raise HTTPException(400, "Write a name or a team, without an email address or phone number")
    if due:
        try:
            date.fromisoformat(due)
        except ValueError:
            raise HTTPException(400, "Choose a date") from None
    storage.work_save(record.target(row), group, owner, due, user["name"], row.get("org_id", "default"))
    return RedirectResponse(f"/scan/{scan_id}#fixlist", status_code=303)


@router.post("/scan/{scan_id}/place/decision")
def decide(request: Request, scan_id: str, place: str = Form(...), decision: str = Form(...), reason: str = Form("")):
    """One decision for a place: it goes to every check that noticed it, so the place leaves or stays as a whole."""
    from .app import review_finding

    _user, _row, report = _open(request, scan_id, "finding.not_issue")
    p = places.one(report, place)
    if not p or decision not in ("not_issue", "confirmed"):
        raise HTTPException(400, "Choose a place on the fix list")
    for f in p["findings"]:
        if decision == "not_issue" or f.get("confidence") != "Confirmed":
            review_finding(request, scan_id, f["rule_id"], f.get("instance_id", ""), decision, reason)
    return RedirectResponse(f"/scan/{scan_id}#fixlist", status_code=303)


@router.post("/scan/{scan_id}/place/check")
def check_again(request: Request, scan_id: str, place: str = Form(...)):
    """Read one table or one file again after a fix. The scan is a record and stays as it was; the new look is kept
    beside it."""
    from . import app, engine, policy
    from .scanners import chosen

    user, row, report = _open(request, scan_id)
    org = row.get("org_id", "default")
    p, src = (
        places.one(report, place),
        storage.get_source(row.get("source_id") or "", (user or {}).get("org_id", "default")),
    )
    of_files, words = places_files.is_about(report), places_files.words()
    if not p or not src or src["kind"] != ("files" if of_files else "database") or not places.can_check_alone(p):
        whole = words["upload_again" if file_source.is_upload(row.get("db_label")) else "cannot_check_alone"]
        raise HTTPException(
            400, whole if of_files else "This place cannot be checked alone. Scan the whole database again."
        )
    try:
        app._check_run(user, src)
        at = app._source_folder(src)[0] if of_files else app._source_job(src)[3]
    except app.RunRefused as exc:
        raise HTTPException(exc.code, str(exc)) from None
    status, says = "unknown", "the table could not be read just now. Try again, or scan the whole database."
    if of_files:
        says = words["try_again"]
    rules = policy.database_policy(src, org)
    left = not of_files and chosen.leaves_out(rules.get("tables"))(p["group"])
    if left:
        says = (
            "you left this table out of the scans, so we did not read it. Tick it again in the settings of the source."
        )
    try:
        if not left:
            d = _read_again(of_files, at, p["group"], rules, row.get("scan_mode"), src["name"])
            status, says = judge(p, d, engine, {x["key"] for b in places.builds(report) for x in b["places"]}, report)
    except Exception:  # the message of a driver can hold an address or a user name, and of a reader a path: never shown
        pass
    storage.place_check_save(scan_id, place, status, says, user["name"], org)
    from urllib.parse import quote

    return RedirectResponse(f"/scan/{scan_id}/place/{quote(place)}", status_code=303)


def _read_again(of_files: bool, at: str, table: str, rules: dict, mode: str | None, name: str) -> dict:
    """One table of a database (at: its address), or one file of a folder (at: its path), read once more. A file is read
    as deeply as the first time, because a rare number would else look as if it were gone."""
    from .scanners import database, files

    if not of_files:
        return database.scan_database(at, max_values=100, time_budget_s=AGAIN_SECONDS, policy=rules, only=table)
    limits = modes.files("deep" if modes.normalise(mode) == "deep" else "standard")
    return files.scan_files(at, **{**limits, "time_budget_s": AGAIN_SECONDS}, policy=rules, only=table, name=name)


def judge(p: dict, d: dict, engine, known=(), first: dict | None = None) -> tuple[str, str]:
    """(fixed / fix / check / unknown, words) from a scan of one table. "Fixed" only when the table was really read.
    known: the places of the first scan, to see that the same data did not only move. first: the first result, which says
    what was found: of a large table every row must have been searched for it, as for History (record.seen_whole)."""
    r = engine.evaluate({"database": d}, {"database": "again"})
    r["inventory"], r["meta"] = {"database": d["inventory"]}, {}
    enough = lambda: not first or all(record.seen_whole(first, r, rid, p["key"]) for rid in p["rules"])  # noqa: E731
    if p.get("file"):
        status, says = places_files.judge(p, r, d, known)
        return (status, says) if status != "fixed" or enough() else ("unknown", places_files.words()["again"]["partly"])
    now = places.one(r, p["key"])
    if now:
        same = now["title"] == p["title"]
        return now["status"], ("nothing changed: " if same else "now: ") + places._lower(now["title"])
    if not d["stats"].get("complete") or d["errors"] or not d["stats"].get("tables_scanned"):
        return "unknown", "the table could not be read completely, so we cannot say that it is fixed."
    column = next(
        (c for c in d["inventory"].get("columns") or [] if (c["table"], c["column"]) == (p["group"], p["name"])), None
    )
    if p["name"] and column and column["state"] == "Not checked":
        return "unknown", "the column was not read, so we cannot say that it is fixed."
    if p["name"] and not column:  # deleted, or hidden from this account: neither is a repair
        return "unknown", (
            "the column is not there any more, or this account may not see it. That is not a repair. Scan the whole "
            "database again: History then asks what happened."
        )
    if d["inventory"].get("looked", {}).get("empty"):
        return "unknown", "the table has no rows now, so there was nothing to check. That is not a repair."
    if not enough():
        return "unknown", (
            "nothing was found in the rows that we read, but we could not prove it for every row of this large table. "
            "History says what to do."
        )
    mine = [x for b in places.builds(r) for x in b["places"] if x["key"] not in known and x["group"] == p["group"]]
    if known and (moved := [x["name"] for x in mine if x["name"] and set(x["types"]) & set(p["types"])]):
        return "fixed", f"But the same type of data is in the column {moved[0]} now. That is a new problem."
    return "fixed", ""


def _screen(request, scan_id):
    from . import app
    from .report import places_of

    user, row, report = _open(request, scan_id, "report.pdf")
    screen = places_of(report, scan_id, app._since(row, user), plan_of(row, row.get("org_id", "default")))
    if not screen:
        raise HTTPException(404, "This result has no fix list")
    return screen


@router.get("/scan/{scan_id}/plan.csv")
def plan_csv(request: Request, scan_id: str):
    from . import dashboard, issues, plan, routes_systems, work

    screen = _screen(request, scan_id)
    _user, row, report = _open(request, scan_id, "report.pdf")
    told, seen = result.told(report), result.rows(report)
    ours = row.get("scan_type") != "public"
    mine = {result.number(i["kind"], i["place"]): i for i in (routes_systems.open_in(request, row)[0] if ours else [])}
    if ours:  # what somebody closed, or accepted as a risk, is no work
        shut = {x["key"] for x in seen if x["no"] not in mine}
        screen = screen | {"places": [p for p in screen["places"] if p["key"] not in shut]}
        seen = [x for x in seen if x["no"] in mine]
    by_key, name = {x["key"]: x for x in seen}, row.get("source_name") or dashboard.name(row)
    lines: list[tuple] = []  # (the issue, its line)
    for line, p in zip(places.plan_rows(screen)[1:], screen["places"], strict=True):
        x = by_key.get(p["key"]) or {"result": "fix" if p["status"] == "fix" else "review", "severity": p["severity"]}
        x = work.about(p["lead"], (), False, p.get("people") or 0) | {"where": line[1]} | x
        i = mine.get(x.get("no", "")) or {}
        line[4] = x["basis"]["name"]
        if i:
            x, line[6:8] = x | {"result": i["result"]}, [i["owner"], i["due"]]
            line[0] = places.IN_LISTS["fix" if i["result"] == "fix" else "check"]
        lines.append((x, line))
    listed = {p["key"] for p in screen["places"]}
    for x in seen:  # an issue of the whole system has no single place, and is work all the same
        if x["whole"] and x["key"] not in listed and (d := result.issue(report, x["no"], row=x, told=told)):
            step = next((s for w in d["ways"] for s in w["steps"]), "")
            status, i = places.IN_LISTS["fix" if x["result"] == "fix" else "check"], mine.get(x["no"]) or {}
            who = [i.get("owner", ""), i.get("due", "")]
            lines.append((x, [status, x["where"], x["title"], "", x["basis"]["name"], step, *who, "", ""]))
    for no in mine.keys() - {x["no"] for x in seen}:
        x = mine[no]
        status = places.IN_LISTS["fix" if x["result"] == "fix" else "check"]
        who = [x["owner"], x["due"], plan.day(x["first"]), ""]
        lines.append((x, [status, x["where"], x["title"], "", x["basis"]["name"], plan.AGAIN, *who]))
    lines.sort(
        key=lambda a: (a[0]["result"] != "fix", issues._rank(a[0]["severity"]), *work.weight(a[0]), a[0]["where"])
    )
    out = [plan.COLUMNS, *(line + plan.facts(x, name) for x, line in lines)]
    return plan.download(out, f"plan-of-work-{scan_id}.csv")


@router.get("/scan/{scan_id}/columns.csv")
def columns_csv(request: Request, scan_id: str):
    from . import plan

    screen = _screen(request, scan_id)
    if not {"database", "code"} & set(screen["maps"]):
        raise HTTPException(404, "A website has no columns")
    return plan.download(
        places.column_rows(screen), f"{'columns' if 'database' in screen['maps'] else 'data-map'}-{scan_id}.csv"
    )
