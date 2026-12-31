"""FastAPI web app (FR-1, FR-5, FR-11, FR-14): scans in a worker pool, persisted in SQLite."""

import base64
import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime
from html import escape as _escape
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from markupsafe import Markup
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import (
    assurance,
    auth,
    connections,
    connectors,
    engine,
    file_source,
    guard,
    jobs,
    points,
    record,
    rulepack,
    storage,
    vault,
)
from . import lead as _lead
from .connectors import repositories
from .declared import CANNOT_KNOW, YEAR_HINT, longest_said, under_a_year
from .report import (
    SHOW_SCORE,
    env,
    public_json,
    render_finding,
    render_html,
    render_pdf,
    run_scan,
    scan_summary,
    steps_for,
    to_sarif,
)
from .scanners import chosen, connect, dialects, line, mongo
from .scanners.database import MAX_TABLES
from .scanners.repo import read_alone
from .scanners.website import limits as _web_limits
from .scanners.website import safe_path


@asynccontextmanager
async def _life(_app):
    storage.stopped_by_restart()  # only the app runs scans: the command line beside it stops nothing
    yield
    if demo_db := sys.modules.get("dpdp_guard.demo_db"):  # loaded only when a demo database was asked for
        demo_db.stop()


app = FastAPI(title="DPDP Guard", lifespan=_life)
POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("DPDP_WORKERS", "2")))
PASSWORD = os.environ.get("DPDP_PASSWORD")
DB_ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("DPDP_DB_ALLOWED_HOSTS", "").split(",") if h.strip()}
DB_PORTS = {kind: dialects.PORTS[kind] for kind in dialects.FORM}
DB_CHOICES = "PostgreSQL, MySQL / MariaDB, SQL Server, Oracle or MongoDB"
HOST_RE = __import__("re").compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")


def allowed_db_hosts() -> set[str]:
    """Hosts from DPDP_DB_ALLOWED_HOSTS, those allowed on the Database hosts page and, for a single user on their own
    computer, that computer. Any other server still has to be allowed once."""
    own = {"127.0.0.1", "localhost"} if SINGLE_USER else set()
    return DB_ALLOWED_HOSTS | own | {h["host"] for h in storage.list_db_hosts()}


def build_db_url(kind, host, port, database, user, password) -> str:
    """Connection string from form fields; every part is URL-encoded so special characters in passwords work."""
    from sqlalchemy.engine import URL

    if kind not in DB_PORTS:
        raise ValueError(f"Choose {DB_CHOICES}")
    if kind == "mongodb" and not port and host.endswith(".mongodb.net"):  # MongoDB's own cloud gives a name, not a port
        kind, port = "mongodb+srv", None
    return URL.create(
        kind,
        username=user or None,
        password=password or None,
        host=host,
        port=int(port) if port else DB_PORTS.get(kind),
        database=database or None,
    ).render_as_string(hide_password=False)


STOPS: dict[str, threading.Event] = {}
# What a running scan is doing, line by line, for the live scan page (kept in memory, newest last, at most 400 lines).
# Only the scanner's own progress messages: names of pages, steps and tables, never a value or page content.
ACTIVITY: dict[str, list] = {}


def _log_activity(scan_id: str, kind: str, text: str) -> None:
    log = ACTIVITY.setdefault(scan_id, [])
    text = (text or "").strip()[:160]
    if not text or (log and log[-1]["text"] == text):
        return
    log.append({"n": (log[-1]["n"] + 1) if log else 1, "t": time.time(), "kind": kind, "text": text})
    del log[:-400]


RATE = int(os.environ.get("DPDP_RATE_PER_HOUR", "20"))
_hits: dict[str, deque] = defaultdict(deque)


PUBLIC = {"/healthz", "/login", "/login/sso", "/login/local", "/auth/callback", "/logout"}
AUTH_MODE = auth.mode()
# Local mode shows a sign-in screen with a role picker so each role's view can be tried. It never exists with SSO:
# there the identity provider proves who someone is and DPDP Guard's own grants decide what they may do.
# v3 default: one full-access user ("Owner") and no sign-in screen in local mode. DPDP_SINGLE_USER=0 brings back the
# local role picker (DPDP_LOCAL_LOGIN, DPDP_DEMO_ROLES); SSO and the shared password are never affected.
SINGLE_USER = auth.single_user()
LOCAL_LOGIN = AUTH_MODE == "open" and not SINGLE_USER and os.environ.get("DPDP_LOCAL_LOGIN", "1") != "0"
DEMO_ROLES = os.environ.get("DPDP_DEMO_ROLES") == "1"
LOCAL_ROLES = {k: auth.ROLES[k] for k in auth.ONBOARDING} if DEMO_ROLES else {"full": "Full access"}
# v3 hides these pages; their code stays and a setting brings each back. Hidden pages answer 404 (GET and POST).
SHOW = {
    "products": os.environ.get("DPDP_SHOW_PRODUCTS", "0") == "1",
    "learn": os.environ.get("DPDP_SHOW_LEARN", "0") == "1",
    # With SSO this page is where an Admin suspends someone, so it stays on there unless switched off explicitly.
    "users": os.environ.get("DPDP_SHOW_USERS", "1" if AUTH_MODE == "oidc" else "0") == "1",
}
HIDDEN_PAGES = {
    "products": ("/products",),
    "learn": ("/what-we-check", "/how-we-test", "/glossary"),
    "users": ("/admin/users", "/admin/invitations"),
}


def hidden_page(path: str) -> bool:
    """True when path belongs to a page that is switched off (the page itself or any of its form actions)."""
    return any(
        not SHOW[k] and any(path == p or path.startswith(p + "/") for p in prefixes)
        for k, prefixes in HIDDEN_PAGES.items()
    )


env.globals.update(under_a_year=under_a_year, YEAR_HINT=YEAR_HINT)  # Rule 8(3)
env.globals.update(role_names=auth.ROLES, auth_mode=AUTH_MODE, show=SHOW)
env.globals["website_limit"] = min(_web_limits()["default_pages"], _web_limits()["page_cap"])
env.globals["web_cap"] = _web_limits()["page_cap"]
env.globals["demo_mode"] = os.environ.get("DPDP_DEMO_SITE") == "1"
env.globals["demo_databases"] = lambda: _demo_databases_on()  # the two made-up databases on the Database tab
env.globals["schedules_on"] = os.environ.get("DPDP_SCHEDULES", "0") == "1"
# one Owner and no other people: sharing with viewers has no one to share with, so its label and button are hidden
env.globals["one_owner"] = SINGLE_USER
env.globals["guided"] = _lead.guided  # which view this person chose
env.globals["guided_offered"] = _lead.offered
env.globals["db_choices"] = dialects.FORM
env.globals["db_ports"] = DB_PORTS
env.globals.update(
    db_tiles=connectors.databases(),
    tile_of=connectors.tile,
    db_accounts={k: Markup(_escape(v, quote=False)) for k, v in connectors.accounts().items()},
    db_lines=line.CHOICES,
)
env.globals["db_most"] = MAX_TABLES
env.globals.update(code_services=connections.services, code_most=20)
env.filters["as_list"] = lambda x: x if isinstance(x, str) else json.dumps(x) if x else ""
from .report import personal_data_view as _pdv  # noqa: E402

env.globals["pd_view"] = _pdv


from .report import _dmy, _short_where  # noqa: E402,F401  (filters live with the templates; kept for tests)

_ERROR_TITLES = {
    400: "This could not be done",
    401: "Please sign in",
    403: "You cannot open this",
    404: "This page does not exist",
    409: "This could not be done",
    413: "This file is too big",
    429: "Too many scans in a short time",
}


@app.exception_handler(StarletteHTTPException)
async def error_page(request: Request, exc: StarletteHTTPException):
    """A person who follows a wrong link or sends an incomplete form gets a page in plain words. Programs, and the app's own
    scripts, still get JSON."""
    wants_page = "text/html" in request.headers.get("accept", "") and not request.url.path.startswith("/api/")
    if not wants_page or exc.status_code < 400:
        return await http_exception_handler(request, exc)
    said = str(exc.detail) if exc.detail and str(exc.detail) != "Not Found" else ""
    if exc.status_code == 404:
        said = said or "The address may be wrong, or the report was deleted."
    html = env.get_template("error.html").render(
        user=getattr(request.state, "user", None),
        title=_ERROR_TITLES.get(exc.status_code, "Something went wrong"),
        said=said,
        code=exc.status_code,
        auth_mode=AUTH_MODE,
        role_names=auth.ROLES,
        request=request,
        can=lambda p: auth.can(getattr(request.state, "user", None), p),
    )
    return HTMLResponse(html, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.middleware("http")
async def authenticate(request: Request, call_next):
    """Sets request.state.user. OIDC: session from the provider; Basic: one shared login; Open: local use."""
    if guard.from_elsewhere(request.method, request.headers):
        return Response("This change was asked for by another website, so it was refused.", status_code=403)
    asked = request.headers.get("host", "")
    if AUTH_MODE == "open" and not LOCAL_LOGIN and request.url.path != "/healthz" and guard.strange_host(asked):
        return Response(
            "DPDP Guard runs here without a sign-in, so it answers only under its own address. If this name is yours, "
            "add it to DPDP_ALLOWED_HOSTS.",
            status_code=403,
        )
    _lead.choose(request.cookies.get(_lead.COOKIE))
    response = await _authenticate(request, call_next)
    guard.protect(response)
    return response


async def _authenticate(request: Request, call_next):
    path = request.url.path
    if hidden_page(path):
        return Response("Not Found", status_code=404)
    if _demo_on() and (path.startswith("/demo-site/") or path in ("/analytics.js", "/en_US/fbevents.js")):
        request.state.user = None  # the demo website is public static content, like any website being scanned
        return await call_next(request)
    if AUTH_MODE == "oidc":
        user = None
        if path not in PUBLIC and request.session.get("uid"):
            # Re-read membership and grants on every request: suspensions and role changes apply at once (BR-13).
            user = storage.get_user(request.session["uid"])
            if not user or user["status"] != "active":
                request.session.clear()
                return Response(
                    "Your access to DPDP Guard has been suspended or removed. Ask an Admin.", status_code=403
                )
        if not user and path not in PUBLIC:
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                request.session["next"] = str(request.url.path)
                return RedirectResponse("/login", status_code=303)
            return Response("Sign in required", status_code=401)
        request.state.user = user
    elif AUTH_MODE == "basic":
        if path != "/healthz":
            ok, name = False, ""
            h = request.headers.get("authorization", "")
            if h.startswith("Basic "):
                try:
                    name, _, pw = base64.b64decode(h[6:]).decode().partition(":")
                    ok = secrets.compare_digest(pw, PASSWORD)
                except Exception:
                    ok = False
            if not ok:
                return Response(
                    "Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="DPDP Guard"'}
                )
            request.state.user = auth.local_user(name or "admin")
    elif LOCAL_LOGIN:
        persona = request.session.get("persona")
        if persona not in LOCAL_ROLES and path not in PUBLIC and not path.startswith("/login"):
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/login", status_code=303)
            return Response("Sign in required", status_code=401)
        request.state.user = (
            {**auth.local_user("Local demo"), "persona": True, "full_demo": True}
            if persona == "full" and not DEMO_ROLES
            else auth.persona_user(persona)
            if persona in LOCAL_ROLES
            else None
        )
    else:
        request.state.user = auth.owner_user() if SINGLE_USER else auth.local_user()
    return await call_next(request)


if AUTH_MODE == "oidc":
    from authlib.integrations.starlette_client import OAuth
    from starlette.middleware.sessions import SessionMiddleware

    app.add_middleware(
        SessionMiddleware,
        secret_key=os.environ["DPDP_SESSION_SECRET"],
        same_site="lax",
        https_only=os.environ.get("DPDP_SESSION_HTTPS_ONLY", "1") == "1",
        max_age=8 * 3600,
    )
    OAUTH = OAuth()
    OAUTH.register(
        "idp",
        server_metadata_url=os.environ["DPDP_OIDC_ISSUER"].rstrip("/") + "/.well-known/openid-configuration",
        client_id=os.environ["DPDP_OIDC_CLIENT_ID"],
        client_secret=os.environ["DPDP_OIDC_CLIENT_SECRET"],
        client_kwargs={"scope": "openid email profile"},
    )

    @app.get("/login", response_class=HTMLResponse)
    def login(request: Request):
        return HTMLResponse(
            env.get_template("login.html").render(
                mode="oidc",
                roles={k: auth.ROLES[k] for k in auth.ONBOARDING},
                personas=auth.PERSONAS,
                idp=os.environ.get("DPDP_OIDC_NAME", "your organisation's SSO"),
            )
        )

    @app.get("/login/sso")
    async def login_sso(request: Request):
        return await OAUTH.idp.authorize_redirect(request, str(request.url_for("auth_callback")))

    @app.get("/auth/callback", name="auth_callback")
    async def auth_callback(request: Request):
        tok = await OAUTH.idp.authorize_access_token(request)
        claims = dict(tok.get("userinfo") or {})
        try:  # Keycloak puts realm roles in the access token; verify it against the provider's keys
            from authlib.jose import JsonWebKey
            from authlib.jose import jwt as _jwt

            keys = JsonWebKey.import_key_set(await OAUTH.idp.fetch_jwk_set())
            at = _jwt.decode(tok["access_token"], keys)
            at.validate()
            claims = {**dict(at), **claims}
        except Exception:
            pass  # fall back to roles in the ID token / userinfo
        ident = auth.user_from_claims(claims)
        if not ident.get("sub"):
            return Response("The identity provider did not return a subject.", status_code=403)
        try:
            user, how = storage.sign_in(ident["sub"], ident.get("email"), ident["name"], ident["roles"])
        except storage.AccessError as e:
            return Response(str(e), status_code=403)
        request.session.clear()
        request.session["uid"] = user["id"]
        storage.audit(user["name"], "login", user.get("email") or "", ",".join(user["roles"]))
        return RedirectResponse(request.session.pop("next", "/"), status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=303)


if LOCAL_LOGIN:
    from starlette.middleware.sessions import SessionMiddleware

    app.add_middleware(
        SessionMiddleware,
        secret_key=os.environ.get("DPDP_SESSION_SECRET") or secrets.token_hex(32),
        same_site="lax",
        https_only=False,
        max_age=8 * 3600,
    )

    @app.get("/login", response_class=HTMLResponse)
    def login(request: Request):
        return HTMLResponse(
            env.get_template("login.html").render(
                mode="local",
                roles=LOCAL_ROLES,
                personas={**auth.PERSONAS, "full": "Website, repository and database scans"},
            )
        )

    @app.post("/login/local")
    def login_local(request: Request, role: str = Form("")):
        if role not in LOCAL_ROLES:
            return RedirectResponse("/login", status_code=303)
        request.session.clear()
        request.session["persona"] = role
        storage.audit(LOCAL_ROLES[role] + " (local)", "login", "local", role)
        return RedirectResponse("/", status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)


if SINGLE_USER:

    @app.get("/login")
    @app.get("/logout")
    def no_sign_in():
        """Single-user mode has no sign-in: old bookmarks to the sign-in page open the app."""
        return RedirectResponse("/", status_code=303)


def _user(request: Request) -> dict:
    """The person behind a request. Without one: somebody with no rights, never an administrator."""
    return getattr(request.state, "user", None) or {**auth.local_user("anonymous"), "roles": [], "single_user": False}


def _back(form) -> str:
    """The page to return to: always one of ours. "//host" and a backslash would leave the app."""
    back = str(form.get("back") or "/")
    return back if back.startswith("/") and not back.startswith("//") and "\\" not in back else "/"


def _need(request: Request, perm: str) -> dict:
    u = _user(request)
    if not auth.can(u, perm):
        raise HTTPException(
            403, f"Your role does not allow this ({perm}). Roles: {', '.join(u.get('roles', [])) or 'none'}"
        )
    return u


def page(request: Request, name: str, **ctx) -> HTMLResponse:
    u, status = _user(request), ctx.pop("status_code", 200)
    return HTMLResponse(
        env.get_template(name).render(
            user=u,
            can=lambda p: auth.can(u, p),
            auth_mode=AUTH_MODE,
            role_names=auth.ROLES,
            **{"request": request, **ctx},
        ),
        status_code=status,
    )


def _rate_limited(ip: str) -> bool:
    now, q = time.time(), _hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE:
        return True
    q.append(now)
    return False


def db_url_error(url: str) -> str | None:
    """Web scans may reach only database hosts the administrator listed; never local files."""
    allowed = allowed_db_hosts()
    try:
        from sqlalchemy.engine import make_url

        u = make_url(url)
    except Exception:
        return "Not a valid connection string. Use postgresql://user:password@host:5432/dbname or mysql://..."
    if u.get_backend_name() not in {*dialects.FORM, "mariadb"}:
        return f"The web app can scan {DB_CHOICES}"
    if u.query or u.drivername not in {*dialects.FORM, "mariadb", "mongodb+srv", *dialects.DRIVERS.values()}:
        return "Use the database fields without connection parameters."
    if (u.host or "").lower() not in allowed:
        return f"The host {u.host or '(none)'} is not on the allowed list. " + (
            "Allow it once with the link below the host."
            if SINGLE_USER
            else "An Admin or Engineer can allow it on the Database hosts page."
        )
    return None


def _queue_ad_hoc(scan_id, repo, token, site, db_url, settings, mode, db_policy=None):
    if not token and not db_url:
        return POOL.submit(_work, scan_id, repo, None, site, None, settings, mode)
    handle = jobs.issue(scan_id, token, db_url)
    try:
        return POOL.submit(_consume, scan_id, handle, repo, site, settings, mode, db_policy)
    except Exception:
        jobs.discard(handle)
        storage.update_scan(scan_id, status="error", error="Could not queue scan. Reconnect to retry.")
        raise


def _consume(scan_id, handle, repo, site, settings, mode, db_policy=None):
    credentials = jobs.take(handle, scan_id)
    if credentials is None:
        storage.update_scan(scan_id, status="error", error="Connection expired. Reconnect to run a new scan.")
        return
    token, db_url = credentials
    if db_url and db_url_error(db_url):
        storage.update_scan(scan_id, status="error", error="Database host no longer allowed.")
        return
    _work(scan_id, repo, token, site, db_url, settings, mode, db_policy)


def _queue_upload(scan_id, upload, label, mode):
    """Queue a scan of uploaded files. From here on the job closes them, or the timer of jobs.py when it never starts."""
    handle = jobs.hold(scan_id, upload)
    upload.queued = True
    try:
        POOL.submit(_consume_upload, scan_id, handle, label, mode)
    except Exception:
        jobs.discard(handle)
        storage.update_scan(scan_id, status="error", error="Could not queue scan. Upload the files again.")
        raise


def _consume_upload(scan_id, handle, label, mode):
    upload = jobs.take(handle, scan_id)
    if upload is None:
        storage.update_scan(
            scan_id,
            status="error",
            error="The scan could not start within 10 minutes, so the uploaded files were removed. Upload them again.",
        )
        return
    try:
        _work(scan_id, None, None, None, mode=mode, files=(upload.files, label))
    finally:
        upload.close()


def _consume_folder(scan_id, key, label, mode):
    """A one-time check of a folder. The owner's list is read again when the job starts."""
    try:
        folder = file_source.open_folder(key)
    except file_source.Refused as e:
        storage.update_scan(scan_id, status="error", error=f"Not started: {e}")
        return
    _work(scan_id, None, None, None, mode=mode, files=(folder["path"], label))


def _tested(may_write: bool) -> dict:
    """For a database whose session cannot be made read-only: what the account itself may do."""
    if may_write:
        return {
            "message": "Connected, but this account can change data. The scan only reads. Use a read-only account to be safe"
        }
    return {"message": "Connected · This account can only read"}


def _test_database(url):
    from sqlalchemy import text

    from .scanners.database import _engine

    if url.startswith("sqlite:///") and _demo_path(url):
        return {"message": "Connected · demo SQLite copy opened read-only"}
    if db_url_error(url):
        raise HTTPException(400, "Check the database host and connection settings.")
    try:
        if mongo.is_address(url):
            return _tested(mongo.may_write(url))
        engine, backend = _engine(url)
        try:
            with engine.connect() as conn:
                if backend == "oracle":  # refuses the transaction itself, before the first statement
                    conn.execute(text("SELECT 1 FROM dual"))
                    return {"message": "Connected · Read-only session verified"}
                if (may := dialects.may_write(conn, backend)) is not None:  # SQL Server has no read-only session
                    return _tested(may)
                query = (
                    "SHOW transaction_read_only"
                    if backend == "postgresql"
                    else "SELECT @@session.transaction_read_only"
                )
                if str(conn.execute(text(query)).scalar()).lower() not in ("on", "1", "true"):
                    raise ValueError()
        finally:
            engine.dispose()
    except Exception:
        raise HTTPException(400, "Could not verify a read-only session. Check access and settings.") from None
    return {"message": "Connected · Read-only session verified"}


def _five_points(user, url: str, how: dict):
    """The test that the pages show. A server that is not on the list is never contacted."""
    if url.startswith("sqlite:///"):
        return _test_database(url)
    if err := db_url_error(url):
        from sqlalchemy.engine import make_url

        try:
            host = (make_url(url).host or "").lower()
        except Exception:
            host = ""
        may = auth.can(user, "settings.databases")
        new = bool(HOST_RE.match(host)) and host not in allowed_db_hosts()
        said = {
            "detail": err
            if not new
            else f"{host} is not on the list of allowed servers yet. We have not contacted it."
            + ("" if may else " Ask an Admin or Engineer to allow it.")
        }
        return JSONResponse(said | ({"host": host, "may_allow": may} if new else {}), 400)
    return connect.test(url, how)


@app.post("/database/test")
def test_database(
    request: Request,
    db_input: str = Form("fields"),
    db_url: str = Form(""),
    db_kind: str = Form(""),
    db_host: str = Form(""),
    db_port: str = Form(""),
    db_name: str = Form(""),
    db_user: str = Form(""),
    db_password: str = Form(""),
    db_line: str = Form("auto"),
    db_ca: str = Form(""),
):
    user = _need(request, "scan.database")
    _need(request, "source.manage")
    if db_input != "url":
        try:
            db_url = build_db_url(
                db_kind, db_host.strip(), db_port.strip(), db_name.strip(), db_user.strip(), db_password
            )
        except ValueError:
            raise HTTPException(400, "Check database type and port.") from None
    if why := line.fault(dialects.family(db_url.split(":")[0].split("+")[0]), db_line, db_ca):
        raise HTTPException(400, why)
    return _five_points(user, db_url, line.of({"line": db_line, "ca": db_ca}))


@app.post("/sources/{sid}/test")
def test_source_connection(request: Request, sid: str):
    user = _user(request)
    if not auth.can_source(user, "scan.database", sid):
        raise HTTPException(403, "Database scan access required")
    src = _src_or_404(sid)
    if src["kind"] != "database":
        raise HTTPException(400, "Choose a database source")
    try:
        _check_run(user, src)
        url = _source_job(src)[3]
    except RunRefused as exc:
        raise HTTPException(exc.code, "Check source access and connection settings.") from None
    except Exception:
        raise HTTPException(400, "Reconnect this source.") from None
    storage.audit(user["name"], "source.test", sid)
    return _five_points(user, url, line.of(src["settings"]))


def _work(
    scan_id,
    repo_url,
    token,
    site_url,
    db_url=None,
    site_settings=None,
    mode=None,
    db_policy=None,
    files=None,
    access=None,
):
    stop = STOPS.setdefault(scan_id, threading.Event())
    from . import policy, record, scope

    row = storage.get_scan(scan_id) or {}
    mode = mode or row.get("scan_mode") or None
    if db_policy is None and row.get("scan_type") != "public":
        db_policy = {"custom_types": policy.own_types()}  # code and website scans use the organisation's own types too
    off = scope.parse(row.get("left_out"))
    to_fix: list = []  # primary keys only; stored encrypted, never in the report
    pictures: list = []  # masked pictures of public pages; stored apart, never in the report
    try:
        storage.update_scan(scan_id, step="Validating")
        demo_repo = _demo_path(Path(repo_url).name) if repo_url and "://" not in repo_url else None
        local = bool(demo_repo) and demo_repo == Path(repo_url).resolve()  # the seeded demo folder only
        with read_alone():  # no file may hold up the scan
            report = run_scan(
                repo_url,
                token,
                site_url,
                scan_id=scan_id,
                allow_local=local,
                db_url=db_url,
                stop=stop,
                site_settings=site_settings,
                db_policy=db_policy,
                found=lambda item: None if item["rule_id"] in off else storage.live_add(scan_id, item),
                # which rows to fix: In-depth scans of an organisation source only, never an external check
                locate=to_fix.extend if storage.locators_wanted({**row, "scan_mode": mode}) else None,
                picture=pictures.append if storage.pictures_on() else None,
                left_out=off,
                files=files,
                mode=mode,
                **({"repo_access": access} if access else {}),
                detail=lambda m: (storage.update_scan(scan_id, detail=m[:160]), _log_activity(scan_id, "detail", m)),
                progress=lambda m: (
                    storage.update_scan(scan_id, step=m, detail="", activity=""),
                    _log_activity(scan_id, "step", m),
                ),
                outcome=lambda st, state: storage.log_step(scan_id, st, state),
            )
        row = storage.get_scan(scan_id)
        storage.update_scan(scan_id, step="Generating report")
        report.setdefault("meta", {})["scan_type"] = row.get("scan_type") or "org"
        prev = (
            storage.get_scan(row["parent_id"])
            if row.get("parent_id")
            else None  # two uploads with the same name can hold different files: never compared
            if file_source.is_upload(row.get("db_label"))
            else storage.previous_scan(
                repo_url,
                site_url,
                row["created_at"],
                row.get("db_label"),
                row.get("scan_type") or "org",
                row.get("initiated_by") or row.get("initiator") or "",
                mode=row.get("scan_mode") or "standard",
                source_id=row.get("source_id"),
            )
        )
        if prev and access and not row.get("source_id") and _branch_said(prev["report"]) != _branch_said(report):
            prev = None  # another branch is other code: nothing in it was fixed
        report["comparison"] = engine.compare(report, prev["report"] if prev else None)
        if (report.get("inventory") or {}).get("database"):  # a table that is not there any more is never a repair
            same = [s for s in storage.list_scans(1_000_000) if record.target(s) == record.target(row)]
            before = [s for s in same if s["id"] != scan_id and (s["created_at"] or 0) < row["created_at"]]
            if away := record.not_there(record.entries(before), report):
                report["lost_tables"] = away
            if came := record.new_tables(record.entries(before), report):
                report["new_tables"] = came
        org_checks(row, report)  # the stored score includes our register and policy checks, as the report does
        points.snapshot(report, _assess(report))
        if (report.get("inventory") or {}).get("database"):
            storage.locators_save(scan_id, to_fix)
        storage.pictures_save(scan_id, pictures)
        storage.update_scan(
            scan_id,
            status="done",
            step="Done",
            score=report["score"],
            risk=report["risk"],
            report=report,
            summary=json.dumps(scan_summary(report)),
        )
        record.save(scan_id, report)
    except Exception as e:  # never leak token or database password
        import logging

        logging.getLogger("dpdp_guard").error("scan %s failed: %s", scan_id, type(e).__name__)
        msg = f"Scan could not finish ({type(e).__name__}). Retry or check the scanner configuration."
        storage.update_scan(scan_id, status="error", error=msg)
    finally:
        STOPS.pop(scan_id, None)


def _my_scans(user, limit=200):
    return [s for s in storage.list_scans(limit) if auth.can_view_scan(user, s)]


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if _lead.guided():
        from .routes_lead import home

        return home(request, _user(request))
    return _home(request)


HISTORY_PAGE = 50


def _day_start(text: str) -> float | None:
    """A date from a filter as a time, or None when it is not a date."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").timestamp()
    except ValueError:
        return None


def _history(request: Request, view, source, kind, status, since, until) -> dict:
    """The record behind the History page and its download: scans, or gaps, after the filters. Only what this person
    may see; unknown filters are ignored and never echoed."""
    from . import dashboard, findings, record

    u = _user(request)
    rows = [s for s in storage.list_scans(1_000_000) if auth.can_view_scan(u, s)]
    sources = {s["id"]: s for s in _visible_sources(u)}
    view = "gaps" if view == "gaps" else "scans"
    source = source if source in sources or source == "none" else ""
    kind = kind if kind in ("website", "repo", "database", "files") else ""
    status = status if view == "gaps" and status in ("open", "fixed", "back") else ""
    begin, end = _day_start(since), _day_start(until)
    since, until = since if begin else "", until if end else ""
    end = end + 86400 if end else None  # the last day counts in full
    for s in rows:
        s["kind"], s["name"] = dashboard.kind(s), dashboard.name(s)
        s["source_name"] = sources.get(s.get("source_id") or "", {}).get("name")
    if source == "none":
        rows = [s for s in rows if not s["source_name"]]
    elif source:
        rows = [s for s in rows if s.get("source_id") == source]
    if kind:
        rows = [s for s in rows if s["kind"] == kind]
    # Lives are worked out from the whole record of a source; dates choose what is shown, never what is known.
    lives: dict[str, list] = defaultdict(list)
    for e in record.entries(rows):
        lives[e["target"]].append(e)
    label = {record.target(s): s["source_name"] or s["name"] for s in rows}
    then, all_gaps, now = {}, [], time.time()
    for key, seen in lives.items():
        then |= record.changes(seen)
        decided = _decided(seen[-1]["id"], u)
        for g in record.gaps(seen):
            if g["status"] == "open" and g["last"] is seen[-1] and g["rule_id"] in decided:
                g["status"] = "decided"
            g |= {"source": label[key], "strip": record.strip(seen, g["rule_id"]), "asked": seen[-1]["id"]}
            g["age"] = record._days(g["first"]["at"], now)
            all_gaps.append(g)
    inside = lambda a, b: (not begin or b >= begin) and (not end or a < end)
    if view == "gaps":
        out = [g for g in all_gaps if inside(g["first"]["at"], (g.get("end") or g["last"])["at"])]
        is_open = lambda g: g["status"] in ("open", "unchecked")
        want = {"open": is_open, "fixed": lambda g: g["status"] == "fixed", "back": lambda g: g["times"] > 0}
        out = [g for g in out if not status or want[status](g)]
        out.sort(key=lambda g: (not is_open(g), g["kind"] != "fix", -g["age"]) if is_open(g) else (True, False, 0))
        for g in out:
            law = findings.law(g["rule_id"], _own_refs(g["rule_id"]))
            g["law"] = law["short"] if law else ""
    else:
        out = [s | {"then": then.get(s["id"])} for s in rows if inside(s["created_at"] or 0, s["created_at"] or 0)]
    return {
        "view": view,
        "rows": out,
        "T": record.totals(all_gaps),
        "sources": sorted(sources.values(), key=lambda x: x["name"].lower()),
        "f_source": source,
        "f_kind": kind,
        "f_status": status,
        "f_since": since,
        "f_until": until,
    }


def _own_refs(rule_id: str) -> list[str]:
    from . import register

    return (register.CHECKS.get(rule_id) or {}).get("ref") or []


def _decided(scan_id: str, u: dict) -> set[str]:
    """Checks of the latest scan that a reviewer has settled as not an issue. Decisions are kept beside the scan, so
    they never change the record itself."""
    org = u.get("org_id", "default")
    if not storage.reviews(scan_id, org) and not storage.resolutions(scan_id, org):
        return set()
    p = _points(storage.get_scan(scan_id))
    still = {i["rule_id"] for i in p["todo"] if i["state"] in ("fix", "review") and not i.get("dismissed")}
    return {i["rule_id"] for i in p["checks"]} - still


@app.get("/history", response_class=HTMLResponse)
def history(
    request: Request,
    view: str = "",
    source: str = "",
    kind: str = "",
    status: str = "",
    since: str = "",
    until: str = "",
    p: int = 1,
):
    """Two views of the record: every scan with what it found at that time, and every gap with its life."""
    from . import dashboard, record

    H = _history(request, view, source, kind, status, since, until)
    total = len(H["rows"])
    pages = max(1, -(-total // HISTORY_PAGE))
    page_no = min(max(1, p), pages)
    H["rows"] = H["rows"][(page_no - 1) * HISTORY_PAGE : page_no * HISTORY_PAGE]
    now = time.time()
    if H["view"] == "scans":
        for s in H["rows"]:
            at = datetime.fromtimestamp(s.get("created_at") or 0)
            s |= {"when": dashboard.ago(s.get("created_at"), now), "date": f"{at:%d %b %Y}", "clock": f"{at:%H:%M}"}
    said = {
        "fix": "to fix",
        "check": "to check",
        "pass": "passed",
        "found": "found, to confirm",
        "untested": "not checked",
        "na": "does not apply",
    }
    words = {
        "gap_words": record.gap_words,
        "answer_words": record.answer_words,
        "proof_words": record.proof_words,
        "moved_words": record.moved_words,
        "what_to_do": record.what_to_do,
        "day": record.day,
        "STATUS": record.STATUS,
        "SAID": said | {"decided": "decided"},
    }
    return page(request, "history.html", total=total, page_no=page_no, pages=pages, **H, **words)


@app.get("/history.csv")
def history_csv(
    request: Request,
    view: str = "",
    source: str = "",
    kind: str = "",
    status: str = "",
    since: str = "",
    until: str = "",
):
    """The record as a spreadsheet: names, dates, results and places, never a value."""
    from . import record

    _need(request, "report.pdf")
    H = _history(request, view, source, kind, status, since, until)
    if H["view"] == "gaps":
        text = record.gaps_csv([g | {"ref": _own_refs(g["rule_id"])} for g in H["rows"]])
    else:
        text = record.scans_csv(H["rows"])
    storage.audit(_user(request)["name"], "history.export", H["view"], f"{len(H['rows'])} lines")
    name = f"dpdp-guard-{H['view']}-{date.today().isoformat()}.csv"
    return Response(
        "\ufeff" + text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _home(request: Request, form=None, errors=None, status=200):
    """The home page; also re-shown with field errors when a scan cannot start."""
    u = _user(request)
    scans = _my_scans(u)
    schedules = storage.list_schedules()
    for x in schedules:
        x["next"] = datetime.fromtimestamp(x["next_at"]).strftime("%d %b %Y %H:%M")
    visible = _visible_sources(u)
    runnable = [x for x in visible if x["enabled"] and auth.can_source(u, _scan_perm(x["kind"]), x["id"])]
    dash = _dashboard(scans, u, visible, runnable)
    from . import modes, scope
    from .scanners.website import limits as web_limits

    cap = web_limits()["page_cap"]
    plans = {
        m: {
            k + once: modes.plan(m, kinds, public=bool(once), cap_pages=cap, saved=not once)
            for k, kinds in (
                ("website", ["website"]),
                ("repo", ["repo"]),
                ("database", ["database"]),
                ("files", ["files"]),
                ("both", ["website", "repo"]),
            )
            for once in ("", "-once")
        }
        for m in modes.MODES
    }
    resp = page(
        request,
        "index.html",
        plans=plans,
        looked_for=scope.looked_for(),
        also={k: scope.information(k) for k in ("website", "repo", "database", "files")},
        scopes={k: scope.groups(k) for k in ("website", "repo", "database", "files")},
        mode_defs=modes.MODES,
        recent=scans,
        db_hosts=sorted(allowed_db_hosts()),
        folders=file_source.folders(),
        upload_limit=file_source.upload_limit(),
        upload_files=file_source.UPLOAD_FILES,
        alerts=alerts(u),
        schedules=schedules,
        form=form or {},
        errors=errors or {},
        runnable=runnable,
        connected=connections.shown(u.get("org_id", "default")) if auth.can(u, "source.manage") else [],
        idem=uuid.uuid4().hex,
        dash=dash,
        profile_done=assurance.assess({}, _facts())["coverage"]["profile_complete"],
        **_demo_here(request, u, ""),
    )
    resp.status_code = status
    return resp


def _start_panel(u, visible):
    """First-run and returning view (brief §11): readiness at a glance, what changed, and an onboarding checklist."""
    from . import diff

    org = u.get("org_id", "default")
    try:
        entries, _, R = _readiness(u)
    except Exception:  # a broken historical report must never take the home page down
        entries, R = [], None
    changed = None
    for src in visible:
        done = [r for r in storage.scans_for_source(src["id"], 5) if r["status"] == "done"]
        if len(done) >= 2:
            cur, prev = storage.get_scan(done[0]["id"]), storage.get_scan(done[1]["id"])
            if cur and prev and isinstance(cur.get("report"), dict) and isinstance(prev.get("report"), dict):
                d = diff.changes(cur["report"], prev["report"])
                lines = d["worse"][:2] + d["better"][:2] + d["lines"][:1]
                if lines:
                    changed = {"source": src, "scan_id": done[0]["id"], "lines": lines[:4], "score": d["score"]}
                    break
    prof = storage.policy_get(org)
    steps = [
        ("Connect a website, repository, database or folder", bool(visible), "/sources"),
        ("Run a first scan", bool(entries), "/sources"),
        ("Declare the personal data you hold", bool(storage.register_rows(org)), "/register"),
        ("Complete the DPDP questionnaire", all(k in prof for k in ("contacts", "breach", "processors")), "/policy"),
        ("Give every source an owner", bool(visible) and all(x.get("owner_name") for x in visible), "/sources"),
    ]
    if SHOW["products"]:
        steps.append(("Group sources into products", bool(storage.products(org)), "/products"))
    return {
        "org": storage.org_name(org),
        "R": R,
        "changed": changed,
        "steps": steps,
        "done": sum(1 for _, ok, _ in steps if ok),
    }


def _dashboard(scans, user=None, sources=(), runnable=()):
    """Live figures for the home page (reviewer decisions and paperwork evidence count at once). See dashboard.py."""
    from . import dashboard

    def load(sid):
        return _tag(storage.get_scan(sid))

    return dashboard.build(
        scans, _points, load, progress=progress_pct, sources=sources, runnable=[x["id"] for x in runnable]
    )


CODE_HOSTS = (
    "github.com",
    "www.github.com",
    "gitlab.com",
    "bitbucket.org",
    "raw.githubusercontent.com",
    "gist.github.com",
)


def _host(url: str) -> str:
    from urllib.parse import urlparse

    u = urlparse(url if "://" in url else "https://" + url)
    return (u.hostname or "").lower()


def _repo_key(url: str) -> str:
    """A repository address without scheme, www., case, trailing slash or .git: the same repository either way."""
    u = (url or "").strip().lower()
    for p in ("https://", "http://", "git+https://"):
        u = u.removeprefix(p)
    return u.removeprefix("www.").rstrip("/").removesuffix(".git").rstrip("/")


def match_source(mode: str, repo_url: str, site_url: str, org="default") -> dict | None:
    """The enabled saved source a New scan address belongs to: the same repository URL, or the same website host.
    Several websites on one host (the demo's before and after) match by the longest path prefix; a tie matches none."""
    from urllib.parse import urlparse

    if mode == "repo" and repo_url:
        key = _repo_key(repo_url)
        hits = [
            s
            for s in storage.list_sources(org)
            if s["kind"] == "repo"
            and s["enabled"]
            and _repo_key(s["target"]) == key
            and not s["settings"].get("branch")  # an address says nothing about a branch
        ]
        return hits[0] if len(hits) == 1 else None
    if mode == "website" and site_url:
        host = _host(site_url).removeprefix("www.")
        hits = [
            s
            for s in storage.list_sources(org)
            if s["kind"] == "website" and s["enabled"] and _host(s["target"]).removeprefix("www.") == host
        ]
        if len(hits) > 1:
            path = urlparse(site_url).path or "/"
            pre = [
                (len(urlparse(s["target"]).path or "/"), s)
                for s in hits
                if path.startswith(urlparse(s["target"]).path or "/")
            ]
            best = max((n for n, _ in pre), default=None)
            hits = [s for n, s in pre if n == best]
        return hits[0] if len(hits) == 1 else None
    return None


def website_url_error(url: str) -> str | None:
    """Field error for the Website box (US-1.3, WS-01, AC-01): repository links, malformed or unsafe addresses."""
    if _host(url) in CODE_HOSTS:
        return "This looks like a code repository link. Choose 'Code repository' and paste it in the repository box, or enter the website address here."
    from .scanners.website import INSIDE, inside_a_network, prepare_url

    try:
        if inside_a_network(prepare_url(url)):
            return INSIDE  # said in the form: a scan would start and then fail
    except ValueError as e:
        return str(e)
    return None


def website_settings(form) -> tuple[dict, dict]:
    """Approved website settings from a form: page limit (capped), consent journeys, optional notice URL."""
    from .scanners.website import limits, prepare_url

    lim, errors, out = limits(), {}, {}
    if form.get("scan_mode"):
        out["scan_mode"] = form["scan_mode"]  # page and time limits come from the mode (modes.py)
    raw = (form.get("page_limit") or "").strip()  # an explicit page limit overrides the preset
    if raw:
        if not raw.isdigit() or not 1 <= int(raw) <= lim["page_cap"]:
            errors["page_limit"] = f"Choose between 1 and {lim['page_cap']} pages"
        else:
            out["page_limit"] = int(raw)
    out["accept_journey"] = form.get("accept_journey") in ("on", "1", "true")
    if "preferences_journey" in form:
        out["preferences_journey"] = form.get("preferences_journey") in ("on", "1", "true")
    else:
        out["preferences_journey"] = form.get("skip_preferences") not in ("on", "1", "true")
    nu = (form.get("notice_url") or "").strip()
    if nu:
        try:
            out["notice_url"] = prepare_url(nu)
        except ValueError as e:
            errors["notice_url"] = str(e)
    ex = [x.strip() for x in (form.get("exclude_paths") or "").split(",") if x.strip()]
    if any(not x.startswith("/") or safe_path(x) != x for x in ex):
        errors["exclude_paths"] = "Paths start with /, separated by commas"
    elif ex:
        out["exclude_paths"] = ex[:20]
    return out, errors


def repo_url_error(url: str) -> str | None:
    """Only links to a repository at github.com or gitlab.com are accepted here (US-1.3)."""
    service, server = repositories.by_address(url)
    if not service or not service.path.fullmatch(connections.repository_of(url, server)):
        return (
            "This is not a link to a GitHub repository or a GitLab project. Use the form https://github.com/owner/repo, "
            "or choose 'Website' to scan a website."
        )
    return None


@app.get("/legal/{name}.pdf")
def legal_pdf(name: str):
    """Official gazette PDFs that every obligation quotes (FR: two official references)."""
    if name not in ("act", "rules", "order", "corrigenda"):
        raise HTTPException(404, "Not found")
    return FileResponse(rulepack.ROOT / "legal" / f"{name}.pdf", media_type="application/pdf")


@app.post("/scan")
def start(
    request: Request,
    mode: str = Form("both"),
    repo_url: str = Form(""),
    token: str = Form(""),
    site_url: str = Form(""),
    db_url: str = Form(""),
    db_kind: str = Form("postgresql"),
    db_host: str = Form(""),
    db_port: str = Form(""),
    db_name: str = Form(""),
    db_user: str = Form(""),
    db_password: str = Form(""),
    db_input: str = Form("fields"),
    db_service: str = Form(""),
    db_line: str = Form("auto"),
    db_ca: str = Form(""),
    tables_out: str = Form(""),
    tables_known: str = Form(""),
    idem: str = Form(""),
    page_limit: str = Form(""),
    notice_url: str = Form(""),
    exclude_paths: str = Form(""),
    accept_journey: str = Form(""),
    skip_preferences: str = Form(""),
    scan_type: str = Form("public"),
    depth: str = Form(""),
    scan_mode: str = Form(""),
    scan_depth: str = Form(""),
    confirm_deep: str = Form(""),
    source_id: str = Form(""),
    source_name: str = Form(""),
    scoped: str = Form(""),
    check: list[str] = Form([]),
    demo_source: str = Form(""),
):
    from . import modes, policy

    if mode == "files":  # the page sends files to /scan/files, which counts their size while they arrive
        return _home(request, {"mode": "files"}, {"files": "The files did not arrive. Choose them again."}, 400)
    if mode == "database" and demo_source:  # the demo database is a saved source: it runs as one
        mode, source_id = "source", demo_source

    if mode == "source":  # v3 "Saved source": its saved target, settings and password, exactly as Run uses them
        src = storage.get_source(source_id) if source_id else None
        if not src or not src.get("enabled", True):
            raise HTTPException(400, "Choose one of your saved sources")
        run_mode = _source_mode({"scan_mode": scan_mode or scan_depth, "confirm_deep": confirm_deep})
        off = _left_out(src["kind"], scoped, check)
        try:
            ids = launch(_user(request), [src], mode=run_mode, left_out=off)
        except RunRefused as e:
            _refused(e)
        return RedirectResponse(f"/scan/{ids[0]}", status_code=303)

    form = {
        "page_limit": page_limit,
        "notice_url": notice_url,
        "exclude_paths": exclude_paths,
        "accept_journey": accept_journey,
        "skip_preferences": skip_preferences,
        "depth": depth,
        "scan_type": scan_type,
    }
    off = _left_out(mode, scoped, check)
    scan_mode = modes.normalise(scan_mode or scan_depth)
    form["scan_mode"] = scan_mode
    idem = (idem or "")[:64]
    # "Owned by our organisation" (v5, every kind): ticked saves the target as a data source and compares it with our register and
    # policy; not ticked is a one-off check with DPDP Act and Rules only, visible to whoever ran it. A typed address of a
    # saved source still runs as that source (matched below).
    scan_type = "org" if scan_type == "org" else "public"
    form["scan_type"] = scan_type
    if mode == "database":
        user = _need(request, "scan.database")
        _need(request, "source.manage")  # choosing a new database target; others run registered sources (BR-23)
    elif scan_type == "public":  # one-off check; only the person who ran it sees the result
        user = _need(request, "scan.public_check")
    else:
        user = _need(request, "scan.run")  # saving it as a source is checked below, after matching
    if not modes.allowed(scan_mode, scan_type):
        raise HTTPException(
            400, "In-depth is for organisation sources. Tick 'Owned by our organisation', or choose a shorter mode."
        )
    if scan_mode == "deep" and confirm_deep not in ("on", "1", "true"):
        raise HTTPException(
            400, "Deep mode reads up to 250 pages or 100,000 files. Confirm the expanded scope to run it."
        )
    repo_url, token, site_url, db_url = repo_url.strip(), token.strip() or None, site_url.strip(), db_url.strip()
    if mode == "database":
        # Never echo the password or the pasted string back to the page.
        keep = {
            "mode": "database",
            "db_kind": db_kind,
            "db_host": db_host.strip(),
            "db_port": db_port.strip(),
            "db_name": db_name.strip(),
            "db_user": db_user.strip(),
            "db_input": db_input,
            "left_out": off,
            "db_service": db_service,
            "db_line": db_line,
            "db_ca": db_ca[: line.MOST],
            "tables_out": tables_out,
            "tables_known": tables_known,
        }
        errors = {}
        if db_input == "url":
            if not db_url:
                errors["db_url"] = "Paste the connection string"
        else:
            h = db_host.strip().lower()
            if not h:
                errors["db_host"] = "Enter the database host"
            elif not HOST_RE.match(h):
                errors["db_host"] = "Use a host name or IP address only, without http:// or a port"
            if db_port.strip() and not (db_port.strip().isdigit() and 0 < int(db_port) < 65536):
                errors["db_port"] = "Port must be a number between 1 and 65535"
            if not db_name.strip():
                errors["db_name"] = "Enter the database name"
            if not db_user.strip():
                errors["db_user"] = "Enter the read-only user name"
            if not errors:
                try:
                    db_url = build_db_url(db_kind, h, db_port.strip(), db_name.strip(), db_user.strip(), db_password)
                except ValueError as e:
                    errors["db_kind"] = str(e)
        if not errors:
            err = db_url_error(db_url)
            if err:
                errors["db_host" if db_input != "url" else "db_url"] = err
        engine_ = dialects.family(db_url.split(":")[0].split("+")[0]) if db_input == "url" else db_kind
        chose, wrong = _chosen(keep, engine_)
        errors |= wrong
        prior = storage.scan_by_idem(idem)
        if prior:  # the same submission again (double click or browser retry): one job only
            return RedirectResponse(f"/scan/{prior}", status_code=303)
        if not errors and scan_type == "org":
            src, errs = _save_typed_source(
                request,
                user,
                "database",
                form=_db_source_form(db_input, db_url, keep, db_password, source_name) | _choice_of(keep),
            )
            names = {
                "host": "db_host",
                "port": "db_port",
                "database": "db_name",
                "user": "db_user",
                "secret": "db_password",
            }
            errors = {names.get(k, k): v for k, v in errs.items()}
            keep["scan_type"] = "org"
            if src:
                return _launch_saved(user, src, scan_mode, idem, off)
        if errors:
            keep["source_name"] = source_name
            return _home(request, keep, errors, 400)
        if _rate_limited(request.client.host if request.client else "?"):
            raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
        from .scanners.database import safe_label

        scan_id = uuid.uuid4().hex[:10]
        label = safe_label(db_url)
        storage.create_scan(
            scan_id,
            "",
            "",
            label,
            db_label=label,
            run_kind="run",
            initiated_by=user.get("id") or "",
            initiator=user["name"],
            idem=idem,
            scan_type="public",
            scan_mode=scan_mode,
            left_out=",".join(off),
        )
        storage.audit(user["name"], "scan.start", label, f"external check, mode {scan_mode}")
        _queue_ad_hoc(scan_id, None, None, None, db_url, None, scan_mode, policy.connection_policy(chose) or None)
        return RedirectResponse(f"/scan/{scan_id}", status_code=303)
    if mode == "website":
        repo_url, token = "", None
    elif mode == "repo":
        site_url = ""
    need = {"website": [site_url], "repo": [repo_url], "both": [site_url, repo_url]}.get(mode)
    if need is None:
        raise HTTPException(400, "Choose what to scan")
    errors = {}
    if mode in ("website", "both"):
        errors["site_url"] = (
            website_url_error(site_url) if site_url else "Enter the website address, for example example.com"
        )
    if mode in ("repo", "both"):
        errors["repo_url"] = repo_url_error(repo_url) if repo_url else "Enter the link of the repository"
    web_settings, werr = website_settings(form) if mode in ("website", "both") else ({}, {})
    errors = {k: v for k, v in {**errors, **werr}.items() if v}
    if errors:
        keep = {
            "mode": mode,
            "scan_mode": scan_mode,
            "site_url": site_url,
            "repo_url": repo_url,
            "scan_type": scan_type,
            "left_out": off,
            **{
                k: form.get(k, "")
                for k in ("page_limit", "notice_url", "exclude_paths", "accept_journey", "skip_preferences", "depth")
            },
        }
        for key in ("site_url", "repo_url", "notice_url", "exclude_paths"):  # never echo credentials or query strings
            if key in errors or any(char in keep.get(key, "") for char in "?@#"):
                keep[key] = ""
        return _home(request, keep, errors, 400)
    from .scanners.website import prepare_url

    site_url = prepare_url(site_url) if site_url else ""
    # A quick check stays a quick check, also for an address that is one of our saved sources: it is never compared
    # with our register and policy unless the person asked for it (owner decision, 31 Dec 2026; it replaces the rule
    # of 20 Dec). Asked for, a saved address runs as that source, when this person may run it.
    ours = scan_type == "org"
    matched = match_source(mode, repo_url, site_url, user.get("org_id", "default")) if ours else None
    if matched and not (
        auth.can_source(user, "scan.run", matched["id"])
        and any(s["id"] == matched["id"] for s in _visible_sources(user))
    ):
        matched = None  # e.g. a Contributor with no grant on it: stays their own public check
    prior = storage.scan_by_idem(idem)
    if prior:  # the same submission again (double click or browser retry): one job only
        return RedirectResponse(f"/scan/{prior}", status_code=303)
    if matched:
        scan_type = "org"
    elif scan_type == "org" and mode in ("website", "repo"):
        # "Owned by our organisation": save it as a data source (its settings, and a token only if an Admin gives one), then run it
        # exactly as a saved source runs, so it is compared with our register and policy.
        src, errs = _save_typed_source(
            request,
            user,
            mode,
            form={
                **form,
                "kind": mode,
                "name": source_name,
                "url": site_url if mode == "website" else repo_url,
                "secret": token or "",
            },
        )
        if not src:
            keep = {
                "mode": mode,
                "scan_mode": scan_mode,
                "site_url": site_url,
                "repo_url": repo_url,
                "scan_type": "org",
                "source_name": source_name,
                "left_out": off,
            }
            for key in ("site_url", "repo_url"):
                if any(char in keep.get(key, "") for char in "?@#"):
                    keep[key] = ""
            return _home(
                request,
                keep,
                {("site_url" if mode == "website" else "repo_url") if k == "url" else k: v for k, v in errs.items()},
                400,
            )
        return _launch_saved(user, src, scan_mode, idem, off)
    elif scan_type == "org":
        _need(request, "source.manage")
    if _rate_limited(request.client.host if request.client else "?"):
        raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
    label = " + ".join(x for x in (repo_url, site_url) if x)
    dup = storage.running_scan("", label)
    drow = storage.get_scan(dup) if dup else None
    if (
        drow
        and auth.can_view_scan(user, drow)
        and (drow.get("scan_type") or "org") == scan_type
        and (drow.get("scan_mode") or "standard") == scan_mode
        and (drow.get("left_out") or "") == ",".join(off)
    ):  # the same job already running: join it
        return RedirectResponse(f"/scan/{dup}", status_code=303)
    scan_id = uuid.uuid4().hex[:10]
    storage.create_scan(
        scan_id,
        repo_url,
        site_url,
        label,
        run_kind="run",
        initiated_by=user.get("id") or "",
        initiator=user["name"],
        idem=idem,
        scan_type=scan_type,
        scan_mode=scan_mode,
        config_version=json.dumps(web_settings) if web_settings else "",
        source_id=matched["id"] if matched else "",
        left_out=",".join(off),
        matched_source=matched["name"] if matched else "",
    )
    storage.audit(
        user["name"],
        "scan.start",
        " + ".join(x for x in (repo_url, site_url) if x)
        + f" ({scan_type}, {scan_mode})"
        + (f" matched to saved source {matched['name']}" if matched else ""),
    )
    _queue_ad_hoc(scan_id, repo_url or None, token, site_url or None, None, web_settings or None, scan_mode)
    return RedirectResponse(f"/scan/{scan_id}", status_code=303)


@app.post("/scan/files")
async def start_files(request: Request):
    """Scan uploaded files, or a folder from the owner's list. The form is read here and not by the framework, so that
    the size limit counts while the files arrive and nothing of them is written to a disk."""
    user = _need(request, "scan.database")  # the same rights as for a database typed in New scan
    _need(request, "source.manage")
    try:
        form, upload = await file_source.receive(request)
    except file_source.Refused as e:
        return await run_in_threadpool(_home, request, {"mode": "files"}, {"files": str(e)}, e.code)
    try:
        return await run_in_threadpool(_start_files, request, user, form, upload)
    finally:
        if not upload.queued:  # refused, sent twice, a folder, or an error: no job will close it
            upload.close()


def _start_files(request: Request, user: dict, form, upload):
    from . import modes

    get = lambda k: form.get(k) if isinstance(form.get(k), str) else ""
    off = _left_out("files", get("scoped"), form.getlist("check"))
    mode, idem = modes.normalise(get("scan_mode")), get("idem")[:64]
    from_folder = get("files_from") == "folder"
    ours = from_folder and get("scan_type") == "org"  # an upload cannot be read again, so it is never a saved source
    if mode == "deep" and get("confirm_deep") not in ("on", "1", "true"):
        raise HTTPException(400, "In-depth reads much more. Confirm the expanded scope to run it.")
    keep = {
        "mode": "files",
        "files_from": "folder" if from_folder else "upload",
        "folder": get("folder") if file_source.folder(get("folder")) else "",
        "scan_mode": mode,
        "scan_type": "org" if ours else "public",
        "source_name": get("source_name")[:120],
        "left_out": off,
    }
    folder, errors = None, {}
    if from_folder:
        try:
            folder = file_source.open_folder(get("folder"))
        except file_source.Refused as e:
            errors["folder"] = "Choose a folder from the list" if str(e) == file_source.NOT_ON_LIST else str(e)
    elif not upload.files:
        errors["files"] = "Choose at least one file"
    elif not any(f.seek(0, 2) for _, f in upload.files):
        errors["files"] = "Every file you chose is empty"
    prior = storage.scan_by_idem(idem)
    if prior:  # the same submission again (double click or browser retry): one job only
        return RedirectResponse(f"/scan/{prior}", status_code=303)
    if ours and not errors:
        src, errors = _save_typed_source(request, user, "files", {"kind": "files", "name": get("source_name"), **keep})
        if src:
            return _launch_saved(user, src, mode, idem, off)
    if errors:
        return _home(request, keep, errors, 400)
    if _rate_limited(request.client.host if request.client else "?"):
        raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
    scan_id = _one_time_files(user, mode, off, folder, upload, idem=idem)
    return RedirectResponse(f"/scan/{scan_id}", status_code=303)


def _one_time_files(user, mode, off, folder=None, upload=None, idem="", kind="run", parent="") -> str:
    """Queue a one-time check of a folder on the list or of uploaded files, and return its scan id."""
    scan_id = uuid.uuid4().hex[:10]
    name = folder["name"] if folder else upload.name
    label = (file_source.FOLDER if folder else file_source.UPLOAD) + name
    storage.create_scan(
        scan_id,
        "",
        "",
        name,
        db_label=label,
        run_kind=kind,
        parent_id=parent,
        initiated_by=user.get("id") or "",
        initiator=user["name"],
        idem=idem,
        scan_type="public",
        scan_mode=mode,
        config_version=json.dumps({"folder": folder["id"]}) if folder else "",
        left_out=",".join(off),
    )
    # the names of uploaded files belong to the person who sent them: the log says how many, never which
    what = f"folder {name}" if folder else f"{len(upload.files)} uploaded file{'s' if len(upload.files) != 1 else ''}"
    storage.audit(user["name"], "scan.start", what, f"one-time check, mode {mode}")
    if folder:
        POOL.submit(_consume_folder, scan_id, folder["id"], label, mode)
    else:
        _queue_upload(scan_id, upload, label, mode)
    return scan_id


def _typed_name(kind: str, form) -> str:
    """A name people recognise for a target typed in New scan: the website host, owner/repo, or database on host."""
    from urllib.parse import urlparse

    if kind == "website":
        return (urlparse(form.get("url") or "").hostname or "Website").removeprefix("www.")
    if kind == "repo":
        path = urlparse(form.get("url") or "").path.strip("/").removesuffix(".git")
        return path or "Repository"
    if kind == "files":
        return (file_source.folder(form.get("folder")) or {}).get("name") or "Files"
    return f"{form.get('database') or 'Database'} on {form.get('host') or 'host'}"


CHOSEN_FIELDS = ("db_service", "db_line", "db_ca", "tables_out", "tables_known")


def _choice_of(form) -> dict:
    return {k: form.get(k) or "" for k in CHOSEN_FIELDS if k in form}


def _chosen(form, engine: str) -> tuple[dict, dict]:
    """(settings, errors): the tile, the line and the tables that a person chose. What is as before is not written down,
    so an older source stays as it is."""
    out: dict = {}
    errors: dict = {}
    tile, mode, ca = (form.get("db_service") or ""), form.get("db_line") or "auto", (form.get("db_ca") or "").strip()
    if any(t["key"] == tile and engine in t["engines"] for t in connectors.databases()):
        out["service"] = tile
    if why := line.fault(engine, mode, ca):
        errors["db_ca" if ca and mode == "checked" else "db_line"] = why
    elif mode != "auto":
        out |= {"line": mode} | ({"ca": ca} if ca and mode == "checked" else {})
    try:
        lists = [json.loads(form.get(k) or "null") for k in ("tables_out", "tables_known")]
        if not all(x is None or isinstance(x, list) and all(isinstance(n, str) for n in x) for x in lists):
            raise ValueError("The list of tables did not arrive. Test the connection again")
        both = chosen.clean(lists[0] or [], lists[1], new=lists[1] is None)
    except json.JSONDecodeError:
        errors["tables"] = "The list of tables did not arrive. Test the connection again"
    except ValueError as e:
        errors["tables"] = str(e)
    else:
        out |= {f"tables_{k}": x for k, x in both.items() if x or (k == "known" and x is not None)}
    return out, errors


def _db_source_form(db_input: str, db_url: str, keep: dict, password: str, name: str) -> dict:
    """The saved-source fields of a typed database, from the separate fields or a pasted connection string."""
    if db_input == "url":
        from sqlalchemy.engine import make_url

        try:
            u = make_url(db_url)
        except Exception:
            return {"kind": "database", "name": name, "db_kind": "", "host": "", "database": "", "user": ""}
        kind = dialects.family(u.get_backend_name())
        return {
            "kind": "database",
            "name": name,
            "db_kind": kind,
            "host": u.host or "",
            "port": str(u.port or ""),
            "database": u.database or "",
            "user": u.username or "",
            "secret": u.password or "",
        }
    return {
        "kind": "database",
        "name": name,
        "db_kind": keep.get("db_kind", ""),
        "host": keep.get("db_host", ""),
        "port": keep.get("db_port", ""),
        "database": keep.get("db_name", ""),
        "user": keep.get("db_user", ""),
        "secret": password,
    }


def _save_typed_source(request: Request, user: dict, kind: str, form: dict):
    """Save a target typed in New scan as a data source ("Owned by our organisation"). Returns (source, errors)."""
    _need(request, "source.manage")  # the tick box is shown only to Admins and Engineers
    form = dict(form)
    form["name"] = (form.get("name") or "").strip() or _typed_name(kind, form)
    secret_given = bool(form.get("secret"))
    if secret_given and not auth.can(user, "source.credentials"):
        what = "a database password" if kind == "database" else "an access token"
        return None, {
            "scan_type": f"Only an Admin can save {what}. Untick 'Owned by our organisation' for an external check, "
            "or ask an Admin to add it in Data sources."
        }
    kind_, name, target, settings, secret, errors = _source_from_form(form, auth.can(user, "source.credentials"))
    if errors:
        return None, errors
    if kind == "database":
        if not secret:
            return None, {"db_password": "Enter the read-only user's password: it is saved sealed, never shown again"}
        same = [
            s
            for s in storage.list_sources(user.get("org_id", "default"))
            if s["kind"] == "database" and s["target"] == target
        ]
        if same:
            return None, {
                "scan_type": f"This database is already saved as '{same[0]['name']}'. Choose it under Saved source."
            }
    if kind == "files":
        mine = [s for s in storage.list_sources(user.get("org_id", "default")) if s["kind"] == "files"]
        same = [s for s in mine if s["settings"].get("folder") == settings["folder"]]
        if same:
            return None, {
                "scan_type": f"This folder is already saved as '{same[0]['name']}'. Choose it under Saved source."
            }
    sid = storage.save_source(None, kind_, name, target, settings, user["name"], secret)
    storage.audit(user["name"], "source.create", name, "added from New scan (owned by our organisation)")
    return storage.get_source(sid), {}


def _left_out(kind: str, scoped: str, chosen: list[str]) -> list[str]:
    """The checks this person switched off on the start screen. A request without the choice runs every check."""
    from . import scope

    if not scoped:
        return []
    try:
        return scope.left_out(kind, chosen)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def _launch_saved(user: dict, src: dict, scan_mode: str, idem: str, left_out=()):
    run_mode = _source_mode({"scan_mode": scan_mode, "confirm_deep": "on"})
    try:
        ids = launch(user, [src], mode=run_mode, idem=idem, left_out=left_out)
    except RunRefused as e:
        _refused(e)
    return RedirectResponse(f"/scan/{ids[0]}", status_code=303)


def _scan(request: Request, scan_id: str) -> dict:
    """The scan, if this user may see it. Hidden scans answer 404 so their existence is not revealed."""
    row = storage.get_scan(scan_id)
    if not row or not auth.can_view_scan(_user(request), row):
        raise HTTPException(404, "Scan not found")
    _tag(row)
    return row


def _tag(row):
    """Older reports predate scan types; the scan row is the source of truth."""
    if isinstance(row.get("report"), dict):
        meta = row["report"].setdefault("meta", {})
        meta["scan_type"] = row.get("scan_type") or "org"
        meta["owner"] = row.get("initiated_by") or row.get("initiator") or ""
        meta["matched_source"] = row.get("matched_source") or ""
        meta["source_id"] = row.get("source_id") or ""
        meta["source_name"] = row.get("matched_source") or (row.get("label") or "" if row.get("source_id") else "")
    return row


def _done(scan_id, request: Request):
    row = _scan(request, scan_id)
    if row["status"] != "done":
        raise HTTPException(409, "Scan not finished")
    return row


def plain_words() -> dict:
    """The plain wording of every check (plain.yaml), for the live list while a scan runs."""
    from . import findings

    return findings.words()["rules"]


def _steps(row) -> list[str]:
    files = file_source.is_files(row.get("db_label"))
    return steps_for(bool(row["repo_url"]), bool(row["site_url"]), bool(row.get("db_label")) and not files, files)


def _targets(row):
    from . import dashboard

    return {
        "repo": dashboard.repository(row["repo_url"] or ""),
        "site": _host(row["site_url"]) if row["site_url"] else "",
        "db": file_source.said(row.get("db_label")),
        "targets": row["label"],
    }


def _facts() -> dict:
    """The answers that decide which duty applies. The question about benefits of the State stands in the organisation
    profile and in the questionnaire: a "Yes" in one of them counts, so that no duty is lost."""
    facts = storage.answers()
    org = storage.policy_get().get("organisation") or {}
    said = {facts.get("state_benefits"), {"Yes": "yes", "No": "no"}.get(org.get("state_benefits"))} & {"yes", "no"}
    return {**facts, **({"state_benefits": "yes" if "yes" in said else "no"} if said else {})}


def _assess(report):
    """The duties with our own answers and documents. A quick check gets neither: they are not about that target."""
    if (report.get("meta") or {}).get("scan_type") == "public":
        return assurance.assess(report, {}, [])
    return assurance.assess(report, _facts(), storage.list_evidence())


@app.get("/scan/{scan_id}", response_class=HTMLResponse)
def view(request: Request, scan_id: str):
    row = _scan(request, scan_id)
    if row["status"] != "done":
        return page(
            request,
            "progress.html",
            job=row,
            scan_id=scan_id,
            percent=progress_pct(row),
            steps=_steps(row),
            targets=_targets(row),
            gaps={k: {"gap": v["gap"], "maybe": (v.get("maybe") or {}).get("gap")} for k, v in plain_words().items()},
        )
    u = _user(request)
    r = _reviewed(row)
    return HTMLResponse(
        render_html(
            r,
            scan_id=scan_id,
            user=u,
            can=lambda p: auth.can(u, p),
            auth_mode=AUTH_MODE,
            expand=request.query_params.get("matches"),
            rows_to_fix=_rows_to_fix(u, scan_id),
            pictures=storage.pictures_list(scan_id),
            since=_since(row, u),
            plan=_plan_of(row, row.get("org_id", "default")),
        )
    )


def _since(row: dict, u: dict) -> dict:
    """When each gap of this scan was first seen on this source, from the scans this person may see."""
    from . import record

    key = record.target(row)
    same = [s for s in storage.list_scans(1_000_000) if record.target(s) == key and auth.can_view_scan(u, s)]
    return record.seen_since(record.entries(same), row["id"]) if len(same) > 1 else {}


@app.get("/scan/{scan_id}/finding/{rule_id}", response_class=HTMLResponse)
def finding(request: Request, scan_id: str, rule_id: str):
    """One finding on its own page: what was seen, what the law asks, how to fix it and how to check it by hand."""
    row = _done(scan_id, request)
    u = _user(request)
    html = render_finding(
        _reviewed(row),
        scan_id,
        rule_id,
        env.filters["shown_target"](row["label"]).removeprefix("https://").rstrip("/") or "Report",
        rows_to_fix=_rows_to_fix(u, scan_id),
        pictures=storage.pictures_list(scan_id),
        since=_since(row, u),
        user=u,
        can=lambda p: auth.can(u, p),
        auth_mode=AUTH_MODE,
    )
    if html is None:  # fixed, dismissed or never found: the summary says so
        return RedirectResponse(f"/scan/{scan_id}", status_code=303)
    return HTMLResponse(html)


def _rows_to_fix(user, scan_id: str) -> dict:
    """The row locators of a scan for people who fix data: {"by": {"table.column": item}, "until": date}."""
    rows, until = storage.locators_get(scan_id) if auth.can(user, "rows.view") else ([], None)
    if not rows:
        return {}
    by = {f"{x['table']}.{x['column']}": x for x in rows if x["check"] != "DB-CON-001"}
    return {
        "by": by,
        "consent": [x for x in rows if x["check"] == "DB-CON-001"],
        "until": datetime.fromtimestamp(until).strftime("%d %b %Y"),
    }


@app.get("/scan/{scan_id}/picture/{key}")
def scan_picture(request: Request, scan_id: str, key: str):
    """A masked picture of a public page, for whoever may see the scan."""
    _done(scan_id, request)
    jpeg = storage.picture_get(scan_id, key)
    if not jpeg:
        raise HTTPException(404, "No picture is kept for this scan")
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/scan/{scan_id}/share")
def share_scan(request: Request, scan_id: str, on: str = Form("")):
    """Share one finished organisation report with viewers, read-only, or stop sharing it. Compliance Manager and
    Admin only; every report starts unshared. A public check is the person's own and is never shared."""
    user = _need(request, "scan.share")
    row = _done(scan_id, request)
    if row.get("org_id", "default") != user.get("org_id", "default"):
        raise HTTPException(404, "Scan not found")
    if (row.get("scan_type") or "org") == "public":
        raise HTTPException(400, "An external check is visible only to whoever ran it and cannot be shared")
    storage.set_shared(scan_id, bool(on))
    storage.audit(user["name"], "scan.shared" if on else "scan.unshared", scan_id, row.get("label") or "")
    return RedirectResponse(f"/scan/{scan_id}#share", status_code=303)


def _reviewed(row):
    """The scan with this organisation's observation-level review decisions applied (engine.reviewed)."""
    org = row.get("org_id", "default")
    r = engine.reviewed(row["report"], storage.reviews(row["id"], org), storage.resolutions(row["id"], org))
    r["resolutions"] = storage.resolutions(row["id"], org)
    r.setdefault("meta", {})["scan_type"] = row.get("scan_type") or "org"
    r["assessment"] = _assess(r)
    r.setdefault("meta", {})["shared_viewers"] = auth.is_shared(row)
    org_checks(row, r)
    return points.snapshot(r, r["assessment"])


def org_checks(row, report):
    """Attach this organisation's data-register and policy checks to a report of one of its own saved sources; they
    count in the Compliance score (points.compute). Anything else is a public check: DPDP Act and Rules only."""
    meta = report.setdefault("meta", {})
    if own_source(row):
        from . import claims, policy, register

        org = row.get("org_id", "default")
        profile, own = storage.policy_get(org), storage.custom_types(org)
        report["answers"] = claims.answers(profile)
        report["register_checks"] = register.compare(
            report, storage.register_rows(org), policy.processor_names(profile), own
        )
        had = meta.get("own_types") or {}  # what this scan did search for
        meta["not_searched"] = [t["name"] for t in own if not t["search"] and t["key"] not in had]
        report["register_checks"] += policy.checks(profile)
        meta.pop("public_check", None)
    else:  # third-party code or a site we do not own: never this organisation's register or policy
        report["register_checks"] = []
        report.pop("answers", None)
        meta.pop("not_searched", None)
        meta["public_check"] = True
    return report


def own_source(row) -> bool:
    """Register and policy checks compare a scan with this organisation's own records, so they run only on an
    organisation scan of one of its saved sources. A New scan of any other repository or website is a public check:
    found on the laptop, Service B said "Not compliant" because of the Academy's register."""
    if not row or (row.get("scan_type") or "org") != "org" or not row.get("source_id"):
        return False
    return storage.get_source(row["source_id"], row.get("org_id", "default")) is not None


def _points(report_or_row):
    """Live points for a stored scan row or report (used by the home page)."""
    row = report_or_row if "report" in report_or_row and "id" in report_or_row else None
    r = _reviewed(row) if row else points.snapshot(dict(report_or_row), _assess(report_or_row))
    from .report import UI_COPY

    return points.compute(r, r.get("assessment"), UI_COPY.get("manual_review", {}))


@app.post("/scan/{scan_id}/decision")
def review_finding(
    request: Request,
    scan_id: str,
    rule_id: str = Form(...),
    instance_id: str = Form(""),
    decision: str = Form(...),
    reason: str = Form(""),
):
    user = _need(request, "finding.not_issue")
    row = _done(scan_id, request)
    org = user.get("org_id", "default")
    if row.get("org_id", "default") != org:
        raise HTTPException(404, "Scan not found")
    item = next(
        (i for i in engine.reviewable(row["report"]) if i["id"] == instance_id and i["rule_id"] == rule_id), None
    )
    if not item or decision not in ("not_issue", "confirmed", "withdraw"):
        raise HTTPException(400, "Choose one reviewable observation on this scan")
    if decision == "confirmed" and item["outcome"] != "Needs Review":
        raise HTTPException(400, "Only an uncertain observation can be confirmed")
    if decision == "not_issue" and reason not in points.DISMISS_REASONS:
        raise HTTPException(400, "Select a reason for this decision")
    if decision != "not_issue":
        reason = "Reviewer verified the observation" if decision == "confirmed" else "Review withdrawn"
    actor = str(user.get("id") or user["roles"][0])
    if not storage.save_review(org, scan_id, instance_id, rule_id, decision, reason, actor):
        raise HTTPException(400, "No active review to withdraw")
    return RedirectResponse(f"/scan/{scan_id}#overview", status_code=303)


def _actor(user):
    return str(user.get("id") or ("demo:" + (user.get("roles") or ["local"])[0]))


@app.post("/scan/{scan_id}/resolution")
def request_resolution(
    request: Request,
    scan_id: str,
    kind: str = Form(...),
    rule_id: str = Form(...),
    instance_id: str = Form(""),
    reason: str = Form(""),
    evidence_ref: str = Form(""),
):
    """Owner decision 4: request an evidence-backed false-positive resolution for one observation, or a justified
    Not Applicable decision for one control. Earns nothing until a different authorised person approves it."""
    user = _need(request, "finding.not_issue")
    row = _done(scan_id, request)
    reason, evidence_ref = " ".join(reason.split())[:300], " ".join(evidence_ref.split())[:120]
    if len(reason) < 20:
        raise HTTPException(400, "Explain the decision in at least 20 characters")
    if any(c in evidence_ref + reason for c in "?@") or "://" in evidence_ref:
        raise HTTPException(
            400, "Refer to evidence by its title or ID. Do not paste links, e-mail addresses or personal data"
        )
    if kind == "false_positive":
        if len(evidence_ref) < 3:
            raise HTTPException(400, "Name the evidence that shows this observation is wrong")
        item = next(
            (i for i in engine.reviewable(row["report"]) if i["id"] == instance_id and i["rule_id"] == rule_id), None
        )
        if not item:
            raise HTTPException(400, "Choose one observation on this scan")
        b = engine.basis(item)
    elif kind == "not_applicable":
        check = (row["report"].get("checks") or {}).get(rule_id)
        if not check or check["outcome"] in ("Not Applicable", "Informational"):
            raise HTTPException(400, "Choose a scored check on this scan")
        instance_id, b = "", points.digest([rule_id, check.get("title")])
    else:
        raise HTTPException(400, "Unknown decision type")
    rid = storage.request_resolution(
        user.get("org_id", "default"), scan_id, rule_id, instance_id, kind, reason, evidence_ref, b, _actor(user)
    )
    if not rid:
        raise HTTPException(409, "A decision for this item is already pending or approved")
    return RedirectResponse(f"/scan/{scan_id}#f-{rule_id}", status_code=303)


@app.post("/scan/{scan_id}/resolution/{res_id}/{action}")
def decide_resolution(request: Request, scan_id: str, res_id: str, action: str):
    user = _need(request, "finding.not_issue")
    _done(scan_id, request)
    if action not in ("approve", "reject", "withdraw"):
        raise HTTPException(404)
    res = next((r for r in storage.resolutions(scan_id, user.get("org_id", "default")) if r["id"] == res_id), None)
    if not res:
        raise HTTPException(404, "Decision not found")
    out = storage.decide_resolution(user.get("org_id", "default"), res_id, action, _actor(user))
    if out == "self":
        raise HTTPException(403, "An independent reviewer must decide: you requested this one")
    if out != "ok":
        raise HTTPException(409, "This decision has already been made or withdrawn")
    return RedirectResponse(f"/scan/{scan_id}#f-{res['rule_id']}", status_code=303)


@app.get("/scan/{scan_id}/obligation/{oid}", response_class=HTMLResponse)
def obligation(request: Request, scan_id: str, oid: str):
    """US-2.4: law quote -> linked checks -> evidence (Step 18: guided evidence)."""
    from . import places_files

    r = _reviewed(_done(scan_id, request))
    o = next((o for o in r["obligations"] if o["id"] == oid), None)
    if not o:
        raise HTTPException(404, "Obligation not found")
    pack = rulepack.load()
    # from the pack of today: a report from before the change of the law shows the new words as well
    o = {**o, "changed": next((x.get("changed") for x in pack["obligations"] if x["id"] == oid), None)}
    rules = places_files.rules_for(r, pack["rules"])
    checks = [
        {
            "id": rid,
            "rule": rules[rid],
            "status": r.get("rule_status", {}).get(rid, "NOT_EVALUATED"),
            "findings": [f for f in r["findings"] if f["rule_id"] == rid],
        }
        for rid in o["rules"]
    ]
    a = _assess(r)
    return page(
        request,
        "obligation.html",
        o=o,
        checks=checks,
        scan_id=scan_id,
        r=r,
        duty=a["duties"].get(oid),
        guide=evidence_guide(oid),
        today=date.today().isoformat(),
    )


STEP_WEIGHT = {"Crawling website": 6, "Testing consent banner": 3, "Sampling columns": 4, "Reading code files": 3}
STEP_WEIGHT |= {"Reading the files": 3, "Checking the values": 4}


def progress_pct(row) -> int:
    """How far the scan is, 0-100. Page crawling counts page by page; other steps count when done."""
    import re

    if row["status"] == "done":
        return 100
    steps = _steps(row)
    log, cur = row.get("step_log") or {}, row.get("step") or ""
    total = sum(STEP_WEIGHT.get(x, 1) for x in steps)
    pos = steps.index(cur) if cur in steps else -1
    done = sum(
        STEP_WEIGHT.get(x, 1) for i, x in enumerate(steps) if log.get(x) or i < pos
    )  # earlier steps are finished
    if cur in steps and not log.get(cur):
        m = re.search(r"page (\d+) of (\d+)", row.get("detail") or "")
        if cur == "Crawling website":  # count page by page; nothing until the first page is done
            part = (int(m[1]) - 1) / max(int(m[2]), 1) if m else 0
        else:
            part = 0.3
        done += STEP_WEIGHT.get(cur, 1) * min(part, 0.95)
    return max(1 if cur != "Queued" else 0, min(99, round(100 * done / total)))


@app.get("/scan/{scan_id}/status")
def status(request: Request, scan_id: str, after: int = 0, log_after: int = 0):
    row = _scan(request, scan_id)
    items = storage.live_items(scan_id)
    counts = {
        "found": len(items),
        "failed": sum(i["result"] == "Failed" for i in items),
        "review": sum(i["result"] == "Needs review" for i in items),
    }
    return {
        "phase": jobs.phase(row),
        "status": row["status"],
        "step": row["step"],
        "detail": row.get("detail") or "",
        "percent": progress_pct(row),
        "activity": row.get("detail") or row.get("activity") or "",
        "error": row["error"],
        "steps": row["step_log"],
        "label": row.get("label") or "",
        "elapsed": max(0, time.time() - (row.get("created_at") or time.time())),
        "findings": [i for i in items if i.get("n", 0) > after][:50],
        "counts": counts,
        "log": [e for e in ACTIVITY.get(scan_id, []) if e["n"] > log_after][-60:],
        "now": time.time(),
    }


@app.post("/scan/{scan_id}/stop")
def stop_scan(request: Request, scan_id: str):
    _scan(request, scan_id)
    if not (auth.can(_user(request), "scan.run") or auth.can(_user(request), "scan.public_check")):
        raise HTTPException(403, "Your role does not allow this (scan.run)")
    """Stop button: the database scanner finishes the table it is on and stops; the report is marked incomplete."""
    ev = STOPS.get(scan_id)
    if ev:
        ev.set()
    return {"stopping": bool(ev)}


@app.post("/scan/{scan_id}/exclude")
def exclude(request: Request, scan_id: str):
    """Ended: one click hid every match of a check from all later scans, new problems included, with no end date."""
    _need(request, "finding.exclude")
    raise HTTPException(410, "A whole check can no longer be left out of future scans. Review each finding instead")


@app.post("/scan/{scan_id}/suppress")
def suppress(request: Request, scan_id: str, fingerprint: str = Form(...), reason: str = Form("")):
    # Fingerprints can identify several observations and were formerly applied to future scans.
    _need(request, "finding.not_issue")
    raise HTTPException(410, "Use the scan decision form to review one observation")


def _download(data, media, name):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/scan/{scan_id}/report.json")
def report_json(request: Request, scan_id: str):
    _need(request, "report.technical")
    r = _reviewed(_done(scan_id, request))
    r["assessment"] = _assess(r)
    return _download(
        json.dumps(public_json(r), indent=2, default=list), "application/json", f"dpdp-guard-{scan_id}.json"
    )


@app.get("/scan/{scan_id}/report.sarif")
def report_sarif(request: Request, scan_id: str):
    _need(request, "report.technical")
    return _download(
        json.dumps(to_sarif(_reviewed(_done(scan_id, request))), indent=2),
        "application/sarif+json",
        f"dpdp-guard-{scan_id}.sarif",
    )


@app.get("/scan/{scan_id}/report.pdf")
def report_pdf(request: Request, scan_id: str):
    _need(request, "report.pdf")
    row = _done(scan_id, request)
    r = _reviewed(row)
    pdf = render_pdf(r)
    return _download(pdf, "application/pdf", f"dpdp-guard-{scan_id}.pdf")


@app.get("/scan/{scan_id}/fix-list.csv")
def fix_list_csv(request: Request, scan_id: str):
    """Which rows to fix: table and primary key, with the problem and the law. No other value from the database."""
    import io

    from . import datatypes, places_files
    from .report import ui_rule_of

    user = _need(request, "rows.view")
    r = _done(scan_id, request)["report"]
    rows, _until = storage.locators_get(scan_id)
    if not rows:
        raise HTTPException(
            404,
            "No fix list is stored for this scan. It is made only by an In-depth scan of an organisation source, and kept "
            "for 30 days or until the next one.",
        )
    rules = rulepack.load()["rules"]
    own = ((r.get("inventory") or {}).get("database") or {}).get("types") or {}
    types = datatypes.categories([{"key": k, "name": v} for k, v in own.items()])
    safe = str  # record.writer keeps formulas out
    out, ui_rule, files = io.StringIO(), ui_rule_of(r), places_files.by_table(r)
    w = record.writer(out)
    names = ["file", "row"] if files else ["table", "primary_key"]  # in a file the key is the number of the row
    w.writerow([*names, "column", "data_type", "problem", "check", "law"])
    n = 0
    for x in rows:
        kinds = ", ".join((types.get(c) or {}).get("label") or c for c in x["categories"])
        rule, at = rules.get(x["check"], {}), places_files.where(files.get(x["table"]), x["column"])
        for key in x["keys"]:
            n += 1
            pk = key[0] if len(key) == 1 else ", ".join(f"{a}={b}" for a, b in zip(x["pk"], key, strict=False))
            w.writerow(
                [
                    safe(at["at"] if at else x["table"]),
                    safe(pk),
                    safe(at["column"] if at else x["column"]),
                    kinds or "Processing after withdrawal",
                    ui_rule(x["check"], "title", rule.get("title", "")),
                    x["check"],
                    "; ".join(rule.get("ref") or []),
                ]
            )
    storage.audit(user["name"], "fixlist.export", scan_id, f"{n} rows")
    res = _download("\ufeff" + out.getvalue(), "text/csv", f"fix-list-{scan_id}.csv")
    res.headers["Cache-Control"] = "no-store"
    return res


@app.get("/scan/{scan_id}/findings.csv")
def findings_csv(request: Request, scan_id: str):
    """Every check and its result, one row per check, with the law and the fix. Masked evidence only (brief §11)."""
    import io

    from . import places_files, vocab

    _need(request, "report.pdf")
    r = _reviewed(_done(scan_id, request))
    P = points.compute(r, r.get("assessment"))
    places_files.reword(r, P)
    rules, files = places_files.rules_for(r, rulepack.load()["rules"]), places_files.by_table(r)
    source = lambda name: places_files.words()["label"] if files and name == "database" else name.title()
    out = io.StringIO()
    w = record.writer(out)
    w.writerow(
        [
            "Check",
            "Title",
            "Result",
            "Severity",
            "Confidence",
            "Source",
            "Where",
            "Evidence",
            "Act and Rules",
            "How to fix",
            *(["Points", "Points earned"] if SHOW_SCORE else []),  # v3: no points unless DPDP_SHOW_SCORE=1
            "Why it needs review",
        ]
    )
    from .report import ui_rule_of

    ui_rule, by_rule = ui_rule_of(r), {}
    for f in r.get("findings", []):
        by_rule.setdefault(f["rule_id"], []).append(f)
    for i in P["checks"]:  # one row per match, so every finding is in the file; checks without a match get one row
        rule = rules.get(i["rule_id"], {})
        fs = by_rule.get(i["rule_id"], [])
        base = [
            i["rule_id"],
            i.get("issue") if i["state"] == "fix" else i.get("title"),
            vocab.state(i["state"]),
            i["severity"].title(),
        ]
        tail = [
            ", ".join(rule.get("ref") or i.get("ref") or []),
            i.get("remediation") or rule.get("remediation", ""),
            *([i["points"], i["earned"]] if SHOW_SCORE else []),
            ui_rule(i["rule_id"], "review_reason") if i["state"] == "review" else "",
        ]
        if not fs:
            w.writerow(
                base
                + [
                    rule.get("confidence", ""),
                    source(i["section"]),
                    "",
                    " | ".join(str(e) for e in (i.get("evidence") or [])[:3]),
                ]
                + tail
            )
        for f in fs:
            e = f["evidence"]
            where = places_files.evidence_at(files, e) or (
                (e.get("file") or e.get("url") or "")
                + (f":{e['line']}" if e.get("line") else "")
                + (f" ({e['column']})" if e.get("column") else "")
            )
            w.writerow(base + [f.get("confidence", ""), source(i["section"]), where, e.get("snippet") or ""] + tail)
    scored = {i["rule_id"] for i in P["checks"]}
    for rid, fs in sorted(by_rule.items()):  # informational inventories (trackers, SDKs, tables) are findings too
        if rid in scored:
            continue
        rule = rules.get(rid, {})
        for f in fs:
            e = f["evidence"]
            where = places_files.evidence_at(files, e) or (
                (e.get("file") or e.get("url") or "")
                + (f":{e['line']}" if e.get("line") else "")
                + (f" ({e['column']})" if e.get("column") else "")
            )
            w.writerow(
                [
                    rid,
                    rule.get("title", rid),
                    "For information",
                    "Info",
                    f.get("confidence", ""),
                    {"repo": "Code"}.get(f.get("target"), source(f.get("target") or "")),
                    where,
                    e.get("snippet") or "",
                    ", ".join(rule.get("ref") or []),
                    rule.get("remediation", ""),
                    0,
                    0,
                    "",
                ]
            )
    for f in r.get("sample_findings") or []:  # test and sample data: listed for review, never scored
        e, rule = f["evidence"], rules.get(f["rule_id"], {})
        where = (e.get("file") or "") + (f":{e['line']}" if e.get("line") else "")
        w.writerow(
            [
                f["rule_id"],
                rule.get("title", f["rule_id"]),
                "Needs review",
                f["severity"].title(),
                f.get("confidence", ""),
                "Test and sample data",
                where,
                e.get("snippet") or "",
                ", ".join(rule.get("ref") or []),
                rule.get("remediation", ""),
                0,
                0,
                f.get("review_reason", ""),
            ]
        )
    return _download(out.getvalue().encode("utf-8-sig"), "text/csv", f"dpdp-guard-{scan_id}-findings.csv")


# ---------------- Verifiable packs (Step 19) ----------------
@app.get("/scan/{scan_id}/pack.zip")
def evidence_pack(request: Request, scan_id: str):
    from . import pack

    user = _need(request, "pack.export")
    r = _reviewed(_done(scan_id, request))
    a = _assess(r)
    r["assessment"] = a
    files = {
        "report.json": json.dumps(public_json(r), indent=2, default=list).encode(),
        "report.html": render_html(r, printable=True, assessment=a).encode(),
        "assessment.json": json.dumps(a, indent=2, default=list).encode(),
    }
    ours = r["meta"].get("scan_type") != "public"  # the pack of a quick check holds nothing of the organisation
    if ours:
        files["profile.json"] = json.dumps(storage.get_profile(), indent=2, default=str).encode()
        files["audit.json"] = json.dumps(storage.audit_log(5000), indent=2, default=str).encode()
    for e in storage.list_evidence(with_content=True) if ours else ():
        if e.get("content") and e["status"] == "accepted":
            files[f"evidence/{e['obligation_id']}/{e['id']}-{e['filename']}"] = e["content"]
    data = pack.build(
        files,
        {
            "scan_id": scan_id,
            "rulepack_version": r.get("rulepack_version"),
            "targets": {k: v for k, v in r["meta"].items() if k in ("repo_url", "site_url", "db_label")},
            "exported_by": user["name"],
        },
    )
    storage.audit(user["name"], "pack.export", scan_id, f"{len(files)} files")
    return _download(data, "application/zip", f"dpdp-guard-pack-{scan_id}.zip")


@app.get("/pack/public-key")
def pack_public_key():
    from . import pack

    return Response(pack.public_pem(), media_type="application/x-pem-file")


# ---------------- Manual scans only (spec RUN-02, T03) ----------------
# Scheduled scanning is retired: no background thread, no new schedules and no replay of old rows after an upgrade
# or a restart. Existing schedule rows stay stored, disabled, for migration review and can be removed.
RETIRED = "Scheduled scans are switched off. Every scan is started by a person: open the source and choose Run scan."


@app.post("/scan/{scan_id}/schedule")
def schedule_scan(request: Request, scan_id: str):
    _need(request, "scan.schedule")
    _scan(request, scan_id)
    raise HTTPException(410, RETIRED)


@app.post("/schedules/{sid}/delete")
def schedule_delete(request: Request, sid: str):
    user = _need(request, "scan.schedule")
    storage.delete_schedule(sid, user["name"])
    return RedirectResponse("/#attention", status_code=303)


def alerts(user: dict | None = None) -> list[dict]:
    """Expiry and drift: what needs attention now. Also served as JSON at /alerts.json.
    With a user, only what that person may see: scans they can open, evidence and cases their role works on."""
    from . import dashboard

    today = date.today()
    soon = today.toordinal() + 30
    out = []
    may = (lambda p: auth.can(user, p)) if user else (lambda p: True)
    evidence = (
        storage.list_evidence() if (may("evidence.submit") or may("evidence.review") or may("audit.view")) else []
    )
    for e in evidence:
        if e["status"] not in ("accepted", "submitted") or not e.get("expires_at"):
            continue
        d = date.fromisoformat(e["expires_at"])
        what = {"document": "Evidence", "attestation": "Attestation", "risk": "Risk acceptance"}[e["kind"]]
        if d < today:
            out.append(
                {
                    "level": "bad",
                    "kind": "expired",
                    "duty": e["obligation_id"],
                    "text": f"{what} for {e['obligation_id']} expired on {e['expires_at']}",
                }
            )
        elif d.toordinal() <= soon:
            out.append(
                {
                    "level": "warn",
                    "kind": "expiring",
                    "duty": e["obligation_id"],
                    "text": f"{what} for {e['obligation_id']} expires on {e['expires_at']}",
                }
            )
    for e in evidence:
        if e["status"] == "submitted" and e["kind"] == "document":
            out.append(
                {
                    "level": "info",
                    "kind": "review",
                    "duty": e["obligation_id"],
                    "text": f"Document for {e['obligation_id']} is waiting for review: {e['title']}",
                }
            )
    prof = storage.get_profile() if may("profile.edit") or may("audit.view") else None
    if prof and max((v.get("updated_at") or 0) for v in prof.values()) < time.time() - 365 * 86400:
        out.append(
            {
                "level": "warn",
                "kind": "profile",
                "text": "The organisation profile has not been reviewed for over 12 months",
            }
        )
    for row in storage.latest_scans_per_target():
        if user and not auth.can_view_scan(user, row):
            continue
        c = (row["report"] or {}).get("comparison") or {}
        new = [f for f in c.get("new", []) if f.get("confidence") == "Confirmed" and f["severity"] != "INFO"]
        nm = dashboard.name(row)
        if c.get("comparable") and new:
            out.append(
                {
                    "level": "bad",
                    "kind": "drift",
                    "scan_id": row["id"],
                    "anchor": "to-fix",
                    "text": f"{len(new)} new confirmed issue{'s' if len(new) != 1 else ''} on {nm} since the previous comparable scan",
                }
            )
        if c.get("not_rechecked"):
            n = len(c["not_rechecked"])
            out.append(
                {
                    "level": "warn",
                    "kind": "scope",
                    "scan_id": row["id"],
                    "anchor": "notchecked",
                    "text": f"{n} earlier issue{'s were' if n != 1 else ' was'} not re-checked on {nm}: rescan to confirm",
                }
            )
        if (row["report"] or {}).get("meta", {}).get("run_state") not in (None, "complete"):
            out.append(
                {
                    "level": "warn",
                    "kind": "incomplete",
                    "scan_id": row["id"],
                    "anchor": "evidence",
                    "text": f"The latest scan of {nm} is only partly complete: some pages or checks could not run",
                }
            )
    org = (user or {}).get("org_id", "default")
    for cs in storage.list_cases(True, org) if may("case.manage") or may("audit.view") else []:
        if cs.get("due_at") and cs["due_at"] - time.time() < 24 * 3600:
            out.append(
                {
                    "level": "bad",
                    "kind": "case",
                    "case_id": cs["id"],
                    "text": f"{cs['title']}: {'overdue' if cs['due_at'] < time.time() else 'due within 24 hours'}",
                }
            )
    order = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["level"]])


@app.get("/alerts.json")
def alerts_json(request: Request):
    return JSONResponse(alerts(_user(request)))


# ---------------- Cases and clocks (Step 20) ----------------
def _case_types():
    return rulepack.load()["cases"]["types"]


def _case_reader(request: Request) -> dict:
    """The person, when they may look at requests and breaches: whoever works on them, and whoever audits."""
    u = _user(request)
    return u if auth.can(u, "case.manage") else _need(request, "audit.view")


def _case_hours(kind: dict, org_id: str) -> tuple[float, int | None]:
    """(hours on the clock, your own published reply time in days when it sets the clock). Never longer than the law."""
    from . import policy

    clk = kind["clock"]
    days = (storage.policy_get(org_id).get("contacts") or {}).get("response_days") if clk.get("own_days") else None
    if isinstance(days, int) and 1 <= days < policy.MAX_REPLY_DAYS:
        return days * 24, days
    return clk["hours"], None


def _time_left(seconds: float) -> str:
    """'12 days left', or hours when there are fewer than four days."""
    n, unit = (seconds / 86400, "day") if seconds >= 4 * 86400 else (seconds / 3600, "hour")
    n = round(n) if n >= 1 else 0
    return f"{n} {unit}{'' if n == 1 else 's'} left" if n else "less than 1 hour left"


def _clock(cs: dict) -> dict:
    t = _case_types()[cs["type"]]
    now = time.time()
    left = (cs["due_at"] - now) if cs.get("due_at") else None
    own = cs["data"].get("own_days")
    return {
        "label": f"Your published reply time: {own} days" if own else t["clock"]["label"],
        "basis": t["clock"]["basis"],
        "note": t.get("note", ""),
        "left": _time_left(left) if left is not None and left >= 0 else "",
        "due_at": cs.get("due_at"),
        "left_hours": round(left / 3600, 1) if left is not None else None,
        "overdue": left is not None and left < 0,
        "due_text": datetime.fromtimestamp(cs["due_at"]).strftime("%d %b %Y %H:%M") if cs.get("due_at") else "",
    }


@app.get("/cases", response_class=HTMLResponse)
def cases_view(request: Request):
    """Requests, complaints and breaches with their clocks: open ones first, by what is due first."""
    cs = storage.list_cases(org_id=_case_reader(request).get("org_id", "default"))
    for c in cs:
        c["clock"] = _clock(c)
        c["opened"] = datetime.fromtimestamp(c["opened_at"]).strftime("%d %b %Y")
    return page(request, "cases.html", cases=cs, types=_case_types())


@app.post("/cases")
async def case_open(request: Request):
    user = _need(request, "case.manage")
    form = await request.form()
    ctype = form.get("type")
    types = _case_types()
    if ctype not in types:
        raise HTTPException(400, "Unknown case type")
    title = (form.get("title") or "").strip()[:200] or types[ctype]["label"]
    opened = time.time()
    begins = types[ctype]["clock"].get("from")  # "received": s.13(2) counts from the date of receipt
    aware = opened
    if given := form.get("received_at" if begins == "received" else "aware_at"):
        try:
            aware = datetime.fromisoformat(str(given)).timestamp()
        except ValueError:
            raise HTTPException(400, "Invalid date and time")
        if aware > opened + 60:
            raise HTTPException(
                400,
                "The day you received it cannot be in the future"
                if begins == "received"
                else "The time you became aware cannot be in the future",
            )
    org = user.get("org_id", "default")
    hours, own_days = _case_hours(types[ctype], org)
    start = aware if begins else opened
    data = {"reference": (form.get("reference") or "").strip()[:100], "milestones": {}}
    if own_days:
        data["own_days"] = own_days  # as it was when the case was opened
    if ctype == "processor_stop":
        data["processors"] = {p.strip()[:100]: None for p in (form.get("processors") or "").split(",") if p.strip()}
    cid = storage.add_case(
        {
            "type": ctype,
            "title": title,
            "opened_at": opened,
            "aware_at": aware,
            "due_at": start + hours * 3600,
            "data": data,
        },
        user["name"],
        org,
    )
    return RedirectResponse(f"/cases/{cid}", status_code=303)


@app.get("/cases/{cid}", response_class=HTMLResponse)
def case_view(request: Request, cid: str):
    cs = storage.get_case(cid, _case_reader(request).get("org_id", "default"))
    if not cs:
        raise HTTPException(404, "Case not found")
    t = _case_types()[cs["type"]]
    base = cs["aware_at"] or cs["opened_at"]
    ms = []
    for m in t["milestones"]:
        done = cs["data"].get("milestones", {}).get(m["id"])
        due = base + m["due_hours"] * 3600 if m.get("due_hours") else None
        ms.append(
            {
                **m,
                "done": done,
                "due_text": datetime.fromtimestamp(due).strftime("%d %b %Y %H:%M") if due else "",
                "overdue": bool(due and not done and due < time.time()),
                "checklist": t.get("checklists", {}).get(m["id"]),
            }
        )
    for e in cs["events"]:
        e["when"] = datetime.fromtimestamp(e["at"]).strftime("%d %b %Y %H:%M")
    ob = storage.list_outbox(cid)
    for o in ob:
        o["when"] = datetime.fromtimestamp(o["requested_at"]).strftime("%d %b %Y %H:%M")
    return page(
        request,
        "case.html",
        cs=cs,
        t=t,
        ms=ms,
        clock=_clock(cs),
        outbox=ob,
        ticket_enabled=bool(os.environ.get("DPDP_TICKET_WEBHOOK_URL")),
    )


@app.post("/cases/{cid}/milestone")
async def case_milestone(request: Request, cid: str):
    user = _need(request, "case.manage")
    form = await request.form()
    cs = storage.get_case(cid, user.get("org_id", "default"))
    if not cs or cs["status"] != "open":
        raise HTTPException(404, "Open case not found")
    t = _case_types()[cs["type"]]
    mid = form.get("milestone")
    m = next((m for m in t["milestones"] if m["id"] == mid), None)
    if not m:
        raise HTTPException(400, "Unknown step")
    note = (form.get("note") or "").strip()[:500]
    items = t.get("checklists", {}).get(mid)
    if items:
        if sum(1 for k in form.keys() if k.startswith("check__")) < len(items):
            raise HTTPException(400, "Confirm every required element before marking this step done")
    cs["data"].setdefault("milestones", {})[mid] = {"by": user["name"], "at": time.time(), "note": note}
    fields = {"data": cs["data"]}
    if m.get("closes") and all(cs["data"]["milestones"].get(x["id"]) for x in t["milestones"] if not x.get("optional")):
        fields.update(status="closed", closed_at=time.time())
    storage.update_case(cid, **fields)
    storage.case_event(cid, user["name"], "step.done", f"{m['label']}{': ' + note if note else ''}")
    if fields.get("status") == "closed":
        storage.case_event(cid, user["name"], "closed", "All required steps done")
    return RedirectResponse(f"/cases/{cid}", status_code=303)


@app.post("/cases/{cid}/receipt")
async def case_receipt(request: Request, cid: str):
    user = _need(request, "case.manage")
    form = await request.form()
    cs = storage.get_case(cid, user.get("org_id", "default"))
    if not cs or cs["type"] != "processor_stop":
        raise HTTPException(404, "Case not found")
    proc = form.get("processor")
    if proc not in cs["data"].get("processors", {}):
        raise HTTPException(400, "This vendor is not in the list")
    cs["data"]["processors"][proc] = {"by": user["name"], "at": time.time(), "note": (form.get("note") or "")[:300]}
    storage.update_case(cid, data=cs["data"])
    storage.case_event(cid, user["name"], "receipt", f"Stop receipt from {proc}")
    return RedirectResponse(f"/cases/{cid}", status_code=303)


@app.post("/cases/{cid}/ticket")
async def case_ticket(request: Request, cid: str):
    """Queue an outgoing ticket. Nothing leaves until someone approves it."""
    user = _need(request, "case.manage")
    form = await request.form()
    cs = storage.get_case(cid, user.get("org_id", "default"))
    if not cs:
        raise HTTPException(404, "Case not found")
    summary = (form.get("summary") or "").strip()[:300]
    if len(summary) < 5:
        raise HTTPException(400, "Write a short summary for the ticket")
    payload = {
        "summary": summary,
        "case_id": cid,
        "case_type": cs["type"],
        "title": cs["title"],
        "due_at": cs.get("due_at"),
        "reference": cs["data"].get("reference"),
    }
    storage.add_outbox(cid, "ticket", payload, user["name"], user.get("org_id", "default"))
    return RedirectResponse(f"/cases/{cid}#outbox", status_code=303)


@app.post("/outbox/{oid}/decide")
async def outbox_decide(request: Request, oid: str):
    user = _need(request, "case.manage")
    form = await request.form()
    ob = storage.get_outbox(oid)
    if not ob or ob["status"] != "pending" or not storage.get_case(ob["case_id"], user.get("org_id", "default")):
        raise HTTPException(404, "Pending action not found")
    if AUTH_MODE == "oidc" and ob["requested_by"] == user["name"]:
        raise HTTPException(403, "Someone other than the requester must approve")
    if form.get("decision") == "reject":
        storage.set_outbox(oid, status="rejected", approved_by=user["name"], approved_at=time.time())
        storage.case_event(ob["case_id"], user["name"], "action.rejected", ob["payload"]["summary"])
        return RedirectResponse(f"/cases/{ob['case_id']}#outbox", status_code=303)
    url = os.environ.get("DPDP_TICKET_WEBHOOK_URL", "")
    if not url.startswith("https://"):
        raise HTTPException(400, "No ticketing system is connected. Ask your administrator to connect one.")
    import httpx

    try:
        res = httpx.post(url, json=ob["payload"], timeout=10, follow_redirects=False)
        result, status = f"HTTP {res.status_code}", "sent" if res.is_success else "failed"
    except Exception as e:
        result, status = type(e).__name__, "failed"
    storage.set_outbox(oid, status=status, approved_by=user["name"], approved_at=time.time(), result=result)
    storage.case_event(ob["case_id"], user["name"], f"action.{status}", f"ticket: {result}")
    return RedirectResponse(f"/cases/{ob['case_id']}#outbox", status_code=303)


# ---------------- Data sources and runs (RBAC phase 2) ----------------
MAX_PER_DAY = int(os.environ.get("DPDP_MAX_SCANS_PER_DAY", "0"))  # organisation usage limit; 0 = no limit


class RunRefused(Exception):
    said = True  # its text is written for the person who reads the page

    def __init__(self, msg, code=403):
        super().__init__(msg)
        self.code = code


def _demo_path(target_or_name: str):
    """The seeded demo repository folder or SQLite copy inside the app's data/demo folder, never any other file. Without
    demo mode only the two demo databases of the Database tab."""
    from .demo import data_dir

    name = target_or_name.removeprefix("demo:").removeprefix("sqlite:///")
    if not _demo_on():
        from . import scenarios

        if not _demo_databases_on() or name not in {scenarios.db_file(x).name for x in scenarios.SCENARIOS}:
            return None
    root = data_dir().resolve()
    path = (root / name).resolve()
    return path if root in path.parents and path.exists() else None


def _source_job(src):
    """(repo_url, token, site_url, db_url) for a source. The credential is decrypted only here, in the worker."""
    st = src["settings"]
    if src["kind"] == "repo" and src["target"].startswith("demo:"):
        path = _demo_path(src["target"])
        if not path:
            raise RunRefused(
                "The demo repository is available only in demo mode (DPDP_DEMO_SITE=1) after the demo seed.", 409
            )
        return str(path), None, None, None
    if src["kind"] == "database" and st.get("db_kind") == "sqlite":
        path = _demo_path(st.get("database", ""))
        if not path:
            raise RunRefused("SQLite is available only for the sample databases that come with DPDP Guard.", 409)
        return None, None, None, f"sqlite:///{path}"
    secret = vault.open_sealed(storage.source_secret(src["id"])) if src["has_secret"] else ""
    if src["kind"] == "website":
        return None, None, src["target"], None  # settings are passed separately (website_settings)
    if src["kind"] == "repo":
        return src["target"], secret or None, None, None
    url = build_db_url(st["db_kind"], st["host"], st.get("port", ""), st["database"], st["user"], secret)
    err = db_url_error(url)
    if err:
        raise RunRefused(err, 400)
    return None, None, None, url


def _source_folder(src) -> tuple[str, str]:
    """(path, label) of a saved folder. The owner's list decides every time, also for a source that was saved before."""
    try:
        return file_source.open_folder(src["settings"].get("folder"))["path"], src["target"]
    except file_source.Refused as e:
        raise RunRefused(str(e), e.code) from None


def _scan_perm(kind: str) -> str:
    """Which right a scan of this kind needs. Files hold rows about people, as a database does."""
    return "scan.database" if kind in ("database", "files") else "scan.run"


def _check_run(user, src):
    if not src:
        raise RunRefused("No such data source.", 404)
    if not auth.can_source(user, _scan_perm(src["kind"]), src["id"]):
        raise RunRefused(f"You are not authorised to scan {src['name']}.")
    if not src["enabled"]:
        raise RunRefused(f"{src['name']} is disabled. Ask an Admin or Engineer.", 409)
    if src["kind"] == "database" and not src["has_secret"] and src["settings"].get("db_kind") != "sqlite":
        raise RunRefused(f"{src['name']} has no saved password. Ask an Admin to add it.", 409)


def _today_start():
    d = datetime.now()
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def launch(user, sources, kind="run", parent=None, mode=None, idem="", left_out=()):
    """Validate every target first, then queue. All-or-nothing (AC-08), duplicate-safe and limited (AC-09)."""
    for s in sources:
        _check_run(user, s)

    off = ",".join(left_out or ())

    def joinable(s):  # a run of the same source with the same mode and checks already going: join it, never mix
        dup = storage.running_scan(s["id"])
        row = storage.get_scan(dup) if dup else None
        same = row and (row.get("scan_mode") or "standard") == modes_normalise(mode)
        return dup if same and (row.get("left_out") or "") == off else None

    fresh = [s for s in sources if not joinable(s)]
    if MAX_PER_DAY and storage.scans_since(_today_start()) + len(fresh) > MAX_PER_DAY:
        raise RunRefused(f"Your organisation's limit of {MAX_PER_DAY} scans per day has been reached.", 429)
    ids = []
    for s in sources:
        dup = joinable(s)
        if dup:
            ids.append(dup)
            continue
        scan_id = uuid.uuid4().hex[:10]
        storage.create_scan(
            scan_id,
            s["target"] if s["kind"] == "repo" else "",
            s["target"] if s["kind"] == "website" else "",
            s["name"],
            db_label=s["target"] if s["kind"] in ("database", "files") else "",
            source_id=s["id"],
            run_kind=kind,
            parent_id=parent or "",
            initiated_by=user.get("id") or "",
            initiator=user["name"],
            config_version=s["version"],
            scan_mode=modes_normalise(mode),
            left_out=off,
            idem=idem,
        )
        storage.audit(
            user["name"],
            "scan.start",
            s["name"],
            f"{kind} · source {s['id']} v{s['version']} · {modes_normalise(mode)}"
            + (f" · parent {parent}" if parent else ""),
        )
        POOL.submit(_work_source, scan_id, s["id"], user.get("id"))
        ids.append(scan_id)
    return ids


def modes_normalise(mode):
    from . import modes

    return modes.normalise(mode)


def _work_source(scan_id, source_id, uid):
    src, files = storage.get_source(source_id), None
    try:
        if uid:  # authority is checked again when the job actually starts (AC-14)
            _check_run(storage.get_user(uid), src)
        if src["kind"] == "repo" and src["settings"].get("connection"):
            st = src["settings"]
            return _work_connected(
                scan_id, st["connection"], src.get("org_id", "default"), src["target"], st.get("branch", "")
            )
        if src["kind"] == "files":
            repo, token, site, db_url, files = None, None, None, None, _source_folder(src)
        else:
            repo, token, site, db_url = _source_job(src)
    except (RunRefused, ValueError) as e:
        storage.update_scan(scan_id, status="error", error=f"Not started: {e}")
        return
    from . import policy

    _work(
        scan_id,
        repo,
        token,
        site,
        db_url,
        site_settings=src["settings"] if src["kind"] == "website" else None,
        db_policy=policy.database_policy(src) if src["kind"] in ("database", "files") else None,
        files=files,
    )


def _branch_said(report: dict | None) -> tuple:
    meta = (report or {}).get("meta") or {}
    hidden = ((report or {}).get("stats") or {}).get("repo", {}).get("branch_hidden")
    return meta.get("repo_branch"), bool(hidden)


def _work_connected(scan_id, cid, org, url, branch, mode=None):
    """Scan one repository with the access of a connected account. "Not started" when the access, the repository or the
    branch is gone: never another branch, and never without the access."""
    try:
        with connections.download(cid, org, url, branch) as (secret, access):
            _work(scan_id, url, secret, None, mode=mode, access=access)
    except (connections.Stopped, connections.NotAllowed, ValueError) as e:
        storage.update_scan(scan_id, status="error", error=f"Not started: {e}")


def _refused(e: RunRefused):
    raise HTTPException(e.code, str(e))


def _src_or_404(sid):
    s = storage.get_source(sid)
    if not s:
        raise HTTPException(404, "No such data source")
    return s


def _visible_sources(user):
    ids = auth.source_ids(user, "source.view")
    run_ids = auth.source_ids(user, "scan.run")
    every = storage.list_sources()
    if ids is None:
        return every
    allowed = ids | (run_ids or set())
    return [s for s in every if s["id"] in allowed]


@app.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request):
    u = _user(request)
    srcs = _visible_sources(u)
    for s in srcs:
        last = storage.scans_for_source(s["id"], 1)
        s["last"] = last[0] if last else None
        s["can_run"] = auth.can_source(u, _scan_perm(s["kind"]), s["id"])
    return page(
        request,
        "sources.html",
        sources=srcs,
        error=request.query_params.get("error", ""),
        db_hosts=sorted(allowed_db_hosts()),
        folders=file_source.folders(),
        form={},
        errors={},
    )


SOURCE_SETTINGS_KEPT = ("consent_links",)  # set on the source page's Consent links form, not in Settings


def _source_from_form(form, can_secret):
    kind, name = form.get("kind", ""), (form.get("name") or "").strip()[:120]
    errors, settings, target, secret = {}, {}, "", None
    if kind not in ("website", "repo", "database", "files"):
        errors["kind"] = "Choose website, repository, database or files"
    if not name:
        errors["name"] = "Give the source a name people will recognise"
    if kind == "website":
        target = (form.get("url") or "").strip()
        errors.update(
            {"url": website_url_error(target)}
            if target and website_url_error(target)
            else {}
            if target
            else {"url": "Enter the website address"}
        )
        from .scanners.website import prepare_url

        target = prepare_url(target) if not errors else ""
        settings, werr = website_settings(form)
        errors.update(werr)
    elif kind == "repo":
        target = (form.get("url") or "").strip()
        errors.update(
            {"url": repo_url_error(target)}
            if target and repo_url_error(target)
            else {}
            if target
            else {"url": "Enter the repository link"}
        )
    elif kind == "database" and (form.get("db_kind") or "") == "sqlite":
        # Demo mode only: a SQLite copy inside the app's data/demo folder (the web app never opens other files)
        settings = {
            "db_kind": "sqlite",
            "database": os.path.basename((form.get("database") or "").strip()),
            "host": "",
            "port": "",
            "user": "",
        }
        if form.get("non_production"):
            settings["non_production"] = True
        if not _demo_path(settings["database"]):
            errors["db_kind"] = (
                "SQLite is available here only for the sample databases that come with DPDP Guard. Use the command line for other files."
            )
        else:
            target = f"sqlite:///{settings['database']}"
    elif kind == "database":
        settings = {k: (form.get(k) or "").strip() for k in ("db_kind", "host", "port", "database", "user")}
        settings["host"] = settings["host"].lower()
        chose, wrong = _chosen(form, settings["db_kind"])
        settings |= chose
        errors |= wrong
        if form.get("non_production"):
            settings["non_production"] = True
        if not HOST_RE.match(settings["host"] or "-"):
            errors["host"] = "Use a host name or IP address only"
        if settings["port"] and not (settings["port"].isdigit() and 0 < int(settings["port"]) < 65536):
            errors["port"] = "Port must be 1-65535"
        if not settings["database"]:
            errors["database"] = "Enter the database name"
        if not settings["user"]:
            errors["user"] = "Enter the read-only user"
        if not errors:
            try:
                url = build_db_url(
                    settings["db_kind"], settings["host"], settings["port"], settings["database"], settings["user"], "x"
                )
                err = db_url_error(url)
                if err:
                    errors["host"] = err
                else:
                    from .scanners.database import safe_label

                    target = safe_label(url)
            except ValueError as e:
                errors["db_kind"] = str(e)
    elif kind == "files":  # the key of a folder on the owner's list, never a path
        folder = file_source.folder(form.get("folder"))
        if folder:
            settings, target = {"folder": folder["id"]}, file_source.FOLDER + folder["name"]
        else:
            errors["folder"] = "Choose a folder from the list"
        if form.get("non_production"):
            settings["non_production"] = True
    pw = (form.get("secret") or "") if kind != "files" else ""
    if pw:
        if not can_secret:
            errors["secret"] = "Only an Admin can set or change saved credentials"
        else:
            secret = vault.seal(pw)
    return kind, name, target, settings, secret, errors


@app.post("/sources")
async def source_create(request: Request):
    user = _need(request, "source.manage")
    form = await request.form()
    kind, name, target, settings, secret, errors = _source_from_form(form, auth.can(user, "source.credentials"))
    if errors:
        keep = {
            k: form.get(k, "")
            for k in (
                "kind",
                "name",
                "url",
                "db_kind",
                "host",
                "port",
                "database",
                "user",
                "folder",
                *CHOSEN_FIELDS,
                "page_limit",
                "notice_url",
                "exclude_paths",
                "accept_journey",
                "skip_preferences",
            )
        }
        for key in ("url", "notice_url", "exclude_paths"):
            if key in errors or any(ch in keep.get(key, "") for ch in "?@#"):
                keep[key] = ""
        resp = page(
            request,
            "sources.html",
            sources=_visible_sources(user),
            error="",
            db_hosts=sorted(allowed_db_hosts()),
            folders=file_source.folders(),
            form=keep,
            errors=errors,
        )
        resp.status_code = 400
        return resp
    sid = storage.save_source(None, kind, name, target, settings, user["name"], secret)
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.get("/sources/{sid}", response_class=HTMLResponse)
def source_detail(request: Request, sid: str):
    u = _user(request)
    s = _src_or_404(sid)
    if s["id"] not in {x["id"] for x in _visible_sources(u)}:
        raise HTTPException(403, "You do not have access to this data source")
    runs = storage.scans_for_source(sid, 20)
    for r in runs:
        r["when"] = datetime.fromtimestamp(r["created_at"]).strftime("%d %b %Y %H:%M")
    members = storage.list_users() if auth.can(u, "source.grant") else []
    from . import dashboard, diff, schedule

    done = [r for r in runs if r["status"] == "done"]
    change = None
    if done:
        cur = storage.get_scan(done[0]["id"])
        prev = storage.get_scan(done[1]["id"]) if len(done) > 1 else None
        if cur and isinstance(cur.get("report"), dict):
            change = diff.changes(
                cur["report"], prev["report"] if prev and isinstance(prev.get("report"), dict) else None
            )
    trend = []  # v3: areas met and open issues over the last 8 completed scans, not a score
    for r in reversed(done[:8]):
        t = {"when": r["when"], "score": r.get("score"), "id": r["id"], "areas_met": None}
        try:
            t.update(dashboard.areas_and_issues(_points(_tag(storage.get_scan(r["id"]))["report"] or {})))
        except Exception:  # an unreadable old report is left out of the trend, never guessed
            pass
        trend.append(t)
    return page(
        request,
        "source.html",
        s=s,
        access=storage.connection(s["settings"].get("connection", ""), u.get("org_id", "default")),
        runs=runs,
        grants=storage.source_grants(sid),
        members=members,
        change=change,
        trend=trend,
        products=storage.products(u.get("org_id", "default")),
        schedules_on=schedule.enabled(),
        can_run=auth.can_source(u, _scan_perm(s["kind"]), sid),
        folders=file_source.folders(),
        error=request.query_params.get("error", ""),
        schedules=[x for x in storage.list_schedules() if x.get("source_id") == sid],
    )


def _goes_elsewhere(src: dict, target: str, settings: dict) -> bool:
    """Would the saved password or token of this source be sent to another place than the one it was saved for?"""
    if src["kind"] != "database":
        return (target or "").rstrip("/").lower() != (src["target"] or "").rstrip("/").lower()
    old = src["settings"]
    if line.weaker(old, settings):  # the same server, but over a line that proves less than before
        return True
    port = lambda x: str(x.get("port") or DB_PORTS.get(x.get("db_kind") or "", ""))  # noqa: E731
    return (old.get("db_kind"), (old.get("host") or "").lower(), port(old)) != (
        settings.get("db_kind"),
        (settings.get("host") or "").lower(),
        port(settings),
    )


def _choice_before(src: dict, form) -> dict:
    """The line and the tables as they were saved, for a request that does not speak about them."""
    st = src["settings"]
    was = {"db_service": st.get("service", ""), "db_line": st.get("line", ""), "db_ca": st.get("ca", "")}
    was |= {k: json.dumps(st[k]) for k in ("tables_out", "tables_known") if k in st}
    if "db_line" in form:
        was.pop("db_ca")
    return was


@app.post("/sources/{sid}/edit")
async def source_edit(request: Request, sid: str):
    user = _need(request, "source.manage")
    s = _src_or_404(sid)
    form = await request.form()
    if s["settings"].get("connection"):  # its server, repository and branch come from the list of the account
        name = (str(form.get("name") or "")).strip()[:80]
        if form.get("secret") or (form.get("url") and form.get("url") != s["target"]) or not name:
            why = "Give the source a name" if not name else "Choose another repository under Connect an account"
            return RedirectResponse(f"/sources/{sid}?" + urlencode({"error": why}), status_code=303)
        storage.save_source(sid, "repo", name, s["target"], s["settings"], user["name"])
        return RedirectResponse(f"/sources/{sid}", status_code=303)
    kind, name, target, settings, secret, errors = _source_from_form(
        {**_choice_before(s, form), **dict(form), "kind": s["kind"]}, auth.can(user, "source.credentials")
    )
    if errors:
        from urllib.parse import quote

        return RedirectResponse(f"/sources/{sid}?error=" + quote("; ".join(errors.values())), status_code=303)
    if s["has_secret"] and not secret and _goes_elsewhere(s, target, settings):
        # Else an Engineer, who may not see the password, could have it sent to a server of their own
        why = "Another server or repository needs its own password: enter it again"
        if s["kind"] == "database" and line.weaker(s["settings"], settings):
            why = "A less safe line, or another certificate, needs the password again: enter it"
        if not auth.can(user, "source.credentials"):
            why = "Only an Admin can change where a source with a saved password or token points to"
        from urllib.parse import quote

        return RedirectResponse(f"/sources/{sid}?error=" + quote(why), status_code=303)
    # Settings kept by their own forms survive an edit here: saving a password used to erase the confirmed
    # consent links, which silently turned DB-CON-001 from Failed back to Needs review.
    settings.update({k: s["settings"][k] for k in SOURCE_SETTINGS_KEPT if k in s["settings"] and k not in settings})
    storage.save_source(sid, kind, name, target, settings, user["name"], secret)
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.post("/sources/{sid}/enabled")
def source_enabled(request: Request, sid: str, enabled: int = Form(...)):
    user = _need(request, "source.manage")
    _src_or_404(sid)
    storage.set_source_enabled(sid, bool(enabled), user["name"])
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.post("/sources/{sid}/grants")
def source_grant(request: Request, sid: str, user_id: str = Form(...), role: str = Form(...)):
    actor = _need(request, "source.grant")
    _src_or_404(sid)
    if role not in (auth.CONTRIB, auth.EM) or not storage.get_user(user_id):
        raise HTTPException(400, "Choose a member and Contributor or Engineer")
    if actor.get("id") and actor["id"] == user_id:
        raise HTTPException(403, "You cannot grant yourself access")
    storage.grant_on_source(user_id, role, sid, actor)
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.post("/sources/{sid}/grants/{gid}/revoke")
def source_revoke(request: Request, sid: str, gid: int):
    actor = _need(request, "source.grant")
    storage.revoke_grant(gid, actor)
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.post("/sources/{sid}/schedule")
def source_schedule(request: Request, sid: str):
    _need(request, "scan.schedule")
    _src_or_404(sid)
    raise HTTPException(410, RETIRED)


@app.post("/sources/{sid}/meta")
async def source_meta(request: Request, sid: str):
    """Owner, team, product and the daily or weekly rescan of a saved source (brief §8)."""
    from . import schedule

    user = _need(request, "source.manage")
    s = _src_or_404(sid)
    form = await request.form()
    every = form.get("every", s.get("every") or "")  # the page does not send the choice while scheduling is off
    if every not in ("", "daily", "weekly"):
        raise HTTPException(400, "Choose daily, weekly or no schedule")
    product = form.get("product_id", "")
    if product and product not in {p["id"] for p in storage.products(user.get("org_id", "default"))}:
        raise HTTPException(400, "Choose a product from the list")
    changes = {
        "owner_name": (form.get("owner_name") or "").strip(),
        "owner_team": (form.get("owner_team") or "").strip(),
        "product_id": product,
        "every": every,
    }
    if every != (s.get("every") or ""):
        changes.update(
            next_at=schedule.next_at(every), schedule_uid=user.get("id") or "" if every else "", schedule_note=""
        )
    storage.source_meta(sid, user["name"], user.get("org_id", "default"), **changes)
    return RedirectResponse(f"/sources/{sid}#owner", status_code=303)


@app.post("/sources/{sid}/consent-links")
async def source_consent_links(request: Request, sid: str):
    """Confirm how consent records relate to processing tables (DB-CON-001 becomes Confirmed evidence)."""
    user = _need(request, "source.manage")
    s = _src_or_404(sid)
    if s["kind"] != "database":
        raise HTTPException(400, "Only database sources have consent links")
    form = await request.form()
    keys = ("consent_table", "subject", "withdrawn_at", "processing_table", "processing_time", "purpose")
    name = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,62}$")
    links = []
    cols = {k: form.getlist(k) for k in keys}
    for i in range(len(cols["consent_table"])):
        link = {k: (cols[k][i] if i < len(cols[k]) else "").strip() for k in keys}
        if not link["consent_table"]:
            continue
        if any(v and not name.match(v) for v in link.values()) or not all(link[k] for k in keys[:5]):
            raise HTTPException(400, "Use table and column names only, and fill in every field except purpose")
        links.append({k: v for k, v in link.items() if v})
    settings = {**s["settings"], "consent_links": links[:10]}
    storage.save_source(sid, s["kind"], s["name"], s["target"], settings, user["name"])
    return RedirectResponse(f"/sources/{sid}#consent", status_code=303)


def _readiness(user):
    """Latest completed organisation scan per visible source, grouped by product (brief §6.5)."""
    from . import products as prod

    entries, by_product = [], {}
    for src in _visible_sources(user):
        if not src.get("enabled", 1):  # a switched-off source is not part of the organisation's current picture
            continue
        last = next((r for r in storage.scans_for_source(src["id"], 10) if r["status"] == "done"), None)
        row = storage.get_scan(last["id"]) if last else None
        if not row or not isinstance(row.get("report"), dict) or (row.get("scan_type") or "org") == "public":
            continue
        e = {"source": src, "scan": row, "P": _points(row)}
        entries.append(e)
        by_product.setdefault(src.get("product_id") or "", []).append(e)
    return entries, by_product, prod.rollup(entries)


@app.get("/products", response_class=HTMLResponse)
def products_page(request: Request):
    from . import products as prod

    u = _user(request)
    entries, by_product, org = _readiness(u)
    items = []
    for p in storage.products(u.get("org_id", "default")):
        es = by_product.get(p["id"], [])
        items.append(
            {
                **p,
                "R": prod.rollup(es),
                "sources": [e["source"] for e in es],
                "all_sources": [s for s in _visible_sources(u) if s.get("product_id") == p["id"]],
            }
        )
    loose = [s for s in _visible_sources(u) if not s.get("product_id")]
    return page(request, "products.html", products=items, org=org, loose=loose)


@app.post("/products")
def product_create(request: Request, name: str = Form(...), description: str = Form(""), owner: str = Form("")):
    user = _need(request, "source.manage")
    if not name.strip():
        raise HTTPException(400, "Give the product a name")
    storage.product_save(name, description, owner, user["name"], user.get("org_id", "default"))
    return RedirectResponse("/products", status_code=303)


@app.post("/sources/run")
async def sources_run(request: Request):
    user = _user(request)
    form = await request.form()
    srcs = [storage.get_source(x) for x in form.getlist("source")]
    if not srcs:
        raise HTTPException(400, "Choose at least one data source")
    mode = _source_mode(form)
    try:
        ids = launch(user, srcs, mode=mode)
    except RunRefused as e:
        _refused(e)
    return RedirectResponse(f"/scan/{ids[0]}" if len(ids) == 1 else "/", status_code=303)


def _source_mode(form) -> str:
    from . import modes

    mode = modes.normalise(form.get("scan_mode"))
    if mode == "deep" and form.get("confirm_deep") not in ("on", "1", "true"):
        raise HTTPException(400, "Deep mode reads much more. Confirm the expanded scope to run it.")
    return mode


@app.post("/sources/{sid}/run")
async def source_run(request: Request, sid: str):
    mode = _source_mode(await request.form())
    try:
        ids = launch(_user(request), [storage.get_source(sid)], mode=mode)
    except RunRefused as e:
        _refused(e)
    return RedirectResponse(f"/scan/{ids[0]}", status_code=303)


@app.post("/scan/{scan_id}/{kind}")
def rerun(request: Request, scan_id: str, kind: str):
    """Rescan a finished run or retry a failed one; the new run links to the original (AC-09)."""
    from . import scope

    if kind not in ("rescan", "retry"):
        raise HTTPException(404)
    row = _scan(request, scan_id)
    if kind == "retry" and row["status"] != "error":
        raise HTTPException(409, "Only a failed scan can be retried")
    if kind == "rescan" and row["status"] == "running":
        raise HTTPException(409, "This scan is still running")
    user = _user(request)
    mode = row.get("scan_mode") or "standard"
    if row.get("source_id"):
        try:
            src = storage.get_source(row["source_id"])
            ids = launch(user, [src], kind, parent=scan_id, mode=mode, left_out=scope.parse(row.get("left_out")))
        except RunRefused as e:
            _refused(e)
        return RedirectResponse(f"/scan/{ids[0]}", status_code=303)
    public = row.get("scan_type") == "public"
    _need(request, "scan.public_check" if public else "source.manage")  # a typed target: only roles that may choose it
    if file_source.is_upload(row.get("db_label")):
        raise HTTPException(
            409, "Uploaded files are not kept after a scan, so it cannot run again. Upload them again in New scan."
        )
    if file_source.is_files(row.get("db_label")):
        _need(request, "source.manage")
        try:
            folder = file_source.open_folder(json.loads(row.get("config_version") or "{}").get("folder"))
        except file_source.Refused as e:
            raise HTTPException(e.code, str(e)) from None
        new = _one_time_files(user, mode, scope.parse(row.get("left_out")), folder, kind=kind, parent=scan_id)
        return RedirectResponse(f"/scan/{new}", status_code=303)
    if row.get("db_label"):
        raise HTTPException(
            409,
            "This external database check used a typed password, which is never kept. Scan it again from New scan "
            "with 'Owned by our organisation' ticked to save it as an organisation source.",
        )
    if '"connection"' in (row.get("config_version") or ""):
        from . import routes_connections

        _need(request, "source.manage")
        if _rate_limited(request.client.host if request.client else "?"):
            raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
        new = routes_connections.again(sys.modules[__name__], user, row, kind)
        return RedirectResponse(f"/scan/{new}", status_code=303)
    dup = storage.running_scan("", row["label"])
    active = storage.get_scan(dup) if dup else None
    if (
        active
        and auth.can_view_scan(user, active)
        and (active.get("scan_mode") or "standard") == mode
        and (active.get("scan_type") or "org") == ("public" if public else "org")
        and (active.get("left_out") or "") == (row.get("left_out") or "")
    ):
        return RedirectResponse(f"/scan/{dup}", status_code=303)
    new = uuid.uuid4().hex[:10]
    storage.create_scan(
        new,
        row["repo_url"],
        row["site_url"],
        row["label"],
        run_kind=kind,
        parent_id=scan_id,
        initiated_by=user.get("id") or "",
        initiator=user["name"],
        config_version=row.get("config_version") or "",
        scan_type="public" if public else "org",
        scan_mode=mode,
        left_out=row.get("left_out") or "",
    )
    storage.audit(user["name"], "scan.start", row["label"], f"{kind} · parent {scan_id}")
    try:
        prev_settings = (
            json.loads(row.get("config_version") or "{}") if (row.get("config_version") or "").startswith("{") else None
        )
    except ValueError:
        prev_settings = None
    POOL.submit(_work, new, row["repo_url"] or None, None, row["site_url"] or None, None, prev_settings, mode)
    return RedirectResponse(f"/scan/{new}", status_code=303)


# ---------------- Users and access (RBAC phase 1) ----------------
@app.get("/admin/users", response_class=HTMLResponse)
def admin_users(request: Request):
    _need(request, "users.manage")
    users = storage.list_users()
    for u in users:
        u["seen"] = datetime.fromtimestamp(u["last_seen"]).strftime("%d %b %Y %H:%M") if u.get("last_seen") else "—"
    invs = storage.list_invitations()
    for i in invs:
        i["until"] = datetime.fromtimestamp(i["expires_at"]).strftime("%d %b %Y")
    return page(
        request,
        "users.html",
        users=users,
        invitations=invs,
        error=request.query_params.get("error", ""),
        single_user=AUTH_MODE != "oidc",
    )


def _roles_from_form(form) -> list[str]:
    return [r for r in auth.ROLES if form.get(f"role__{r}")]


def _admin_action(request: Request, fn):
    try:
        fn()
    except storage.AccessError as e:
        from urllib.parse import quote

        return RedirectResponse("/admin/users?error=" + quote(str(e)), status_code=303)
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/invite")
async def admin_invite(request: Request):
    actor = _need(request, "users.manage")
    form = await request.form()
    return _admin_action(request, lambda: storage.invite(form.get("email", ""), _roles_from_form(form), actor))


@app.post("/admin/users/{uid}/roles")
async def admin_roles(request: Request, uid: str):
    actor = _need(request, "users.manage")
    form = await request.form()
    return _admin_action(request, lambda: storage.set_user_roles(uid, _roles_from_form(form), actor))


@app.post("/admin/users/{uid}/status")
def admin_status(request: Request, uid: str, status: str = Form(...)):
    actor = _need(request, "users.manage")
    return _admin_action(request, lambda: storage.set_user_status(uid, status, actor))


@app.post("/admin/invitations/{iid}/{action}")
def admin_invitation(request: Request, iid: str, action: str):
    actor = _need(request, "users.manage")
    if action not in ("resend", "revoke"):
        raise HTTPException(404)
    return _admin_action(request, lambda: storage.update_invitation(iid, action, actor))


# ---------------- Allowed database hosts (UI) ----------------
@app.get("/settings/databases", response_class=HTMLResponse)
def db_settings(request: Request):
    hosts, code = storage.list_db_hosts(), storage.list_code_hosts()
    for h in hosts + code:
        h["when"] = datetime.fromtimestamp(h["added_at"]).strftime("%d %b %Y")
    return page(
        request,
        "databases.html",
        hosts=hosts,
        code_hosts=code,
        code_env=sorted(connections.public_servers() | connections._from_settings()),
        env_hosts=sorted(DB_ALLOWED_HOSTS),
        error=request.query_params.get("error"),
    )


@app.post("/settings/databases")
def db_settings_add(request: Request, host: str = Form(""), note: str = Form("")):
    user = _need(request, "settings.databases")
    h = host.strip().lower()
    if not HOST_RE.match(h):
        return RedirectResponse("/settings/databases?error=host", status_code=303)
    storage.add_db_host(h, note.strip()[:200], user["name"])
    return RedirectResponse("/settings/databases", status_code=303)


@app.post("/settings/databases/remove")
def db_settings_remove(request: Request, host: str = Form("")):
    user = _need(request, "settings.databases")
    storage.remove_db_host(host.strip().lower(), user["name"])
    return RedirectResponse("/settings/databases", status_code=303)


# ---------------- Onboarding profile (Step 16) ----------------
@app.get("/setup", response_class=HTMLResponse)
def setup(request: Request):
    return page(
        request,
        "setup.html",
        questions=assurance.questions(_facts()),
        profile=storage.get_profile(),
        saved=request.query_params.get("saved"),
    )


@app.post("/setup")
async def setup_save(request: Request):
    user = _need(request, "profile.edit")
    form = await request.form()
    qs = {q["id"]: q for q in assurance.questions()}
    changes = []
    for qid, q in qs.items():  # validate everything before writing anything
        if qid not in form:
            continue
        v = (form.get(qid) or "").strip()
        allowed = ["yes", "no"] if q["type"] == "yesno" else q.get("options", [])
        if v and v not in allowed:
            raise HTTPException(400, f"Invalid answer for {qid}")
        changes.append((qid, v, (form.get(qid + "__note") or "").strip()[:300]))
    current = storage.get_profile()
    for qid, v, note in changes:
        old = current.get(qid, {})
        if v != (old.get("value") or "") or note != (old.get("note") or ""):
            storage.set_answer(qid, v, note, user["name"])
    return RedirectResponse("/setup?saved=1", status_code=303)


# ---------------- Guided evidence (Steps 15, 18) ----------------
MAX_DOC = 10 * 1024 * 1024
DOC_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "text/plain": ".txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}


def evidence_guide(oid: str) -> dict:
    from .report import UI_COPY

    cl = rulepack.load()["checklists"]
    m = UI_COPY.get("manual_review", {}).get(oid, {})
    spec = next((c for c in cl["checklists"].values() if oid in c["duties"]), None)
    items = list(spec["items"]) if spec else []
    items += [g for g in cl["generic"] if g not in items]
    return {
        "title": spec["title"] if spec else "Supporting document",
        "items": items,
        "question": m.get("question"),
        "suggested": m.get("suggested_evidence"),
        "when": m.get("when"),
        "check": m.get("check"),
    }


def _sniff(data: bytes, declared: str) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"PK\x03\x04") and declared.endswith("document"):
        return declared
    try:
        data[:4096].decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        return None


@app.post("/evidence/{oid}")
async def evidence_add(request: Request, oid: str):
    import hashlib

    form = await request.form()
    kind = form.get("kind")
    back = _back(form)
    if not any(o["id"] == oid for o in rulepack.load()["obligations"]):
        raise HTTPException(404, "Unknown duty")
    note = (form.get("note") or "").strip()[:1000]
    expires = (form.get("expires_at") or "").strip() or None
    if expires:
        try:
            expires = date.fromisoformat(expires).isoformat()
        except ValueError:
            raise HTTPException(400, "Enter a valid evidence expiry date")
    if kind == "document":
        user = _need(request, "evidence.submit")
        up = form.get("file")
        if not up or not getattr(up, "filename", ""):
            raise HTTPException(400, "Choose a file")
        data = await up.read(MAX_DOC + 1)
        if len(data) > MAX_DOC:
            raise HTTPException(413, "Files up to 10 MB")
        mt = _sniff(data, up.content_type or "")
        if mt not in DOC_TYPES:
            raise HTTPException(415, "Upload a PDF, Word (.docx), PNG, JPEG or text file")
        rec = {
            "obligation_id": oid,
            "kind": "document",
            "status": "submitted",
            "title": (form.get("title") or up.filename)[:200],
            "note": note,
            "filename": os.path.basename(up.filename)[:200],
            "media_type": mt,
            "sha256": hashlib.sha256(data).hexdigest(),
            "content": data,
            "owner": user["name"],
            "expires_at": expires,
        }
    elif kind == "attestation":
        user = _need(request, "evidence.attest")
        if len(note) < 10:
            raise HTTPException(400, "Describe what you are confirming (at least 10 characters)")
        rec = {
            "obligation_id": oid,
            "kind": "attestation",
            "status": "submitted",
            "title": "Attestation",
            "note": note,
            "owner": user["name"],
            "expires_at": expires or (date.today().replace(year=date.today().year + 1)).isoformat(),
        }
    elif kind == "risk":
        user = _need(request, "risk.accept")
        if len(note) < 10 or not expires:
            raise HTTPException(400, "A reason and an expiry date are required to accept a risk")
        rec = {
            "obligation_id": oid,
            "kind": "risk",
            "status": "accepted",
            "title": "Risk accepted",
            "note": note,
            "owner": (form.get("owner") or user["name"])[:100],
            "expires_at": expires,
        }
    else:
        raise HTTPException(400, "Unknown evidence type")
    storage.add_evidence(rec, user["name"])
    return RedirectResponse(back if "#" in back else back + "#evidence", status_code=303)


@app.post("/evidence/{eid}/review")
async def evidence_review(request: Request, eid: str):
    user = _need(request, "evidence.review")
    form = await request.form()
    ev = storage.get_evidence(eid)
    if not ev:
        raise HTTPException(404, "Evidence not found")
    decision = form.get("decision")
    if decision not in ("accepted", "rejected"):
        raise HTTPException(400, "Accept or reject")
    if ev["created_by"] == user["name"] and decision == "accepted" and AUTH_MODE == "oidc":
        raise HTTPException(403, "Someone other than the submitter must accept evidence")
    ticks = [k.removeprefix("check__") for k in form.keys() if k.startswith("check__") and form[k] == "on"]
    note = (form.get("review_note") or "").strip()[:500]
    if decision == "accepted" and ev["kind"] == "document":
        guide = evidence_guide(ev["obligation_id"])
        needed = {str(i) for i, text in enumerate(guide["items"], 1) if not text.endswith("(good practice)")}
        if not needed <= set(ticks):
            raise HTTPException(
                400, "Tick every checklist item that the law asks for before accepting, or reject with a note"
            )
    if decision == "rejected" and len(note) < 5:
        raise HTTPException(400, "Say why the evidence is rejected")
    storage.review_evidence(eid, decision, note + (f" [checked: {len(ticks)} items]" if ticks else ""), user["name"])
    return RedirectResponse(_back(form) + "#evidence", status_code=303)


DOCUMENTS = ("evidence.submit", "evidence.review", "pack.export")  # who may open an evidence document


@app.get("/evidence/{eid}/file")
def evidence_file(request: Request, eid: str):
    """A document of the organisation: for the people who work with evidence, never for everybody who is signed in."""
    if not any(auth.can(_user(request), p) for p in DOCUMENTS):
        raise HTTPException(403, "Your role cannot open evidence documents")
    ev = storage.get_evidence(eid)
    if not ev or not ev.get("content"):
        raise HTTPException(404, "No file")
    storage.audit(_user(request)["name"], "evidence.download", eid, ev["filename"] or "")
    return Response(
        ev["content"],
        media_type=ev["media_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{ev["filename"]}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/audit", response_class=HTMLResponse)
def audit_view(request: Request):
    _need(request, "audit.view")
    from . import policy

    rows = storage.audit_log(500)
    names = {s["id"]: s["name"] for s in storage.list_sources()}
    steps = {**{st["key"]: st["title"] for st in policy.STEPS}, "vendor_terms": "Vendors and transfers"}
    for r in rows:
        r["when"] = datetime.fromtimestamp(r["at"]).strftime("%d %b %Y %H:%M:%S")
        t = str(r.get("target") or "")
        # plain names for what the entry is about: a policy step's title, a source's name (the id stays in the
        # tooltip); every other target is shown as recorded
        r["shown"] = steps.get(t, t) if r.get("action") == "policy.save" else names.get(t, t)
    return page(request, "audit.html", rows=rows)


@app.get("/readiness", response_class=HTMLResponse)
def readiness_page(request: Request):
    """DPDP readiness: every enabled source of the organisation together, plus its register and policy, out of the
    10 areas. Each area takes the worst result of the latest scan of each source."""
    u = _user(request)
    try:
        entries, _, R = _readiness(u)
    except Exception:  # a broken historical report must never take the page down
        entries, R = [], None
    return page(request, "readiness.html", R=R, entries=entries)


@app.get("/controls", response_class=HTMLResponse)
def controls(request: Request):
    """DPDP controls: every requirement of the Act and Rules, grouped by area, with how each one is checked."""
    _user(request)
    from . import coverage, criteria, datatypes, findings, policy, rulepack

    rp = rulepack.load()
    asked: dict[str, list[dict]] = {}  # duty id -> the DPDP questionnaire steps whose questions evidence it
    for i, st in enumerate(policy.STEPS, 1):
        for q in st["questions"]:
            for o in [*(q.get("ob") or []), *(q.get("also") or [])]:
                if not any(x["key"] == st["key"] for x in asked.get(o, [])):
                    asked.setdefault(o, []).append({"key": st["key"], "title": st["title"], "n": i})
    return page(
        request,
        "controls.html",
        types=datatypes.catalogue(),
        how_label=rp["protection"]["how_label"],
        M=coverage.build(),
        plain=findings.words()["rules"],
        areas=criteria.CRITERIA,
        rules=rp["rules"],
        review=rp.get("legal_review") or {},
        asked=asked,
    )


@app.get("/what-we-check", response_class=HTMLResponse)
def what_we_check(request: Request):
    _user(request)
    from . import coverage

    return page(request, "whatwecheck.html", M=coverage.build())


@app.get("/how-we-test", response_class=HTMLResponse)
def how_we_test(request: Request):
    _user(request)
    acc = json.loads((Path(__file__).parent / "accuracy.json").read_text(encoding="utf-8"))
    rp = rulepack.load()
    measured = set(acc["rule"])
    return page(
        request,
        "howwetest.html",
        A=acc,
        rules=rp["rules"],
        confirmed=[r for r, x in rp["rules"].items() if x["confidence"] == "Confirmed"],
        unmeasured=sorted(r for r, x in rp["rules"].items() if r not in measured and x["severity"] != "INFO"),
    )


@app.get("/glossary", response_class=HTMLResponse)
def glossary(request: Request):
    _user(request)
    from . import vocab

    return page(request, "glossary.html", terms=vocab.GLOSSARY + (vocab.SCORE_TERMS if SHOW_SCORE else []))


# ---------------------------------------------------------------- demo website (brief §10), DPDP_DEMO_SITE=1 only
DEMO_SITE = Path(__file__).parent / "demo_site"


def _demo_on():
    return os.environ.get("DPDP_DEMO_SITE") == "1"


def _demo_databases_on() -> bool:
    """The two made-up databases on the Database tab. They are there for everybody who may add a source. With a company
    sign-in they are off, because real work happens there; DPDP_DEMO_DATABASES (1 or 0) decides otherwise."""
    said = os.environ.get("DPDP_DEMO_DATABASES", "")
    return _demo_on() or (said != "0" if said else AUTH_MODE != "oidc")


@app.get("/demo-site/{version}/{path:path}")
def demo_site(version: str, path: str = ""):
    """A fictional learning platform, before and after its privacy fixes. Static files; no form is processed."""
    if not _demo_on() or version not in ("before", "after"):
        raise HTTPException(404)
    root = (DEMO_SITE / version).resolve()
    target = (root / (path or "index.html")).resolve()
    if root not in target.parents and target != root or not target.is_file():
        raise HTTPException(404)
    return FileResponse(target)


@app.get("/analytics.js")
@app.get("/en_US/fbevents.js")
def demo_tracker():
    """Inert stand-ins for the two tracker scripts the demo pages load (Chromium maps those hosts here in a demo scan)."""
    if not _demo_on():
        raise HTTPException(404)
    return Response("/* DPDP Guard demo: inert tracker stand-in */", media_type="application/javascript")


@app.get("/healthz")
def health():
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- data register (specs/08-criteria.md §4)
def _register_found(user):
    """What the organisation's latest scans found that the register could declare: categories and services."""
    from . import register

    cats, services, seen = {}, {}, set()
    for s in _my_scans(user):
        if (s.get("scan_type") or "org") == "public" or s.get("status") != "done":
            continue
        key = s.get("site_url") or s.get("repo_url") or s.get("source_id") or s["id"]
        if key in seen:
            continue  # latest scan of each target only
        seen.add(key)
        row = storage.get_scan(s["id"])
        if not row or not isinstance(row.get("report"), dict):
            continue
        c, v = register.observed(row["report"])
        for k, where in c.items():
            cats.setdefault(k, []).extend(w for w in where if w not in cats.get(k, []))
        for k, where in v.items():
            services.setdefault(k, where)
    return cats, services


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request, edit: str = ""):
    return _register_page(request, edit)


def _register_page(
    request: Request,
    edit: str = "",
    own_entry: dict | None = None,
    typed: dict | None = None,
    plan=None,
    entry: dict | None = None,
    message: str = "",
    status_code: int = 200,
):
    """own_entry: a change of a data type that was not saved: {"tid", "seen", "values", "wrong"}. Examples are not repeated.
    typed: a new entry for a type that is already declared, to be merged by the person.
    plan: what an import would change, to be confirmed: {"rows", "problems", "file"}.
    entry: an entry that was not saved: {"rid", "values", "wrong": {field: what to correct}}; its dialog opens again. With a
    new data type its values are type_name and so on, and "near" is a type of the list that its name probably means."""
    from . import datatypes, ownwords, register

    u = _need(request, "register.view")
    org = u.get("org_id", "default")
    rows, own = storage.register_rows(org), storage.custom_types(org)
    cats, services = _register_found(u)
    declared = {r["category"] for r in rows}
    from . import policy
    from .declared import is_nothing

    vendors = policy.processor_names(storage.policy_get(org))  # they count as declared (REG-003)
    labels = {k: v for k, v, _ in register.options(own)}
    todo = [
        {
            "key": k,
            "label": labels.get(k)
            or (
                "Removed type"
                if k.startswith("CUSTOM_")
                else "Government ID"
                if "AADHAAR" in k
                else "Financial details"
            ),
            "choices": k.split("|"),
            "where": w,
        }
        for k, w in cats.items()
        if not set(k.split("|")) & declared
    ]
    svc_todo = [{"name": n, "where": w} for n, w in services.items() if not register.is_declared(n, rows, vendors)]
    several = policy.uses_with_limits(rows)
    for r, title in zip(rows, register.names_of_uses(rows, labels), strict=True):
        r["label"], r["title"] = register.name_of(r["category"], labels), title
        r["uses"] = (
            several.get(r["category"]) or []
        )  # the longest limit first, when the type is recorded more than once
        r["found"] = cats.get(r["category"]) or next((w for k, w in cats.items() if r["category"] in k.split("|")), [])
        r["explained"] = register.basis_explained(r)
        must = (("purpose", "purpose"), ("basis", "legal basis"), ("retention", "how long you keep it"))
        gone = [name for k, name in must if is_nothing(r.get(k))]
        r["complete"] = not gone
        r["missing"] = [name for name in gone if not (r["explained"] and name == "legal basis")]
        r["seen"] = storage.entry_version(r)
        text = r["category"].startswith(datatypes.TEXT)  # kept when its type was removed
        r["searched"] = next((t["search"] for t in own if t["key"] == r["category"]), not text)
        r["days"] = policy.retention_days(r.get("retention"))  # how scans check it (DB-RET-002); None: not a period
    sugg = _register_suggestions(u)
    for t in todo:
        t["suggestion"] = next((sugg[c] for c in t["choices"] if c in sugg), None)
    imported = request.query_params.get("imported")
    entries = {t["key"]: [r for r in rows if r["category"] == t["key"]] for t in own}
    held = [r for r in rows if typed and r["category"] == typed["category"]]
    twin = register.same_use(held, typed["category"], typed["purpose"]) if typed else None
    # the entry that the person's text is compared with; None: there are several, and the page asks which one
    there = next((r for r in held if r["id"] == (typed or {}).get("rid")), None) or twin
    there = there or (held[0] if len(held) == 1 else None)
    past = storage.register_history(org, 30)
    split = {h["category"] for h in past for x in past if x["category"] == h["category"] and x["entry"] != h["entry"]}
    history = [
        {
            **h,
            "label": register.name_of(h["category"], labels)
            + (
                f" ({h['was']['purpose'][:60]})"
                if h["category"] in split | set(several) and h["was"]["purpose"]
                else ""
            ),
            "changes": _changes(h),
        }
        for h in past
        if h["was"]
    ]
    return page(
        request,
        "register.html",
        rows=rows,
        todo=todo,
        svc_todo=svc_todo,
        options=register.options(own),
        bases=register.BASES,
        edit=edit,
        services=sorted(services),
        focus=request.query_params.get("focus", ""),
        imported=int(imported) if (imported or "").isdigit() else None,
        plan=plan,
        typed={**typed, "label": held[0]["label"], "now": there, "held": held, "twin": twin} if held else None,
        types_n=len({r["category"] for r in rows}),
        types_done=len({r["category"] for r in rows} - {r["category"] for r in rows if not r["complete"]}),
        held={k: [{"id": r["id"], "purpose": r["purpose"]} for r in rows if r["category"] == k] for k in declared},
        CANNOT=CANNOT_KNOW,
        limit_said=longest_said,
        entry=entry,
        message=message,
        OWN=ownwords,
        meant=ownwords.meant,
        ask=register.ASK,
        status_code=status_code,
        history=history,
        own_types=[
            {
                **t,
                "seen": storage.type_version(t),
                "entries": entries[t["key"]],
                "gone": storage.removal_version(t, entries[t["key"]]),
            }
            for t in own
        ],
        own_entry=own_entry,
        names={k: "|".join(v) for k, v in register.other_names(own).items()},
        limits=datatypes,
        demo=_demo_loaded(request),
        **_demo_here(request, u, "register"),
        vendors=vendors,
    )


CHANGED = "Somebody changed this meanwhile. Load the page again."


def _changes(h: dict) -> list[tuple]:
    """(field, before, after) of one change in the register's history; an entry that was removed gives its last text."""
    from .register import FIELD_WORDS as _FIELD_NAMES

    was, became = h["was"], h["became"]
    if not became:
        return [(name, was.get(k), None) for k, name in _FIELD_NAMES.items() if was.get(k)]
    if became["category"] != was["category"]:  # its type was removed, or came back
        text = became["category"].startswith("TEXT:")
        return [("data type", *(("in the list", "only a text") if text else ("only a text", "in the list")))]
    return [
        (n, was.get(k), became.get(k)) for k, n in _FIELD_NAMES.items() if (was.get(k) or "") != (became.get(k) or "")
    ]


@app.get("/register/export.csv")
def register_export(request: Request):
    """The data register as CSV, in the same headings the import reads. Types and purposes only, never values."""
    import io

    from . import register

    u = _need(request, "register.view")
    labels = {k: v for k, v, _ in register.options(storage.custom_types(u.get("org_id", "default")))}
    rows = storage.register_rows(u.get("org_id", "default"))
    heads = ["Category", "Purpose", "Legal basis", "Legal basis: note", "Retention", "Shared with", "Where collected"]
    fields = ("purpose", "basis", "basis_note", "retention", "shared_with", "collected_at")
    noted = any(under_a_year(r.get("retention")) for r in rows)  # a column more only when there is something to say
    buf = io.StringIO()
    w = record.writer(buf)
    w.writerow(heads + ["Note"] * noted)
    for r in rows:
        note = [YEAR_HINT if under_a_year(r.get("retention")) else ""] * noted
        w.writerow([register.name_of(r["category"], labels), *(r.get(f) or "" for f in fields), *note])
    return Response(
        "\ufeff" + buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="data-register.csv"'},
    )


def _register_suggestions(user):
    """Purpose wording from the latest organisation website scan's privacy notice (a suggestion to confirm)."""
    from . import register

    for s in _my_scans(user):
        if (s.get("scan_type") or "org") == "public" or s.get("status") != "done" or not s.get("site_url"):
            continue
        row = storage.get_scan(s["id"])
        if row and isinstance(row.get("report"), dict):
            return register.suggest_purposes(row["report"])
    return {}


@app.post("/register")
def register_save(
    request: Request,
    category: str = Form(""),
    purpose: str = Form(""),
    basis: str = Form(""),
    basis_note: str = Form(""),
    retention: str = Form(""),
    shared_with: str = Form(""),
    collected_at: str = Form(""),
    rid: str = Form(""),
    seen: str | None = Form(None),
    use: str = Form(""),
    change: str = Form(""),
    take: str = Form(""),
    new_type: str = Form(""),
    type_name: str = Form(""),
    type_sensitive: str = Form(""),
    type_search: str = Form("no"),
    type_words: str = Form(""),
    type_pattern: str = Form(""),
    type_examples: str = Form(""),
    type_sure: str = Form(""),
):
    from . import ownwords, register

    u = _need(request, "register.edit")
    org, who = u.get("org_id", "default"), u.get("name", "user")
    if take.startswith("type:"):  # the button "Choose Identifier you issue"
        category, new_type = take.removeprefix("type:"), ""
    kind = None
    if new_type and not rid:
        kind = {"name": type_name, "sensitive": type_sensitive, "search": type_search}
        kind |= {"words": type_words, "pattern": type_pattern, "examples": type_examples}
    known = {k for k, _, _ in register.options(storage.custom_types(org))}
    known |= {r["category"] for r in storage.register_rows(org) if r["id"] == rid}  # also one that was kept as text
    if not kind and category not in known:
        raise HTTPException(400, "Choose a data type from the list")
    rec = {
        "category": category,
        "purpose": purpose,
        "basis": take if take in register.BASES else basis,  # the button "Choose Consent (s.6)"
        "basis_note": basis_note,
        "retention": retention,
        "shared_with": shared_with,
        "collected_at": collected_at,
    }
    if not basis and basis_note.strip():
        rec["basis"] = ownwords.OTHER  # the text can always be seen in an older browser
    bad = register.faults(rec)
    if take.startswith("type:") and not purpose.strip():
        bad["purpose"] = ("purpose", "Scans search for it already. To record it, write why you collect it.")
    if kind:
        return _save_new_type(request, kind, type_sure, rec, bad, who, org)
    rows = storage.register_rows(org)
    others, now = [r for r in rows if r["category"] == category and r["id"] != rid], rid and _by_id(rows, rid)
    twin = register.same_use(others, category, purpose)
    moved = not now or register.plain(now["purpose"]) != register.plain(purpose)
    if "purpose" not in bad and others and (use == "another" or rid) and moved:
        name = register.name_of(category, {k: v for k, v, _ in register.options(storage.custom_types(org))})
        if twin:
            bad["purpose"] = ("purpose", f"You already recorded this purpose for {name}. {SAME_USE}")
        elif not rid and not purpose.strip():
            bad["purpose"] = ("purpose", "Write the purpose of this other use.")
    if bad:
        values = {**_shown(rec, bad), "use": use}
        return _register_page(request, entry={"rid": rid, "values": values, "wrong": bad, "seen": seen})
    if rec["basis"] == ownwords.OTHER:
        rec["basis"] = ""
    if not rid and others and use != "another":
        return _register_page(request, typed={**rec, "rid": change})  # never overwritten without a clear choice
    try:
        storage.register_save(rec, who, org, rid or None, seen)
    except storage.Changed:  # shows both texts; nothing is saved until the person has compared them
        return _register_page(request, typed={**rec, "rid": rid, "changed": CHANGED}, status_code=409)
    except storage.SameUse:  # somebody recorded the same purpose a moment ago
        return _register_page(request, typed=rec, status_code=409)
    except storage.NotYours:
        raise HTTPException(404, "This entry is not in your register") from None
    return RedirectResponse("/register#saved", status_code=303)


SAME_USE = "Write another purpose, or change that entry."


def _by_id(rows: list[dict], rid: str) -> dict | None:
    return next((r for r in rows if r["id"] == rid), None)


def _shown(values: dict, bad: dict) -> dict:
    """What a person typed, for the page that asks to correct it, without a value that must not be sent back."""
    from . import ownwords

    hide = lambda k, v: (k in bad and ownwords.holds_value(bad[k][1])) or len(v) > ownwords.LOOKED_AT
    return {k: "" if hide(k, v) else v for k, v in values.items()}


TYPE_WORDS = {"name": "name", "words": "column names", "pattern": "pattern", "examples": "made-up examples"}


def _type_faults(problems, before="") -> dict:
    """own_type_faults() as {field: (its name, what to correct)}, one line for each field."""
    out: dict[str, tuple[str, str]] = {}
    for field, why in problems:
        said = out.get(before + field)
        out[before + field] = (TYPE_WORDS[field], f"{said[1]} {why}" if said else why)
    return out


def _save_new_type(request, kind: dict, sure: str, rec: dict, bad: dict, who: str, org: str):
    """ "Not in the list? Add a data type": the type and its entry in one save. An empty purpose adds only a type that scans
    search for; everything else that was typed is then empty too, so that no text is lost silently."""
    from . import datatypes, ownwords, register

    own = storage.custom_types(org)
    new, problems = datatypes.own_type_faults(kind, own)
    bad = {**_type_faults(problems, "type_"), **bad}
    sure = sure if sure.strip().lower() == new["name"].lower() else ""  # "No, add it" was said about this name only
    if near := None if sure else register.near(new["name"], own):
        bad["type_name"] = ("name", f"Do you mean {near[1]}?")
    if not near and "type_name" not in bad and register.kept_as_text(storage.register_rows(org), new["name"]):
        only_type = new["search"] and not any(rec[k].strip() for k in register.FIELD_SIZE)
        if not only_type:  # its entry is never written over
            bad["type_name"] = (
                "name",
                f"{new['name']} is in your register already, as text. Edit that entry. To let scans search for it, choose "
                "Yes and leave the other fields empty: the entry then belongs to the new type.",
            )
    more = [k for k in ("basis", "retention", "shared_with", "collected_at") if rec[k].strip()]
    only = not rec["purpose"].strip()
    if only and not new["search"]:
        bad["purpose"] = ("purpose", "Write why you collect it. No scan searches for this type, so it needs an entry.")
    elif only and more:
        bad["purpose"] = ("purpose", "Write why you collect it, or leave the other fields empty too.")
    if bad:
        typed = {**rec, **{f"type_{k}": str(v or "") for k, v in kind.items()}, "type_examples": "", "new_type": "1"}
        shown = {**_shown(typed, bad), "type_sure": sure}
        return _register_page(request, entry={"rid": "", "values": shown, "wrong": bad, "seen": None, "near": near})
    if rec["basis"] == ownwords.OTHER:
        rec["basis"] = ""
    try:
        storage.type_with_entry(new, None if only else rec, who, org)
    except storage.Changed:
        return _register_page(request, message=f"Nothing was saved. {CHANGED}", status_code=409)
    return RedirectResponse("/register#saved", status_code=303)


@app.post("/register/import", response_class=HTMLResponse)
async def register_import(request: Request):
    """Read a record of processing (CSV or .xlsx) and show what it would change. Nothing is saved yet (brief §9)."""
    from . import register

    u = _need(request, "register.edit")
    org = u.get("org_id", "default")
    form = await request.form()
    f = form.get("file")
    if not f or not getattr(f, "filename", ""):
        raise HTTPException(400, "Choose a CSV or Excel file")
    data = await f.read()
    if len(data) > 2_000_000:
        raise HTTPException(413, "The file is larger than 2 MB")
    own, now, unknown = storage.custom_types(org), storage.register_rows(org), []
    try:
        rows, problems = register.parse_rows(register.read_table(f.filename, data), own, now, unknown)
    except Exception:
        raise HTTPException(400, "The file could not be read. Save it as CSV (UTF-8) or .xlsx and try again") from None
    marks = {r["id"]: storage.entry_version(r) for r in now}
    plan = register.import_plan(rows, now, own)
    for r in plan:
        # what the person sees: the text of each entry the row may change, or that the type has no entry yet
        r["seen"] = {k: marks[k] for k in (r["id"], *(x["id"] for x in r.get("ask", ()))) if k}
        r["seen"] |= {r["category"]: ""} if r["state"] == "new" and not r["another"] else {}
    asked = register.import_questions(unknown, rows, now, own)
    return _register_page(request, plan={"rows": plan, "problems": problems, "file": f.filename[:80], "new": asked})


@app.post("/register/import/save")
async def register_import_save(request: Request, rows: str = Form(...), file: str = Form(""), new: str = Form("[]")):
    """Save the import the person has just seen. Only the fields the file gave are changed. new: the types that are not in
    the list; add_0, add_1 ... hold the answer for each: "yes" adds it, "near" takes the type it probably means."""
    from . import datatypes, ownwords, register

    u = _need(request, "register.edit")
    org, who = u.get("org_id", "default"), u.get("name", "user")
    own, now, form = storage.custom_types(org), storage.register_rows(org), await request.form()
    known = {k for k, _, _ in register.options(own)} | set(register.kept_as_text(now).values())
    types, wrong = [], []
    try:
        found = json.loads(rows)
        said = [register.import_answer(r, str(form.get(f"use_{i}") or ""), now) for i, r in enumerate(found)]
        given = [x for x in said if x]
        seen = {str(k): str(v) for r in found for k, v in dict(r.get("seen") or {}).items()}
        added: dict[str, str] = {}
        for i, r in enumerate(json.loads(new)[: register.MAX_ROWS]):
            answer, fields = (
                form.get(f"add_{i}"),
                {k: str(r["given"][k]) for k in register.FIELD_SIZE if k in r["given"]},
            )
            near = register.near(str(r["name"]), own) if answer == "near" else None
            if near:
                given.append((near[0], fields, ""))
                seen[near[0]] = ""  # only while that type has no entry
            elif answer == "yes" and str(r["name"]).lower() in added:  # a second use of the type that this file adds
                given.append((added[str(r["name"]).lower()], fields, ""))
            elif answer == "yes":
                kind, faults = datatypes.own_type_faults({"name": str(r["name"]), "search": "no"}, [*own, *types])
                wrong += [why for _, why in faults]
                types.append(kind)
                known.add(kind["key"])
                added[str(r["name"]).lower()] = kind["key"]
                given.append((kind["key"], fields, ""))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(400, "The import could not be read. Choose the file again") from None
    fits = lambda v: (
        v.get("basis", register.BASES[0]) in register.BASES or (not v["basis"] and bool(v.get("basis_note")))
    )
    if any(c not in known or not fits(v) for c, v, _ in given):
        raise HTTPException(400, "The import holds a type or a legal basis that is not in the list")
    for _, v, _ in given:  # the page that sends this read the file before; a text sent by hand is checked again
        if register.faults({**v, "basis": v.get("basis") or (ownwords.OTHER if v.get("basis_note") else "")}):
            raise HTTPException(400, "The import holds a text that cannot be saved. Choose the file again")
    if wrong:
        said = f"Nothing was saved. {' '.join(dict.fromkeys(wrong))} Then choose the file again."
        return _register_page(request, message=said, status_code=400)
    try:
        storage.register_import(given[: register.MAX_ROWS], who, org, seen, types)
    except storage.Changed:
        return _register_page(
            request, message=f"Nothing was saved. {CHANGED} Then choose the file again.", status_code=409
        )
    storage.audit(who, "register.import", file[:80], f"{len(given)} entries")
    return RedirectResponse(f"/register?imported={len(given)}", status_code=303)


@app.post("/register/types", response_class=HTMLResponse)
async def own_type_save(request: Request):
    """Add your own data type, or change one (tid). The example values check the pattern now and are then dropped: never
    stored or logged. A changed type keeps its ID and its entry in the register."""
    from . import datatypes

    u = _need(request, "register.edit")
    org, form = u.get("org_id", "default"), dict(await request.form())
    own, tid = storage.custom_types(org), str(form.get("tid") or "")
    now = next((t for t in own if t["id"] == tid), None)
    if tid and not now:
        raise HTTPException(404, "This type is not in your register")
    form = {k: str(v) for k, v in form.items()}
    rec, problems = datatypes.own_type_faults(form, own, now)
    values = {k: form.get(k, "") for k in ("name", "sensitive", "search", "words", "pattern")}
    if problems and not now:  # a new type by the old address: its dialog opens with what to correct
        bad, given = _type_faults(problems, "type_"), {f"type_{k}": v for k, v in values.items()}
        given |= {"type_search": "yes" if rec["search"] else "no", "new_type": "1"}
        return _register_page(request, entry={"rid": "", "values": _shown(given, bad), "wrong": bad})
    seen = form.get("seen")
    again = {"tid": tid, "seen": seen, "values": {**values, "search": "yes" if rec["search"] else "no"}}
    if problems:
        bad = _type_faults(problems)
        return _register_page(request, own_entry={**again, "values": _shown(again["values"], bad), "wrong": bad})
    try:
        storage.custom_type_save(rec, u.get("name", "user"), org, tid or None, seen)
    except storage.Changed:
        wrong = {"name": ("data type", CHANGED)}
        return _register_page(request, own_entry={**again, "wrong": wrong}, status_code=409)
    return RedirectResponse("/register#saved", status_code=303)


@app.post("/register/types/{tid}/delete")
def own_type_delete(request: Request, tid: str, keep: str = Form(""), seen: str | None = Form(None)):
    """Remove a data type that was added. Its entry in the register goes too, or stays as text (keep)."""
    u = _need(request, "register.edit")
    try:
        storage.custom_type_delete(tid, u.get("name", "user"), u.get("org_id", "default"), bool(keep), seen)
    except storage.NotYours:
        raise HTTPException(404, "This type is not in your register") from None
    except storage.Changed:
        return _register_page(request, message=f"Nothing was removed. {CHANGED}", status_code=409)
    return RedirectResponse("/register#saved", status_code=303)


@app.get("/register/template.csv")
def register_template(request: Request):
    _need(request, "register.view")
    body = (
        "Category,Purpose,Legal basis,Legal basis: note,Retention,Shared with,Where collected\n"
        "Email,Account sign-in and order updates,Consent (s.6),,3 years after the last order,AWS SES,Sign-up form\n"
    )
    return Response(
        body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="data-register.csv"'}
    )


# ---------------------------------------------------------------- DPDP questionnaire (brief §9)
@app.get("/policy", response_class=HTMLResponse)
def policy_page(request: Request):
    """The DPDP questionnaire, guided: a task list of steps, one step at a time, and a check of every
    answer at the end. Each step's checks (POL-...) show its result as soon as it is saved."""
    return _policy_page(request)


def _policy_page(
    request: Request, typed: dict | None = None, problems=(), want: str = "", bad=None, seen=None, status_code=200
):
    """typed and problems: a step that was not saved, with what the person wrote and what to correct. bad: the same for each
    field; seen: what the person had on the page before, so that a later save still notices the change of somebody else."""
    from . import ownwords, policy, register

    u = _need(request, "register.view")
    org = u.get("org_id", "default")
    prof = policy.upgraded(storage.policy_get(org))
    rows = storage.register_rows(org)
    added = storage.custom_types(org)
    labels = {k: v for k, v, _ in register.options(added)}
    schedule = [
        {
            "label": title,
            "retention": r.get("retention") or "",
            "days": policy.retention_days(r.get("retention")),
            "short": under_a_year(r.get("retention")),
        }
        for r, title in zip(rows, register.names_of_uses(rows, labels), strict=True)
    ]
    checks = policy.checks(prof)
    by_id = {c["rule_id"]: c for c in checks}
    steps = [{**st, "state": policy.step_state(st["key"], prof, by_id)} for st in policy.steps(added, prof)]
    keys = [st["key"] for st in steps]
    want = want or request.query_params.get("step", "")
    own = policy.own_answers(prof)
    said = {s: storage.policy_versions(s, org) for s in {x["section"] for x in own}} if want == "review" else {}
    own = [policy.written(x, said.get(x["section"], [])) for x in own]
    marks = {s: (prof.get("_meta") or {}).get(s, {}).get("v", "") for s in policy.SECTIONS} | (seen or {})
    prof = {**prof, **(typed or {})}
    if want not in keys and want != "review":
        want = next((st["key"] for st in steps if st["state"] == "not_started"), "review")
    i = keys.index(want) if want in keys else len(keys)
    return page(
        request,
        "policy.html",
        P=prof,
        checks=checks,
        by_id=by_id,
        steps=steps,
        step=want,
        prev=keys[i - 1] if i > 0 else "",
        next=keys[i + 1] if i + 1 < len(keys) else "review",
        n=i + 1,
        done=sum(1 for st in steps if st["state"] == "done"),
        schedule=schedule,
        history=storage.policy_history(org, 20),
        contract=policy.CONTRACT,
        wrong=list(problems),
        yesno=policy.YESNO,
        applies=policy.applies,
        offered=policy.offered,
        vendor_roles=policy.VENDOR_ROLES,
        vendor_terms_list=policy.VENDOR_TERMS,
        advice=policy.advice(prof),
        OB={o["id"]: o["ref"] for o in rulepack.load()["obligations"]},
        transfers=policy.transfers(prof),
        saved=request.query_params.get("saved", ""),
        own=own,
        own_kind=policy.own_kind,
        explained=policy.explained,
        row_explained=policy.row_explained,
        meant=ownwords.meant,
        OWN=ownwords,
        BASED=policy.OWN_HINT,
        bad={k: why for k, (_, why) in (bad or {}).items()},
        marks=marks,
        changed=status_code == 409,
        status_code=status_code,
        demo=_demo_loaded(request),
        **_demo_here(request, u, "policy"),
    )


def _demo_loaded(request: Request) -> dict | None:
    """The "Load demo data" result carried on the redirect: how many entries were filled and how many were kept."""
    a, k = request.query_params.get("demo_added", ""), request.query_params.get("demo_kept", "")
    return {"added": int(a), "kept": int(k)} if a.isdigit() and k.isdigit() else None


def _load_demo(request: Request, part: str, replace: str):
    from . import demo

    u = _need(request, "register.edit")
    res = demo.load_demo_data(part, u.get("name", "user"), u.get("org_id", "default"), replace=replace == "1")
    page_url = "/register" if part == "register" else "/policy"
    return RedirectResponse(f"{page_url}?demo_added={res['added']}&demo_kept={res['kept']}#demo", status_code=303)


_DEMO_REMOVED: dict[str, tuple[str, dict]] = {}  # the last results, for the page that follows: (organisation, result)


def _demo_here(request: Request, user, part: str) -> dict:
    """What a page needs for "Remove demo data": the dialog (DR) while there is something to remove, and the result after
    it. part: "register", "policy", or "" for the Database tab, which offers only all demo data."""
    from . import demo_data

    org = user.get("org_id", "default")
    owner, result = _DEMO_REMOVED.get(request.query_params.get("removed", ""), ("", None))
    out: dict = {"DR": None, "removed": result if owner == org else None}
    if not auth.can(user, "register.edit") or (not part and (_lead.guided() or not _demo_on())):
        return out
    every = demo_data.plan(org) if auth.can(user, "source.manage") else None
    here = demo_data.plan(org, part) if part else None
    every, here = (p if p and p["any"] else None for p in (every, here))
    if every or here:
        out["DR"] = {"part": part, "all": every, "here": here, "back": f"/{part}"}
    return out


@app.post("/demo/remove")
async def demo_remove(request: Request):
    """Remove the demo data of one page, or all of it (demo_data.py). What the owner entered always stays."""
    from . import demo_data

    u = _need(request, "register.edit")
    form = await request.form()
    what, back = str(form.get("what") or ""), str(form.get("back") or "")
    if what not in demo_data.PARTS:
        raise HTTPException(400, "Choose which demo data to remove")
    if what == "all":
        _need(request, "source.manage")
    ticked = lambda name: str(form.get(f"{name}_{'all' if what == 'all' else 'here'}") or "").split()
    org = u.get("org_id", "default")
    try:
        result = demo_data.remove(u.get("name", "user"), org, what, ticked("changed"), ticked("looks"))
    except demo_data.Refused as e:
        raise HTTPException(409, str(e)) from None
    key = uuid.uuid4().hex[:12]
    _DEMO_REMOVED[key] = (org, result)
    while len(_DEMO_REMOVED) > 20:
        _DEMO_REMOVED.pop(next(iter(_DEMO_REMOVED)))
    return RedirectResponse(
        f"{back if back in ('/register', '/policy', '/') else '/register'}?removed={key}", status_code=303
    )


@app.post("/demo/scenario")
def demo_scenario(request: Request, scenario: str = Form(...), scan: str = Form(""), back: str = Form("/register")):
    """Load a whole demo scenario (register, policy and a 340,000-row database) and, if asked, scan it straight away.
    Demo mode only: the databases are synthetic SQLite files next to the app's own data."""
    from . import scenarios

    if os.environ.get("DPDP_DEMO_SITE") != "1":
        raise HTTPException(404)
    u = _need(request, "register.edit")
    if scenario not in scenarios.SCENARIOS:
        raise HTTPException(400, "Choose the positive or the negative scenario")
    res = scenarios.load(scenario, u.get("name", "user"), u.get("org_id", "default"))
    if scan:
        try:
            ids = launch(u, [storage.get_source(res["source_id"])], mode="standard")
        except RunRefused as e:
            _refused(e)
        return RedirectResponse(f"/scan/{ids[0]}", status_code=303)
    target = back if back in ("/register", "/policy", "/") else "/register"
    return RedirectResponse(f"{target}?scenario={scenario}&rows={res['rows']}#demo", status_code=303)


@app.post("/demo/database")
def demo_database(request: Request, scenario: str = Form(...)):
    """Prepare the fictional Academy database: start a private server, fill it, save it as a source."""
    from . import demo_db, scenarios

    if not _demo_databases_on():
        raise HTTPException(404)
    _need(request, "scan.database")
    u = _need(request, "source.manage")
    if scenario not in scenarios.SCENARIOS:
        raise HTTPException(400, "Choose one of the two demo databases")
    return demo_db.start(scenario, u["name"], u.get("org_id", "default"), auth.can(u, "register.edit"))


@app.get("/demo/database")
def demo_database_state(request: Request):
    """How far the demo database is."""
    from . import demo_db

    if not _demo_databases_on():
        raise HTTPException(404)
    _need(request, "source.manage")
    return demo_db.state()


@app.post("/register/demo")
def register_demo(request: Request, replace: str = Form("")):
    """Fill the register with the Academy demo values; existing entries are kept unless the person confirmed replace."""
    return _load_demo(request, "register", replace)


@app.post("/policy/demo")
def policy_demo(request: Request, replace: str = Form("")):
    """Fill the DPDP questionnaire with the Academy demo values; saved sections are kept unless replace was confirmed."""
    return _load_demo(request, "policy", replace)


@app.post("/policy/{section}")
async def policy_save(request: Request, section: str):
    from . import policy

    u = _need(request, "register.edit")
    if section not in policy.SECTIONS:
        raise HTTPException(404)
    if section == "vendor_terms":
        raise HTTPException(404)  # saved with the vendors step
    form = await request.form()
    org, who = u.get("org_id", "default"), u.get("name", "user")
    parts = [section]
    terms = [q["id"] for q in policy.questions("vendor_terms")]  # asked on the same page as the vendors
    if section == "processors" and any(k in form for k in ("seen_vendor_terms", *terms)):
        parts.append("vendor_terms")
    form = policy.taken(form)  # the button "Choose Signed" beside a text that says just that
    now = policy.upgraded(storage.policy_get(org))
    marks = {p: str(form[f"seen_{p}"]) for p in parts if f"seen_{p}" in form}
    bad = {k: v for p in parts for k, v in policy.faults(p, form, now.get(p), now).items()}
    added = storage.custom_types(org)
    typed = lambda: {p: policy.typed(p, form, bad, added) for p in parts}
    if bad or (wrong := policy.problems(section, form, now.get(section), now)):
        wrong = [w for p in parts for w in policy.problems(p, form, now.get(p), now)]
        return _policy_page(request, typed(), wrong, section, bad, marks)
    try:
        storage.policy_save_all({p: policy.normalise(p, form, custom=added) for p in parts}, who, org, marks)
    except storage.Changed:
        return _policy_page(request, typed(), [CHANGED], section, None, marks, 409)
    nxt = form.get("next") or section
    if nxt not in policy.STEP and nxt != "review":
        nxt = section
    return RedirectResponse(f"/policy?step={nxt}&saved={section}", status_code=303)


@app.post("/register/{rid}/delete")
def register_delete(request: Request, rid: str):
    u = _need(request, "register.edit")
    try:
        storage.register_delete(rid, u.get("name", "user"), u.get("org_id", "default"))
    except storage.NotYours:
        raise HTTPException(404, "This entry is not in your register") from None
    return RedirectResponse("/register", status_code=303)


from . import schedule as _schedule  # noqa: E402  (daily and weekly rescans, opt-in: DPDP_SCHEDULES=1)

_schedule.start(launch)

from .routes_columns import router as _columns_router  # noqa: E402  (answers about tables and columns, file 16 C1)

app.include_router(_columns_router)

from .routes_places import plan_of as _plan_of  # noqa: E402  (one page for each place, owners, a second look)
from .routes_places import router as _places_router  # noqa: E402

app.include_router(_places_router)
from .routes_record import router as _record_router  # noqa: E402  (what a person says about a missing table)

app.include_router(_record_router)

from .routes_connections import router as _connections_router  # noqa: E402  (accounts at GitHub and GitLab)

app.include_router(_connections_router)

from .routes_journey import router as _journey_router  # noqa: E402  (the journey of each kind of data, what is new)

app.include_router(_journey_router)

from .routes_lead import router as _lead_router  # noqa: E402  (the guided view: Scan, Fix, Prove)

app.include_router(_lead_router)
