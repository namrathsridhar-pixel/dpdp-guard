"""FastAPI web app: form -> background scan -> dashboard, PDF, JSON (FR-1, FR-5)."""
import json
import threading
import uuid

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .report import env, public_json, render_html, render_pdf, run_scan

app = FastAPI(title="DPDP Guard")
JOBS: dict[str, dict] = {}
_sem = threading.Semaphore(2)


def _work(job_id, repo_url, token, site_url):
    job = JOBS[job_id]
    with _sem:
        try:
            job["report"] = run_scan(repo_url, token, site_url, progress=lambda m: job.update(step=m))
            job["status"] = "done"
        except Exception as e:  # never leak token
            msg = str(e).replace(token, "***") if token else str(e)
            job.update(status="error", error=msg)


@app.get("/", response_class=HTMLResponse)
def index():
    recent = [{"id": k, **{x: v.get(x) for x in ("label", "status")}} for k, v in list(JOBS.items())[-10:]][::-1]
    return env.get_template("index.html").render(recent=recent)


@app.post("/scan")
def start(repo_url: str = Form(""), token: str = Form(""), site_url: str = Form("")):
    repo_url, token, site_url = repo_url.strip(), token.strip() or None, site_url.strip()
    if not repo_url and not site_url:
        raise HTTPException(400, "Provide a repository URL and/or a website URL")
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"status": "running", "step": "Queued…", "label": " + ".join(x for x in (repo_url, site_url) if x)}
    threading.Thread(target=_work, args=(job_id, repo_url or None, token, site_url or None), daemon=True).start()
    return RedirectResponse(f"/scan/{job_id}", status_code=303)


def _job(job_id):
    if job_id not in JOBS:
        raise HTTPException(404, "Scan not found (results are kept in memory only)")
    return JOBS[job_id]


@app.get("/scan/{job_id}", response_class=HTMLResponse)
def view(job_id: str):
    job = _job(job_id)
    if job["status"] != "done":
        return env.get_template("progress.html").render(job=job, job_id=job_id)
    return render_html(job["report"], scan_id=job_id)


@app.get("/scan/{job_id}/report.json")
def report_json(job_id: str):
    job = _job(job_id)
    if job["status"] != "done":
        raise HTTPException(409, "Scan not finished")
    return Response(json.dumps(public_json(job["report"]), indent=2, default=list), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="dpdp-guard-{job_id}.json"'})


@app.get("/scan/{job_id}/report.pdf")
def report_pdf(job_id: str):
    job = _job(job_id)
    if job["status"] != "done":
        raise HTTPException(409, "Scan not finished")
    if "pdf" not in job:
        job["pdf"] = render_pdf(job["report"])
    return Response(job["pdf"], media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="dpdp-guard-{job_id}.pdf"'})


@app.get("/healthz")
def health():
    return {"ok": True}
