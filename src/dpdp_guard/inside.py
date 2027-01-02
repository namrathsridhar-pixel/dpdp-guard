"""Internal websites that may be scanned: a list that an Admin keeps (SPEC 5, point 5).

One line is one exact address with its port, a reason and a last day. No ranges and no wildcards. The list counts only in
"My organisation", never for a quick check, and a scan gets only the line of its own website. So a public website can never
lead the browser to an address of the list. What is never allowed, whatever the list says, is in scanners/gate.py."""

from __future__ import annotations

import ipaddress
import time
from datetime import timedelta
from urllib.parse import urlsplit

from . import storage
from .scanners import gate

MOST_DAYS = 366
OWN_PORTS: set[int] = set()  # where this app itself answers; the app adds them when it is asked


class Refused(ValueError):
    """This line is not taken. The text is for the person."""


def address(said: str) -> tuple[str, int]:
    """(host, port) of an address as somebody opens it: http://portal.example.internal:8080"""
    said = (said or "").strip()
    try:
        u = urlsplit(said if "://" in said else "http://" + said)
        host, port = (u.hostname or "").rstrip(".").lower(), u.port
    except ValueError:
        raise Refused("Write one address, for example http://portal.example.internal:8080") from None
    if u.scheme not in ("http", "https") or not host or any(c in said for c in "*, \\") or "@" in u.netloc:
        raise Refused("Write one address, for example http://portal.example.internal:8080")
    if u.path.strip("/").isdigit():
        raise Refused("Write one address, not a range")
    return host, port or (443 if u.scheme == "https" else 80)


def _own_laptop() -> bool:
    from . import auth

    return auth.single_user()


def add(said: str, reason: str, until: str, user: dict, org_id: str = "default") -> None:
    host, port = address(said)
    reason = " ".join((reason or "").split())[:200]
    if len(reason) < 5:
        raise Refused("Say why this website is scanned")
    try:
        last = storage._end_date(until)
    except storage.AccessError as e:
        raise Refused(str(e)) from None
    if not last:
        raise Refused("Choose the last day")
    from datetime import date

    if date.fromisoformat(last) > date.fromisoformat(storage._today()) + timedelta(days=MOST_DAYS):
        raise Refused("Choose a last day within one year")
    try:
        ip = str(ipaddress.ip_address(host))
    except ValueError:
        ip = ""  # a name: its address is looked at when the scan starts
    if host in gate.METADATA or ip and (why := gate.never(ip, port, _own_laptop(), OWN_PORTS)):
        raise Refused("This address can never be scanned" + (f": {why}" if ip else ""))
    with storage.together() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO inside_sites(org_id,host,port,reason,until,added_by,added_by_id,added_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (org_id, host, port, reason, last, user["name"], user.get("id") or "", time.time()),
        )
        storage.audit_put(conn, user["name"], "inside.allowed", f"{host}:{port}", f"until {last}: {reason}")


def remove(n: int, user: dict, org_id: str = "default") -> None:
    with storage.together() as conn:
        r = conn.execute("SELECT host, port FROM inside_sites WHERE id=? AND org_id=?", (n, org_id)).fetchone()
        if r:
            conn.execute("DELETE FROM inside_sites WHERE id=?", (n,))
            storage.audit_put(conn, user["name"], "inside.removed", f"{r['host']}:{r['port']}")


def every(org_id: str = "default") -> list[dict]:
    today = storage._today()
    rows = storage._all("SELECT * FROM inside_sites WHERE org_id=? ORDER BY host, port", (org_id,))
    return [{**dict(r), "over": r["until"] < today} for r in rows]


def for_website(url: str, org_id: str = "default") -> dict | None:
    """What a scan of this website may reach inside: its own line of the list, or None."""
    try:
        host, port = address(url.partition("#")[0].partition("?")[0])
    except Refused:
        return None
    if not any((r["host"], r["port"]) == (host, port) and not r["over"] for r in every(org_id)):
        return None
    return {"host": host, "port": port, "laptop": _own_laptop(), "own_ports": sorted(OWN_PORTS)}
