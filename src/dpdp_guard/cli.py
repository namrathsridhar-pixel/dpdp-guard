"""CLI (FR-6): dpdp-guard scan --repo URL|PATH --url URL --out DIR"""
import argparse
import json
import os
from pathlib import Path

from .report import public_json, render_html, render_pdf, run_scan


def main():
    ap = argparse.ArgumentParser(prog="dpdp-guard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="Scan a repository and/or website")
    s.add_argument("--repo", help="GitHub HTTPS URL or local path")
    s.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"), help="Token for private repos (or GITHUB_TOKEN)")
    s.add_argument("--url", help="Website URL")
    s.add_argument("--out", default="dpdp-report")
    s.add_argument("--no-pdf", action="store_true")
    w = sub.add_parser("web", help="Start the dashboard")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if a.cmd == "web":
        import uvicorn
        uvicorn.run("dpdp_guard.app:app", host=a.host, port=a.port)
        return
    if not a.repo and not a.url:
        ap.error("give --repo and/or --url")
    r = run_scan(a.repo, a.token, a.url, progress=print, allow_local=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(public_json(r), indent=2, default=list))
    (out / "report.html").write_text(render_html(r, printable=True))
    if not a.no_pdf:
        (out / "report.pdf").write_bytes(render_pdf(r))
    print(f"\nDPDP readiness score: {r['score'] if r['score'] is not None else 'n/a'}")
    print("Findings:", ", ".join(f"{k} {v}" for k, v in r["severity_counts"].items()))
    for e in r["errors"]:
        print("!", e)
    print(f"Reports written to {out}/")


if __name__ == "__main__":
    main()
