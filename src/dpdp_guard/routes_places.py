"""The places of a result: one page for each, who fixes it and by when, a second look at one table, and two lists to
take away (the plan of work and the column list). Names, counts and kinds only."""

from __future__ import annotations

import csv
import io
import re

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import auth, places, record, storage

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

    user = app._need(request, perm) if perm else app._user(request)
    row = app._done(scan_id, request)
    if perm and row.get("org_id", "default") != (user or {}).get("org_id", "default"):
        raise HTTPException(404, "Scan not found")
    return user, row, app._reviewed(row)


@router.get("/scan/{scan_id}/place/{key:path}", response_class=HTMLResponse)
def place_page(request: Request, scan_id: str, key: str):
    """One place: where it is, how sure we are, how to see it yourself and how to fix it."""
    from . import app
    from .report import render_place

    user, row, report = _open(request, scan_id)
    org = row.get("org_id", "default")
    p = places.one(report, key)
    own = bool(row.get("source_id"))
    html = p and render_place(
        report,
        scan_id,
        key,
        app.env.filters["shown_target"](row["label"]).removeprefix("https://").rstrip("/") or "Report",
        since=app._since(row, user),
        plan=plan_of(row, org),
        rows_to_fix=app._rows_to_fix(user, scan_id),
        own=own,
        own_org=org == (user or {}).get("org_id", "default"),
        can_check=own
        and p["kind"] == "database"
        and places.can_check_alone(p)
        and auth.can_source(user, "scan.database", row["source_id"]),
        user=user,
        can=lambda perm: auth.can(user, perm),
        auth_mode=app.AUTH_MODE,
    )
    if not html:  # fixed, closed or never found: the list says so
        return RedirectResponse(f"/scan/{scan_id}#fixlist", status_code=303)
    return HTMLResponse(html)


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
    """Read one table again after a fix. The scan is a record and stays as it was; the new look is kept beside it."""
    from . import app, engine, policy
    from .scanners.database import scan_database

    user, row, report = _open(request, scan_id)
    org = row.get("org_id", "default")
    p, src = (
        places.one(report, place),
        storage.get_source(row.get("source_id") or "", (user or {}).get("org_id", "default")),
    )
    if not p or not src or src["kind"] != "database" or not places.can_check_alone(p):
        raise HTTPException(400, "This place cannot be checked alone. Scan the whole database again.")
    try:
        app._check_run(user, src)
        url = app._source_job(src)[3]
    except app.RunRefused as exc:
        raise HTTPException(exc.code, str(exc)) from None
    status, says = "unknown", "the table could not be read just now. Try again, or scan the whole database."
    try:
        d = scan_database(
            url, max_values=100, time_budget_s=AGAIN_SECONDS, policy=policy.database_policy(src, org), only=p["group"]
        )
        status, says = judge(p, d, engine)
    except Exception:  # the message of a driver can hold an address or a user name: never shown
        pass
    storage.place_check_save(scan_id, place, status, says, user["name"], org)
    from urllib.parse import quote

    return RedirectResponse(f"/scan/{scan_id}/place/{quote(place)}", status_code=303)


def judge(p: dict, d: dict, engine) -> tuple[str, str]:
    """(fixed / fix / check / unknown, words) from a scan of one table. "Fixed" only when the table was really read."""
    r = engine.evaluate({"database": d}, {"database": "again"})
    r["inventory"], r["meta"] = {"database": d["inventory"]}, {}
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
    return "fixed", ""


def _csv(rows: list[list[str]], name: str) -> Response:
    out = io.StringIO()
    csv.writer(out).writerows([record._cell(v) for v in line] for line in rows)
    return Response(
        "\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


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
    return _csv(places.plan_rows(_screen(request, scan_id)), f"plan-of-work-{scan_id}.csv")


@router.get("/scan/{scan_id}/columns.csv")
def columns_csv(request: Request, scan_id: str):
    screen = _screen(request, scan_id)
    if not {"database", "code"} & set(screen["maps"]):
        raise HTTPException(404, "A website has no columns")
    return _csv(
        places.column_rows(screen), f"{'columns' if 'database' in screen['maps'] else 'data-map'}-{scan_id}.csv"
    )
