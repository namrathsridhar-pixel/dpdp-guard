"""Short-lived in-process credentials for the existing thread-pool worker."""

import secrets
import threading
import time

_lock = threading.Lock()
_handles = {}


def issue(scan_id, token, db_url):
    """Hold a scan's one-time credentials in memory for up to 10 minutes and return a handle."""
    key = secrets.token_urlsafe(32)
    timer = threading.Timer(600, discard, args=(key,))
    timer.daemon = True
    with _lock:
        _handles[key] = (scan_id, time.monotonic() + 600, token, db_url, timer)
    timer.start()
    return key


def discard(key):
    """Forget a credential handle and cancel its expiry timer."""
    with _lock:
        entry = _handles.pop(key, None)
    if entry:
        entry[-1].cancel()


def take(key, scan_id):
    """Return (token, db_url) for the handle once, if it belongs to this scan and has not expired."""
    with _lock:
        entry = _handles.get(key)
        if not entry or entry[0] != scan_id:
            return None
        del _handles[key]
    entry[-1].cancel()
    return entry[2:4] if time.monotonic() < entry[1] else None


def phase(row):
    """Phase of a scan row for the progress page (Discovering, Inspecting, Evaluating, Completed, Failed...)."""
    if row["status"] == "error":
        return "Interrupted" if (row.get("error") or "").startswith("Interrupted") else "Failed"
    if row["status"] == "done":
        return {"partial": "Partial", "failed": "Failed", "cancelled": "Cancelled"}.get(
            ((row.get("report") or {}).get("meta") or {}).get("run_state"), "Completed"
        )
    step = row.get("step")
    if step in ("Queued", "Validating", "Generating report"):
        return step
    if step in ("Reading database structure", "Downloading repository", "Crawling website"):
        return "Discovering"
    if step == "Connecting to database":
        return "Validating"
    return "Evaluating" if step in ("Applying DPDP rules", "Checking database findings") else "Inspecting"
