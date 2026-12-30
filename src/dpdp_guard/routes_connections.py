"""Connect an account at GitHub or GitLab, choose repositories there, and disconnect it (specs/19).

Making, replacing and removing: source.credentials. Seeing the list and choosing: source.manage. The list shows every
repository that the account can read, and the page says so."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import auth, connections, storage
from .connectors import repositories
from .connectors.repositories import Stopped

router = APIRouter()
MOST_AT_ONCE = 20


def _org(user: dict) -> str:
    return user.get("org_id", "default")


def _who(user: dict) -> str:
    return user.get("id") or user["name"]


def _said(user: dict, job):
    """The answer of job(), or our words for what stopped it."""
    try:
        return job()
    except connections.NotAllowed as e:
        may = auth.can(user, "settings.databases")
        text = str(e) + ("" if may else " Ask an Admin or Engineer to allow it.")
        return JSONResponse({"detail": text, "host": e.server, "may_allow": may}, 400)
    except Stopped as e:
        return JSONResponse({"detail": e.text, "state": e.state or ("reconnect" if e.ended else "")}, 400)


def _mine(user: dict, cid: str) -> dict:
    row = storage.connection(cid, _org(user))
    if not row or row["state"] == "off":
        raise HTTPException(404, "No such connection")
    return row


@router.post("/connections/token")
def with_token(request: Request, provider: str = Form(""), server: str = Form(""), token: str = Form("")):
    from . import app

    user = app._need(request, "source.credentials")
    return _said(
        user, lambda: connections.connect(_org(user), provider, server, token, "token", user["name"]) | {"state": "ok"}
    )


@router.post("/connections/sign-in")
def sign_in(request: Request, provider: str = Form(""), server: str = Form("")):
    from . import app

    user = app._need(request, "source.credentials")
    return _said(user, lambda: connections.begin(_org(user), _who(user), provider, server, user["name"]))


@router.post("/connections/sign-in/check")
def sign_in_check(request: Request, key: str = Form("")):
    from . import app

    user = app._need(request, "source.credentials")
    return _said(user, lambda: connections.check(_org(user), _who(user), key))


@router.get("/connections/{cid}/repositories")
def list_repositories(request: Request, cid: str):
    from . import app

    user = app._need(request, "source.manage")
    _mine(user, cid)
    return _said(user, lambda: connections.repositories_of(cid, _org(user)))


@router.get("/connections/{cid}/branches")
def list_branches(request: Request, cid: str, repository: str = ""):
    from . import app

    user = app._need(request, "source.manage")
    _mine(user, cid)
    return _said(user, lambda: connections.branches_of(cid, _org(user), repository))


@router.post("/connections/{cid}/disconnect")
def disconnect(request: Request, cid: str):
    from . import app

    user = app._need(request, "source.credentials")
    _mine(user, cid)
    return connections.disconnect(cid, _org(user), user["name"])


def _picked(service, text: str) -> list[tuple[str, str]]:
    """[(repository, branch)] from the page. An empty branch is the main branch of the repository."""
    try:
        got = json.loads(text or "[]")
        out = {str(x["name"]): str(x.get("branch") or "") for x in got}
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(400, "The list of repositories did not arrive. Choose them again.") from None
    if not out:
        raise HTTPException(400, "Choose at least one repository.")
    if len(out) > MOST_AT_ONCE:
        raise HTTPException(400, f"Choose at most {MOST_AT_ONCE} repositories at a time.")
    if any(not service.path.fullmatch(n) or (b and not repositories.branch_ok(b)) for n, b in out.items()):
        raise HTTPException(400, "The list of repositories did not arrive. Choose them again.")
    return list(out.items())


@router.post("/connections/{cid}/scan")
async def scan(request: Request, cid: str):
    """One scan for each chosen repository. "Owned by our organisation" makes a saved source of each."""
    from . import app

    user = app._need(request, "source.manage")
    row, form = _mine(user, cid), await request.form()
    service = repositories.service(row["provider"])
    picked, mode = _picked(service, str(form.get("repositories") or "")), app.modes_normalise(form.get("scan_mode"))
    if row["state"] != "ok":
        raise HTTPException(400, repositories.ENDED)
    off = app._left_out("repo", str(form.get("scoped") or ""), [str(x) for x in form.getlist("check")])
    owned = form.get("scan_type") == "org"
    kinds = {b: connections.branch_to_keep(b) for _n, b in picked if b}
    if owned and (kind := next((k for k in kinds.values() if k), "")):
        raise HTTPException(
            400,
            f"The name of a branch looks like it holds personal data ({kind}). We do not save such a name. "
            "Rename the branch, or scan it without saving it as a source.",
        )
    for _ in picked:
        if not owned and app._rate_limited(request.client.host if request.client else "?"):
            raise HTTPException(429, f"Rate limit: {app.RATE} scans per hour")
    if owned:
        ids = _saved(app, user, cid, row, picked, mode, off)
    else:
        ids = [once(app, user, cid, f"https://{row['server']}/{n}", b, mode, off) for n, b in picked]
    return RedirectResponse(f"/scan/{ids[0]}" if len(ids) == 1 else "/history", status_code=303)


def _saved(app, user, cid, row, picked, mode, off) -> list[str]:
    have = {
        (s["target"], s["settings"].get("connection", ""), s["settings"].get("branch", "")): s
        for s in storage.list_sources(_org(user))
        if s["kind"] == "repo"
    }
    sources = []
    for name, branch in picked:
        target = f"https://{row['server']}/{name}"
        src = have.get((target, cid, branch))
        if not src:
            settings = {"connection": cid} | ({"branch": branch} if branch else {})
            title = name + (f" ({branch})" if branch else "")
            sid = storage.save_source(None, "repo", title[:80], target, settings, user["name"])
            src = storage.get_source(sid, _org(user))
        sources.append(src)
    try:
        return app.launch(user, sources, mode=mode, left_out=off)
    except app.RunRefused as e:
        raise HTTPException(e.code, str(e)) from None


def once(app, user, cid, url, branch, mode, off, kind="run", parent="") -> str:
    """A check that is not saved as a source. The secret stays in the connection: the scan never holds a copy."""
    from . import scope

    hidden = bool(branch and connections.branch_to_keep(branch))
    label = url + (f" · {branch}" if branch and not hidden else "")
    dup = storage.get_scan(storage.running_scan("", label) or "")
    if (
        dup
        and not hidden
        and auth.can_view_scan(user, dup)
        and (dup.get("scan_mode"), dup.get("left_out") or "") == (mode, ",".join(off))
    ):
        return dup["id"]
    scan_id = uuid.uuid4().hex[:10]
    kept = {"connection": cid} | ({"branch_hidden": True} if hidden else {"branch": branch} if branch else {})
    storage.create_scan(
        scan_id,
        url,
        "",
        label,
        run_kind=kind,
        parent_id=parent,
        initiated_by=user.get("id") or "",
        initiator=user["name"],
        scan_type="public",
        scan_mode=mode,
        config_version=json.dumps(kept),
        left_out=",".join(scope.parse(",".join(off))) if off else "",
    )
    storage.audit(user["name"], "scan.start", label, f"{kind} · through a connected account, mode {mode}")
    app.POOL.submit(app._work_connected, scan_id, cid, _org(user), url, branch, mode)
    return scan_id


def again(app, user, row: dict, kind: str) -> str:
    """Run a check once more that was not saved as a source."""
    kept = json.loads(row["config_version"])
    if kept.get("branch_hidden"):
        raise HTTPException(409, "The name of this branch was not kept. Choose the repository again on the first page.")
    if not storage.connection(kept["connection"], _org(user)):
        raise HTTPException(409, repositories.ENDED)
    off = [x for x in (row.get("left_out") or "").split(",") if x]
    mode = row.get("scan_mode") or "standard"
    return once(app, user, kept["connection"], row["repo_url"], kept.get("branch", ""), mode, off, kind, row["id"])


# ---------------------------------------------------------------- the list of allowed code servers
@router.post("/settings/code-servers")
def allow_server(request: Request, host: str = Form(""), note: str = Form("")):
    from . import app

    user = app._need(request, "settings.databases")
    server = repositories.server_of(host)
    if not server:
        return RedirectResponse("/settings/databases?error=code#code", status_code=303)
    storage.add_code_host(server, note.strip()[:200], user["name"])
    return RedirectResponse("/settings/databases#code", status_code=303)


@router.post("/settings/code-servers/remove")
def remove_server(request: Request, host: str = Form("")):
    from . import app

    user = app._need(request, "settings.databases")
    storage.remove_code_host(host.strip().lower(), user["name"])
    return RedirectResponse("/settings/databases#code", status_code=303)
