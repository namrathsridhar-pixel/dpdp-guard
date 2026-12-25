"""Two pages about the whole organisation: the journey of each kind of data, and what is new. Read only."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from . import journey, record, storage

router = APIRouter()


def _latest(user, scans: int) -> list[dict]:
    """The newest finished scans of each switched-on source this person may see: [{source, runs: [row with report]}]."""
    from .app import _visible_sources

    out = []
    for src in _visible_sources(user):
        if not src.get("enabled", 1):
            continue
        runs: list[dict] = []
        for r in storage.scans_for_source(src["id"], 30):
            if r["status"] == "done" and len(runs) < scans:
                row = storage.get_scan(r["id"])
                if row and isinstance(row.get("report"), dict) and (row.get("scan_type") or "org") != "public":
                    runs.append(row)
        if runs:
            out.append({"source": src, "runs": runs})
    return out


@router.get("/journey", response_class=HTMLResponse)
def journey_page(request: Request, type: str = ""):
    from .app import _need, _reviewed, page

    u = _need(request, "register.view")
    entries = [{"source": x["source"], "scan": x["runs"][0], "report": _reviewed(x["runs"][0])} for x in _latest(u, 1)]
    J = journey.journeys(entries, storage.custom_types(u.get("org_id", "default")))
    chosen = next((t for t in J["types"] if t["key"] == type), J["types"][0] if J["types"] else None)
    return page(request, "journey.html", J=J, t=chosen, sources=len(entries))


@router.get("/whats-new", response_class=HTMLResponse)
def news_page(request: Request):
    from .app import _need, page

    u = _need(request, "register.view")
    own, rows = storage.custom_types(u.get("org_id", "default")), []
    for x in _latest(u, 2):
        now, before = x["runs"][0], x["runs"][1] if len(x["runs"]) > 1 else None
        N = journey.news(before and before["report"], now["report"], own)
        rows.append(
            {
                "source": x["source"],
                "scan": now,
                "at": record.day(now["created_at"]),
                "since": before and record.day(before["created_at"]),
                **N,
            }
        )
    rows.sort(key=lambda r: (-r["count"], bool(r["first"]), r["source"]["name"].lower()))
    return page(request, "whats_new.html", rows=rows, total=sum(r["count"] for r in rows))
