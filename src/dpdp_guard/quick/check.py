"""Running a quick check, and keeping its result for 30 days for the person who started it."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid

from .. import auth, engine, file_source, jobs, result, storage
from ..report import run_scan
from ..scanners.repo import read_alone
from ..web import deps

KINDS = ("website", "repo", "file")


def kind_of(row: dict) -> str:
    if row.get("db_label"):
        return "file" if file_source.is_files(row["db_label"]) else "database"  # a database: from an older version only
    return "repo" if row.get("repo_url") else "website"


def new(
    user: dict, *, repo="", site="", label="", mode="standard", settings=None, idem="", kind="run", db_label=""
) -> str:
    scan_id = uuid.uuid4().hex[:10]
    storage.create_scan(
        scan_id,
        repo,
        site,
        label or repo or site,
        db_label=db_label,
        run_kind=kind,
        initiated_by=user.get("id") or "",
        initiator=user["name"],
        idem=idem,
        scan_type="public",
        scan_mode=mode,
        config_version=json.dumps(settings) if settings else "",
    )
    return scan_id


def address(user: dict, *, repo="", site="", mode="standard", settings=None, idem="", kind="run") -> str:
    """Check a website or a public repository. The same check that runs already is not started twice."""
    for row in storage.list_scans(50):
        same = (row.get("repo_url") or "", row.get("site_url") or "") == (repo, site)
        if row["status"] == "running" and row.get("scan_type") == "public" and same and auth.owns_scan(user, row):
            return row["id"]
    scan_id = new(user, repo=repo, site=site, mode=mode, settings=settings, idem=idem, kind=kind)
    storage.audit(user["name"], "scan.start", repo or site, f"quick check, mode {mode}")
    deps.pool().submit(run, scan_id, repo=repo or None, site=site or None, settings=settings or None)
    return scan_id


def files(user: dict, upload, mode="standard", idem="") -> str:
    """Check uploaded files. From here on the job closes them, or the timer of jobs.py when the job never starts."""
    label = file_source.UPLOAD + upload.name
    scan_id = new(user, label=upload.name, db_label=label, mode=mode, idem=idem)
    # the names of uploaded files belong to the person who sent them: the log says how many, never which
    n = len(upload.files)
    storage.audit(user["name"], "scan.start", f"{n} uploaded file{'s' if n != 1 else ''}", f"quick check, mode {mode}")
    handle = jobs.hold(scan_id, upload)
    upload.queued = True
    try:
        deps.pool().submit(_take, scan_id, handle, label)
    except Exception:
        jobs.discard(handle)
        storage.update_scan(scan_id, status="error", error="The check could not start. Upload the files again.")
        raise
    return scan_id


def _take(scan_id: str, handle: str, label: str) -> None:
    upload = jobs.take(handle, scan_id)
    if upload is None:
        why = "The check could not start within 10 minutes, so the files were removed. Upload them again."
        storage.update_scan(scan_id, status="error", error=why)
        return
    try:
        run(scan_id, files=(upload.files, label))
    finally:
        upload.close()


def run(scan_id: str, *, repo=None, site=None, settings=None, files=None) -> None:
    """The scan itself. It gets the target and the limits of its mode, and nothing about the organisation."""
    stop = deps.stops().setdefault(scan_id, threading.Event())
    pictures: list = []  # masked pictures of public pages; stored apart, deleted with the result
    row = storage.get_scan(scan_id) or {}
    say = lambda kind, m: deps.log_activity(scan_id, kind, m)
    try:
        storage.update_scan(scan_id, step="Validating")
        with read_alone():  # no file may hold up the check
            report = run_scan(
                repo,
                None,
                site,
                scan_id=scan_id,
                stop=stop,
                site_settings=settings,
                found=lambda item: storage.live_add(scan_id, item),
                picture=pictures.append if storage.pictures_on() else None,
                files=files,
                mode=row.get("scan_mode") or "standard",
                detail=lambda m: (storage.update_scan(scan_id, detail=m[:160]), say("detail", m)),
                progress=lambda m: (storage.update_scan(scan_id, step=m, detail="", activity=""), say("step", m)),
                outcome=lambda step, state: storage.log_step(scan_id, step, state),
            )
        storage.update_scan(scan_id, step="Generating report")
        report["meta"] |= {"scan_type": "public", "public_check": True}
        report["register_checks"] = []
        report["comparison"] = engine.compare(report, None)  # one time: there is nothing before it
        storage.pictures_save(scan_id, pictures)
        storage.update_scan(
            scan_id,
            status="done",
            step="Done",
            score=report.get("score"),
            risk=report.get("risk"),
            report=report,
            summary=json.dumps({"numbers": result.numbers(report)}),
        )
    except Exception as e:  # never leak what stood in a file or an address
        logging.getLogger("dpdp_guard").error("quick check %s failed: %s", scan_id, type(e).__name__)
        storage.update_scan(
            scan_id, status="error", error=f"The check could not finish ({type(e).__name__}). Try again."
        )
    finally:
        deps.stops().pop(scan_id, None)


# ---------------------------------------------------------------- keeping it
def mine(user: dict, now: float | None = None) -> list[dict]:
    """The quick checks of this person that are still kept, the newest first."""
    clean(now)
    out = []
    for row in storage.list_scans(1000):
        if row.get("scan_type") == "public" and auth.can_view_scan(user, row):
            old = (row.get("keep_until") or 0) - row["created_at"] > (storage.QUICK_DAYS + 1) * 86400
            numbers = (row.get("summary") or {}).get("numbers")
            out.append({**row, "kind": kind_of(row), "numbers": numbers, "before_update": old})
    return out


def clean(now: float | None = None) -> int:
    """Delete the results that are older than their 30 days, with everything that hangs on them."""
    return storage.quick_purge(now or time.time())


def every_hour() -> threading.Event:
    """Clean up now and once an hour while the app runs. The caller sets the event to end it."""
    end = threading.Event()

    def work():
        while True:
            try:
                clean()
            except Exception as e:  # the next hour tries again
                logging.getLogger("dpdp_guard").error("quick checks were not cleaned up: %s", type(e).__name__)
            if end.wait(3600):
                return

    threading.Thread(target=work, daemon=True, name="quick-clean").start()
    return end
