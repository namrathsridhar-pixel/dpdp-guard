"""CLI (FR-6, FR-15): dpdp-guard scan --repo URL|PATH --url URL --out DIR [--fail-on LEVEL]"""

import argparse
import json
import os
import sys
from pathlib import Path

from .report import exit_code, pr_summary, public_json, render_html, render_pdf, run_scan, to_sarif
from .scanners.repo import read_alone


def _printable_stdout():
    """Never crash on a character the console or a redirected file cannot encode (Windows code pages): print a
    replacement character instead."""
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass


def _models(do: str, names: list[str]) -> int:
    """dpdp-guard models list | install | check | remove [name ...]. Returns the exit code."""
    from . import local_models as lm
    from . import model_reader

    known, bad = lm.catalogue(), False
    if unknown := [n for n in names if n not in known]:
        print(f"There is no model called {unknown[0]}. Known: {', '.join(known) or 'none'}")
        return 1
    for name in names or known:
        m, size = known[name], f"{lm.size_of(name) // 1_000_000} MB"
        if do == "install":
            try:
                lm.install(name)
            except lm.ModelError as e:
                print(e)
                bad = True
        elif do == "remove":
            print(f"{name}: {'removed' if lm.remove(name) else 'was not installed'}")
        else:
            why = lm.problem(name, thorough=do == "check")
            works, says = model_reader.trial(name) if do == "check" and not why else (True, m.get("title", ""))
            bad |= do == "check" and bool(why) or not works
            print(f"{name} ({size}, {m['licence']}): {why or 'installed'}. {says}")
    if not known:
        print("No model is offered in this version.")
    if do != "remove" and (missing := model_reader.packages_missing()) and not all(map(lm.problem, known)):
        print(f"Not used yet: this Python has no {' and no '.join(missing)}. Install what is missing with:")
        print('pip install "onnxruntime>=1.20" "tokenizers>=0.21,<1"')
    return int(bad)


def main():
    """Command-line entry point: `dpdp-guard scan ...`."""
    ap = argparse.ArgumentParser(prog="dpdp-guard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="Scan a repository and/or website")
    s.add_argument("--repo", help="GitHub HTTPS URL or local path")
    s.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"), help="Token for private repos (or GITHUB_TOKEN)")
    s.add_argument("--url", help="Website URL")
    s.add_argument(
        "--db",
        default=os.environ.get("DPDP_SCAN_DB_URL"),
        help="Database connection string, read-only user (or DPDP_SCAN_DB_URL). "
        "postgresql://user:pass@host:5432/db, mysql://..., mssql://..., oracle://.../service, mongodb://..., "
        "sqlite:///path/file.db",
    )
    s.add_argument("--out", default="dpdp-report")
    s.add_argument("--no-pdf", action="store_true")
    s.add_argument(
        "--mode", default="standard", choices=["quick", "standard", "deep"], help="Scan mode (default standard)"
    )
    s.add_argument(
        "--fail-on",
        default=None,
        choices=["BLOCKER", "CRITICAL", "MAJOR", "MINOR"],
        type=str.upper,
        help="Optional severity threshold instead of the Release Gate: exit 1 if any finding is at or above it, 2 if the scan is incomplete. Without it the Release Gate decides: 1 Fail, 2 Insufficient evidence, 0 Pass",
    )
    s.add_argument(
        "--include-possible",
        action="store_true",
        help="Let Possible findings fail the gate too (default: only Confirmed findings block)",
    )
    s.add_argument("--profile", help="YAML file with applicability answers (see rulepack/applicability.yaml)")
    s.add_argument(
        "--changed-since",
        help="PR mode: scan only files changed since this git ref (e.g. origin/main). "
        "Checks that need the whole codebase become Not tested; the gate judges new code",
    )
    s.add_argument(
        "--policy",
        help="YAML or JSON with database policy: retention_days {CATEGORY: days} and "
        "consent_links [{consent_table, subject, withdrawn_at, processing_table, processing_time, purpose}], "
        "protection {CATEGORY: tier A, B or C, only stricter}, non_production true for a test copy, and "
        "custom_types [{key: CUSTOM_X, name, sensitive, words [column names], pattern}]",
    )
    v = sub.add_parser("verify", help="Verify a signed evidence pack offline")
    v.add_argument("pack")
    v.add_argument(
        "--public-key", help="Signer's public key obtained separately (PEM). Without it only integrity is checked"
    )
    w = sub.add_parser("web", help="Start the dashboard")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    sub.add_parser("validate-pack", help="Check the rule pack (IDs, references, citations, enums, review status)")
    md = sub.add_parser("models", help="Open models that run on this computer (optional)")
    md.add_argument("do", choices=["list", "install", "check", "remove"], nargs="?", default="list")
    md.add_argument("name", nargs="*", help="Which ones; without a name: all")
    dm = sub.add_parser("demo", help="Demo organisation")
    dms = dm.add_subparsers(dest="demo_cmd", required=True)
    sd = dms.add_parser(
        "seed", help="Create the fictional Academy Learning Platform with sources, policy and scan history"
    )
    sd.add_argument(
        "--reset", action="store_true", help="Delete this app's own database first (never a scanned database)"
    )
    sd.add_argument(
        "--no-website", action="store_true", help="Skip the website history (needs Playwright and Chromium)"
    )
    sd.add_argument(
        "--demo-data",
        action="store_true",
        help="Fill the data register and policy profile with the demo values first (they start empty)",
    )
    a = ap.parse_args()
    if a.cmd == "demo":
        from .demo import seed

        _printable_stdout()

        res = seed(reset=a.reset, website=not a.no_website, demo_data=a.demo_data)
        sys.exit(0 if res else 1)
    if a.cmd == "models":
        _printable_stdout()
        sys.exit(_models(a.do, a.name))
    if a.cmd == "validate-pack":
        from . import packcheck, rulepack

        try:
            p = rulepack.load()
        except packcheck.PackError as e:
            print(e)
            sys.exit(1)
        print(
            f"Rule pack {p['version']} is valid: {len(p['rules'])} rules, {len(p['obligations'])} duties, "
            f"legal review {p['legal_review'].get('status', 'draft')}."
        )
        sys.exit(0)
    if a.cmd == "verify":
        from .pack import verify

        res = verify(a.pack, Path(a.public_key).read_bytes() if a.public_key else None)
        m = res["manifest"]
        print(
            f"Pack for scan {m.get('scan_id')} created {m.get('created_at')} by {m.get('exported_by')}, "
            f"signer key {m.get('signer_key_id')}, {len(m.get('files', {}))} files"
        )
        for p in res["problems"]:
            print("!", p)
        if res["ok"]:
            print(
                "VERIFIED"
                + ("" if res["trusted_key"] else " (integrity only: pass --public-key to check who signed it)")
            )
        sys.exit(0 if res["ok"] else 1)
    if a.cmd == "web":
        import uvicorn

        uvicorn.run("dpdp_guard.app:app", host=a.host, port=a.port)
        return
    if not a.repo and not a.url and not a.db:
        ap.error("give --repo, --url and/or --db")
    db_policy = None
    if a.policy:
        import yaml

        db_policy = yaml.safe_load(Path(a.policy).read_text(encoding="utf-8")) or {}
    with read_alone():  # no file may hold up the scan
        r = run_scan(
            a.repo,
            a.token,
            a.url,
            progress=lambda m: print("…", m),
            allow_local=True,
            db_url=a.db,
            mode=a.mode,
            db_policy=db_policy,
            changed_since=a.changed_since,
        )
    answers = {}
    if a.profile:
        import yaml

        answers = {
            k: ("yes" if v is True else "no" if v is False else str(v))
            for k, v in (yaml.safe_load(Path(a.profile).read_text(encoding="utf-8")) or {}).items()
        }
    from .assurance import assess

    r["assessment"] = assess(r, answers)
    from . import points

    points.snapshot(r, r["assessment"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(public_json(r), indent=2, default=list), encoding="utf-8")
    (out / "report.sarif").write_text(json.dumps(to_sarif(r), indent=2), encoding="utf-8")
    (out / "report.html").write_text(render_html(r, printable=True), encoding="utf-8")
    (out / "summary.md").write_text(pr_summary(r), encoding="utf-8")  # for a pull-request comment
    if not a.no_pdf:
        (out / "report.pdf").write_bytes(render_pdf(r))
    if r["meta"]["run_state"] != "complete":
        print(f"\nSCAN {r['meta']['run_state'].upper()} - no overall result given")
    else:
        cv = r["assessment"]["coverage"]
        print(
            f"\nEvidence coverage: {cv['proved_all']} of {cv['applicable']} applicable duties proved"
            f" ({cv['upcoming']} start later). Failing duties: {r['assessment']['counts']['Failing']}"
        )
    from . import dashboard, points
    from .report import SHOW_SCORE, gate_reason

    p = points.compute(r, r.get("assessment"))
    if SHOW_SCORE:  # v3 switched the score off; DPDP_SHOW_SCORE=1 brings these lines back
        print(
            f"{p['name']}:",
            p["reason"]
            if p["score"] is None
            else f"{p['score']}/100 · {p['rating']}{' · provisional' if p['provisional'] else ''} · {p['earned']} of {p['available']} points",
        )
        e = p["evidence"]
        print(
            "Evidence Readiness:",
            e["message"]
            or ("not applicable" if e["score"] is None else f"{e['score']}/100 · {e['earned']} of {e['total']} points"),
        )
    h = dashboard.areas_and_issues(p)
    print(
        "Older scan: scan again for a current result"
        if h["older"]
        else f"Areas met: {h['areas_met']} of {h['areas_total']}"
    )
    print(dashboard.issue_line(h))
    if p["known"]:
        print(
            f"{h['checks_clear']} of {h['checks_known']} checks gave a clear result; {h['checks_review']} need a person to review"
            f" · mode {p['mode']}"
        )
    print("Release gate:", p["gate"]["status"], "·", gate_reason(p["gate"]["reason"]))
    print(points.DISCLAIMER)
    w = r.get("website") or {}
    if w.get("rules"):
        rc = w.get("rule_counts", {})
        sc = (w.get("observations") or {}).get("scope", {})
        print(
            f"Website ({w['run_state']}): {sc.get('inspected', 0)} of {sc.get('attempted', 0)} attempted pages inspected; rules "
            + ", ".join(f"{k} {v}" for k, v in rc.items() if v)
        )
        if w.get("reviews"):
            print(f"  {len(w['reviews'])} item(s) need human review. They are not passes.")
    print("Findings:", ", ".join(f"{k} {v}" for k, v in r["severity_counts"].items()))
    for line in r["summary"]:
        if not line.startswith("Readiness score"):
            print(" -", line)
    for e in r["errors"]:
        print("!", e)
    print(f"Reports written to {out}/")
    code = exit_code(r, a.fail_on, a.include_possible)
    if code == 2:
        print("Exit 2: insufficient evidence or an incomplete scan, so there is no pass")
    elif code == 1:
        print(f"Quality gate FAILED: findings at or above {a.fail_on}" if a.fail_on else "Release gate: Fail")
    else:
        print("Release gate: Pass")
        print(
            "Exit 0: the scan workflow finished and no finding reached the gate. This is not a statement of compliance;"
            " review items and manual duties still apply."
        )
    sys.exit(code)


if __name__ == "__main__":
    main()
