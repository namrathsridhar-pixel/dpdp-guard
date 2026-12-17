"""CLI (FR-6, FR-15): dpdp-guard scan --repo URL|PATH --url URL --out DIR [--fail-on LEVEL]"""
import argparse
import json
import os
import sys
from pathlib import Path

from .report import exit_code, public_json, render_html, render_pdf, run_scan, to_sarif


def main():
    ap = argparse.ArgumentParser(prog="dpdp-guard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="Scan a repository and/or website")
    s.add_argument("--repo", help="GitHub HTTPS URL or local path")
    s.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"), help="Token for private repos (or GITHUB_TOKEN)")
    s.add_argument("--url", help="Website URL")
    s.add_argument("--db", default=os.environ.get("DPDP_SCAN_DB_URL"),
                   help="Database connection string, read-only user (or DPDP_SCAN_DB_URL). "
                        "postgresql://user:pass@host:5432/db, mysql://..., sqlite:///path/file.db")
    s.add_argument("--out", default="dpdp-report")
    s.add_argument("--no-pdf", action="store_true")
    s.add_argument("--fail-on", choices=["BLOCKER", "CRITICAL", "MAJOR", "MINOR"], type=str.upper,
                   help="Exit 1 if any finding at or above this severity (quality gate). Exit 2 if the scan is incomplete")
    w = sub.add_parser("web", help="Start the dashboard")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if a.cmd == "web":
        import uvicorn
        uvicorn.run("dpdp_guard.app:app", host=a.host, port=a.port)
        return
    if not a.repo and not a.url and not a.db:
        ap.error("give --repo, --url and/or --db")
    r = run_scan(a.repo, a.token, a.url, progress=lambda m: print("…", m), allow_local=True, db_url=a.db)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(public_json(r), indent=2, default=list), encoding="utf-8")
    (out / "report.sarif").write_text(json.dumps(to_sarif(r), indent=2), encoding="utf-8")
    (out / "report.html").write_text(render_html(r, printable=True), encoding="utf-8")
    if not a.no_pdf:
        (out / "report.pdf").write_bytes(render_pdf(r))
    if r["meta"]["run_state"] != "complete":
        print("\nSCAN INCOMPLETE - no result given")
    else:
        print(f"\nDPDP readiness score: {r['score'] if r['score'] is not None else 'n/a'} ({r['risk']} risk)")
    print("Findings:", ", ".join(f"{k} {v}" for k, v in r["severity_counts"].items()))
    for line in r["summary"]:
        print(" -", line)
    for e in r["errors"]:
        print("!", e)
    print(f"Reports written to {out}/")
    code = exit_code(r, a.fail_on)
    if code == 2:
        print("Exit 2: the scan did not complete, so it cannot pass a quality gate")
    elif code == 1:
        print(f"Quality gate FAILED: findings at or above {a.fail_on}")
    sys.exit(code)


if __name__ == "__main__":
    main()
