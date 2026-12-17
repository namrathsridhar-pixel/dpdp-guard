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

from . import assurance, auth, engine, rulepack, storage
from .report import STEPS, steps_for, env, public_json, render_html, render_pdf, run_scan, to_sarif

app = FastAPI(title="DPDP Guard")
POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("DPDP_WORKERS", "2")))
PASSWORD = os.environ.get("DPDP_PASSWORD")
DB_ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("DPDP_DB_ALLOWED_HOSTS", "").split(",") if h.strip()}
STOPS: dict[str, threading.Event] = {}
RATE = int(os.environ.get("DPDP_RATE_PER_HOUR", "20"))
_hits: dict[str, deque] = defaultdict(deque)


PUBLIC = {"/healthz", "/login", "/auth/callback", "/logout"}
AUTH_MODE = auth.mode()
env.globals.update(role_names=auth.ROLES, auth_mode=AUTH_MODE)


@app.middleware("http")
async def authenticate(request: Request, call_next):
    """Sets request.state.user. OIDC: session from the provider; Basic: one shared login; Open: local use."""
    path = request.url.path
    if AUTH_MODE == "oidc":
        user = request.session.get("user") if path not in PUBLIC else None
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

    @app.get("/login")
    async def login(request: Request):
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
        user = auth.user_from_claims(claims)
        if not user["roles"]:
            return Response("Your account has no DPDP Guard role. Ask your administrator to assign one.", status_code=403)
        request.session["user"] = user
        storage.audit(user["name"], "login", user.get("email") or "", ",".join(user["roles"]))
        return RedirectResponse(request.session.pop("next", "/"), status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=303)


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
    if not DB_ALLOWED_HOSTS:
        return "Database scanning is not enabled on this server. Ask your administrator to set DPDP_DB_ALLOWED_HOSTS."
    try:
        from sqlalchemy.engine import make_url
        u = make_url(url)
    except Exception:
        return "Not a valid connection string. Use postgresql://user:password@host:5432/dbname or mysql://..."
    if u.get_backend_name() not in ("postgresql", "mysql", "mariadb"):
        return "Only PostgreSQL and MySQL/MariaDB can be scanned from the web app"
    if (u.host or "").lower() not in DB_ALLOWED_HOSTS:
        return "This database host is not on the server's allowed list"
    return None


def _work(scan_id, repo_url, token, site_url, db_url=None):
    stop = STOPS.setdefault(scan_id, threading.Event())
    try:
        report = run_scan(repo_url, token, site_url, suppressed=storage.suppressions(), scan_id=scan_id,
                          db_url=db_url, stop=stop,
                          progress=lambda m: storage.update_scan(scan_id, step=m),
                          outcome=lambda st, state: storage.log_step(scan_id, st, state))
        row = storage.get_scan(scan_id)
        prev = storage.previous_scan(repo_url, site_url, row["created_at"], row.get("db_label"))
        report["comparison"] = engine.compare(report, prev["report"] if prev else None)
        storage.update_scan(scan_id, status="done", step="Done", score=report["score"], risk=report["risk"], report=report)
    except Exception as e:  # never leak token or database password
        msg = str(e).replace(token, "***") if token else str(e)
        if db_url:
            msg = msg.replace(db_url, "database")
        storage.update_scan(scan_id, status="error", error=msg)
    finally:
        STOPS.pop(scan_id, None)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    scans = storage.list_scans()
    for s in scans:
        s["when"] = datetime.fromtimestamp(s["created_at"]).strftime("%d %b %Y %H:%M")
    return page(request, "index.html", recent=scans, db_enabled=bool(DB_ALLOWED_HOSTS),
                profile_done=assurance.assess({}, storage.answers())["coverage"]["profile_complete"])


CODE_HOSTS = ("github.com", "www.github.com", "gitlab.com", "bitbucket.org", "raw.githubusercontent.com", "gist.github.com")


def _host(url: str) -> str:
    from urllib.parse import urlparse
    u = urlparse(url if "://" in url else "https://" + url)
    return (u.hostname or "").lower()


def website_url_error(url: str) -> str | None:
    """A code-hosting link in the Website box is a user mistake (US-1.3)."""
    if _host(url) in CODE_HOSTS:
        return "This looks like a code repository link. Choose 'GitHub repository' and paste it in the repository box, or enter the website address here."
    return None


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
          site_url: str = Form(""), db_url: str = Form("")):
    user = _need(request, "scan.database" if mode == "database" else "scan.run")
    repo_url, token, site_url, db_url = repo_url.strip(), token.strip() or None, site_url.strip(), db_url.strip()
    if mode == "database":
        err = db_url_error(db_url) if db_url else "Enter the database connection string"
        if err:
            raise HTTPException(400, err)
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
    if need is None or not all(need):
        raise HTTPException(400, "Fill in the URL(s) for the selected scan type")
    err = (site_url and website_url_error(site_url)) or (repo_url and repo_url_error(repo_url))
    if err:
        raise HTTPException(400, err)
    if _rate_limited(request.client.host if request.client else "?"):
        raise HTTPException(429, f"Rate limit: {RATE} scans per hour")
    scan_id = uuid.uuid4().hex[:10]
    storage.create_scan(scan_id, repo_url, site_url, " + ".join(x for x in (repo_url, site_url) if x))
    storage.audit(user["name"], "scan.start", " + ".join(x for x in (repo_url, site_url) if x))
    POOL.submit(_work, scan_id, repo_url or None, token, site_url or None)
    return RedirectResponse(f"/scan/{scan_id}", status_code=303)


def _done(scan_id):
    row = storage.get_scan(scan_id)
    if not row:
        raise HTTPException(404, "Scan not found")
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
    row = storage.get_scan(scan_id)
    if not row:
        raise HTTPException(404, "Scan not found")
    if row["status"] != "done":
        return page(request, "progress.html", job=row, scan_id=scan_id,
                    steps=steps_for(bool(row["repo_url"]), bool(row["site_url"]), bool(row.get("db_label"))), targets=_targets(row))
    u = _user(request)
    return HTMLResponse(render_html(row["report"], scan_id=scan_id, assessment=_assess(row["report"]), user=u,
                                    can=lambda p: auth.can(u, p)))


@app.get("/scan/{scan_id}/obligation/{oid}", response_class=HTMLResponse)
def obligation(request: Request, scan_id: str, oid: str):
    """US-2.4: law quote -> linked checks -> evidence (Step 18: guided evidence)."""
    r = _done(scan_id)["report"]
    o = next((o for o in r["obligations"] if o["id"] == oid), None)
    if not o:
        raise HTTPException(404, "Obligation not found")
    rules = rulepack.load()["rules"]
    checks = [{"id": rid, "rule": rules[rid], "status": r.get("rule_status", {}).get(rid, "NOT_EVALUATED"),
               "findings": [f for f in r["findings"] if f["rule_id"] == rid]} for rid in o["rules"]]
    a = _assess(r)
    return page(request, "obligation.html", o=o, checks=checks, scan_id=scan_id, r=r, duty=a["duties"].get(oid),
                guide=evidence_guide(oid), today=date.today().isoformat())


@app.get("/scan/{scan_id}/status")
def status(scan_id: str):
    row = storage.get_scan(scan_id)
    if not row:
        raise HTTPException(404, "Scan not found")
    return {"status": row["status"], "step": row["step"], "error": row["error"], "steps": row["step_log"]}


@app.post("/scan/{scan_id}/stop")
def stop_scan(request: Request, scan_id: str):
    _need(request, "scan.run")
    """Stop button: the database scanner finishes the table it is on and stops; the report is marked incomplete."""
    ev = STOPS.get(scan_id)
    if ev:
        ev.set()
    return {"stopping": bool(ev)}


@app.post("/scan/{scan_id}/exclude")
def exclude(request: Request, scan_id: str, rule_id: str = Form(...), reason: str = Form("")):
    """Exclude every match of one rule on this target from future scans. A reason is required (audit note)."""
    user = _need(request, "finding.exclude")
    row = _done(scan_id)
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
    row = _done(scan_id)
    f = next((f for f in row["report"]["findings"] if f["fingerprint"] == fingerprint), None)
    if not f:
        raise HTTPException(404, "Finding not found")
    storage.add_suppression(fingerprint, f["rule_id"], f["target_key"], reason.strip()[:300] or "Marked as not an issue")
    storage.audit(user["name"], "finding.not_issue", f"{f['rule_id']} {fingerprint}", reason.strip()[:300])
    return RedirectResponse(f"/scan/{scan_id}#findings", status_code=303)


def _download(data, media, name):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/scan/{scan_id}/report.json")
def report_json(scan_id: str):
    r = _done(scan_id)["report"]
    r["assessment"] = _assess(r)
    return _download(json.dumps(public_json(r), indent=2, default=list),
                     "application/json", f"dpdp-guard-{scan_id}.json")


@app.get("/scan/{scan_id}/report.sarif")
def report_sarif(scan_id: str):
    return _download(json.dumps(to_sarif(_done(scan_id)["report"]), indent=2), "application/sarif+json",
                     f"dpdp-guard-{scan_id}.sarif")


@app.get("/scan/{scan_id}/report.pdf")
def report_pdf(scan_id: str):
    row = _done(scan_id)
    r = row["report"]
    r["assessment"] = _assess(r)  # evidence changes after the scan, so the PDF is rendered fresh
    pdf = render_pdf(r)
    return _download(pdf, "application/pdf", f"dpdp-guard-{scan_id}.pdf")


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
    return RedirectResponse(back + "#evidence", status_code=303)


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
