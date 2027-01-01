"""How a day and a time are written: "31 December 2026" and "31 December 2026, 11:28", always in India time. India has one
time zone and no summer time, so no list of time zones is needed (Windows has none for Python)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

INDIA = timezone(timedelta(hours=5, minutes=30))
MONTHS = "January February March April May June July August September October November December".split()


def local(at: float) -> datetime:
    return datetime.fromtimestamp(at, INDIA)


def day(value) -> str:
    """A day: from a time in seconds, a date, or a stored "2026-12-31". Anything else is returned as it is."""
    if isinstance(value, int | float):
        value = local(value).date()
    elif isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}" if value else ""


def moment(at: float | None) -> str:
    return f"{day(at)}, {local(at):%H:%M}" if at else ""
