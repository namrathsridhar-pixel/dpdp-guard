"""The pages of the quick check: /quick (what to check), /quick/<id> (the result) and /quick/<id>/issue/<no>."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import auth, file_source, modes, result, storage
from ..web import deps, targets
from . import check

router = APIRouter()
MODES = ("standard", "quick")  # In-depth is for the systems of the organisation


def _row(request: Request, scan_id: str) -> dict:
    """The quick check, if this person started it. Every other one answers 404: nobody learns that it exists."""
    row = storage.get_scan(scan_id)
    if not row or row.get("scan_type") != "public" or not auth.can_view_scan(deps.user_of(request), row):
        raise HTTPException(404, "This quick check is not there. Results are deleted after 30 days.")
    return row


def _form(request: Request, kind: str, form=None, errors=None, status=200) -> HTMLResponse:
    u = deps.need(request, "scan.public_check")
    return deps.page(
        request,
        "quick.html",
        kind=kind if kind in check.KINDS else "website",
        form=form or {},
        errors=errors or {},
        mine=check.mine(u),
        idem=uuid.uuid4().hex,
        limit=file_source.upload_limit(),
        most=file_source.UPLOAD_FILES,
        times=modes.WEB_TIME,
        status_code=status,
    )


@router.get("/quick", response_class=HTMLResponse)
def ask(request: Request, kind: str = "website"):
    return _form(request, kind)


@router.post("/quick")
def start(
    request: Request,
    kind: str = Form(...),
    url: str = Form(""),
    mode: str = Form("standard"),
    notice_url: str = Form(""),
    exclude_paths: str = Form(""),
    idem: str = Form(""),
):
    u = deps.need(request, "scan.public_check")
    if kind not in ("website", "repo"):
        raise HTTPException(400, "Choose what you want to check")
    url, mode = url.strip(), mode if mode in MODES else "standard"
    sent = {"scan_mode": mode, "notice_url": notice_url, "exclude_paths": exclude_paths}
    settings, wrong = targets.website_settings(sent) if kind == "website" else ({}, {})
    if kind == "website":
        fault = targets.website_url_error(url) if url else "Enter the address of the website, for example example.com"
    else:
        fault = targets.repo_url_error(url) if url else "Enter the address of the repository"
    if fault:
        wrong["url"] = fault
    if wrong:
        keep = {"url": url, "mode": mode, "notice_url": notice_url, "exclude_paths": exclude_paths}
        for k in wrong:  # an address with a password or a query string is not sent back
            if any(c in keep.get(k, "") for c in "?@#"):
                keep[k] = ""
        return _form(request, kind, keep, wrong, 400)
    if prior := storage.scan_by_idem(idem[:64]):  # the same form again (double click or a browser that tries again)
        return RedirectResponse(f"/quick/{prior}", status_code=303)
    deps.not_too_often(request)
    if kind == "website":
        from ..scanners.website import prepare_url

        scan_id = check.address(u, site=prepare_url(url), mode=mode, settings=settings, idem=idem[:64])
    else:
        scan_id = check.address(u, repo=url, mode=mode, idem=idem[:64])
    return RedirectResponse(f"/quick/{scan_id}", status_code=303)


@router.post("/quick/file")
async def start_file(request: Request):
    """The form is read here and not by the framework, so that the size limit counts while the files arrive and nothing of
    them is written to a disk."""
    u = deps.need(request, "scan.public_check")
    try:
        form, upload = await file_source.receive(request)
    except file_source.Refused as e:
        return await run_in_threadpool(_form, request, "file", None, {"files": str(e)}, e.code)
    try:
        return await run_in_threadpool(_start_file, request, u, form, upload)
    finally:
        if not upload.queued:  # refused, sent twice, or an error: no job will close it
            upload.close()


def _start_file(request: Request, user: dict, form, upload):
    get = lambda k: form.get(k) if isinstance(form.get(k), str) else ""
    mode, idem = get("mode") if get("mode") in MODES else "standard", get("idem")[:64]
    fault = "Choose at least one file" if not upload.files else ""
    if not fault and not any(f.seek(0, 2) for _, f in upload.files):
        fault = "Every file you chose is empty"
    if fault:
        return _form(request, "file", {"mode": mode}, {"files": fault}, 400)
    if prior := storage.scan_by_idem(idem):
        return RedirectResponse(f"/quick/{prior}", status_code=303)
    deps.not_too_often(request)
    return RedirectResponse(f"/quick/{check.files(user, upload, mode, idem)}", status_code=303)


@router.get("/quick/{scan_id}", response_class=HTMLResponse)
def show(request: Request, scan_id: str):
    row = _row(request, scan_id)
    if row["status"] != "done":
        return deps.progress(request, row)
    r, kind = row["report"], check.kind_of(row)
    state = (r.get("meta") or {}).get("run_state")
    return deps.page(
        request,
        "quick_result.html",
        row=row,
        r=r,
        kind=kind,
        failed=state == "failed",
        partly=state not in ("complete", "failed"),
        numbers=result.numbers(r),
        rows=result.rows(r),
        checks=result.checks(r),
        ours=deps.saved_system(request, row),
    )


@router.get("/quick/{scan_id}/issue/{no}", response_class=HTMLResponse)
def issue(request: Request, scan_id: str, no: str):
    row = _row(request, scan_id)
    if row["status"] != "done":
        return RedirectResponse(f"/quick/{scan_id}", status_code=303)
    i = result.issue(row["report"], no, storage.pictures_list(scan_id))
    if not i:
        raise HTTPException(404, "This issue is not in the result.")
    # advice that only makes sense beside the records of an organisation is left out here
    i["ways"] = [w | {"steps": steps} for w in i["ways"] if (steps := [s for s in w["steps"] if not _about_us(s)])]
    if i["ask"] and _about_us(i["ask"]["text"]):
        i["ask"] = None
    return deps.page(request, "quick_issue.html", row=row, i=i, r=row["report"])


def _about_us(text: str) -> bool:
    return "register" in text or "page of this issue" in text


@router.post("/quick/{scan_id}/again")
def again(request: Request, scan_id: str):
    """The same address once more. Files are not kept, so they are uploaded again."""
    u, row = deps.need(request, "scan.public_check"), _row(request, scan_id)
    if row["status"] == "running" or row.get("db_label") or '"connection"' in (row.get("config_version") or ""):
        raise HTTPException(409, "This check cannot run again. Start a new quick check.")
    deps.not_too_often(request)
    kept = json.loads(row.get("config_version") or "{}") if (row.get("config_version") or "{")[0] == "{" else {}
    mode = row.get("scan_mode") if row.get("scan_mode") in MODES else "standard"
    new = check.address(
        u, repo=row["repo_url"] or "", site=row["site_url"] or "", mode=mode, settings=kept, kind="rescan"
    )
    return RedirectResponse(f"/quick/{new}", status_code=303)
