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
from datetime import datetime

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import engine, rulepack, storage
from .report import STEPS, steps_for, env, public_json, render_html, render_pdf, run_scan, to_sarif

app = FastAPI(title="DPDP Guard")
POOL = ThreadPoolExecutor(max_workers=int(os.environ.get("DPDP_WORKERS", "2")))
PASSWORD = os.environ.get("DPDP_PASSWORD")
DB_ALLOWED_HOSTS = {h.strip().lower() for h in os.environ.get("DPDP_DB_ALLOWED_HOSTS", "").split(",") if h.strip()}
STOPS: dict[str, threading.Event] = {}
RATE = int(os.environ.get("DPDP_RATE_PER_HOUR", "20"))
_hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    """Optional HTTP Basic auth (FR-14.2). Any username; password from DPDP_PASSWORD."""
    if PASSWORD and request.url.path != "/healthz":
        ok = False
        h = request.headers.get("authorization", "")
        if h.startswith("Basic "):
            try:
                _, _, pw = base64.b64decode(h[6:]).decode().partition(":")
                ok = secrets.compare_digest(pw, PASSWORD)
            except Exception:
                ok = False
        if not ok:
            return Response("Authentication required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="DPDP Guard"'})
    return await call_next(request)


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
def index():
    scans = storage.list_scans()
    for s in scans:
        s["when"] = datetime.fromtimestamp(s["created_at"]).strftime("%d %b %Y %H:%M")
    return env.get_template("index.html").render(recent=scans, db_enabled=bool(DB_ALLOWED_HOSTS))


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


@app.get("/scan/{scan_id}", response_class=HTMLResponse)
def view(scan_id: str):
    row = storage.get_scan(scan_id)
    if not row:
        raise HTTPException(404, "Scan not found")
    if row["status"] != "done":
        return env.get_template("progress.html").render(job=row, scan_id=scan_id, steps=steps_for(bool(row["repo_url"]), bool(row["site_url"]), bool(row.get("db_label"))),
                                                            targets=_targets(row))
    return render_html(row["report"], scan_id=scan_id)


@app.get("/scan/{scan_id}/obligation/{oid}", response_class=HTMLResponse)
def obligation(scan_id: str, oid: str):
    """US-2.4: law quote -> linked checks -> evidence."""
    r = _done(scan_id)["report"]
    o = next((o for o in r["obligations"] if o["id"] == oid), None)
    if not o:
        raise HTTPException(404, "Obligation not found")
    rules = rulepack.load()["rules"]
    checks = [{"id": rid, "rule": rules[rid], "status": r.get("rule_status", {}).get(rid, "NOT_EVALUATED"),
               "findings": [f for f in r["findings"] if f["rule_id"] == rid]} for rid in o["rules"]]
    return env.get_template("obligation.html").render(o=o, checks=checks, scan_id=scan_id, r=r)


@app.get("/scan/{scan_id}/status")
def status(scan_id: str):
    row = storage.get_scan(scan_id)
    if not row:
        raise HTTPException(404, "Scan not found")
    return {"status": row["status"], "step": row["step"], "error": row["error"], "steps": row["step_log"]}


@app.post("/scan/{scan_id}/stop")
def stop_scan(scan_id: str):
    """Stop button: the database scanner finishes the table it is on and stops; the report is marked incomplete."""
    ev = STOPS.get(scan_id)
    if ev:
        ev.set()
    return {"stopping": bool(ev)}


@app.post("/scan/{scan_id}/exclude")
def exclude(scan_id: str, rule_id: str = Form(...), reason: str = Form("")):
    """Exclude every match of one rule on this target from future scans. A reason is required (audit note)."""
    row = _done(scan_id)
    f = next((f for f in row["report"]["findings"] if f["rule_id"] == rule_id), None)
    if not f:
        raise HTTPException(404, "Issue not found")
    if len(reason.strip()) < 5:
        raise HTTPException(400, "A reason is required to exclude findings")
    storage.add_suppression(f"rule:{rule_id}:{f['target_key']}", rule_id, f["target_key"], reason.strip()[:300])
    return RedirectResponse(f"/scan/{scan_id}#issues", status_code=303)


@app.post("/scan/{scan_id}/suppress")
def suppress(scan_id: str, fingerprint: str = Form(...), reason: str = Form("")):
    row = _done(scan_id)
    f = next((f for f in row["report"]["findings"] if f["fingerprint"] == fingerprint), None)
    if not f:
        raise HTTPException(404, "Finding not found")
    storage.add_suppression(fingerprint, f["rule_id"], f["target_key"], reason.strip()[:300] or "Marked as not an issue")
    return RedirectResponse(f"/scan/{scan_id}#findings", status_code=303)


def _download(data, media, name):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/scan/{scan_id}/report.json")
def report_json(scan_id: str):
    return _download(json.dumps(public_json(_done(scan_id)["report"]), indent=2, default=list),
                     "application/json", f"dpdp-guard-{scan_id}.json")


@app.get("/scan/{scan_id}/report.sarif")
def report_sarif(scan_id: str):
    return _download(json.dumps(to_sarif(_done(scan_id)["report"]), indent=2), "application/sarif+json",
                     f"dpdp-guard-{scan_id}.sarif")


@app.get("/scan/{scan_id}/report.pdf")
def report_pdf(scan_id: str):
    row = _done(scan_id)
    pdf = row["pdf"]
    if not pdf:
        pdf = render_pdf(row["report"])
        storage.update_scan(scan_id, pdf=pdf)
    return _download(pdf, "application/pdf", f"dpdp-guard-{scan_id}.pdf")


@app.get("/healthz")
def health():
    return JSONResponse({"ok": True})
