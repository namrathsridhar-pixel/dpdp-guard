"""Step 2, Record: the data register with its activities, and the older entries that become activities."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import (
    activities,
    activity_file,
    activity_form,
    auth,
    declared,
    issues,
    notices,
    org_profile,
    ownwords,
    policy,
    records,
    storage,
    vendors,
)
from .web.deps import need, org_of, page

router = APIRouter()
LIST, OLDER = "/records/register", "/records/register/older"


# ---------------------------------------------------------------- what the pages show beside the answers
def seen_by_scans(user: dict) -> list[dict]:
    from . import app

    return activities.seen(app._visible_sources(user))


def around(user: dict) -> dict[str, Any]:
    """Everything a form of an activity can choose from."""
    org = org_of(user)
    profile = org_profile.of(policy.upgraded(storage.policy_get(org)))
    people = [{"id": issues.member_id(u), "name": u["name"]} for u in issues.members(org)]
    if auth.mode() != "oidc" and not people:
        people = [{"id": issues.member_id(user), "name": user["name"]}]
    return {
        "types": activity_form.labels(storage.custom_types(org)),
        "vendors": vendors.every(org),
        "systems": seen_by_scans(user),
        "owners": people,
        "notices": notices.every(org),
        "sectors": profile.get("sectors") or [],
        "ours": [k for k in org_profile.PEOPLE if k in (profile.get("people") or [])],  # the groups of the profile
    }


def _known(x: dict, org: str) -> dict:
    return {
        "types": x["types"],
        "vendors": {v["id"]: v["name"] for v in x["vendors"]},
        "systems": [s["id"] for s in x["systems"]],
        "notices": {n["id"] for n in x["notices"]},
        "people_ids": {p["id"] for p in x["owners"]},
    }


def _form(request: Request, u: dict, a: dict, x: dict, *, old=(), wrong=None, status=200, **more) -> HTMLResponse:
    org, chosen = org_of(u), {d["category"] for d in a["data"]}
    every = activities.every(org)
    against = activities.against(a, x["systems"], every, vendors.aside(org))
    asked = {"children", "guardian"} if any(c["about"] == "people" for c in against) else set()
    shown_first = {
        *x["ours"],
        *a["people"],
        *asked,
    }  # the groups that stand there first; the others are behind "Show all"
    first = [k for k in org_profile.PEOPLE if k in shown_first or not x["ours"]]
    found: dict[str, list[str]] = {}  # what the scans of its systems hold comes first
    for s in x["systems"]:
        if s["id"] in a["systems"] or not a["systems"]:
            for c in s["types"]:
                if c in x["types"]:
                    found.setdefault(c, []).append(s["name"])
    types = {**x["types"], **{c: type_name(c, x["types"]) for c in chosen}}
    near, far = activity_form.split(types, [*chosen, *found])
    near = [*[c for c in near if c in chosen], *[c for c in near if c not in chosen]]
    return page(
        request,
        "activity.html",
        near=near,
        far=far,
        small={c: f"in {', '.join(names)}" for c, names in found.items() if a["systems"]},
        a=a,
        x=x,
        F=activity_form,
        A=activities,
        who=org_profile.PEOPLE,
        who_first=first,
        not_ours=[org_profile.PEOPLE[p] for p in a["people"] if x["ours"] and p not in x["ours"]],
        against=against,
        apart={k: {**v, "name": activity_form.apart_name(k, x["types"])} for k, v in (a.get("apart") or {}).items()},
        long=activity_form.asks_for_a_law(a),
        found=found,
        chosen=chosen,
        types=types,
        other=register_names(org),
        delicate=[c for c in types if activities.delicate(c, storage.custom_types(org))],
        whys={d["category"]: d["why"] for d in a["data"]},
        basis=activity_form.basis_choices(),
        picked=activity_form.basis_key(a),
        old=old,
        old_names=activity_form.old_names(a, x["vendors"]),
        missing=activities.missing(a),
        wrong=wrong or {},
        said=activities.said,
        short=any(
            declared.under_a_year(activities.said(k)) for k in [a["keep"], *[d["keep"] for d in a["data"] if d["keep"]]]
        ),
        YEAR_HINT=declared.YEAR_HINT,
        history=_history("activity", a["id"], org, lambda b: activity_form.told(b, x)) if a.get("id") else [],
        ro=not auth.can(u, "register.edit"),
        status_code=status,
        **more,
    )


def _history(kind: str, item: str, org: str, told: Callable[[dict], dict[str, str]]) -> list[dict]:
    return [{**h, "what": records.changes(h, told)} for h in records.history(kind, item, org, 10)]


def typed(form) -> dict[str, str]:
    """What a person typed in the fields that are read into something else, for the page that asks to correct it."""
    from . import ownwords

    one = lambda k: str(form.get(k) or "").strip()[:120]
    return {k: "" if ownwords.personal(one(k), strict=False) else one(k) for k in ("keep_n", "new_vendor", "law_n")}


def type_name(category: str, labels: dict[str, str]) -> str:
    from . import register

    return register.name_of(category, labels)


def register_names(org: str) -> dict[str, str]:
    """{type: its other names}, for the search in the list of types."""
    from . import register

    return {k: " ".join(v) for k, v in register.other_names(storage.custom_types(org)).items()}


# ---------------------------------------------------------------- the register
@router.get(LIST, response_class=HTMLResponse)
def register_list(request: Request):
    u, n = need(request, "register.view"), request.query_params.get("imported", "")
    return _list(request, u, imported=int(n) if n.isascii() and n.isdigit() else None)


def _not_for(system: str, category: str, rows: list[dict]) -> bool:
    """True when nothing records this type for this system: it is nowhere, or only with other systems."""
    from . import register

    return register.recorded(category, rows, system) in ("no", "elsewhere")


def _list(request: Request, u: dict, **more) -> HTMLResponse:
    from . import app

    org, x = org_of(u), around(u)
    rows, no = activities.every(org), vendors.aside(org)
    waiting = activities.proposals(activities.waiting(org))
    recorded = storage.register_rows(org)
    found = []
    for s in x["systems"]:
        if left := sorted(c for c in s["types"] if c in x["types"] and _not_for(s["id"], c, recorded)):
            found.append({"id": s["id"], "name": s["name"], "types": left})
    return page(
        request,
        "activities.html",
        title_of=activities.title,
        in_order=activity_form.in_order,
        rows=[
            {
                **a,
                "missing": activities.missing(a),
                "why": activity_form.basis_said(a),
                "against": activities.against(a, x["systems"], rows, no),
            }
            for a in rows
        ],
        older=len(waiting),
        moved=len(activities.moved(org)),
        found=found,
        types={**x["types"], **{d["category"]: type_name(d["category"], x["types"]) for a in rows for d in a["data"]}},
        people=org_profile.PEOPLE,
        named={v["id"]: v["name"] for v in x["vendors"]},
        said=activities.said,
        typical_of=activity_form.typical_of(x["sectors"]),
        scanned=[s for s in x["systems"] if s["types"]],
        ro=not auth.can(u, "register.edit"),
        demo=app._demo_loaded(request),
        **app._demo_here(request, u, "register"),
        **more,
    )


@router.get(LIST + "/typical", response_class=HTMLResponse)
def typical_list(request: Request):
    """Typical activities of the own sector. They are suggestions: nothing is kept before a person saves one."""
    u = need(request, "register.edit")
    org = org_of(u)
    sectors = org_profile.of(policy.upgraded(storage.policy_get(org))).get("sectors") or []
    there = {" ".join(a["name"].lower().split()): a["id"] for a in activities.every(org)}
    rows = [{**a, "there": there.get(a["name"].lower())} for a in activity_form.typical(sectors)]
    labels = activity_form.labels(storage.custom_types(org))
    return page(
        request, "typical.html", rows=rows, of=activity_form.typical_of(sectors), labels=labels, sectors=sectors
    )


# ---------------------------------------------------------------- Excel
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MOST = 5_000_000  # bytes of a file with the register


@router.get(LIST + "/export.xlsx")
def export(request: Request):
    """The register as an Excel file: the activities. Older entries that wait are not in it, because they are no activities
    yet, and a file with them could be read in as new ones. /register/export.csv has them."""
    u = need(request, "register.view")
    org, x = org_of(u), around(u)
    return Response(
        activity_file.workbook(activities.every(org), x),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="data-register.xlsx"'},
    )


@router.get(LIST + "/import", response_class=HTMLResponse)
def import_page(request: Request):
    need(request, "register.edit")
    return page(request, "import.html", plan=None, heads=[h for h, _ in activity_file.HEADS.values()], wrong="")


@router.get(LIST + "/template.xlsx")
def template(request: Request):
    """An Excel file with the headings and the typical activities of the own sector, to fill in."""
    u = need(request, "register.view")
    x = around(u)
    rows = [a for t in activity_form.typical(x["sectors"]) if (a := activity_form.from_typical(t["key"]))]
    return Response(
        activity_file.workbook(rows, x, to_fill_in=True),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="data-register-to-fill-in.xlsx"'},
    )


@router.post(LIST + "/import", response_class=HTMLResponse)
async def import_plan(request: Request):
    """What a file would change. Nothing is saved here."""
    from starlette.concurrency import run_in_threadpool

    from . import register

    u, form = need(request, "register.edit"), await request.form()
    up, table, wrong = form.get("file"), [], ""
    if not up or not getattr(up, "filename", ""):
        wrong = "Choose a file"
    elif len(data := await up.read(MOST + 1)) > MOST:
        wrong = "A file can have up to 5 MB"
    else:
        try:
            table = activity_file.readable(await run_in_threadpool(register.read_table, up.filename, data))
        except Exception:  # a damaged file, or one that is no table: its content is not repeated
            wrong = "This file could not be read. Save it as Excel (.xlsx) or CSV and try again"
    plan = None if wrong else activity_file.plan(table, around(u), org_of(u))
    return _import(request, plan, table, wrong, up.filename if plan else "")


def _import(request: Request, plan: dict | None, table: list, wrong: str, name: str, status: int = 0) -> HTMLResponse:
    import json

    heads = [h for h, _ in activity_file.HEADS.values()]
    return page(request, "import.html", plan=plan, table=json.dumps(table, ensure_ascii=False), heads=heads, wrong=wrong, file=name[:120], marks=",".join(i["mark"] for i in plan["items"]) if plan else "", status_code=status or (400 if wrong else 200))  # fmt: skip


@router.post(LIST + "/import/save")
async def import_save(request: Request):
    """Save what the person has just seen. The file is read again, and when the register changed meanwhile, the page shows
    the new comparison instead."""
    import json

    u, form = need(request, "register.edit"), await request.form()
    try:
        table = activity_file.readable([r for r in json.loads(str(form.get("table") or "[]")) if isinstance(r, list)])
    except (ValueError, TypeError):
        raise HTTPException(400, "This page is not complete. Choose the file again") from None
    plan, name = activity_file.plan(table, around(u), org_of(u)), str(form.get("name") or "")
    if ",".join(i["mark"] for i in plan["items"]) != form.get("marks"):
        return _import(
            request, plan, table, "Somebody changed the register meanwhile. Look at the comparison again", name, 409
        )
    try:
        n = activity_file.save(plan["items"], u.get("name", "user"), org_of(u))
    except storage.Changed:
        return _import(
            request, plan, table, "Somebody changed the register meanwhile. Look at the comparison again", name, 409
        )
    return RedirectResponse(f"{LIST}?imported={n}", status_code=303)


# ---------------------------------------------------------------- older entries
@router.get(OLDER, response_class=HTMLResponse)
def older(request: Request):
    """The older entries of the register as proposals. Nothing counts before a person has looked at it."""
    u = need(request, "register.view")
    org = org_of(u)
    labels, gone = activity_form.labels(storage.custom_types(org)), activities.moved(org)
    rows = storage.register_rows(org, old=True)
    names = {a["id"]: activities.title(a) for a in activities.every(org)}
    done = [
        {**r, "moved": gone[r["id"]], "into": names.get(gone[r["id"]]["activity_id"], "")}
        for r in rows
        if r["id"] in gone
    ]
    return page(
        request,
        "older.html",
        in_order=activity_form.in_order,
        proposals=activities.proposals([r for r in rows if r["id"] not in gone]),
        done=done,
        labels={r["category"]: type_name(r["category"], labels) for r in rows},
        said=activities.said,
        basis=activity_form.basis_said,
        saved=names.get(request.query_params.get("saved") or "", ""),
        saved_id=request.query_params.get("saved") or "",
        ro=not auth.can(u, "register.edit"),
    )


def _older(org: str, ids: list[str]) -> list[dict]:
    """The older entries with these IDs, all of them still waiting."""
    wanted = list(dict.fromkeys(i for part in ids for i in part.split(",") if i))
    there = {r["id"]: r for r in activities.waiting(org)}
    if not wanted or not all(i in there for i in wanted):
        raise HTTPException(409, "Somebody confirmed or deleted one of these entries meanwhile. Open the list again.")
    return [there[i] for i in wanted]


@router.get(OLDER + "/look", response_class=HTMLResponse)
def look(request: Request):
    """One proposal, or several put together, in the form of an activity with the older entries beside it."""
    u = need(request, "register.view")
    old = _older(org_of(u), request.query_params.getlist("ids"))
    return _form(request, u, activities.proposal(old), around(u), old=old)


@router.post(OLDER + "/look")
async def confirm(request: Request):
    """The person has looked at a proposal. A type of data that they took out stays with its older entry, as an own
    proposal: that is how one is split."""
    u, form = need(request, "register.edit"), await request.form()
    org, x = org_of(u), around(u)
    old = _older(org, [str(i) for i in form.getlist("ids")])
    a, wrong = activity_form.read(form, activities.proposal(old), _known(x, org))
    kept = {d["category"] for d in a["data"]}
    ids = [r["id"] for r in old if r["category"] in kept]
    if not ids and not wrong:
        wrong["data"] = "Keep at least one of the older entries, or go back and leave them as they are"
    if wrong:
        return _form(request, u, a, x, old=old, wrong=wrong, status=400, typed=typed(form))
    try:
        aid = activities.confirm(ids, a, u.get("name", "user"), org)
    except storage.Changed:
        raise HTTPException(
            409, "Somebody confirmed or deleted one of these entries meanwhile. Open the list again."
        ) from None
    return RedirectResponse(f"{OLDER}?saved={aid}", status_code=303)


# ---------------------------------------------------------------- one activity
@router.get(LIST + "/new", response_class=HTMLResponse)
def new(request: Request, typical: str = "", system: str = ""):
    """An empty form, a typical activity to look at, or what the scan of one system found."""
    u = need(request, "register.edit")
    x = around(u)
    a = (activity_form.from_typical(typical) if typical else None) or activity_form.empty()
    if s := next((s for s in x["systems"] if s["id"] == system), None):
        recorded = storage.register_rows(org_of(u))
        left = [c for c in s["types"] if c in x["types"]]
        left = [c for c in left if _not_for(system, c, recorded)] or left
        a = activity_form.empty(systems=[system], data=[activity_form.item(c) for c in left])
    return _form(request, u, a, x, suggested=bool(typical and a["name"]), taken=(s or {}).get("name", ""))


@router.post(LIST + "/new")
async def add(request: Request):
    u, form = need(request, "register.edit"), await request.form()
    org, x = org_of(u), around(u)
    a, wrong = activity_form.read(form, activity_form.empty(), _known(x, org))
    if wrong:
        return _form(request, u, a, x, wrong=wrong, status=400, typed=typed(form))
    aid = activities.save(a, u.get("name", "user"), org)
    return RedirectResponse(f"{LIST}/{aid}?saved=1", status_code=303)


@router.get(LIST + "/{aid}", response_class=HTMLResponse)
def show(request: Request, aid: str):
    u = need(request, "register.view")
    a = activities.one(aid, org_of(u)) if re.fullmatch(r"\w{6,32}", aid) else None
    if not a:
        raise HTTPException(404, "This activity is not in your register")
    return _form(request, u, a, around(u), saved=request.query_params.get("saved"))


@router.post(LIST + "/{aid}")
async def change(request: Request, aid: str):
    from .app import CHANGED

    u, form = need(request, "register.edit"), await request.form()
    org, x = org_of(u), around(u)
    now = activities.one(aid, org)
    if not now:
        raise HTTPException(404, "This activity is not in your register")
    a, wrong = activity_form.read(form, now, _known(x, org))
    seen = str(form.get("seen") or "")
    if wrong:
        return _form(request, u, {**a, "mark": seen}, x, wrong=wrong, status=400, typed=typed(form))
    try:
        activities.save(a, u.get("name", "user"), org, aid, seen)
    except storage.Changed:
        return _form(request, u, {**a, "mark": seen}, x, wrong={"": CHANGED}, status=409)
    return RedirectResponse(f"{LIST}/{aid}?saved=1", status_code=303)


@router.post(LIST + "/{aid}/delete")
async def remove(request: Request, aid: str):
    """back: the older entries of a confirmed proposal wait and count again. Otherwise they stay to read."""
    u, form = need(request, "register.edit"), await request.form()
    org, who = org_of(u), u.get("name", "user")
    try:
        if form.get("back"):
            activities.take_back(aid, who, org)
            return RedirectResponse(OLDER, status_code=303)
        activities.delete(aid, who, org)
    except storage.NotYours:
        raise HTTPException(404, "This activity is not in your register") from None
    return RedirectResponse(LIST, status_code=303)


# ---------------------------------------------------------------- vendors
VENDORS, NOTICES = "/records/vendors", "/records/notices"


@router.get(VENDORS, response_class=HTMLResponse)
def vendor_list(request: Request):
    u = need(request, "register.view")
    org = org_of(u)
    rows, labels = vendors.every(org), activity_form.labels(storage.custom_types(org))
    seen, no = seen_by_scans(u), vendors.aside(org)
    left = vendors.unlisted(seen, rows, no)
    said = storage.policy_get(org)
    return page(
        request,
        "vendors.html",
        in_order=activity_form.in_order,
        rows=[{**v, "missing": vendors.missing(v), "ends": vendors.ends(v)} for v in rows],
        seen=left,
        aside={k: v for k, v in no.items() if k not in {x["name"] for x in left}},
        labels=labels,
        V=vendors,
        says_none=(said.get("vendor_terms") or {}).get("uses_vendors") == "No",
        none_by=said["_meta"].get("vendor_terms"),
        ro=not auth.can(u, "register.edit"),
    )


@router.post(VENDORS + "/not-ours")
async def not_ours(request: Request):
    """A service that a scan saw is no vendor: why, and who says so. Or that answer is taken back."""
    u, form = need(request, "register.edit"), await request.form()
    org, name = org_of(u), str(form.get("name") or "")
    seen, no, reason = seen_by_scans(u), vendors.aside(org), " ".join(str(form.get("reason") or "").split())
    if form.get("undo"):
        vendors.take_back(name, u.get("name", "user"), org)
    elif name not in vendors.services(seen) and name not in no:
        raise HTTPException(404, "No scan saw this service")
    else:
        reason = " ".join(str(form.get("other") or "").split()) if reason == "other" else reason
        if (
            why := "Say why it is not a vendor of yours."
            if not reason
            else ownwords.text_fault(reason, 160, strict=False)
        ):
            raise HTTPException(400, why)
        vendors.put_aside(name, reason, seen, u.get("name", "user"), org)
    return RedirectResponse(VENDORS, status_code=303)


@router.post(VENDORS + "/none")
async def no_vendors(request: Request):
    """ "We have no vendors" is an answer. An empty list is not."""
    u, form = need(request, "register.edit"), await request.form()
    org = org_of(u)
    if vendors.every(org):
        raise HTTPException(409, "There are vendors in your list. Delete them first.")
    _uses(org, "" if form.get("undo") else "No", u)
    return RedirectResponse(VENDORS, status_code=303)


def _uses(org: str, said: str, u: dict) -> None:
    terms = storage.policy_get(org).get("vendor_terms") or {}
    if terms.get("uses_vendors", "") != said:
        storage.policy_save("vendor_terms", {**terms, "uses_vendors": said}, u.get("name", "user"), org)


def _vendor(request: Request, u: dict, v: dict, *, wrong=None, status=200, **more) -> HTMLResponse:
    org = org_of(u)
    vid = v.get("id", "")
    types = {
        **activity_form.labels(storage.custom_types(org)),
        **{c: type_name(c, {}) for c in v["gets"] if c.startswith("TEXT:")},
    }
    near, far = activity_form.split(types, v["gets"])
    return page(
        request,
        "vendor.html",
        title_of=activities.title,
        v=v,
        V=vendors,
        OPENS=ownwords.opens,
        types=types,
        near=near,
        far=far,
        other=register_names(org),
        missing=vendors.missing(v),
        problem=vendors.contract(v),
        used=[a for a in activities.every(org) if vid and vid in {x["id"] for x in a["vendors"]}],
        history=_history("vendor", vid, org, lambda b: vendors.told(b, types)) if vid else [],
        wrong=wrong or {},
        ro=not auth.can(u, "register.edit"),
        status_code=status,
        **more,
    )


@router.get(VENDORS + "/new", response_class=HTMLResponse)
def vendor_new(request: Request, name: str = ""):
    """name: a service that a scan saw. Only its name is known, and the person says the rest."""
    u = need(request, "register.edit")
    seen = {x["name"] for x in vendors.unlisted(seen_by_scans(u), vendors.every(org_of(u)), {})}
    return _vendor(request, u, vendors.named(name if name in seen else ""), from_scan=name in seen)


@router.post(VENDORS + "/new")
async def vendor_add(request: Request):
    u, form = need(request, "register.edit"), await request.form()
    org = org_of(u)
    v, wrong = vendors.read(form, vendors.named(""), activity_form.labels(storage.custom_types(org)))
    if (
        any(" ".join(x["name"].lower().split()) == v["name"].lower() for x in vendors.every(org))
        and "name" not in wrong
    ):
        wrong["name"] = "This vendor is in your list already"
    if wrong:
        return _vendor(request, u, v, wrong=wrong, status=400)
    vid = vendors.save(v, u.get("name", "user"), org)
    _uses(org, "Yes", u)
    return RedirectResponse(f"{VENDORS}/{vid}?saved=1", status_code=303)


def _the_vendor(org: str, vid: str) -> dict:
    v = vendors.one(vid, org)
    if not v:
        raise HTTPException(404, "This vendor is not in your list")
    return v


@router.get(VENDORS + "/{vid}", response_class=HTMLResponse)
def vendor_show(request: Request, vid: str):
    u = need(request, "register.view")
    return _vendor(request, u, _the_vendor(org_of(u), vid), saved=request.query_params.get("saved"))


@router.post(VENDORS + "/{vid}")
async def vendor_change(request: Request, vid: str):
    from .app import CHANGED

    u, form = need(request, "register.edit"), await request.form()
    org = org_of(u)
    now, seen = _the_vendor(org, vid), str(form.get("seen") or "")
    v, wrong = vendors.read(form, now, activity_form.labels(storage.custom_types(org)))
    if wrong:
        return _vendor(request, u, {**v, "mark": seen}, wrong=wrong, status=400)
    try:
        vendors.save(v, u.get("name", "user"), org, vid, seen)
    except storage.Changed:
        return _vendor(request, u, {**v, "mark": seen}, wrong={"": CHANGED}, status=409)
    return RedirectResponse(f"{VENDORS}/{vid}?saved=1", status_code=303)


@router.post(VENDORS + "/{vid}/delete")
def vendor_remove(request: Request, vid: str):
    u = need(request, "register.edit")
    _the_vendor(org_of(u), vid)
    vendors.delete(vid, u.get("name", "user"), org_of(u))
    return RedirectResponse(VENDORS, status_code=303)


# ---------------------------------------------------------------- notices
@router.get(NOTICES, response_class=HTMLResponse)
def notice_list(request: Request):
    u = need(request, "register.view")
    rows = notices.every(org_of(u))
    return page(
        request,
        "notices.html",
        rows=[{**n, "missing": notices.missing(n), "n": notices.counted(n)} for n in rows],
        ro=not auth.can(u, "register.edit"),
    )


def _notice(request: Request, u: dict, n: dict, *, wrong=None, status=200, **more) -> HTMLResponse:
    nid = n.get("id", "")
    return page(
        request,
        "notice.html",
        title_of=activities.title,
        n=n,
        N=notices,
        since=notices.since(),
        parts=notices.shown(n),
        missing=notices.missing(n),
        covers=[a for a in activities.every(org_of(u)) if nid and a.get("notice") == nid],
        history=_history("notice", nid, org_of(u), notices.told) if nid else [],
        wrong=wrong or {},
        ro=not auth.can(u, "register.edit"),
        status_code=status,
        **more,
    )


def _no_notice() -> dict:
    return {**dict.fromkeys(notices._PLAIN, ""), "answers": {}, "found": {}}


@router.get(NOTICES + "/new", response_class=HTMLResponse)
def notice_new(request: Request):
    return _notice(request, need(request, "register.edit"), _no_notice())


async def _file(form, wrong: dict) -> tuple[str, str, bytes] | None:
    """The uploaded file of a notice: a PDF, Word or text file up to 10 MB, like the documents of a duty."""
    from .app import _sniff

    up = form.get("file")
    if not up or not getattr(up, "filename", ""):
        return None
    data = await up.read(notices.MOST + 1)
    if len(data) > notices.MOST:
        wrong["file"] = "A file can have up to 10 MB"
    elif (media := _sniff(data, up.content_type or "")) not in notices.TYPES:
        wrong["file"] = "Choose a PDF, a Word file (.docx) or a text file"
    elif not data.strip():
        wrong["file"] = "This file is empty"
    else:
        return up.filename.replace("\\", "/").rsplit("/", 1)[-1], media, data
    return None


async def _save_notice(request: Request, nid: str = ""):
    from starlette.concurrency import run_in_threadpool

    from .app import CHANGED

    u, form = need(request, "register.edit"), await request.form()
    org, who = org_of(u), u.get("name", "user")
    now = notices.one(nid, org) if nid else _no_notice()
    if not now:
        raise HTTPException(404, "This notice is not in your list")
    n, wrong = notices.read(form, now)
    file, seen = await _file(form, wrong), str(form.get("seen") or "")
    if wrong:
        return _notice(request, u, {**n, "mark": seen}, wrong=wrong, status=400)
    try:
        nid = notices.save(n, who, org, nid, seen if nid else None, file)
    except storage.Changed:
        return _notice(request, u, {**n, "mark": seen}, wrong={"": CHANGED}, status=409)
    if file:
        notices.found(nid, await run_in_threadpool(notices.read_file, file[0], file[2], file[1]), org)
    return RedirectResponse(f"{NOTICES}/{nid}?saved=1", status_code=303)


@router.post(NOTICES + "/new")
async def notice_add(request: Request):
    return await _save_notice(request)


@router.get(NOTICES + "/{nid}", response_class=HTMLResponse)
def notice_show(request: Request, nid: str):
    u = need(request, "register.view")
    n = notices.one(nid, org_of(u))
    if not n:
        raise HTTPException(404, "This notice is not in your list")
    return _notice(request, u, n, saved=request.query_params.get("saved"))


@router.post(NOTICES + "/{nid}")
async def notice_change(request: Request, nid: str):
    return await _save_notice(request, nid)


@router.post(NOTICES + "/{nid}/read")
def notice_read(request: Request, nid: str):
    """Open the link of a notice once and read it. Only when a person presses the button."""
    import time

    from .web.deps import not_too_often, pool

    u = need(request, "register.edit")
    org = org_of(u)
    n = notices.one(nid, org)
    if not n or not n["link"]:
        raise HTTPException(404, "This notice has no link")
    if n["found"].get("state") == "reading" and time.time() - n["found"]["at"] < 120:
        return RedirectResponse(f"{NOTICES}/{nid}", status_code=303)
    not_too_often(request)
    notices.found(nid, {"state": "reading", "at": time.time(), "from": "link"}, org)
    pool().submit(lambda: notices.found(nid, notices.read_link(n["link"]), org))
    storage.audit(u.get("name", "user"), "notice.read", nid, n["name"][:120])
    return RedirectResponse(f"{NOTICES}/{nid}", status_code=303)


@router.get(NOTICES + "/{nid}/file")
def notice_file(request: Request, nid: str):
    u = need(request, "register.view")
    f = notices.file_of(nid, org_of(u))
    if not f:
        raise HTTPException(404, "This notice has no file")
    name = re.sub(r"[^\w .()-]+", "_", f[0], flags=re.ASCII) or "notice"
    return Response(
        f[2],
        media_type=f[1],
        headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff"},
    )


@router.post(NOTICES + "/{nid}/delete")
def notice_remove(request: Request, nid: str):
    u = need(request, "register.edit")
    try:
        notices.delete(nid, u.get("name", "user"), org_of(u))
    except storage.NotYours:
        raise HTTPException(404, "This notice is not in your list") from None
    return RedirectResponse(NOTICES, status_code=303)
