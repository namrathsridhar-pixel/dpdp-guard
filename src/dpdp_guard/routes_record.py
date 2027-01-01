"""What a person says about a table that a scan did not find any more: deleted on purpose, or we lost the right to read
it (specs/17). The answer stands beside the record, never in it, and counts for this absence only."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, record, storage

router = APIRouter()


@router.post("/scan/{scan_id}/table/missing")
def say_missing(
    request: Request,
    scan_id: str,
    table: str = Form(...),
    column: str = Form(""),
    said: str = Form(...),
    issue: str = Form(""),
):
    """said: deleted, lost, or withdraw to take the answer back. Only about something the latest scan did not find."""
    from . import app

    user = app._need(request, "finding.not_issue")
    row, org = app._done(scan_id, request), user.get("org_id", "default")
    if row.get("org_id", "default") != org:
        raise HTTPException(404, "Scan not found")
    if said not in ("deleted", "lost", "withdraw"):
        raise HTTPException(400, "Choose one of the two answers")
    here = (table, column)
    if said == "withdraw":
        if here not in {(a["table"], a["column"]) for a in storage.missing_said([scan_id]).get(scan_id, [])}:
            raise HTTPException(400, "There is no answer to take back")
    else:
        key = record.target(row)
        same = [
            s
            for s in storage.list_scans(1_000_000)
            if s.get("scan_type") != "public" and record.target(s) == key and auth.can_view_scan(user, s)
        ]
        history = record.entries(same)
        asked = {(m["table"], m["column"]) for g in record.gaps(history) for m in g.get("missing") or []}
        if not history or history[-1]["id"] != scan_id or here not in asked:
            raise HTTPException(400, "Choose a table that the latest scan did not find")
    storage.missing_save(scan_id, table, column, "" if said == "withdraw" else said, user["name"], org)
    if issue.isalnum():
        return RedirectResponse(f"/issues/{issue}", status_code=303)
    return RedirectResponse(
        f"/issues?system={row['source_id']}" if row.get("source_id") else "/issues", status_code=303
    )
