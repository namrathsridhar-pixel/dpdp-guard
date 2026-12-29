"""The accounts at GitHub and GitLab that an organisation connected.

Both secrets are kept sealed (vault.py) and used for one server only. A sign-in ends after some hours and is renewed with a
second secret that works once, so only one thread may renew it at a time, and the new pair is saved before it is used."""

from __future__ import annotations

import logging
import os
import re
import secrets
import threading
import time
from collections import defaultdict
from contextlib import contextmanager

from . import ownwords, storage, vault
from .connectors import repositories
from .connectors.repositories import Stopped

EARLY = 300  # renew when less than this is left (seconds)
DOWNLOAD = 600  # a download needs a sign-in that lives longer than the download may take
WAITING_MOST = 200
_guard = threading.Lock()
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_busy: dict[str, int] = defaultdict(int)  # downloads that use the secret right now
_waiting: dict[str, dict] = {}  # sign-ins that wait for a person: in memory only


class NotAllowed(Exception):
    """This server is not on the list of allowed code servers. It was not contacted."""

    def __init__(self, server: str):
        self.server = server
        super().__init__(f"{server} is not on the list of allowed code servers yet. We have not contacted it.")


# ---------------------------------------------------------------- servers
def public_servers() -> set[str]:
    return {s.public for s in repositories.SERVICES.values()}


def _from_settings() -> set[str]:
    return {s for x in os.environ.get("DPDP_CODE_ALLOWED_HOSTS", "").split(",") if (s := repositories.server_of(x))}


def allowed_servers() -> set[str]:
    return public_servers() | _from_settings() | {h["host"] for h in storage.list_code_hosts()}


def place(provider: str, typed: str = ""):
    """(service, server), or Stopped / NotAllowed. An empty name is the public server of the service."""
    service = repositories.service(provider)
    if not service:
        raise Stopped("Choose GitHub or GitLab.")
    server = repositories.server_of(typed) if (typed or "").strip() else service.public
    if not server:
        raise Stopped("Enter the name of the server only, for example git.example.in")
    if server != service.public and server in public_servers():
        raise Stopped(f"{server} is not a server of {service.name}.")
    if server not in allowed_servers():
        raise NotAllowed(server)
    return service, server


def client_of(service, server: str) -> str:
    """The number of our app at this server, or "": then there is no sign-in with the browser. It is not a secret."""
    return _setting(service.client_id, service, server)


def _setting(name: str, service, server: str) -> str:
    """One value for the public server, and others as "server=value", separated by commas."""
    for part in os.environ.get(name, "").split(",") if name else []:
        where, _, value = part.strip().rpartition("=")
        if value and (repositories.server_of(where) if where else service.public) == server:
            return value.strip()
    return ""


def services() -> list[dict]:
    """The services for the page. sign_in: the servers where our app is registered; elsewhere only a token works."""
    return [
        {k: getattr(s, k) for k in ("key", "name", "public", "own", "token_help", "token_example")}
        | {"sign_in": [x for x in sorted(allowed_servers()) if client_of(s, x)]}
        for s in repositories.SERVICES.values()
    ]


def install_page(service, server: str) -> str:
    """Where a person gives our app access to more repositories, or ""."""
    slug = _setting(service.slug, service, server)
    return f"https://{server}/apps/{slug}/installations/new" if re.fullmatch(r"[\w-]+", slug) else ""


# ---------------------------------------------------------------- connect
def connect(org: str, provider: str, typed: str, secret: str, way: str, actor: str, access=None) -> dict:
    """Try the access and keep it. Nothing is kept when it does not work."""
    service, server = place(provider, typed)
    access = access or repositories.Access((secret or "").strip())
    if not access.secret or len(access.secret) > 4000 or not access.secret.isascii() or not access.secret.isprintable():
        raise Stopped("Enter the access token.")
    try:
        who = service.account(server, access.secret)
    except Stopped as e:
        if e.ended:
            raise Stopped(f"{service.name} refused this access token. It may be wrong, ended or taken back.") from None
        raise
    cid = storage.connection_save(
        org,
        service.key,
        server,
        who["name"],
        way,
        vault.seal(access.secret),
        vault.seal(access.refresh),
        access.ends_at or who["ends_at"],
        "write" if who["writes"] else "read" if who["writes"] is False else "",
        actor,
    )
    return {"id": cid, "account": who["name"], "note": repositories.CAN_WRITE if who["writes"] else ""}


def begin(org: str, user: str, provider: str, typed: str, actor: str) -> dict:
    """Ask for a code that a person types at the page of the service."""
    service, server = place(provider, typed)
    client = client_of(service, server)
    if not client:
        raise Stopped(f"The sign-in with {service.name} is not set up here. Use an access token.")
    waiting, key = service.begin(server, client), secrets.token_urlsafe(24)
    now = time.time()
    with _guard:
        for k in [k for k, w in _waiting.items() if w["waiting"].ends_at < now - 60]:
            del _waiting[k]
        if len(_waiting) >= WAITING_MOST:
            raise Stopped("Too many people sign in at the same time. Try again in a few minutes.")
        _waiting[key] = {
            "org": org,
            "user": user,
            "actor": actor,
            "service": service,
            "server": server,
            "client": client,
            "waiting": waiting,
            "next": now + waiting.every,
            "lock": threading.Lock(),
        }
    return {
        "key": key,
        "code": waiting.code,
        "page": waiting.page,
        "minutes": max(1, round((waiting.ends_at - now) / 60)),
        "every": waiting.every,
    }


def check(org: str, user: str, key: str) -> dict:
    """Did the person allow it? Never asks the service more often than it wants."""
    w = _waiting.get(key)
    if not w or (w["org"], w["user"]) != (org, user):
        raise Stopped(repositories.CODE_ENDED, state="ended")
    with w["lock"]:
        if key not in _waiting:
            raise Stopped(repositories.CODE_ENDED, state="ended")
        waiting, now = w["waiting"], time.time()
        try:
            if now > waiting.ends_at:
                raise Stopped(repositories.CODE_ENDED, state="ended")
            if now < w["next"]:
                return {"state": "waiting", "every": waiting.every}
            place(w["service"].key, w["server"])  # still on the list
            w["next"] = now + waiting.every
            access = w["service"].check(w["server"], w["client"], waiting)
            w["next"] = time.time() + waiting.every
            if access is None:
                return {"state": "waiting", "every": waiting.every}
            _waiting.pop(key, None)
            made = connect(org, w["service"].key, w["server"], "", "sign-in", w["actor"], access)
            return {"state": "ok", **made}
        except Stopped as e:
            if e.state:
                _waiting.pop(key, None)
            raise


# ---------------------------------------------------------------- use
def _lock_of(cid: str) -> threading.Lock:
    with _guard:
        return _locks[cid]


def _row(cid: str, org: str) -> dict:
    row = storage.connection_secrets(cid, org)
    if not row or not row["secret"] or row["state"] != "ok":
        raise Stopped(repositories.ENDED, ended=True)
    return row


def _usable(cid: str, org: str, need: float = EARLY) -> tuple:
    """(service, row, secret) that works for at least "need" seconds when that is possible."""
    with _lock_of(cid):  # one at a time: the second secret works once
        row = _row(cid, org)
        service, server = place(row["provider"], row["server"])  # the list decides every time
        left = row["ends_at"] - time.time() if row["ends_at"] else None
        if left is not None and left < need and row["way"] == "sign-in" and row["refresh_secret"]:
            if not (_busy[cid] and left > 30):  # renewing ends the old secret, also for a download that uses it
                client = client_of(service, server)
                if not client:
                    raise Stopped(f"The sign-in with {service.name} is not set up here any more. Use an access token.")
                try:
                    new = service.refresh(server, client, vault.open_sealed(row["refresh_secret"]))
                except Stopped as e:
                    if e.ended:
                        storage.connection_state(cid, "reconnect")
                    raise
                storage.connection_renewed(cid, vault.seal(new.secret), vault.seal(new.refresh), new.ends_at)
                return service, row, new.secret
        if left is not None and left <= 0:
            storage.connection_state(cid, "reconnect")
            raise Stopped(repositories.ENDED, ended=True)
        storage.connection_used(cid)
        return service, row, vault.open_sealed(row["secret"])


def use(cid: str, org: str, job, need: float = EARLY):
    """job(service, server, secret, way) with a secret that works. When the service refuses it, a person has to connect
    again; but another thread may have renewed it in between, so we look once more."""
    for again in (True, False):
        service, row, secret = _usable(cid, org, need)
        try:
            return job(service, row["server"], secret, row["way"])
        except Stopped as e:
            if not e.ended:
                raise
            with _lock_of(cid):
                now = storage.connection_secrets(cid, org)
                same = not now or now["secret"] == row["secret"] or vault.open_sealed(now["secret"]) == secret
                if same:
                    storage.connection_state(cid, "reconnect")
            if same or not again:
                raise
    raise AssertionError


def repository_of(url: str, server: str) -> str:
    """The name of a repository in its address, only when it lies on this server. "" otherwise."""
    start = f"https://{server}/"
    return url[len(start) :].rstrip("/").removesuffix(".git") if (url or "").startswith(start) else ""


@contextmanager
def download(cid: str, org: str, url: str, branch: str):
    """(secret, access) for the time of one scan. Asks first whether the repository and the branch are still there."""

    def ready(service, server, secret, _way):
        name = repository_of(url, server)
        if not name or not service.path.fullmatch(name):
            raise Stopped(repositories.GONE)
        service.repository(server, secret, name)
        if branch and not (repositories.branch_ok(branch) and service.has_branch(server, secret, name, branch)):
            raise Stopped(repositories.NO_BRANCH)
        return secret, {"provider": service.key, "server": server, "user": service.git_user, "branch": branch}

    got = use(cid, org, ready, DOWNLOAD)
    with _guard:
        _busy[cid] += 1
    try:
        yield got
    finally:
        with _guard:
            _busy[cid] -= 1


def repositories_of(cid: str, org: str) -> dict:
    def job(service, server, secret, way):
        found, more = service.repositories(server, secret, way)
        install = install_page(service, server) if way == "sign-in" else ""
        return {"repositories": found, "more": more, "install": install}

    return use(cid, org, job)


def branches_of(cid: str, org: str, name: str) -> dict:
    def job(service, server, secret, _way):
        if not service.path.fullmatch(name or ""):
            raise Stopped(repositories.GONE)
        return service.branches(server, secret, name)

    found, more = use(cid, org, job)
    return {"branches": found, "more": more}


# ---------------------------------------------------------------- lists and the end
def used_by(cid: str, org: str) -> list[dict]:
    return [s for s in storage.list_sources(org) if s["kind"] == "repo" and s["settings"].get("connection") == cid]


def shown(org: str) -> list[dict]:
    """The connections for the pages: no secret, and not those that a person disconnected."""
    out = []
    for c in storage.list_connections(org):
        service = repositories.service(c["provider"])
        if service and c["state"] != "off":
            out.append({**c, "service": service.name, "public": c["server"] == service.public})
    return out


def disconnect(cid: str, org: str, actor: str) -> dict:
    """Delete both secrets here. The sources stay. We do not take the right away at the service, and say so."""
    row = storage.connection(cid, org)
    if not row:
        raise KeyError(cid)
    service = repositories.service(row["provider"])
    sources = used_by(cid, org)
    with _lock_of(cid):
        storage.connection_drop(cid, org, keep=bool(sources), actor=actor)
    return {
        "text": ("The sources stay, but cannot be scanned again until you connect. " if sources else "")
        + f"To take away the right at {service.name} too, open your {service.name} settings.",
        "page": f"https://{row['server']}{service.settings}",
    }


def branch_to_keep(branch: str) -> str:
    """The kind of personal value in the name of a branch, or "". Such a name is never saved and never shown."""
    try:
        return ownwords.personal(branch)
    except Exception as e:  # what cannot be checked is not kept
        logging.getLogger(__name__).warning("a branch name could not be checked: %s", type(e).__name__)
        return "personal value"
