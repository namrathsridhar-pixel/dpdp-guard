"""Every address of the older pages leads to the page that took its place (303). A saved link keeps its filters; what
follows a # stays in the browser and needs nothing here. Only addresses of pages: forms and downloads kept theirs."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

router = APIRouter()


def _to(path: str, request: Request | None = None, **more: str) -> RedirectResponse:
    kept = {**(dict(request.query_params) if request else {}), **more}
    return RedirectResponse(path + (f"?{urlencode(kept)}" if kept else ""), status_code=303)


@router.get("/setup")
def setup():
    return _to("/profile")


@router.get("/policy")
def questionnaire(request: Request, step: str = ""):
    return _to("/profile") if step == "organisation" else _to("/records/policies", request)


@router.get("/register")
def data_register(request: Request):
    return _to("/records/register", request)


@router.get("/sources")
def sources(request: Request):
    return _to("/systems", request)


@router.get("/sources/{sid}")
def source(request: Request, sid: str):
    return _to(f"/systems/{sid}", request)


@router.get("/settings/databases")
def servers(request: Request):
    return _to("/systems/servers", request)


@router.get("/history")
def history(source: str = "", view: str = "", status: str = ""):
    """The scans of one system are on its page; fixed problems are in the list of issues."""
    if source and source != "none" and view != "gaps":
        return _to(f"/systems/{source}")
    more = {"system": source} if source and source != "none" else {}
    return _to("/issues", **more, **({"show": "closed"} if status == "fixed" else {}))


@router.get("/readiness")
@router.get("/controls")
def duties():
    return _to("/prove")


@router.get("/cases")
def cases(request: Request):
    return _to("/requests", request)


@router.get("/cases/{cid}")
def case(cid: str):
    return _to(f"/requests/{cid}")


@router.get("/whats-new")
def news():
    return _to("/issues")


@router.get("/fix")
def fix_list():
    return _to("/issues", show="fix")


@router.get("/ask")
def questions():
    return _to("/issues", show="review")


@router.get("/journey")
@router.get("/scan-new")
def places_and_scans():
    return _to("/systems")


@router.get("/view/{name}")
def view(name: str):
    return _to("/home")
