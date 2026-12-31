"""The pages of the guided view (lead.py). Each change goes through the function that the classic page uses."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import lead, policy, storage


def _switched_on():
    if not lead.offered():
        raise HTTPException(404)


router = APIRouter(dependencies=[Depends(_switched_on)])


@router.get("/view/{name}")
def choose_view(name: str):
    """Switch between the guided and the classic view, for this person only."""
    if name not in ("guided", "classic"):
        raise HTTPException(404)
    r = RedirectResponse("/home", status_code=303)
    r.set_cookie(lead.COOKIE, name, max_age=365 * 86400, httponly=True, samesite="lax")
    return r


def _entries(user) -> list[dict]:
    from . import findings
    from .app import _points, _reviewed
    from .routes_journey import _latest

    out = []
    for x in _latest(user, 1):
        row = x["runs"][0]
        report, summary = _reviewed(row), None
        points = _points(row)
        if points.get("legacy"):  # judged by older rules: its page asks for a new scan, and so does this view
            out.append({"source": x["source"], "scan": row, "old": True, "report": {}, "summary": None, "again": {}})
            continue
        summary = findings.build(report, points)
        again = storage.place_checks(row["id"], user.get("org_id", "default"))
        out.append({"source": x["source"], "scan": row, "report": report, "summary": summary, "again": again})
    return out


def _single(user) -> list[dict]:
    """The newest finished checks that belong to no source of the organisation. Their problems are not in "Fix", so the
    pages name them: else a person who has just uploaded a file would read that there is nothing to fix."""
    from .app import _my_scans

    return [s for s in _my_scans(user, 20) if s["status"] == "done" and not s.get("source_id")][:3]


def home(request: Request, user) -> HTMLResponse:
    from .app import _my_scans, page

    entries = _entries(user)
    todo = lead.problems(entries)
    fixed = sum(a.get("status") == "fixed" for e in entries for a in e["again"].values())
    running = [s for s in _my_scans(user, 20) if s["status"] not in ("done", "error")]
    return page(
        request,
        "lead_home.html",
        todo=todo,
        fixed=fixed,
        away=lead.away(entries, storage.missing_said([e["scan"]["id"] for e in entries])),
        sources=len(entries),
        running=running[:3],
        single=_single(user),
        old=[e for e in entries if e.get("old")],
    )


@router.get("/scan-new", response_class=HTMLResponse)
def new_scan(request: Request, kind: str = "", own: int = 0):
    """The form for a new scan, whatever view is chosen. own: the person said that the target is theirs."""
    from .app import _home

    form = {"mode": kind} if kind in ("website", "repo", "database", "files") else {}
    return _home(request, form={**form, **({"scan_type": "org"} if own else {})} or None)


@router.get("/fix", response_class=HTMLResponse)
def fix_page(request: Request, at: str = "", done: str = ""):
    from .app import _need, page

    u = _need(request, "register.view")
    entries = _entries(u)
    todo = lead.problems(entries)
    i = next((k for k, p in enumerate(todo) if p["id"] == at), 0)
    second = None
    if done:  # a second look has just ended: what it saw
        sid, _, key = done.partition(":")
        e = next((e for e in entries if e["scan"]["id"] == sid), None)
        second = (e or {"again": {}})["again"].get(key) and {**e["again"][key], "id": done}  # type: ignore[index]
    p = todo[i] if todo else None
    return page(
        request,
        "lead_fix.html",
        todo=todo,
        p=p,
        i=i,
        x=lead.explained(p) if p else None,
        second=second,
        sources=len(entries),
        single=_single(u),
    )


@router.post("/fix/check")
def check_again(request: Request, scan_id: str = Form(...), place: str = Form(...)):
    """Read one place again, exactly as its own page does, and come back here."""
    from .routes_places import check_again as look

    look(request, scan_id, place)
    at = quote(f"{scan_id}:{place}")
    return RedirectResponse(f"/fix?at={at}&done={at}", status_code=303)


@router.get("/prove", response_class=HTMLResponse)
def prove_page(request: Request):
    from .app import _need, _readiness, page

    u = _need(request, "register.view")
    try:
        entries, _, R = _readiness(u)
    except Exception:  # a broken historical report must never take the page down
        entries, R = [], None
    open_, n = lead.questions(policy.upgraded(storage.policy_get(u.get("org_id", "default"))))
    return page(request, "lead_prove.html", R=R, sources=len(entries), open=len(open_), asked=n)


@router.get("/ask", response_class=HTMLResponse)
def ask_page(request: Request, skip: int = 0, said: str = "", g: int = 0):
    from .app import _need, page

    u = _need(request, "register.view")
    profile = policy.upgraded(storage.policy_get(u.get("org_id", "default")))
    open_, n = lead.questions(profile)
    k = min(max(0, skip), max(0, len(open_) - 1))
    q = open_[k] if open_ else None
    return page(
        request,
        "lead_ask.html",
        q=q,
        why=lead.why(q) if q else None,
        skip=k,
        left=len(open_),
        asked=n,
        said=said if said in policy.YN else "",
        was_gap=bool(g),  # the question before this one was about a duty
        duty=bool(q) and lead.gap(profile, q),
    )


@router.post("/ask")
def answer(request: Request, key: str = Form(...), value: str = Form(...), skip: int = Form(0)):
    """Save one answer. It is kept, checked and logged like an answer in the full questionnaire."""
    from .app import _need

    u = _need(request, "register.edit")
    org = u.get("org_id", "default")
    profile = policy.upgraded(storage.policy_get(org))
    new, q = lead.answered(profile, key, value), next((q for q in lead.questions(profile)[0] if q["key"] == key), None)
    if not new or not q:
        raise HTTPException(400, "Choose Yes, No or Not sure for an open question")
    duty = int(lead.gap(profile, q))
    storage.policy_save(new[0], new[1], u.get("name", "user"), org)
    return RedirectResponse(f"/ask?skip={max(0, skip)}&said={quote(value)}&g={duty}", status_code=303)
