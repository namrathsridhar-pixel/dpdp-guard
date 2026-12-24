"""Answers about the tables and columns of a saved database or folder (specs/16-every-column.md, stage C1).

A question is asked per table, never per column, and tables that look like things share one list per database. An
answer is kept for the saved source and reused at its next scan while the table or column has not changed; then it is
asked again. Only names, the answer, a short reason and fingerprints (types and value shapes in words) are kept."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import auth, file_source, places_files, storage
from .scanners import linkage

router = APIRouter()
ANSWERS = {"about": "about", "not": "not", "clear": "cleared"}


def _personal_value(text: str) -> bool:
    """True when a reason holds a person's identifier or contact (refused, so the audit log never keeps one)."""
    from .validators import detect_all

    return any(certain for *_rest, certain in detect_all(text))


def _place(request: Request, scan_id: str):
    """(user, inventory, saved source, organisation) for a scan the person may open, of a saved database or folder."""
    from .app import _need

    user = _need(request, "register.edit")
    row = storage.get_scan(scan_id)
    org = user.get("org_id", "default")
    if not row or not auth.can_view_scan(user, row):
        raise HTTPException(404, "Scan not found")
    sid = row.get("source_id")
    if not sid:
        raise HTTPException(
            400,
            places_files.words()["answers_once"]
            if file_source.is_files(row.get("db_label"))
            else "Answers are kept for your organisation's own saved databases. This scan was an external check.",
        )
    src = storage.get_source(sid, org)
    if not src:
        raise HTTPException(404, "Scan not found")  # another organisation's source: never say more
    if src.get("kind") not in ("database", "files"):
        raise HTTPException(400, "Answers about tables and columns are for databases and files")
    inv = ((row.get("report") or {}).get("inventory") or {}).get("database") or {}
    return user, inv, src, org


@router.post("/scan/{scan_id}/columns/answer")
def answer_columns(
    request: Request,
    scan_id: str,
    kind: str = Form(...),
    answer: str = Form(...),
    table: str = Form(""),
    column: str = Form(""),
    reason: str = Form(""),
    pick: list[str] = Form([]),
):
    """One answer: a table (about people or not), the list of tables that look like things (all at once), one column,
    or the record dates of this source."""
    user, inv, src, org = _place(request, scan_id)
    sid = src["id"]
    if answer not in ANSWERS:
        raise HTTPException(400, "Choose about people, not about people, or clear the answer")
    reason = " ".join(reason.split())[:200]
    if reason and _personal_value(reason):
        raise HTTPException(400, "Do not type personal details in the reason: name the kind of data instead.")
    actor = user.get("name") or user.get("email") or "a person"
    questions = inv.get("questions") or []
    saved = 0
    if kind == "bulk":
        q = next((q for q in questions if q["kind"] == "bulk"), None)
        if not q:
            raise HTTPException(400, "This scan has no list of tables that look like things")
        for t in [table] if table else q["tables"]:
            if t not in q["fingerprints"]:
                raise HTTPException(400, "That table is not in the list")
            why = reason or ("confirmed in the list of tables that look like things" if answer == "not" else "")
            storage.column_answer_save(sid, t, None, ANSWERS[answer], why, q["fingerprints"][t], actor, org)
            saved += 1
    elif kind == "table":
        cols = [(c["column"], c.get("data_type") or "") for c in inv.get("columns") or [] if c["table"] == table]
        if not cols:
            raise HTTPException(400, "That table is not in this scan")
        storage.column_answer_save(
            sid, table, None, ANSWERS[answer], reason, linkage.table_fingerprint(cols), actor, org
        )
        saved = 1
    elif kind == "column":
        c = next((c for c in inv.get("columns") or [] if c["table"] == table and c["column"] == column), None)
        if not c:
            raise HTTPException(400, "That column is not in this scan")
        storage.column_answer_save(sid, table, column, ANSWERS[answer], reason, c.get("fingerprint", ""), actor, org)
        saved = 1
    elif kind == "similar":  # the columns a person ticked, out of those that look like one already answered
        given = storage.column_answers(sid, org)
        offered = next(
            (
                s
                for s in linkage.suggestions(inv.get("columns") or [], given)
                if (s["table"], s["column"], ANSWERS[answer]) == (table, column, s["answer"])
            ),
            None,
        )
        ticked = {tuple(p.split("::", 1)) for p in pick if "::" in p}
        if not offered or not ticked or not ticked <= {(c["table"], c["column"]) for c in offered["columns"]}:
            raise HTTPException(400, "Tick at least one of the columns that look the same")
        prints = {(c["table"], c["column"]): c.get("fingerprint", "") for c in inv.get("columns") or []}
        for t, c in sorted(ticked):
            why = f"the same answer as {table}.{column}"
            storage.column_answer_save(sid, t, c, ANSWERS[answer], why, prints[(t, c)], actor, org)
            saved += 1
    elif kind == "record_dates":
        storage.column_answer_save(sid, "*record_dates", None, ANSWERS[answer], reason, "", actor, org)
        saved = 1
    else:
        raise HTTPException(400, "Unknown kind of answer")
    if "application/json" in request.headers.get("accept", ""):
        return {"saved": saved, "used_from": f"the next scan of {src['name']}"}
    return RedirectResponse(f"/scan/{scan_id}#evidence", status_code=303)


@router.get("/sources/{source_id}/column-answers")
def column_answers(request: Request, source_id: str):
    """The answers that count now for a saved database, and how many were given in all (names only)."""
    from .app import _need

    user = _need(request, "register.view")
    org = user.get("org_id", "default")
    if not storage.get_source(source_id, org):
        raise HTTPException(404, "Source not found")
    return {
        "answers": storage.column_answers(source_id, org),
        "given": len(storage.column_answer_history(source_id, org)),
    }
