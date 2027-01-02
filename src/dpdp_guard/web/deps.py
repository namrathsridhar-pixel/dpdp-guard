"""What every page file needs from the app: who asks, what they may do, and how a page is drawn. The app is looked up when a
page is asked for, because the app itself imports the page files."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import steps, storage


def user_of(request: Request) -> dict:
    from ..app import _user

    return _user(request)


def need(request: Request, permission: str) -> dict:
    """The person, or a refusal in words."""
    from ..app import _need

    return _need(request, permission)


def page(request: Request, name: str, **ctx: Any) -> HTMLResponse:
    from ..app import page as draw

    return draw(request, name, **ctx)


def org_of(user: dict) -> str:
    return user.get("org_id", "default")


def reviewed(row: dict) -> dict:
    """The report of a scan with the decisions of reviewers beside it."""
    from ..app import _reviewed

    return _reviewed(row)


_KEPT: dict[str, tuple] = {}  # person: (state of the data, what the page of the organisation shows)


def organisation(request: Request) -> dict:
    """The five steps and everything beside them (steps.of), worked out again only after something was written."""
    from ..app import _visible_sources

    u = user_of(request)
    who = json.dumps([u.get(k) for k in ("id", "name", "roles", "grants", "org_id")], default=str, sort_keys=True)
    now = (*storage.state_of_data(), date.today())
    kept = _KEPT.get(who)
    if not kept or kept[0] != now:
        said = steps.of(u, _visible_sources(u))
        now = (*storage.state_of_data(), date.today())  # reading an issue for the first time notes the day
        if len(_KEPT) > 200:
            _KEPT.clear()
        kept = _KEPT[who] = (now, said)
    return kept[1]


# ---------------------------------------------------------------- what runs in the background
def pool():
    from .. import app

    return app.POOL


def stops() -> dict:
    """The events that end a running scan: {scan id: event}."""
    from .. import app

    return app.STOPS


def log_activity(scan_id: str, kind: str, text: str) -> None:
    from ..app import _log_activity

    _log_activity(scan_id, kind, text)


def not_too_often(request: Request) -> None:
    from ..app import RATE, _rate_limited

    if _rate_limited(request.client.host if request.client else "?"):
        raise HTTPException(429, f"Rate limit: {RATE} scans per hour")


def progress(request: Request, row: dict) -> HTMLResponse:
    """The page of a scan that still runs, or that could not finish."""
    from ..app import _steps, _targets, plain_words, progress_pct, step_shown

    return page(
        request,
        "progress.html",
        frame="_front.html" if row.get("scan_type") == "public" else "_base.html",
        job=row,
        scan_id=row["id"],
        percent=progress_pct(row),
        at=step_shown(row),
        steps=_steps(row),
        targets=_targets(row),
        gaps={k: {"gap": v["gap"], "maybe": (v.get("maybe") or {}).get("gap")} for k, v in plain_words().items()},
    )


def saved_system(request: Request, row: dict) -> dict | None:
    """The system of the organisation with the same address, if this person may see it. Only for a line and a link."""
    from ..app import _visible_sources
    from .targets import match_source

    u, kind = user_of(request), "repo" if row.get("repo_url") else "website"
    if row.get("db_label"):
        return None
    src = match_source(kind, row.get("repo_url") or "", row.get("site_url") or "", org_of(u))
    return src if src and any(s["id"] == src["id"] for s in _visible_sources(u)) else None
