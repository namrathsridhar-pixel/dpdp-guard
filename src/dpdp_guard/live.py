"""Live findings while a scan runs (brief §11): masked previews only, never values.

run_scan installs a callback for the scanning thread; scanners call emit() as soon as they see a signal. Worker
threads (database sampling) capture the callback with current() first and pass it explicitly.
"""

from __future__ import annotations

import contextvars
from contextlib import contextmanager

_cb = contextvars.ContextVar("dpdp_live", default=None)


def current():
    """The live-findings callback for the running scan, if any."""
    return _cb.get()


@contextmanager
def capture(callback):
    """Context manager that routes live findings to the callback for the duration of a scan."""
    token = _cb.set(callback)
    try:
        yield
    finally:
        _cb.reset(token)


def emit(rule_id: str, where: str, source: str, cb=None, confirmed: bool | None = None):
    """One preview: the rule, where (file:line, table.column, service and journey) and the likely result."""
    cb = cb or _cb.get()
    if not cb:
        return
    from . import rulepack

    rule = rulepack.load()["rules"].get(rule_id) or {}
    if rule.get("severity") == "INFO":
        return
    conf = rule.get("confidence") == "Confirmed" if confirmed is None else confirmed
    try:
        cb(
            {
                "rule_id": rule_id,
                "title": rule.get("title", rule_id),
                "severity": rule.get("severity", ""),
                "result": "Failed" if conf else "Needs review",
                "where": str(where)[:160],
                "source": source,
            }
        )
    except Exception:
        pass  # a preview must never break a scan
