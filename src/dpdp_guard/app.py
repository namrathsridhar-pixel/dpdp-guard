"""FastAPI web app (FR-1, FR-5, FR-11, FR-14): scans in a worker pool, persisted in SQLite."""
import base64
import json
import os
import secrets
import time
import threading
import uuid
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import assurance, auth, engine, rulepack, storage, vault
from .scanners.website import limits as _web_limits
from .report import STEPS, steps_for, env, public_json, render_html, render_pdf, run_scan, scan_summary, to_sarif

app = FastAPI(title="DPDP Guard")
POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("DPDP_WORKERS", "2")))
PASSWORD = os.environ.get("DPDP_PASSWORD")
DB_ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("DPDP_DB_ALLOWED_HOSTS", "").split(",") if h.strip()}
DB_PORTS = {"postgresql": 5432, "mysql": 3306}
HOST_RE = __import__("re").compile(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$")


def allowed_db_hosts() -> set[str]:
    """Hosts from DPDP_DB_ALLOWED_HOSTS plus those an admin allowed on the Databases page."""
    return DB_ALLOWED_HOSTS | {h["host"] for h in storage.list_db_hosts()}


def build_db_url(kind, host, port, database, user, password) -> str:
    """Connection string from form fields; every part is URL-encoded so special characters in passwords work."""
    from sqlalchemy.engine import URL
    if kind not in DB_PORTS:
        raise ValueError("Choose PostgreSQL or MySQL / MariaDB")
    return URL.create(kind, username=user or None, password=password or None, host=host,
                      port=int(port) if port else DB_PORTS[kind], database=database or None).render_as_string(hide_password=False)
STOPS: dict[str, threading.Event] = {}
RATE = int(os.environ.get("DPDP_RATE_PER_HOUR", "20"))
_hits: dict[str, deque] = defaultdict(deque)


PUBLIC = {"/healthz", "/login", "/login/sso", "/login/local", "/auth/callback", "/logout"}
AUTH_MODE = auth.mode()
# Local mode shows a sign-in screen with a role picker so each role's view can be tried. It never exists with SSO:
# there the identity provider proves who someone is and DPDP Guard's own grants decide what they may do.
LOCAL_LOGIN = AUTH_MODE == "open" and os.environ.get("DPDP_LOCAL_LOGIN", "1") != "0"
env.globals.update(role_names=auth.ROLES, auth_mode=AUTH_MODE)
env.globals["website_limit"] = min(_web_limits()["default_pages"], _web_limits()["page_cap"])
env.globals["web_cap"] = _web_limits()["page_cap"]


@app.middleware("http")
async def authenticate(request: Request, call_next):
    """Sets request.state.user. OIDC: session from the provider; Basic: one shared login; Open: local use."""
    path = request.url.path
    if AUTH_MODE == "oidc":
        user = None
        if path not in PUBLIC and request.session.get("uid"):
            # Re-read membership and grants on every request: suspensions and role changes apply at once (BR-13).
            user = storage.get_user(request.session["uid"])
            if not user or user["status"] != "active":
                request.session.clear()
                return Response("Your access to DPDP Guard has been suspended or removed. Ask an Admin.", status_code=403)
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
                return Response("Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="DPDP Guard"'})
            request.state.user = auth.local_user(name or "admin")
    elif LOCAL_LOGIN:
        persona = request.session.get("persona")
        if persona not in auth.ROLES and path not in PUBLIC and not path.startswith("/login"):
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/login", status_code=303)
            return Response("Sign in required", status_code=401)
        request.state.user = auth.persona_user(persona) if persona in auth.ROLES else None
    else:
        request.state.user = auth.local_user()
    return await call_next(request)


if AUTH_MODE == "oidc":
    from authlib.integrations.starlette_client import OAuth
    from starlette.middleware.sessions import SessionMiddleware
    app.add_middleware(SessionMiddleware, secret_key=os.environ["DPDP_SESSION_SECRET"], same_site="lax",
                       https_only=os.environ.get("DPDP_SESSION_HTTPS_ONLY", "1") == "1", max_age=8 * 3600)
    OAUTH = OAuth()
    OAUTH.register("idp", server_metadata_url=os.environ["DPDP_OIDC_ISSUER"].rstrip("/") + "/.well-known/openid-configuration",
                   client_id=os.environ["DPDP_OIDC_CLIENT_ID"], client_secret=os.environ["DPDP_OIDC_CLIENT_SECRET"],
                   client_kwargs={"scope": "openid email profile"})

    @app.get("/login", response_class=HTMLResponse)
    def login(request: Request):
        return HTMLResponse(env.get_template("login.html").render(mode="oidc", roles=auth.ROLES, personas=auth.PERSONAS,
                                                                  idp=os.environ.get("DPDP_OIDC_NAME", "your organisation's SSO")))

    @app.get("/login/sso")
    async def login_sso(request: Request):
        return await OAUTH.idp.authorize_redirect(request, str(request.url_for("auth_callback")))

    @app.get("/auth/callback", name="auth_callback")
    async def auth_callback(request: Request):
        tok = await OAUTH.idp.authorize_access_token(request)
        claims = dict(tok.get("userinfo") or {})
        try:  # Keycloak puts realm roles in the access token; verify it against the provider's keys
            from authlib.jose import JsonWebKey, jwt as _jwt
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
    app.add_middleware(SessionMiddleware, secret_key=os.environ.get("DPDP_SESSION_SECRET") or secrets.token_hex(32),
                       same_site="lax", https_only=False, max_age=8 * 3600)

    @app.get("/login", response_class=HTMLResponse)
    def login(request: Request):
        return HTMLResponse(env.get_template("login.html").render(mode="local", roles=auth.ROLES, personas=auth.PERSONAS))

    @app.post("/login/local")
    def login_local(request: Request, role: str = Form("")):
        if role not in auth.ROLES:
            return RedirectResponse("/login", status_code=303)
        request.session.clear()
        request.session["persona"] = role
        storage.audit(auth.ROLES[role] + " (local)", "login", "local", role)
        return RedirectResponse("/", status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)


def _user(request: Request) -> dict:
    return getattr(request.state, "user", None) or auth.local_user("anonymous")


def _need(request: Request, perm: str) -> dict:
    u = _user(request)
    if not auth.can(u, perm):
        raise HTTPException(403, f"Your role does not allow this ({perm}). Roles: {', '.join(u.get('roles', [])) or 'none'}")
    return u


def page(request: Request, name: str, **ctx) -> HTMLResponse:
    u = _user(request)
    return HTMLResponse(env.get_template(name).render(user=u, can=lambda p: auth.can(u, p), auth_mode=AUTH_MODE,
                                                      role_names=auth.ROLES, **ctx))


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
    if u.get_backend_name() not in ("postgresql", "mysql", "mariadb"):
        return "Only PostgreSQL and MySQL/MariaDB can be scanned from the web app"
    if (u.host or "").lower() not in allowed:
        return (f"The host {u.host or '(none)'} is not on the allowed list. An Org admin or Security lead can allow it "
                f"on the Databases page.")
    return None


def _work(scan_id, repo_url, token, site_url, db_url=None, site_settings=None):
    stop = STOPS.setdefault(scan_id, threading.Event())
    try:
        report = run_scan(repo_url, token, site_url, suppressed=storage.suppressions(), scan_id=scan_id,
                          db_url=db_url, stop=stop, site_settings=site_settings,
                          detail=lambda m: storage.update_scan(scan_id, detail=m[:160]),
                          progress=lambda m: storage.update_scan(scan_id, step=m, detail="", activity=""),
                          outcome=lambda st, state: storage.log_step(scan_id, st, state))
        row = storage.get_scan(scan_id)
        report.setdefault("meta", {})["scan_type"] = row.get("scan_type") or "org"
        prev = storage.previous_scan(repo_url, site_url, row["created_at"], row.get("db_label"), row.get("scan_type") or "org",
                                     row.get("initiated_by") or row.get("initiator") or "")
        report["comparison"] = engine.compare(report, prev["report"] if prev else None)
        storage.update_scan(scan_id, status="done", step="Done", score=report["score"], risk=report["risk"], report=report,
                           website_score=report.get("website_readiness", {}).get("score"),
                           summary=json.dumps(scan_summary(report)))
    except Exception as e:  # never leak token or database password
        msg = str(e).replace(token, "***") if token else str(e)
        if db_url:
            msg = msg.replace(db_url, "database")
        storage.update_scan(scan_id, status="error", error=msg)
    finally:
        STOPS.pop(scan_id, None)


def _my_scans(user):
    return [s for s in storage.list_scans() if auth.can_view_scan(user, s)]


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    scans = _my_scans(_user(request))
    for s in scans:
        s["when"] = datetime.fromtimestamp(s["created_at"]).strftime("%d %b %Y %H:%M")
    schedules = storage.list_schedules()
    for x in schedules:
        x["next"] = datetime.fromtimestamp(x["next_at"]).strftime("%d %b %Y %H:%M")
    u = _user(request)
    runnable = [x for x in _visible_sources(u) if x["enabled"] and auth.can_source(
        u, "scan.database" if x["kind"] == "database" else "scan.run", x["id"])]
    dash = _dashboard(scans)
    return page(request, "index.html", recent=scans, db_hosts=sorted(allowed_db_hosts()), alerts=alerts(), schedules=schedules,
                form={}, errors={}, runnable=runnable, idem=uuid.uuid4().hex, dash=dash,
                profile_done=assurance.assess({}, storage.answers())["coverage"]["profile_complete"])


def _dashboard(scans, live=12):
    """Live points for the latest scans (reviewer decisions and manual evidence count at once)."""
    latest, actions = {}, []
    for s in scans[:live]:
        s["public"] = s.get("scan_type") == "public"
        s["kind"] = "website" if s.get("site_url") and not s.get("repo_url") else ("repo" if s.get("repo_url") and not s.get("site_url") else "mixed")
        if s["status"] != "done":
            continue
        row = _tag(storage.get_scan(s["id"]))
        p = _points(row["report"] or {})
        s["pts"] = {k: p[k] for k in ("score", "level", "name", "to_fix", "to_review", "not_checked")}
        s["open"] = p["to_fix"] + p["to_review"]
        s["gain"] = p["gain"]
        if s["label"] not in latest and not s["public"]:  # public checks never count in the organisation's dashboard
            latest[s["label"]] = s
            actions += [{**i, "scan_id": s["id"], "target": s["label"]} for i in p["todo"] if i["state"] in ("fix", "review")][:6]
    actions.sort(key=lambda i: -i["points"])
    tl = list(latest.values())
    scored = [t["pts"]["score"] for t in tl if t["pts"]["score"] is not None]
    return {"targets": len(tl), "latest": tl[0] if tl else None, "avg": round(sum(scored) / len(scored)) if scored else None,
            "open": sum(t["open"] for t in tl), "gain": sum(t["gain"] for t in tl), "actions": actions[:6]}


CODE_HOSTS = ("github.com", "www.github.com", "gitlab.com", "bitbucket.org", "raw.githubusercontent.com", "gist.github.com")


def _host(url: str) -> str:
    from urllib.parse import urlparse
    u = urlparse(url if "://" in url else "https://" + url)
    return (u.hostname or "").lower()


def website_url_error(url: str) -> str | None:
    """Field error for the Website box (US-1.3, WS-01, AC-01): repository links, malformed or unsafe addresses."""
    if _host(url) in CODE_HOSTS:
        return "This looks like a code repository link. Choose 'GitHub repository' and paste it in the repository box, or enter the website address here."
    from .scanners.website import prepare_url
    try:
        prepare_url(url)
    except ValueError as e:
        return str(e)
    return None


SCAN_SIZES = {"quick": (10, 300), "standard": (50, 900), "full": (300, 2700)}  # pages, time limit in seconds


def website_settings(form) -> tuple[dict, dict]:
    """Approved website settings from a form: page limit (capped), consent journeys, optional notice URL."""
    from .scanners.website import limits, prepare_url
    lim, errors, out = limits(), {}, {}
    depth = form.get("depth") or ""
    if depth in SCAN_SIZES:
        if depth == "full" and form.get("scan_type") != "org":
            errors["depth"] = "A Full scan is only for your own website"
        pages, budget = SCAN_SIZES[depth]
        out["page_limit"], out["time_budget_s"], out["depth"] = min(pages, lim["page_cap"]), budget, depth
    raw = "" if depth in SCAN_SIZES else (form.get("page_limit") or "").strip()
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
    if any(not x.startswith("/") for x in ex):
        errors["exclude_paths"] = "Paths start with /, separated by commas"
    elif ex:
        out["exclude_paths"] = ex[:20]
    return out, errors


def repo_url_error(url: str) -> str | None:
    """Only https://github.com/<owner>/<repo> links are accepted as repositories (US-1.3)."""
    import re
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+?(\.git)?/?", url):
        return "This is not a GitHub repository link. Use the form https://github.com/owner/repo, or choose 'Website' to scan a website."
    return None


@app.get("/legal/{name}.pdf")
def legal_pdf(name: str):
    """Official gazette PDFs that every obligation quotes (FR: two official references)."""
    if name not in ("act", "rules"):
        raise HTTPException(404, "Not found")
    return FileResponse(rulepack.ROOT / "legal" / f"{name}.pdf", media_type="application/pdf")


@app.post("/scan")
def start(request: Request, mode: str = Form("both"), repo_url: str = Form(""), token: str = Form(""),
          site_url: str = Form(""), db_url: str = Form(""), db_kind: str = Form("postgresql"), db_host: str = Form(""),
          db_port: str = Form(""), db_name: str = Form(""), db_user: str = Form(""), db_password: str = Form(""),
          db_input: str = Form("fields"), idem: str = Form(""),
          page_limit: str = Form(""), notice_url: str = Form(""), exclude_paths: str = Form(""),
          accept_journey: str = Form(""), skip_preferences: str = Form(""), scan_type: str = Form("public"), depth: str = Form("")):
    form = {"page_limit": page_limit, "notice_url": notice_url, "exclude_paths": exclude_paths,
            "accept_journey": accept_journey, "skip_preferences": skip_preferences, "depth": depth, "scan_type": scan_type}
    idem = (idem or "")[:64]
    scan_type = "public" if mode == "website" and scan_type != "org" else "org"
    form["scan_type"] = scan_type
    if scan_type == "public":  # check any website; only the person who ran it sees the result
        user = _need(request, "scan.public_check")
    else:
        user = _need(request, "scan.database" if mode == "database" else "scan.run")
        _need(request, "source.manage")  # choosing a new target; others run registered sources (BR-23)
    repo_url, token, site_url, db_url = repo_url.strip(), token.strip() or None, site_url.strip(), db_url.strip()
    if mode == "database":
        # Never echo the password or the pasted string back to the page.
        keep = {"mode": "database", "db_kind": db_kind, "db_host": db_host.strip(), "db_port": db_port.strip(),
                "db_name": db_name.strip(), "db_user": db_user.strip(), "db_input": db_input}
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
        if errors:
            scans = _my_scans(user)
            for x in scans:
                x["when"] = datetime.fromtimestamp(x["created_at"]).strftime("%d %b %Y %H:%M")
            resp = page(request, "index.html", recent=scans, db_hosts=sorted(allowed_db_hosts()), alerts=alerts(),
                        schedules=[], form=keep, errors=errors, runnable=[],
                        profile_done=assurance.assess({}, storage.answers())["coverage"]["profile_complete"])
            resp.status_code = 400
            return resp
        if _rate_limited(request.client.host if request.client else "?"):
            raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
        from .scanners.database import safe_label
        scan_id = uuid.uuid4().hex[:10]
        label = safe_label(db_url)
        storage.create_scan(scan_id, "", "", label, db_label=label)
        storage.audit(user["name"], "scan.start", label)
        POOL.submit(_work, scan_id, None, None, None, db_url)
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
        errors["site_url"] = website_url_error(site_url) if site_url else "Enter the website address, for example example.com"
    if mode in ("repo", "both"):
        errors["repo_url"] = repo_url_error(repo_url) if repo_url else "Enter the GitHub repository link"
    web_settings, werr = website_settings(form) if mode in ("website", "both") else ({}, {})
    errors = {k: v for k, v in {**errors, **werr}.items() if v}
    if errors:
        scans = _my_scans(user)
        for x in scans:
            x["when"] = datetime.fromtimestamp(x["created_at"]).strftime("%d %b %Y %H:%M")
        keep = {"mode": mode, "site_url": site_url, "repo_url": repo_url, "scan_type": scan_type,
                **{k: form.get(k, "") for k in ("page_limit", "notice_url", "exclude_paths", "accept_journey", "skip_preferences", "depth")}}
        resp = page(request, "index.html", recent=scans, db_hosts=sorted(allowed_db_hosts()), alerts=alerts(), schedules=[],
                    form=keep, errors=errors, runnable=[], idem=uuid.uuid4().hex,
                    profile_done=assurance.assess({}, storage.answers())["coverage"]["profile_complete"])
        resp.status_code = 400
        return resp
    from .scanners.website import prepare_url
    site_url = prepare_url(site_url) if site_url else ""
    prior = storage.scan_by_idem(idem)
    if prior:  # the same submission again (double click or browser retry): one job only
        return RedirectResponse(f"/scan/{prior}", status_code=303)
    if _rate_limited(request.client.host if request.client else "?"):
        raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
    label = " + ".join(x for x in (repo_url, site_url) if x)
    dup = storage.running_scan("", label)
    if dup and auth.can_view_scan(user, storage.get_scan(dup)):
        return RedirectResponse(f"/scan/{dup}", status_code=303)
    scan_id = uuid.uuid4().hex[:10]
    storage.create_scan(scan_id, repo_url, site_url, label, run_kind="run", initiated_by=user.get("id") or "",
                        initiator=user["name"], idem=idem, scan_type=scan_type, config_version=json.dumps(web_settings) if web_settings else "")
    storage.audit(user["name"], "scan.start", " + ".join(x for x in (repo_url, site_url) if x) + f" ({scan_type})")
    POOL.submit(_work, scan_id, repo_url or None, token, site_url or None, None, web_settings or None)
    return RedirectResponse(f"/scan/{scan_id}", status_code=303)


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
    return row


def _done(scan_id, request: Request):
    row = _scan(request, scan_id)
    if row["status"] != "done":
        raise HTTPException(409, "Scan not finished")
    return row


def _targets(row):
    return {"repo": (row["repo_url"] or "").removeprefix("https://github.com/").rstrip("/"),
            "site": _host(row["site_url"]) if row["site_url"] else "",
            "db": row.get("db_label") or "", "targets": row["label"]}


def _assess(report):
    return assurance.assess(report, storage.answers(), storage.list_evidence())


@app.get("/scan/{scan_id}", response_class=HTMLResponse)
def view(request: Request, scan_id: str):
    row = _scan(request, scan_id)
    if row["status"] != "done":
        return page(request, "progress.html", job=row, scan_id=scan_id, percent=progress_pct(row),
                    steps=steps_for(bool(row["repo_url"]), bool(row["site_url"]), bool(row.get("db_label"))), targets=_targets(row))
    u = _user(request)
    return HTMLResponse(render_html(row["report"], scan_id=scan_id, assessment=_assess(row["report"]), user=u,
                                    can=lambda p: auth.can(u, p), decisions=_decisions(row["report"]), auth_mode=AUTH_MODE))


def _decision_key(report):
    """Review decisions apply to that website for the organisation. Decisions on a public check stay with the
    person who ran it, so they never change the organisation's own scans."""
    from urllib.parse import urlparse
    meta = (report or {}).get("meta", {})
    site = (urlparse(meta.get("site_url") or "").hostname or "").lower()
    if not site:
        return ""
    return f"public:{meta.get('owner', '')}:{site}" if meta.get("scan_type") == "public" else site


def _decisions(report):
    key = _decision_key(report)
    return storage.web_decisions(key) if key else {}


def _points(report):
    from . import points
    from .report import UI_COPY
    return points.compute(report, _assess(report), _decisions(report), UI_COPY.get("manual_review", {}))


@app.post("/scan/{scan_id}/decision")
def web_decision(request: Request, scan_id: str, rule_id: str = Form(...), decision: str = Form(...), reason: str = Form("")):
    """Reviewer decision on a website check: not an issue (earns its points), confirmed issue, or withdraw."""
    user = _need(request, "finding.not_issue")
    row = _scan(request, scan_id)
    if not row or row["status"] != "done":
        raise HTTPException(404, "Scan not found")
    rule = ((row["report"].get("website") or {}).get("rules") or {}).get(rule_id)
    if not rule or decision not in ("not_issue", "confirmed", "withdraw"):
        raise HTTPException(400, "Unknown check or decision")
    if decision == "not_issue" and rule["summary"]["outcome"] not in ("Failed", "Needs Review"):
        raise HTTPException(400, "Only failed or review items can be marked not an issue")
    reason = reason.strip()
    if decision == "not_issue" and len(reason) < 10:
        raise HTTPException(400, "Explain why this is not an issue (at least 10 characters)")
    from urllib.parse import urlparse
    site = _decision_key(row["report"])
    storage.set_web_decision(site, rule_id, None if decision == "withdraw" else decision, reason, user["name"])
    storage.audit(user["name"], "website_decision", f"{site} {rule_id}", f"{decision}: {reason}"[:300])
    return RedirectResponse(f"/scan/{scan_id}#score", status_code=303)


@app.get("/scan/{scan_id}/obligation/{oid}", response_class=HTMLResponse)
def obligation(request: Request, scan_id: str, oid: str):
    """US-2.4: law quote -> linked checks -> evidence (Step 18: guided evidence)."""
    r = _done(scan_id, request)["report"]
    o = next((o for o in r["obligations"] if o["id"] == oid), None)
    if not o:
        raise HTTPException(404, "Obligation not found")
    rules = rulepack.load()["rules"]
    checks = [{"id": rid, "rule": rules[rid], "status": r.get("rule_status", {}).get(rid, "NOT_EVALUATED"),
               "findings": [f for f in r["findings"] if f["rule_id"] == rid]} for rid in o["rules"]]
    a = _assess(r)
    return page(request, "obligation.html", o=o, checks=checks, scan_id=scan_id, r=r, duty=a["duties"].get(oid),
                guide=evidence_guide(oid), today=date.today().isoformat())


STEP_WEIGHT = {"Crawling website": 6, "Testing consent banner": 3, "Sampling columns": 4, "Reading code files": 3}


def progress_pct(row) -> int:
    """How far the scan is, 0-100. Page crawling counts page by page; other steps count when done."""
    import re
    if row["status"] == "done":
        return 100
    steps = steps_for(bool(row["repo_url"]), bool(row["site_url"]), bool(row.get("db_label")))
    log, cur = row.get("step_log") or {}, row.get("step") or ""
    total = sum(STEP_WEIGHT.get(x, 1) for x in steps)
    pos = steps.index(cur) if cur in steps else -1
    done = sum(STEP_WEIGHT.get(x, 1) for i, x in enumerate(steps) if log.get(x) or i < pos)  # earlier steps are finished
    if cur in steps and not log.get(cur):
        m = re.search(r"page (\d+) of (\d+)", row.get("detail") or "")
        if cur == "Crawling website":  # count page by page; nothing until the first page is done
            part = (int(m[1]) - 1) / max(int(m[2]), 1) if m else 0
        else:
            part = 0.3
        done += STEP_WEIGHT.get(cur, 1) * min(part, 0.95)
    return max(1 if cur != "Queued" else 0, min(99, round(100 * done / total)))


@app.get("/scan/{scan_id}/status")
def status(request: Request, scan_id: str):
    row = _scan(request, scan_id)
    return {"status": row["status"], "step": row["step"], "detail": row.get("detail") or "", "percent": progress_pct(row),
            "activity": row.get("detail") or row.get("activity") or "", "error": row["error"],
            "steps": row["step_log"]}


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
def exclude(request: Request, scan_id: str, rule_id: str = Form(...), reason: str = Form("")):
    """Exclude every match of one rule on this target from future scans. A reason is required (audit note)."""
    user = _need(request, "finding.exclude")
    row = _done(scan_id, request)
    f = next((f for f in row["report"]["findings"] if f["rule_id"] == rule_id), None)
    if not f:
        raise HTTPException(404, "Issue not found")
    if len(reason.strip()) < 5:
        raise HTTPException(400, "A reason is required to exclude findings")
    storage.add_suppression(f"rule:{rule_id}:{f['target_key']}", rule_id, f["target_key"], reason.strip()[:300])
    storage.audit(user["name"], "finding.exclude", f"{rule_id} on {f['target_key']}", reason.strip()[:300])
    return RedirectResponse(f"/scan/{scan_id}#issues", status_code=303)


@app.post("/scan/{scan_id}/suppress")
def suppress(request: Request, scan_id: str, fingerprint: str = Form(...), reason: str = Form("")):
    user = _need(request, "finding.not_issue")
    row = _done(scan_id, request)
    f = next((f for f in row["report"]["findings"] if f["fingerprint"] == fingerprint), None)
    if not f:
        raise HTTPException(404, "Finding not found")
    storage.add_suppression(fingerprint, f["rule_id"], f["target_key"], reason.strip()[:300] or "Marked as not an issue")
    storage.audit(user["name"], "finding.not_issue", f"{f['rule_id']} {fingerprint}", reason.strip()[:300])
    return RedirectResponse(f"/scan/{scan_id}#findings", status_code=303)


def _download(data, media, name):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/scan/{scan_id}/report.json")
def report_json(request: Request, scan_id: str):
    _need(request, "report.technical")
    r = _done(scan_id, request)["report"]
    r["assessment"] = _assess(r)
    return _download(json.dumps(public_json(r), indent=2, default=list),
                     "application/json", f"dpdp-guard-{scan_id}.json")


@app.get("/scan/{scan_id}/report.sarif")
def report_sarif(request: Request, scan_id: str):
    _need(request, "report.technical")
    return _download(json.dumps(to_sarif(_done(scan_id, request)["report"]), indent=2), "application/sarif+json",
                     f"dpdp-guard-{scan_id}.sarif")


@app.get("/scan/{scan_id}/report.pdf")
def report_pdf(request: Request, scan_id: str):
    _need(request, "report.pdf")
    row = _done(scan_id, request)
    r = row["report"]
    r["assessment"] = _assess(r)  # evidence changes after the scan, so the PDF is rendered fresh
    pdf = render_pdf(r)
    return _download(pdf, "application/pdf", f"dpdp-guard-{scan_id}.pdf")


# ---------------- Verifiable packs (Step 19) ----------------
@app.get("/scan/{scan_id}/pack.zip")
def evidence_pack(request: Request, scan_id: str):
    from . import pack
    user = _need(request, "pack.export")
    r = _done(scan_id, request)["report"]
    a = _assess(r)
    r["assessment"] = a
    files = {"report.json": json.dumps(public_json(r), indent=2, default=list).encode(),
             "report.html": render_html(r, printable=True, assessment=a).encode(),
             "assessment.json": json.dumps(a, indent=2, default=list).encode(),
             "profile.json": json.dumps(storage.get_profile(), indent=2, default=str).encode(),
             "audit.json": json.dumps(storage.audit_log(5000), indent=2, default=str).encode()}
    for e in storage.list_evidence(with_content=True):
        if e.get("content") and e["status"] == "accepted":
            files[f"evidence/{e['obligation_id']}/{e['id']}-{e['filename']}"] = e["content"]
    data = pack.build(files, {"scan_id": scan_id, "rulepack_version": r.get("rulepack_version"),
                              "targets": {k: v for k, v in r["meta"].items() if k in ("repo_url", "site_url", "db_label")},
                              "exported_by": user["name"]})
    storage.audit(user["name"], "pack.export", scan_id, f"{len(files)} files")
    return _download(data, "application/zip", f"dpdp-guard-pack-{scan_id}.zip")


@app.get("/pack/public-key")
def pack_public_key():
    from . import pack
    return Response(pack.public_pem(), media_type="application/x-pem-file")


# ---------------- Scheduled scans and alerts (Step 19) ----------------
@app.post("/scan/{scan_id}/schedule")
def schedule_scan(request: Request, scan_id: str, every_days: int = Form(7)):
    user = _need(request, "scan.schedule")
    row = _done(scan_id, request)
    if row.get("db_label"):
        raise HTTPException(400, "Database scans cannot be scheduled from the web app: the connection string is never stored. "
                                 "Schedule the command-line scan in your own job runner instead.")
    if not 1 <= every_days <= 90:
        raise HTTPException(400, "Choose between 1 and 90 days")
    storage.add_schedule(row["repo_url"], row["site_url"], row["label"], every_days, user["name"])
    return RedirectResponse("/#schedules", status_code=303)


@app.post("/schedules/{sid}/delete")
def schedule_delete(request: Request, sid: str):
    user = _need(request, "scan.schedule")
    storage.delete_schedule(sid, user["name"])
    return RedirectResponse("/#schedules", status_code=303)


def run_due_schedules():
    """Start every due scheduled scan (public repositories and websites only; no stored secrets)."""
    started = []
    for sch in storage.due_schedules():
        if sch.get("source_id"):
            owner = storage.get_user(sch["owner_uid"]) if sch.get("owner_uid") else auth.local_user("scheduler")
            try:  # the schedule runs with its owner's current authority, re-checked now
                if not auth.can(owner, "scan.schedule"):
                    raise RunRefused("schedule owner can no longer schedule scans")
                ids = launch(owner, [storage.get_source(sch["source_id"])], "scheduled")
            except RunRefused as e:
                storage.audit("scheduler", "schedule.skipped", sch["label"], str(e))
                storage.mark_schedule_run(sch["id"], None, sch["every_days"])
                continue
            storage.mark_schedule_run(sch["id"], ids[0], sch["every_days"])
            started += ids
            continue
        scan_id = uuid.uuid4().hex[:10]
        storage.create_scan(scan_id, sch["repo_url"], sch["site_url"], sch["label"])
        storage.mark_schedule_run(sch["id"], scan_id, sch["every_days"])
        storage.audit("scheduler", "scan.start", sch["label"], f"schedule {sch['id']}")
        POOL.submit(_work, scan_id, sch["repo_url"] or None, None, sch["site_url"] or None)
        started.append(scan_id)
    return started


def _scheduler_loop():
    while True:
        try:
            run_due_schedules()
        except Exception:
            pass
        time.sleep(60)


def _start_scheduler():
    if os.environ.get("DPDP_SCHEDULER", "1") == "1":
        threading.Thread(target=_scheduler_loop, daemon=True, name="dpdp-scheduler").start()


app.router.on_startup.append(_start_scheduler)


def alerts() -> list[dict]:
    """Expiry and drift: what needs attention now. Also served as JSON at /alerts.json."""
    today = date.today()
    soon = (today.toordinal() + 30)
    out = []
    for e in storage.list_evidence():
        if e["status"] not in ("accepted", "submitted") or not e.get("expires_at"):
            continue
        d = date.fromisoformat(e["expires_at"])
        what = {"document": "Evidence", "attestation": "Attestation", "risk": "Risk acceptance"}[e["kind"]]
        if d < today:
            out.append({"level": "bad", "kind": "expired", "duty": e["obligation_id"],
                        "text": f"{what} for {e['obligation_id']} expired on {e['expires_at']}"})
        elif d.toordinal() <= soon:
            out.append({"level": "warn", "kind": "expiring", "duty": e["obligation_id"],
                        "text": f"{what} for {e['obligation_id']} expires on {e['expires_at']}"})
    for e in storage.list_evidence():
        if e["status"] == "submitted" and e["kind"] == "document":
            out.append({"level": "info", "kind": "review", "duty": e["obligation_id"],
                        "text": f"Document for {e['obligation_id']} is waiting for review: {e['title']}"})
    prof = storage.get_profile()
    if prof and max((v.get("updated_at") or 0) for v in prof.values()) < time.time() - 365 * 86400:
        out.append({"level": "warn", "kind": "profile", "text": "The organisation profile has not been reviewed for over 12 months"})
    for row in storage.latest_scans_per_target():
        c = (row["report"] or {}).get("comparison") or {}
        if c.get("new"):
            out.append({"level": "bad", "kind": "drift", "scan_id": row["id"],
                        "text": f"{len(c['new'])} new issues on {row['label']} since the previous scan"})
        if c.get("not_rechecked"):
            out.append({"level": "warn", "kind": "scope", "scan_id": row["id"],
                        "text": f"{len(c['not_rechecked'])} earlier issues on {row['label']} were not re-checked in the latest scan"})
        if (row["report"] or {}).get("meta", {}).get("run_state") not in (None, "complete"):
            out.append({"level": "bad", "kind": "incomplete", "scan_id": row["id"], "text": f"The latest scan of {row['label']} is incomplete"})
    for cs in storage.list_cases(open_only=True):
        if cs.get("due_at") and cs["due_at"] - time.time() < 24 * 3600:
            out.append({"level": "bad", "kind": "case", "case_id": cs["id"],
                        "text": f"{cs['title']}: {'overdue' if cs['due_at'] < time.time() else 'due within 24 hours'}"})
    order = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["level"]])


@app.get("/alerts.json")
def alerts_json():
    return JSONResponse(alerts())


# ---------------- Cases and clocks (Step 20) ----------------
def _case_types():
    return rulepack.load()["cases"]["types"]


def _clock(cs: dict) -> dict:
    t = _case_types()[cs["type"]]
    now = time.time()
    left = (cs["due_at"] - now) if cs.get("due_at") else None
    return {"label": t["clock"]["label"], "basis": t["clock"]["basis"], "due_at": cs.get("due_at"),
            "left_hours": round(left / 3600, 1) if left is not None else None, "overdue": left is not None and left < 0,
            "due_text": datetime.fromtimestamp(cs["due_at"]).strftime("%d %b %Y %H:%M") if cs.get("due_at") else ""}


@app.get("/cases", response_class=HTMLResponse)
def cases_view(request: Request):
    cs = storage.list_cases()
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
    aware = opened
    if form.get("aware_at"):
        try:
            aware = datetime.fromisoformat(form.get("aware_at")).timestamp()
        except ValueError:
            raise HTTPException(400, "Invalid date and time")
        if aware > opened + 60:
            raise HTTPException(400, "The time you became aware cannot be in the future")
    clk = types[ctype]["clock"]
    start = aware if clk.get("from") == "aware" else opened
    data = {"reference": (form.get("reference") or "").strip()[:100], "milestones": {}}
    if ctype == "processor_stop":
        data["processors"] = {p.strip()[:100]: None for p in (form.get("processors") or "").split(",") if p.strip()}
    cid = storage.add_case({"type": ctype, "title": title, "opened_at": opened, "aware_at": aware,
                            "due_at": start + clk["hours"] * 3600, "data": data}, user["name"])
    return RedirectResponse(f"/cases/{cid}", status_code=303)


@app.get("/cases/{cid}", response_class=HTMLResponse)
def case_view(request: Request, cid: str):
    cs = storage.get_case(cid)
    if not cs:
        raise HTTPException(404, "Case not found")
    t = _case_types()[cs["type"]]
    base = cs["aware_at"] or cs["opened_at"]
    ms = []
    for m in t["milestones"]:
        done = cs["data"].get("milestones", {}).get(m["id"])
        due = base + m["due_hours"] * 3600 if m.get("due_hours") else None
        ms.append({**m, "done": done, "due_text": datetime.fromtimestamp(due).strftime("%d %b %Y %H:%M") if due else "",
                   "overdue": bool(due and not done and due < time.time()), "checklist": t.get("checklists", {}).get(m["id"])})
    for e in cs["events"]:
        e["when"] = datetime.fromtimestamp(e["at"]).strftime("%d %b %Y %H:%M")
    ob = storage.list_outbox(cid)
    for o in ob:
        o["when"] = datetime.fromtimestamp(o["requested_at"]).strftime("%d %b %Y %H:%M")
    return page(request, "case.html", cs=cs, t=t, ms=ms, clock=_clock(cs), outbox=ob,
                ticket_enabled=bool(os.environ.get("DPDP_TICKET_WEBHOOK_URL")))


@app.post("/cases/{cid}/milestone")
async def case_milestone(request: Request, cid: str):
    user = _need(request, "case.manage")
    form = await request.form()
    cs = storage.get_case(cid)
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
    cs = storage.get_case(cid)
    if not cs or cs["type"] != "processor_stop":
        raise HTTPException(404, "Case not found")
    proc = form.get("processor")
    if proc not in cs["data"].get("processors", {}):
        raise HTTPException(400, "Unknown processor")
    cs["data"]["processors"][proc] = {"by": user["name"], "at": time.time(), "note": (form.get("note") or "")[:300]}
    storage.update_case(cid, data=cs["data"])
    storage.case_event(cid, user["name"], "receipt", f"Stop receipt from {proc}")
    return RedirectResponse(f"/cases/{cid}", status_code=303)


@app.post("/cases/{cid}/ticket")
async def case_ticket(request: Request, cid: str):
    """Queue an outgoing ticket. Nothing leaves until someone approves it."""
    user = _need(request, "case.manage")
    form = await request.form()
    cs = storage.get_case(cid)
    if not cs:
        raise HTTPException(404, "Case not found")
    summary = (form.get("summary") or "").strip()[:300]
    if len(summary) < 5:
        raise HTTPException(400, "Write a short summary for the ticket")
    payload = {"summary": summary, "case_id": cid, "case_type": cs["type"], "title": cs["title"],
               "due_at": cs.get("due_at"), "reference": cs["data"].get("reference")}
    storage.add_outbox(cid, "ticket", payload, user["name"])
    return RedirectResponse(f"/cases/{cid}#outbox", status_code=303)


@app.post("/outbox/{oid}/decide")
async def outbox_decide(request: Request, oid: str):
    user = _need(request, "case.manage")
    form = await request.form()
    ob = storage.get_outbox(oid)
    if not ob or ob["status"] != "pending":
        raise HTTPException(404, "Pending action not found")
    if AUTH_MODE == "oidc" and ob["requested_by"] == user["name"]:
        raise HTTPException(403, "Someone other than the requester must approve")
    if form.get("decision") == "reject":
        storage.set_outbox(oid, status="rejected", approved_by=user["name"], approved_at=time.time())
        storage.case_event(ob["case_id"], user["name"], "action.rejected", ob["payload"]["summary"])
        return RedirectResponse(f"/cases/{ob['case_id']}#outbox", status_code=303)
    url = os.environ.get("DPDP_TICKET_WEBHOOK_URL", "")
    if not url.startswith("https://"):
        raise HTTPException(400, "No ticketing webhook is configured (DPDP_TICKET_WEBHOOK_URL, https only)")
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
    def __init__(self, msg, code=403):
        super().__init__(msg)
        self.code = code


def _source_job(src):
    """(repo_url, token, site_url, db_url) for a source. The credential is decrypted only here, in the worker."""
    st = src["settings"]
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


def _check_run(user, src):
    if not src:
        raise RunRefused("No such data source.", 404)
    perm = "scan.database" if src["kind"] == "database" else "scan.run"
    if not auth.can_source(user, perm, src["id"]):
        raise RunRefused(f"You are not authorised to scan {src['name']}.")
    if not src["enabled"]:
        raise RunRefused(f"{src['name']} is disabled. Ask an Admin or Engineering Manager.", 409)
    if src["kind"] == "database" and not src["has_secret"]:
        raise RunRefused(f"{src['name']} has no saved password. Ask an Admin to add it.", 409)


def _today_start():
    d = datetime.now()
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def launch(user, sources, kind="run", parent=None):
    """Validate every target first, then queue. All-or-nothing (AC-08), duplicate-safe and limited (AC-09)."""
    for s in sources:
        _check_run(user, s)
    fresh = [s for s in sources if not storage.running_scan(s["id"])]
    if MAX_PER_DAY and storage.scans_since(_today_start()) + len(fresh) > MAX_PER_DAY:
        raise RunRefused(f"Your organisation's limit of {MAX_PER_DAY} scans per day has been reached.", 429)
    ids = []
    for s in sources:
        dup = storage.running_scan(s["id"])
        if dup:
            ids.append(dup)
            continue
        scan_id = uuid.uuid4().hex[:10]
        storage.create_scan(scan_id, s["target"] if s["kind"] == "repo" else "", s["target"] if s["kind"] == "website" else "",
                            s["name"], db_label=s["target"] if s["kind"] == "database" else "",
                            source_id=s["id"], run_kind=kind, parent_id=parent or "", initiated_by=user.get("id") or "",
                            initiator=user["name"], config_version=s["version"])
        storage.audit(user["name"], "scan.start", s["name"], f"{kind} · source {s['id']} v{s['version']}"
                      + (f" · parent {parent}" if parent else ""))
        POOL.submit(_work_source, scan_id, s["id"], user.get("id"))
        ids.append(scan_id)
    return ids


def _work_source(scan_id, source_id, uid):
    src = storage.get_source(source_id)
    try:
        if uid:  # authority is checked again when the job actually starts (AC-14)
            _check_run(storage.get_user(uid), src)
        repo, token, site, db_url = _source_job(src)
    except (RunRefused, ValueError) as e:
        storage.update_scan(scan_id, status="error", error=f"Not started: {e}")
        return
    _work(scan_id, repo, token, site, db_url, site_settings=src["settings"] if src["kind"] == "website" else None)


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
        s["can_run"] = auth.can_source(u, "scan.database" if s["kind"] == "database" else "scan.run", s["id"])
    return page(request, "sources.html", sources=srcs, error=request.query_params.get("error", ""),
                db_hosts=sorted(allowed_db_hosts()), form={}, errors={})


def _source_from_form(form, can_secret):
    kind, name = form.get("kind", ""), (form.get("name") or "").strip()[:120]
    errors, settings, target, secret = {}, {}, "", None
    if kind not in ("website", "repo", "database"):
        errors["kind"] = "Choose website, repository or database"
    if not name:
        errors["name"] = "Give the source a name people will recognise"
    if kind == "website":
        target = (form.get("url") or "").strip()
        errors.update({"url": website_url_error(target)} if target and website_url_error(target) else {} if target else {"url": "Enter the website address"})
        target = target if "://" in target else "https://" + target
        settings, werr = website_settings(form)
        errors.update(werr)
    elif kind == "repo":
        target = (form.get("url") or "").strip()
        errors.update({"url": repo_url_error(target)} if target and repo_url_error(target) else {} if target else {"url": "Enter the repository link"})
    elif kind == "database":
        settings = {k: (form.get(k) or "").strip() for k in ("db_kind", "host", "port", "database", "user")}
        settings["host"] = settings["host"].lower()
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
                url = build_db_url(settings["db_kind"], settings["host"], settings["port"], settings["database"], settings["user"], "x")
                err = db_url_error(url)
                if err:
                    errors["host"] = err
                else:
                    from .scanners.database import safe_label
                    target = safe_label(url)
            except ValueError as e:
                errors["db_kind"] = str(e)
    pw = form.get("secret") or ""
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
        keep = {k: form.get(k, "") for k in ("kind", "name", "url", "db_kind", "host", "port", "database", "user",
                                              "page_limit", "notice_url", "exclude_paths", "accept_journey", "skip_preferences")}
        resp = page(request, "sources.html", sources=_visible_sources(user), error="", db_hosts=sorted(allowed_db_hosts()),
                    form=keep, errors=errors)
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
    return page(request, "source.html", s=s, runs=runs, grants=storage.source_grants(sid), members=members,
                can_run=auth.can_source(u, "scan.database" if s["kind"] == "database" else "scan.run", sid),
                error=request.query_params.get("error", ""), schedules=[x for x in storage.list_schedules() if x.get("source_id") == sid])


@app.post("/sources/{sid}/edit")
async def source_edit(request: Request, sid: str):
    user = _need(request, "source.manage")
    s = _src_or_404(sid)
    form = await request.form()
    kind, name, target, settings, secret, errors = _source_from_form({**dict(form), "kind": s["kind"]},
                                                                      auth.can(user, "source.credentials"))
    if errors:
        from urllib.parse import quote
        return RedirectResponse(f"/sources/{sid}?error=" + quote("; ".join(errors.values())), status_code=303)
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
        raise HTTPException(400, "Choose a member and Contributor or Engineering Manager")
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
def source_schedule(request: Request, sid: str, every_days: int = Form(7)):
    user = _need(request, "scan.schedule")
    s = _src_or_404(sid)
    if every_days not in (1, 7, 30):
        raise HTTPException(400, "Choose daily, weekly or monthly")
    storage.add_source_schedule(sid, s["name"], every_days, user)
    return RedirectResponse(f"/sources/{sid}", status_code=303)


@app.post("/sources/run")
async def sources_run(request: Request):
    user = _user(request)
    form = await request.form()
    srcs = [storage.get_source(x) for x in form.getlist("source")]
    if not srcs:
        raise HTTPException(400, "Choose at least one data source")
    try:
        ids = launch(user, srcs)
    except RunRefused as e:
        _refused(e)
    return RedirectResponse(f"/scan/{ids[0]}" if len(ids) == 1 else "/", status_code=303)


@app.post("/sources/{sid}/run")
def source_run(request: Request, sid: str):
    try:
        ids = launch(_user(request), [storage.get_source(sid)])
    except RunRefused as e:
        _refused(e)
    return RedirectResponse(f"/scan/{ids[0]}", status_code=303)


@app.post("/scan/{scan_id}/{kind}")
def rerun(request: Request, scan_id: str, kind: str):
    """Rescan a finished run or retry a failed one; the new run links to the original (AC-09)."""
    if kind not in ("rescan", "retry"):
        raise HTTPException(404)
    row = _scan(request, scan_id)
    if kind == "retry" and row["status"] != "error":
        raise HTTPException(409, "Only a failed scan can be retried")
    if kind == "rescan" and row["status"] == "running":
        raise HTTPException(409, "This scan is still running")
    user = _user(request)
    if row.get("source_id"):
        try:
            ids = launch(user, [storage.get_source(row["source_id"])], kind, parent=scan_id)
        except RunRefused as e:
            _refused(e)
        return RedirectResponse(f"/scan/{ids[0]}", status_code=303)
    _need(request, "source.manage")  # a typed target: only roles that may choose targets
    if row.get("db_label"):
        raise HTTPException(409, "This database scan used a typed password, which is never kept. "
                                 "Register the database as a data source to rescan it.")
    dup = storage.running_scan("", row["label"])
    if dup:
        return RedirectResponse(f"/scan/{dup}", status_code=303)
    new = uuid.uuid4().hex[:10]
    storage.create_scan(new, row["repo_url"], row["site_url"], row["label"], run_kind=kind, parent_id=scan_id,
                        initiated_by=user.get("id") or "", initiator=user["name"], config_version=row.get("config_version") or "")
    storage.audit(user["name"], "scan.start", row["label"], f"{kind} · parent {scan_id}")
    try:
        prev_settings = json.loads(row.get("config_version") or "{}") if (row.get("config_version") or "").startswith("{") else None
    except ValueError:
        prev_settings = None
    POOL.submit(_work, new, row["repo_url"] or None, None, row["site_url"] or None, None, prev_settings)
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
    return page(request, "users.html", users=users, invitations=invs, error=request.query_params.get("error", ""),
                single_user=AUTH_MODE != "oidc")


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
    hosts = storage.list_db_hosts()
    for h in hosts:
        h["when"] = datetime.fromtimestamp(h["added_at"]).strftime("%d %b %Y")
    return page(request, "databases.html", hosts=hosts, env_hosts=sorted(DB_ALLOWED_HOSTS),
                error=request.query_params.get("error"))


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
    return page(request, "setup.html", questions=assurance.questions(), profile=storage.get_profile(), saved=request.query_params.get("saved"))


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
DOC_TYPES = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "text/plain": ".txt",
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx"}


def evidence_guide(oid: str) -> dict:
    from .report import UI_COPY
    cl = rulepack.load()["checklists"]
    m = UI_COPY.get("manual_review", {}).get(oid, {})
    spec = next((c for c in cl["checklists"].values() if oid in c["duties"]), None)
    items = list(spec["items"]) if spec else []
    items += [g for g in cl["generic"] if g not in items]
    return {"title": spec["title"] if spec else "Supporting document", "items": items,
            "question": m.get("question"), "suggested": m.get("suggested_evidence"), "when": m.get("when"), "check": m.get("check")}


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
    back = form.get("back") or "/"
    if not back.startswith("/"):
        back = "/"
    if not any(o["id"] == oid for o in rulepack.load()["obligations"]):
        raise HTTPException(404, "Unknown duty")
    note = (form.get("note") or "").strip()[:1000]
    expires = (form.get("expires_at") or "").strip()[:10] or None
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
        rec = {"obligation_id": oid, "kind": "document", "status": "submitted", "title": (form.get("title") or up.filename)[:200],
               "note": note, "filename": os.path.basename(up.filename)[:200], "media_type": mt,
               "sha256": hashlib.sha256(data).hexdigest(), "content": data, "owner": user["name"], "expires_at": expires}
    elif kind == "attestation":
        user = _need(request, "evidence.attest")
        if len(note) < 10:
            raise HTTPException(400, "Describe what you are confirming (at least 10 characters)")
        rec = {"obligation_id": oid, "kind": "attestation", "status": "submitted", "title": "Attestation", "note": note,
               "owner": user["name"], "expires_at": expires or (date.today().replace(year=date.today().year + 1)).isoformat()}
    elif kind == "risk":
        user = _need(request, "risk.accept")
        if len(note) < 10 or not expires:
            raise HTTPException(400, "A reason and an expiry date are required to accept a risk")
        rec = {"obligation_id": oid, "kind": "risk", "status": "accepted", "title": "Risk accepted", "note": note,
               "owner": (form.get("owner") or user["name"])[:100], "expires_at": expires}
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
    ticks = [k.removeprefix("check__") for k in form.keys() if k.startswith("check__")]
    note = (form.get("review_note") or "").strip()[:500]
    if decision == "accepted" and ev["kind"] == "document":
        guide = evidence_guide(ev["obligation_id"])
        if len(ticks) < len(guide["items"]):
            raise HTTPException(400, "Tick every checklist item before accepting, or reject with a note")
    if decision == "rejected" and len(note) < 5:
        raise HTTPException(400, "Say why the evidence is rejected")
    storage.review_evidence(eid, decision, note + (f" [checked: {len(ticks)} items]" if ticks else ""), user["name"])
    back = form.get("back") or "/"
    return RedirectResponse((back if back.startswith("/") else "/") + "#evidence", status_code=303)


@app.get("/evidence/{eid}/file")
def evidence_file(request: Request, eid: str):
    ev = storage.get_evidence(eid)
    if not ev or not ev.get("content"):
        raise HTTPException(404, "No file")
    storage.audit(_user(request)["name"], "evidence.download", eid, ev["filename"] or "")
    return Response(ev["content"], media_type=ev["media_type"],
                    headers={"Content-Disposition": f'attachment; filename="{ev["filename"]}"', "X-Content-Type-Options": "nosniff"})


@app.get("/audit", response_class=HTMLResponse)
def audit_view(request: Request):
    _need(request, "audit.view")
    rows = storage.audit_log(500)
    for r in rows:
        r["when"] = datetime.fromtimestamp(r["at"]).strftime("%d %b %Y %H:%M:%S")
    return page(request, "audit.html", rows=rows)


@app.get("/healthz")
def health():
    return JSONResponse({"ok": True})
