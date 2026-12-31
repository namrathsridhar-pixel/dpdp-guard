"""Step 1, Set up: the organisation profile (org_profile.py)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import org_profile, rulepack, storage
from .web.deps import need, org_of, page, user_of

router = APIRouter()


def _show(request: Request, p: dict, sections: dict, seen: str, wrong=None, status=200) -> HTMLResponse:
    org = org_of(user_of(request))
    names = {k: s["label"] for k, s in sorted(rulepack.load()["sectors"].items(), key=lambda x: x[1].get("order", 99))}
    if not p.get("name") and (name := storage.org_name(org)) != "My organisation":
        p = {**p, "name": name}
    saved = sections.get("_meta", {}).get("profile")
    return page(
        request,
        "profile.html",
        P=p,
        questions=org_profile.QUESTIONS,
        options={"sectors": names, "people": org_profile.PEOPLE},
        ask={a["fact"]: a["said"] for a in p.get("ask") or []},
        settle=[k for k in ("children", "guardian") if k in (p.get("open") or {})]
        if p.get("people") or p.get("old")
        else [],
        people=org_profile.PEOPLE,
        yn=org_profile.YN,
        large=list(org_profile.LARGE),
        progress=org_profile.progress(p),
        D=org_profile.duties({**sections, "profile": p}),
        abroad=[v["name"] for v in sections.get("processors") or [] if org_profile._outside(v)],
        wrong=wrong or {},
        seen=seen,
        by=saved,
        saved=request.query_params.get("saved"),
        status_code=status,
    )


@router.get("/profile", response_class=HTMLResponse)
def profile(request: Request):
    u = need(request, "register.view")
    sections = storage.policy_get(org_of(u))
    return _show(request, org_profile.of(sections), sections, sections["_meta"].get("profile", {}).get("v", ""))


@router.post("/profile/duties", response_class=HTMLResponse)
async def duties(request: Request):
    """What the answers on the page mean for the duties, before they are saved. Nothing is kept."""
    u = need(request, "register.view")
    sections = storage.policy_get(org_of(u))
    p, _ = org_profile.read(await request.form(), org_profile.of(sections))
    return page(request, "_duties.html", D=org_profile.duties({**sections, "profile": p}))


@router.post("/profile")
async def save(request: Request):
    from .app import CHANGED

    u = need(request, "profile.edit")
    org, form = org_of(u), await request.form()
    sections = storage.policy_get(org)
    p, wrong = org_profile.read(form, org_profile.of(sections))
    seen = str(form.get("seen") or "")
    if wrong:
        return _show(request, {k: v for k, v in p.items() if k not in wrong}, sections, seen, wrong, 400)
    parts: dict = {"profile": p}
    if p.get("vendors") == "no" and not sections.get(
        "processors"
    ):  # said here once: from now on the vendor list says it
        terms = sections.get("vendor_terms") or {}
        parts["vendor_terms"] = {**terms, "uses_vendors": "No"}
    try:
        storage.policy_save_all(parts, u.get("name", "user"), org, {"profile": seen})
    except storage.Changed:
        return _show(request, p, sections, seen, {"": CHANGED}, 409)
    if p.get("name"):
        storage.org_rename(org, p["name"])
    return RedirectResponse("/profile?saved=1", status_code=303)
