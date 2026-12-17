"""Scan orchestration + rendering: dashboard HTML, PDF, JSON, SARIF (FR-5, FR-11, FR-15)."""
import copy
from datetime import date, datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import __version__, engine, rulepack
from .scanners.repo import scan_repo
from .scanners.website import _launch, scan_website

env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape())

DISCLAIMER = ("DPDP Guard reports automated technical indicators mapped to the Digital Personal Data Protection Act, 2023 "
              "and DPDP Rules, 2025. It is not legal advice and does not certify compliance. Obligations marked MANUAL "
              "require organisational evidence.")

REPO_STEPS = ["Downloading repository", "Reading code files", "Checking for secrets"]
WEB_STEPS = ["Crawling website", "Testing consent banner"]
STEPS = ["Queued", *REPO_STEPS, *WEB_STEPS, "Applying DPDP rules", "Done"]


def steps_for(repo: bool, site: bool) -> list[str]:
    """Only the steps that apply to this scan's targets."""
    return (REPO_STEPS if repo else []) + (WEB_STEPS if site else []) + ["Applying DPDP rules"]


def run_scan(repo_url=None, token=None, site_url=None, progress=lambda m: None, allow_local=False,
             suppressed=None, scan_id=None) -> dict:
    results, inventory, errors, stats, targets = {}, {}, [], {}, {}
    if repo_url:
        progress("Downloading repository")
        try:
            r = scan_repo(repo_url, token, allow_local, progress)
            results["repo"], inventory["repo"], stats["repo"] = r, r["inventory"], r["stats"]
            targets["repo"] = repo_url
            errors += r["errors"]
        except Exception as e:
            msg = str(e).replace(token, "***") if token else str(e)
            errors.append(f"Repository scan failed: {msg}")
    if site_url:
        progress("Crawling website")
        try:
            w = scan_website(site_url, progress)
            results["website"], inventory["website"] = w, w["inventory"]
            targets["website"] = site_url
            errors += w["errors"]
        except Exception as e:
            errors.append(f"Website scan failed: {e}")
    progress("Applying DPDP rules")
    ev = engine.evaluate(results, targets, suppressed or {})
    return {
        "meta": {"scan_id": scan_id, "repo_url": repo_url, "site_url": site_url, "tool_version": __version__,
                 "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                 "scan_date": date.today().isoformat(), "targets": list(results)},
        **ev, "inventory": inventory, "stats": stats, "errors": errors, "disclaimer": DISCLAIMER,
    }


def render_html(report: dict, scan_id: str | None = None, printable=False, auth=False) -> str:
    rules = rulepack.load()["rules"]
    return env.get_template("report.html").render(r=report, scan_id=scan_id, printable=printable, rules=rules)


def render_pdf(report: dict) -> bytes:
    from playwright.sync_api import sync_playwright
    html = render_html(report, printable=True)
    with sync_playwright() as p:
        b = _launch(p)
        pg = b.new_page()
        pg.set_content(html, wait_until="load")
        pdf = pg.pdf(format="A4", print_background=True,
                     margin={"top": "12mm", "bottom": "14mm", "left": "10mm", "right": "10mm"},
                     display_header_footer=True, header_template="<span></span>",
                     footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#888">DPDP Guard report · page <span class="pageNumber"></span>/<span class="totalPages"></span></div>')
        b.close()
    return pdf


def public_json(report: dict) -> dict:
    r = copy.deepcopy(report)
    if "website" in r.get("inventory", {}):
        r["inventory"]["website"].pop("screenshot", None)
    return r


SARIF_LEVEL = {"BLOCKER": "error", "CRITICAL": "error", "MAJOR": "warning", "MINOR": "note", "INFO": "note"}


def to_sarif(report: dict) -> dict:
    """SARIF 2.1.0 (FR-15.1). Repo findings use file locations; website findings use the URL as artifact."""
    rules = rulepack.load()["rules"]
    used = sorted({f["rule_id"] for f in report["findings"]})
    sarif_rules = [{
        "id": rid, "name": rid.replace("-", ""), "shortDescription": {"text": rules[rid]["title"]},
        "fullDescription": {"text": rules[rid]["rationale"]}, "help": {"text": rules[rid]["remediation"]},
        "defaultConfiguration": {"level": SARIF_LEVEL[rules[rid]["severity"]]},
        "properties": {"dpdp_ref": rules[rid]["ref"], "obligations": rules[rid]["obligations"],
                       "severity": rules[rid]["severity"], "tags": ["privacy", "dpdp"]},
    } for rid in used]
    results = []
    for f in report["findings"]:
        ev = f["evidence"]
        uri = ev.get("file") if ev.get("file") and not ev["file"].startswith("(") else (ev.get("url") or ev.get("file") or "")
        loc = {"physicalLocation": {"artifactLocation": {"uri": uri.lstrip("/") if uri else "."}}}
        if ev.get("line"):
            loc["physicalLocation"]["region"] = {"startLine": int(ev["line"])}
        results.append({"ruleId": f["rule_id"], "level": SARIF_LEVEL[f["severity"]],
                        "message": {"text": f"{f['title']}. {ev.get('snippet', '')} (DPDP {', '.join(f['ref'])})"},
                        "locations": [loc], "partialFingerprints": {"dpdpGuard/v1": f["fingerprint"]}})
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "DPDP Guard", "version": __version__,
                                          "informationUri": "https://github.com/namrathsridhar-pixel/dpdp-guard",
                                          "rules": sarif_rules}},
                      "results": results,
                      "properties": {"score": report["score"], "risk": report["risk"],
                                     "rulepack_version": report["rulepack_version"]}}]}


def gate(report: dict, fail_on: str | None) -> bool:
    """Return True when the quality gate fails (FR-15.2)."""
    if not fail_on:
        return False
    limit = engine.SEV_ORDER.index(fail_on.upper())
    return any(engine.SEV_ORDER.index(f["severity"]) <= limit for f in report["findings"])
