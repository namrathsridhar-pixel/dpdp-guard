"""Who may ask the app for something: only its own pages.

A page of another site that is open in the same browser can send a form to this app, and the browser adds the sign-in by
itself. On a computer where the app runs without a sign-in it needs nothing at all. So a request that changes something
must come from the app's own pages, and an app without a sign-in answers only under its own address."""

from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlsplit

READS = {"GET", "HEAD", "OPTIONS"}
# Names that nobody can register on the internet, so no other site can point them at this computer
_PRIVATE_NAMES = (".localhost", ".local", ".internal", ".lan", ".home.arpa", ".test", ".intranet", ".corp")


def from_elsewhere(method: str, headers) -> bool:
    """Does another site ask for a change? Browsers say where a request comes from; a program that is no browser sends
    neither line, and no other site can make it ask."""
    if method in READS:
        return False
    if site := headers.get("sec-fetch-site"):
        return site not in ("same-origin", "none")
    if origin := headers.get("origin"):
        return urlsplit(origin).netloc.lower() != (headers.get("host") or "").lower()
    return False


def strange_host(host: str) -> bool:
    """For an app without a sign-in: is it asked under a name that somebody else can own? A page can point its own name
    at 127.0.0.1 and then read the answers. DPDP_ALLOWED_HOSTS adds names of your own; the public demo knows its own
    name (SPACE_HOST, set by the place that runs it)."""
    name = urlsplit("//" + (host or "")).hostname or ""
    names = os.environ.get("DPDP_ALLOWED_HOSTS", "") + "," + os.environ.get("SPACE_HOST", "")
    own = {h.strip().lower() for h in names.split(",") if h.strip()}
    if not name or "." not in name or name in own or name.endswith(_PRIVATE_NAMES):
        return False
    try:
        ipaddress.ip_address(name)
        return False
    except ValueError:
        return True


def protect(response) -> None:
    """No other site may show the app inside its own page, guess file types or learn addresses from links."""
    frames = "'self'" + (" https://huggingface.co" if os.environ.get("SPACE_ID") else "")  # the public demo lives there
    response.headers.setdefault("Content-Security-Policy", f"frame-ancestors {frames}")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
