"""Daily or weekly rescans of saved sources (brief §8). Off unless the installation sets DPDP_SCHEDULES=1.

A scheduled run starts as the person who set the schedule and is checked against that person's current access when
it starts, exactly like a manual run. The legacy schedules table of earlier versions is never replayed.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from . import storage

EVERY = {"daily": 86400, "weekly": 7 * 86400}
TICK_S = 60
_thread = None


def enabled() -> bool:
    """True when opt-in scheduled rescans are on (DPDP_SCHEDULES=1)."""
    return os.environ.get("DPDP_SCHEDULES", "0") == "1"


def next_at(every: str, now: float | None = None) -> str:
    """Unix time of the next run for a schedule interval, as a string ('' if unknown)."""
    return str(int((now or time.time()) + EVERY[every])) if every in EVERY else ""


def tick(launch, now: float | None = None) -> list[str]:
    """Start every due source once and move its next run forward. Returns the scan ids started."""
    started = []
    for sid in storage.due_sources(now):
        src = storage.get_source(sid)
        if not src:
            continue
        storage.source_meta(sid, "scheduler", next_at=next_at(src.get("every"), now))  # never twice for one slot
        user = storage.get_user(src.get("schedule_uid") or "")
        if not user:
            storage.audit("scheduler", "schedule.skipped", sid, "the person who set the schedule no longer has access")
            continue
        try:
            started += launch(user, [src], kind="scheduled", mode="standard")
        except Exception as e:  # a refused run (access removed, source disabled) is logged, not retried
            storage.audit("scheduler", "schedule.refused", sid, type(e).__name__)
    return started


def start(launch):
    """Start the background schedule thread once, if schedules are enabled."""
    global _thread
    if not enabled() or (_thread and _thread.is_alive()):
        return

    def loop():
        while True:
            try:
                tick(launch)
            except Exception:
                logging.getLogger("dpdp_guard").exception("schedule tick failed")
            time.sleep(TICK_S)

    _thread = threading.Thread(target=loop, name="dpdp-source-schedules", daemon=True)
    _thread.start()
