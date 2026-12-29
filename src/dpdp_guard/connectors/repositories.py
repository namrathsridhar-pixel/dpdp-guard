"""Accounts at a service that keeps code: what every service needs, and the list of the services.

One file for each service (github.py, gitlab.py). A service appears on the pages only when it is in SERVICES.
A secret goes in a header, over an encrypted line, to the exact server it was entered for, and nowhere else: addresses are
built here and never taken from an answer, and no redirect is followed. Every text is ours; the words of a server are never
passed on."""

from __future__ import annotations

import json
import re
import socket
import ssl
import time
from dataclasses import dataclass, field

SECONDS = 20.0
PAGE, PAGES = 100, 20  # entries of one page, and pages: at most 2,000 repositories
MOST_BYTES = 40_000_000
ENDED = "The access has ended. Connect again."
GONE = "This repository does not exist any more, or the account may not see it."
NO_BRANCH = "This branch does not exist any more. Choose another one."
CODE_ENDED = "The code is no longer valid. Get a new one."
SAID_NO = "You did not allow access. Nothing was saved."
NAME = "We cannot find a server with this name. Check the spelling."
SILENT = (
    "The server did not answer. A firewall may block us, or DPDP Guard runs on another computer than you think: "
    "'localhost' means the computer where DPDP Guard runs."
)
WRONG_CERTIFICATE = "We could not confirm that this is the right server. We stopped and sent nothing."
SENT_ON = "The server sent us on to another address. We stopped, because the access was given for this server only."
CAN_WRITE = "This access can also change code. We only read, but please use one that can only read."
SERVER = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?(:[1-9]\d{0,4})?$")


class Stopped(Exception):
    """It did not work, with our words for it. ended: the access itself is not valid any more."""

    def __init__(self, text: str, ended: bool = False, state: str = ""):
        self.text, self.ended, self.state = text, ended, state
        super().__init__(text)


@dataclass
class Access:
    """The two secrets of a sign-in. repr shows neither of them."""

    secret: str = field(repr=False)
    refresh: str = field(default="", repr=False)
    ends_at: float | None = None


@dataclass
class SignIn:
    """A sign-in that waits for a person. device is a secret until then."""

    code: str
    page: str
    device: str = field(repr=False)
    ends_at: float = 0
    every: int = 5


def _tls() -> ssl.SSLContext:
    """The certificates that this computer trusts, as Git does it, and the public ones."""
    import certifi

    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def _connection_fault(e: Exception) -> Stopped:
    seen: list = []
    x: BaseException | None = e
    while x is not None and x not in seen:
        seen.append(x)
        x = x.__cause__ or x.__context__
    text = " ".join(str(x) for x in seen)
    if any(isinstance(x, socket.gaierror) for x in seen) or "Name or service not known" in text:
        return Stopped(NAME)
    if any(isinstance(x, ssl.SSLError) for x in seen) or "CERTIFICATE_VERIFY_FAILED" in text:
        return Stopped(WRONG_CERTIFICATE)
    return Stopped(SILENT)


def ask(service, method: str, url: str, secret: str = "", params=None, data=None, passing=()):
    """(status, answer, headers). passing: codes that are an answer here and no fault. The only place that asks a server."""
    import httpx

    headers = {"Accept": service.accept, "User-Agent": "dpdp-guard"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    try:
        with (
            httpx.Client(verify=_tls(), timeout=SECONDS, follow_redirects=False) as client,
            client.stream(method, url, params=params, data=data, headers=headers) as r,
        ):
            body, size = [], 0
            for part in r.iter_bytes():
                size += len(part)
                if size > MOST_BYTES:
                    raise Stopped(f"The answer of {service.name} is too long.")
                body.append(part)
            status, got = r.status_code, r.headers
    except httpx.HTTPError as e:
        raise _connection_fault(e) from None
    if 300 <= status < 400:
        raise Stopped(SENT_ON)
    if wait := _wait(service, status, got):
        raise Stopped(wait)
    if status >= 400 and status not in passing:
        if status == 401:
            raise Stopped(ENDED, ended=True)
        if status == 403:
            raise Stopped(service.not_allowed)
        if status == 404:
            raise Stopped(GONE)
        raise Stopped(f"{service.name} could not answer just now. Try again later.")
    try:
        return status, json.loads(b"".join(body) or b"null"), got
    except ValueError:
        raise Stopped(f"This server does not answer as {service.name} does. Check the name of the server.") from None


def _wait(service, status: int, headers) -> str:
    """The sentence for "too many requests", or ""."""
    after = headers.get("retry-after", "")
    if status != 429 and not (status == 403 and (after or headers.get("x-ratelimit-remaining") == "0")):
        return ""
    until = None
    if after.isdigit():
        until = time.time() + int(after)
    elif status == 403 or headers.get("x-ratelimit-remaining") == "0":
        reset = headers.get("x-ratelimit-reset", "")
        until = float(reset) if reset.isdigit() and len(reset) < 12 else None
    if until is None:
        return f"{service.name} asks us to wait. Try again in a few minutes."
    far = until - time.time() > 20 * 3600
    return f"{service.name} asks us to wait until {time.strftime('%d %b %H:%M' if far else '%H:%M', time.localtime(until))}."


def pages(service, url: str, secret: str, params: dict | None = None, key: str = "", most: int = PAGES):
    """(entries, more): a list that comes in pages. We count the pages: an address of the next page is not followed."""
    out: list = []
    for n in range(1, most + 1):
        _, got, _h = ask(service, "GET", url, secret, {**(params or {}), "per_page": PAGE, "page": n})
        part = got.get(key) if key and isinstance(got, dict) else got
        if not isinstance(part, list):
            raise Stopped(f"This server does not answer as {service.name} does. Check the name of the server.")
        out += [x for x in part if isinstance(x, dict)]
        if len(part) < PAGE:
            return out, False
    return out, True


def access_of(answer) -> Access:
    """The secrets in an answer about a sign-in."""
    if not isinstance(answer, dict) or not isinstance(answer.get("access_token"), str) or not answer["access_token"]:
        raise Stopped(ENDED, ended=True)
    seconds = answer.get("expires_in")
    ends = time.time() + int(seconds) if isinstance(seconds, (int, float)) and seconds > 0 else None
    return Access(answer["access_token"], str(answer.get("refresh_token") or ""), ends)


def sign_in_of(service, answer, page: str) -> SignIn:
    a = answer if isinstance(answer, dict) else {}
    code, device = a.get("user_code"), a.get("device_code")
    if not (isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9-]{4,24}", code) and isinstance(device, str) and device):
        raise Stopped(
            f"{service.name} did not give us a code. The sign-in may be switched off there. Use an access token."
        )
    seconds, every = a.get("expires_in"), a.get("interval")
    ends = time.time() + (min(int(seconds), 3600) if isinstance(seconds, (int, float)) else 900)
    return SignIn(code, page, device, ends, min(max(int(every), 1), 60) if isinstance(every, (int, float)) else 5)


GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def asked(service, answer, waiting: SignIn) -> Access | None:
    """The answer to "did the person allow it?": the access, or None while we wait. Slower when the server asks for it."""
    fault = answer.get("error") if isinstance(answer, dict) else None
    if not fault:
        return access_of(answer)
    if fault == "slow_down":
        every = answer.get("interval")
        waiting.every = min(max(waiting.every + 5, every if isinstance(every, int) else 0), 120)
        return None
    if fault == "authorization_pending":
        return None
    if fault == "access_denied":
        raise Stopped(SAID_NO, state="no")
    if fault == "expired_token":
        raise Stopped(CODE_ENDED, state="ended")
    raise Stopped(f"The sign-in at {service.name} did not work. Get a new code, or use an access token.", state="ended")


def refreshed(answer) -> Access:
    """The answer to a refresh. An error means that the old pair is not valid any more."""
    if isinstance(answer, dict) and answer.get("error"):
        raise Stopped(ENDED, ended=True)
    return access_of(answer)


def service(key: str):
    """The service with this key, or None."""
    return SERVICES.get(key)


def server_of(typed: str) -> str:
    """The name of a server as we keep it: small letters, with a port only when it is not 443. "" when it is none."""
    s = (typed or "").strip().lower().removeprefix("https://").removesuffix("/").removesuffix(":443")
    if not SERVER.match(s) or ".." in s or (":" in s and int(s.rsplit(":", 1)[1]) > 65535):
        return ""
    return s


def by_address(url: str):
    """(service, server) of a public service for the address of a repository, or (None, "")."""
    m = re.match(r"https://([^/]+)/", url or "")
    return next(((s, s.public) for s in SERVICES.values() if m and m[1] == s.public), (None, ""))


BRANCH = re.compile(r"^(?![-/.])(?!.*(//|\.\.|@\{|\.lock(/|$)|/\.))[^\s~^:?*\[\\\x00-\x1f\x7f]{1,200}(?<![/.])$")


def branch_ok(name: str) -> bool:
    """A name that Git allows for a branch. One that starts with "-" would be read as a switch."""
    return bool(BRANCH.match(name or ""))


from . import github as _github  # noqa: E402  (they use what is above)
from . import gitlab as _gitlab  # noqa: E402

SERVICES = {s.key: s for s in (_github.GitHub(), _gitlab.GitLab())}
