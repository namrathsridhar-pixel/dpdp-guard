"""Step 3, Scan: the list of systems, and the page of one system. That page shows the result of its last scan in three tabs
(Issues, Data found, Checks), the earlier scans and the settings. Every number comes from the one list of issues."""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import auth, file_source, issues, linked, org_profile, places, policy, record, result, steps, storage
from .web import deps

router = APIRouter()
KIND = {"website": "Website", "repo": "Code repository", "database": "Database", "files": "Files"}
TABS = {"issues": "Issues", "data": "Data found", "checks": "Checks"}
OLD_TABS = {"evidence": "data", "map": "data", "overview": "checks"}  # names of the older result page
PAGE = 200


def kind_of(row: dict) -> str:
    """What a scan looked at. "" for an older scan of a website and a repository together."""
    if row.get("db_label"):
        return "files" if file_source.is_files(row["db_label"]) else "database"
    return "" if row.get("repo_url") and row.get("site_url") else "repo" if row.get("repo_url") else "website"


def compared_with(org: str) -> list[dict]:
    """What a scan is compared with, and what not because it is empty: said before the scan and beside its result."""
    sections = policy.upgraded(storage.policy_get(org))
    kinds = len({r["category"] for r in storage.register_rows(org)})
    done = steps.records(org, sections)
    answers = sum(p["done"] for p in done["parts"] if p["key"] != "register")
    prof = org_profile.progress(org_profile.of(sections))
    return [
        {"what": "The DPDP Act and Rules", "said": "always", "ok": True, "link": ""},
        {
            "what": "Your data register",
            "said": f"{kinds} {'type' if kinds == 1 else 'types'} of data" if kinds else "it is empty",
            "ok": bool(kinds),
            "link": "/records/register",
        },
        {
            "what": "Your policies and vendors",
            "said": f"{answers} of {done['all'] - 1} parts complete" if answers else "no part is complete",
            "ok": bool(answers),
            "link": "/records/policies",
        },
        {
            "what": "Your profile",
            "said": f"{prof['answered']} of {prof['asked']} questions answered",
            "ok": bool(prof["answered"]),
            "link": "/profile",
        },
    ]


# ---------------------------------------------------------------- the list
@router.get("/systems", response_class=HTMLResponse)
def systems_page(request: Request, error: str = ""):
    from . import app, dashboard

    u = deps.user_of(request)
    org = deps.org_of(u)
    numbers: dict[str, list] = {}
    for i in issues.every(org, u):
        numbers.setdefault(i["source_id"], []).append(i)
    rows, named = [], {p["id"]: p["name"] for p in storage.products(org)}
    for s in steps.systems(app._visible_sources(u)):
        src = storage.get_source(s["id"], org) or {}
        rows.append(
            {
                **src,
                **s,
                "kind_name": KIND[src["kind"]],
                "product": named.get(src.get("product_id") or "", ""),
                "n": issues.count(numbers.get(s["id"], [])) if s["last"] else None,
                "can_run": src["enabled"] and auth.can_source(u, app._scan_perm(src["kind"]), s["id"]),
                "no_password": src["kind"] == "database"
                and not src["has_secret"]
                and (src["settings"] or {}).get("db_kind") != "sqlite",
            }
        )
    return deps.page(
        request,
        "systems.html",
        rows=rows,
        others=[
            {
                "id": x["id"],
                "name": dashboard.name(x),
                "at": x["created_at"],
                "kind": KIND.get(kind_of(x), "Website and code"),
            }
            for x in storage.list_scans(1_000_000)
            if x["status"] == "done"
            and x.get("scan_type") != "public"
            and x.get("source_id") not in {r["id"] for r in rows}
            and auth.can_view_scan(u, x)
        ][:PAGE],
        error=error,
        compared=compared_with(org) if auth.can(u, "register.view") else [],
        days=steps.SCAN_DAYS,
    )


# ---------------------------------------------------------------- one system
@router.get("/systems/scan/{scan_id}", response_class=HTMLResponse)
def scan_page(request: Request, scan_id: str, tab: str = ""):
    """An older scan without a saved system, or a result that was shared with somebody who does not see the system."""
    row = _row(request, scan_id)
    if row.get("scan_type") == "public":
        return RedirectResponse(f"/quick/{scan_id}", status_code=303)
    if row["status"] != "done":
        return deps.progress(request, row)
    if to := _home_of(request, row):
        return RedirectResponse(to + (f"{'&' if '?' in to else '?'}tab={tab}" if tab else ""), status_code=303)
    return _result(request, None, row, [row], tab)


@router.get("/systems/{sid}", response_class=HTMLResponse)
def system_page(request: Request, sid: str, scan: str = "", tab: str = "", error: str = ""):
    from . import app

    u = deps.user_of(request)
    s = app._src_or_404(sid)
    if s["id"] not in {x["id"] for x in app._visible_sources(u)}:
        raise HTTPException(403, "You do not have access to this system")
    runs = [r for r in storage.scans_for_source(sid, 50) if auth.can_view_scan(u, r)]
    done = [r for r in runs if r["status"] == "done"]
    row = next((r for r in done if r["id"] == scan), None) if scan else done[0] if done else None
    if scan and not row:
        raise HTTPException(404, "This scan is not in the list of this system")
    if not row and runs and runs[0]["status"] not in ("done", "error"):
        return RedirectResponse(f"/scan/{runs[0]['id']}", status_code=303)
    return _result(request, s, _row(request, row["id"]) if row else None, runs, tab, error)


@router.post("/systems/{sid}/product")
async def system_product(request: Request, sid: str):
    """Which product a system belongs to: one of the list, a new one, or none."""
    from . import app

    u, s, form = deps.need(request, "source.manage"), app._src_or_404(sid), await request.form()
    org, name = deps.org_of(u), str(form.get("name") or "").strip()[:120]
    pid, have = str(form.get("product_id") or ""), storage.products(org)
    if name:
        same = next((p["id"] for p in have if p["name"].lower() == name.lower()), None)
        pid = same or storage.product_save(name, "", "", u["name"], org)
    elif pid and pid not in {p["id"] for p in have}:
        raise HTTPException(400, "Choose a product from the list")
    storage.source_meta(s["id"], u["name"], org, product_id=pid)
    return RedirectResponse(f"/systems/{sid}#product", status_code=303)


@router.post("/systems/{sid}/link")
async def system_link(request: Request, sid: str):
    """A person says whether another repository answers for this one. An answer about a repository outside the product also
    puts it into the product."""
    from . import app

    u = deps.user_of(request)
    if not (auth.can(u, "source.manage") or auth.can(u, "finding.not_issue")):
        deps.need(request, "source.manage")
    seen = {x["id"]: x for x in app._visible_sources(u)}
    form, org = await request.form(), deps.org_of(u)
    other, state = str(form.get("other") or ""), str(form.get("state") or "")
    if sid not in seen or other not in seen or other == sid:
        raise HTTPException(404, "This system is not in your list")
    if {seen[sid]["kind"], seen[other]["kind"]} != {"repo"}:
        raise HTTPException(400, "Only code repositories answer for each other")
    if state not in ("yes", "no", ""):
        raise HTTPException(400, "Answer Yes or No")
    mine, its = (seen[x].get("product_id") or "" for x in (sid, other))
    if state == "yes" and mine != its or not mine:
        if not auth.can(u, "source.manage") or (mine and its):
            raise HTTPException(400, "Both systems have to be in the same product first")
        pid = mine or its or storage.product_save(seen[sid]["name"], "", "", u["name"], org)
        for x in (sid, other):
            storage.source_meta(x, u["name"], org, product_id=pid)
    linked.say(org, sid, other, state, u["name"])
    if (no := str(form.get("issue") or "")) and re.fullmatch(r"[0-9a-f]{14}", no):
        return RedirectResponse(f"/issues/{no}", status_code=303)
    return RedirectResponse(f"/systems/{sid}#product", status_code=303)


def _row(request: Request, scan_id: str) -> dict:
    from . import app

    return app._scan(request, scan_id)


def _home_of(request: Request, row: dict) -> str:
    """The address of a finished scan on the page of its system, or "" when this person does not see the system."""
    from . import app

    sid = row.get("source_id") or ""
    if not sid or sid not in {x["id"] for x in app._visible_sources(deps.user_of(request))}:
        return ""
    last = next((r for r in storage.scans_for_source(sid, 50) if r["status"] == "done"), None)
    return f"/systems/{sid}" if last and last["id"] == row["id"] else f"/systems/{sid}?scan={row['id']}"


def address(request: Request, row: dict, tab: str = "") -> str:
    """Where the result of a finished scan stands."""
    if row.get("scan_type") == "public":
        return f"/quick/{row['id']}"
    to = _home_of(request, row) or f"/systems/scan/{row['id']}"
    tab = OLD_TABS.get(tab, tab)
    return to + (f"{'&' if '?' in to else '?'}tab={tab}" if tab in TABS and tab != "issues" else "")


def issues_of(request: Request, row: dict) -> list[dict]:
    """The issues that the scans of this system saw, as they stand today."""
    u = deps.user_of(request)
    return [i for i in issues.every(deps.org_of(u), u) if i["target"] == record.target(row)]


def _target(s: dict) -> str:
    """What is scanned, in short: a repository with its server, a website, a server and its database, a folder."""
    from . import dashboard, file_source

    if s["kind"] == "files":
        return file_source.said(s["target"])
    return dashboard.repository(s["target"]) if s["kind"] == "repo" else re.sub(r"^\w+://", "", s["target"]).strip("/")


def open_in(request: Request, row: dict, today: list[dict] | None = None) -> tuple[list[dict], bool]:
    """(the issues of this scan that are open, whether it is an earlier scan). For the page, the PDF and the plan of work."""
    today = issues_of(request, row) if today is None else today
    done = [r for r in storage.scans_for_source(row["source_id"], 200) if r["status"] == "done"] if row.get("source_id") else []  # fmt: skip
    earlier = bool(done) and done[0]["id"] != row["id"]
    return (_then(row, done, today) if earlier else [i for i in today if i["open"]]), earlier


def _then(row: dict, runs: list[dict], today: list[dict]) -> list[dict]:
    """The issues that were open after an earlier scan, each with its page of today."""
    now, ids = {i["id"]: i for i in today}, {r["id"] for r in runs}
    same = [r for r in storage.list_scans(1_000_000) if r["id"] in ids and record.target(r) == record.target(row)]
    out = [
        {**now.get(i["id"], {}), **i, "refs": [], "open": True, "system": ""}
        for i in issues.of_system(same, upto=row["id"])
        if i["life"] in issues.OPEN
    ]
    return sorted(out, key=issues.order)


def _result(request: Request, s: dict | None, row: dict | None, runs: list[dict], tab: str, error: str = ""):
    from . import app, dashboard, diff, report, schedule
    from .routes_places import plan_of

    u = deps.user_of(request)
    org = deps.org_of(u)
    done = [r for r in runs if r["status"] == "done"]
    tab = tab if (tab := OLD_TABS.get(tab, tab)) in TABS else "issues"
    see: dict[str, Any] = {}
    if row:
        r = app._reviewed(row)
        today = issues_of(request, row)
        mine, earlier = open_in(request, row, today)
        checks = result.checks(r)
        state = r["meta"].get("run_state")
        see = {
            "r": r,
            "row": row,
            "fix_rows": auth.can_source(u, "rows.view", row.get("source_id") or "")
            and bool(storage.locators_get(row["id"])[0]),
            "earlier": earlier,
            "n": issues.count(mine),
            "rows": mine[:PAGE] if tab == "issues" else [],
            "more": max(0, len(mine) - PAGE),
            "checks": checks,
            "failed": state == "failed",
            "partly": state not in (None, "complete", "failed"),
            "old": checks["old"],
        }
        if tab == "data":
            r["meta"]["scan_id"] = row["id"]  # the answers about columns belong to this scan
            PL = report.places_of(r, row["id"], None, plan_of(row, org))
            see |= {
                "PL": PL,
                "pictures": storage.pictures_list(row["id"]),
                "every": report.every_column_view(r) if PL else None,
                "at": {i["place"]: i["id"] for i in today},
                "STATUS": places.STATUS,
            }
        elif tab == "checks":
            see["S"] = result.told(r)
            see["by_rule"] = {rid: i["id"] for i in today if i["open"] for rid in i["rules"]}
        if not earlier and len(done) > 1:
            before = storage.get_scan(done[1]["id"])
            if before and isinstance(before.get("report"), dict):
                see["change"] = diff.changes(row["report"], before["report"])
                see["before"] = done[1]
    past = storage.scan_places([x["id"] for x in done]) if done else {}
    kind = s["kind"] if s else kind_of(row or {})
    return deps.page(
        request,
        "system.html",
        here=s["id"] if s else (row or {}).get("source_id") or "",
        s=s,
        title=s["name"] if s else dashboard.name(row),
        kind=kind,
        address=_target(s) if s else "",
        kind_name=KIND.get(kind, "Website and code"),
        tab=tab,
        today=time.strftime("%Y-%m-%d"),
        tabs=TABS,
        base=f"/systems/{s['id']}" if s else f"/systems/scan/{row['id'] if row else ''}",
        running=next((x for x in runs if x["status"] not in ("done", "error")), None),
        broken=storage.get_scan(runs[0]["id"]) if s and runs and runs[0]["status"] == "error" else None,
        runs=[
            {**x, "n": issues._numbers(*_kept(past[x["id"]])) if past.get(x["id"]) else None}
            for x in runs
            if x["status"] in ("done", "error")
        ]
        if s
        else [],
        late=bool(done) and time.time() - (done[0]["created_at"] or 0) > steps.SCAN_DAYS * 86400,
        days=steps.SCAN_DAYS,
        can_run=bool(s) and s["enabled"] and auth.can_source(u, app._scan_perm(s["kind"]), s["id"]),
        compared=compared_with(org) if auth.can(u, "register.view") else [],
        error=error,
        **see,
        **(_settings(s, u, org, schedule, app) if s else {}),
    )


def _kept(places_: dict) -> tuple[int, int]:
    fix = sum(x["s"] == "fix" for x in places_["at"])
    return fix, len(places_["at"]) - fix


def _settings(s: dict, u: dict, org: str, schedule, app) -> dict:
    return {
        "access": storage.connection(s["settings"].get("connection", ""), org),
        "grants": storage.source_grants(s["id"]),
        "members": storage.list_users() if auth.can(u, "source.grant") else [],
        "products": storage.products(org),
        "product": linked.about(s, org),
        "schedules_on": schedule.enabled(),
        "folders": file_source.folders(),
        "schedules": [x for x in storage.list_schedules() if x.get("source_id") == s["id"]],
    }


# ---------------------------------------------------------------- older addresses of one result
def issue_of(request: Request, row: dict, place: str = "", rule: str = "") -> str:
    """The page that says today what an older page of one location or one check said."""
    if row.get("scan_type") == "public":
        return f"/quick/{row['id']}"
    mine = issues_of(request, row)
    found = [i for i in mine if (i["place"] == place if place else rule in i["rules"])]
    if len(found) == 1:
        return f"/issues/{quote(found[0]['id'])}"
    return address(request, row, "" if found or place else "checks")
