"""What a waiting scan needs and nobody may keep: one-time credentials and uploaded files, in memory, for a short time."""

import secrets
import threading
import time

KEEP_SECONDS = 600
_lock = threading.Lock()
_handles = {}


def _put(scan_id, kept, forget=lambda: None):
    key = secrets.token_urlsafe(32)
    timer = threading.Timer(KEEP_SECONDS, discard, args=(key,))
    timer.daemon = True
    with _lock:
        _handles[key] = (scan_id, time.monotonic() + KEEP_SECONDS, kept, forget, timer)
    timer.start()
    return key


def issue(scan_id, token, db_url):
    """Hold a scan's one-time credentials in memory for up to 10 minutes and return a handle."""
    return _put(scan_id, (token, db_url))


def hold(scan_id, upload):
    """Hold the uploaded files of a scan until it starts, for up to 10 minutes. After that they are closed."""
    return _put(scan_id, upload, upload.close)


def discard(key):
    """Forget what a handle stands for and cancel its expiry timer."""
    with _lock:
        entry = _handles.pop(key, None)
    if entry:
        entry[-1].cancel()
        entry[-2]()


def take(key, scan_id):
    """What the handle stands for, once, if it belongs to this scan and has not expired. Files are then the caller's."""
    with _lock:
        entry = _handles.get(key)
        if not entry or entry[0] != scan_id:
            return None
        del _handles[key]
    entry[-1].cancel()
    if time.monotonic() < entry[1]:
        return entry[2]
    entry[-2]()
    return None


def phase(row):
    """Phase of a scan row for the progress page (Discovering, Inspecting, Evaluating, Completed, Failed...)."""
    if row["status"] == "error":
        said = row.get("error") or ""
        return (
            "Interrupted" if said.startswith("Interrupted") else "Stopped" if said.startswith("Stopped") else "Failed"
        )
    if row["status"] == "done":
        return {"partial": "Partial", "failed": "Failed", "cancelled": "Cancelled"}.get(
            ((row.get("report") or {}).get("meta") or {}).get("run_state"), "Completed"
        )
    step = row.get("step")
    if step in ("Queued", "Validating", "Generating report"):
        return step
    if step in ("Reading database structure", "Downloading repository", "Crawling website", "Looking at the files"):
        return "Discovering"
    if step == "Connecting to database":
        return "Validating"
    return "Evaluating" if step in ("Applying DPDP rules", "Checking database findings") else "Inspecting"
