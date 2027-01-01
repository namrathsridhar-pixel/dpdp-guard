"""Step 2, Record: the data register with its activities, and the older entries that become activities."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import activities, activity_form, auth, issues, org_profile, policy, records, storage, vendors
from .web.deps import need, org_of, page

router = APIRouter()
LIST, OLDER = "/records/register", "/records/register/older"


# ---------------------------------------------------------------- what the pages show beside the answers
def seen_by_scans(user: dict) -> list[dict]:
    """What the last scan of each system found: [{"id", "name", "kind", "types": {type: [where]}, "services": {name: where}}].
    Types and names of services only."""
    from . import app, steps

    out = []
    for s in steps.systems(app._visible_sources(user)):
        x = (issues.of_scan(s["last"]) if s["last"] else None) or {}
        types: dict[str, list] = {}
        for k, at in (x.get("types") or {}).items():
            for c in k.split("|"):
                types.setdefault(c, []).extend(at if isinstance(at, list) else [])
        out.append(
            {"id": s["id"], "name": s["name"], "kind": s["kind"], "types": types, "services": x.get("services") or {}}
        )
    return out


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
        "notices": [],
        "sectors": profile.get("sectors") or [],
        "who": {k: v for k, v in org_profile.PEOPLE.items() if k in (profile.get("people") or [])}
        or org_profile.PEOPLE,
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
    found: dict[str, list[str]] = {}  # what the scans of its systems hold comes first
    for s in x["systems"]:
        if s["id"] in a["systems"] or not a["systems"]:
            for c in s["types"]:
                if c in x["types"]:
                    found.setdefault(c, []).append(s["name"])
    return page(
        request,
        "activity.html",
        a=a,
        x=x,
        F=activity_form,
        who={**x["who"], **{p: org_profile.PEOPLE[p] for p in a["people"] if p in org_profile.PEOPLE}},
        found=found,
        chosen=chosen,
        types={**x["types"], **{c: type_name(c, x["types"]) for c in chosen}},
        other=register_names(org),
        basis=activity_form.basis_choices(),
        picked=activity_form.basis_key(a),
        old=old,
        old_names=activity_form.old_names(a, x["vendors"]),
        missing=activities.missing(a),
        wrong=wrong or {},
        said=activities.said,
        history=records.history("activity", a["id"], org, 10) if a.get("id") else [],
        ro=not auth.can(u, "register.edit"),
        status_code=status,
        **more,
    )


def type_name(category: str, labels: dict[str, str]) -> str:
    from . import register

    return register.name_of(category, labels)


def register_names(org: str) -> dict[str, str]:
    """{type: its other names}, for the search in the list of types."""
    from . import register

    return {k: " ".join(v) for k, v in register.other_names(storage.custom_types(org)).items()}


# ---------------------------------------------------------------- older entries
@router.get(OLDER, response_class=HTMLResponse)
def older(request: Request):
    """The older entries of the register as proposals. Nothing counts before a person has looked at it."""
    u = need(request, "register.view")
    org = org_of(u)
    labels, gone = activity_form.labels(storage.custom_types(org)), activities.moved(org)
    rows = storage.register_rows(org, old=True)
    names = {a["id"]: a["name"] for a in activities.every(org)}
    done = [
        {**r, "moved": gone[r["id"]], "into": names.get(gone[r["id"]]["activity_id"], "")}
        for r in rows
        if r["id"] in gone
    ]
    return page(
        request,
        "older.html",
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
        return _form(request, u, a, x, old=old, wrong=wrong, status=400)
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
        a = activity_form.empty(systems=[system], data=[activity_form.item(c) for c in s["types"] if c in x["types"]])
    return _form(request, u, a, x, suggested=bool(typical and a["name"]), taken=(s or {}).get("name", ""))


@router.post(LIST + "/new")
async def add(request: Request):
    u, form = need(request, "register.edit"), await request.form()
    org, x = org_of(u), around(u)
    a, wrong = activity_form.read(form, activity_form.empty(), _known(x, org))
    if wrong:
        return _form(request, u, a, x, wrong=wrong, status=400)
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
        return _form(request, u, {**a, "mark": seen}, x, wrong=wrong, status=400)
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
