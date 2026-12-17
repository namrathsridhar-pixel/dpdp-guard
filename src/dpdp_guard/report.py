"""Scan orchestration + rendering (FR-5)."""
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import __version__, engine
from .scanners.repo import scan_repo
from .scanners.website import scan_website, _launch

env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape())

DISCLAIMER = ("DPDP Guard reports automated technical indicators mapped to the Digital Personal Data Protection Act, 2023 "
              "and DPDP Rules, 2025. It is not legal advice and does not certify compliance. Obligations marked MANUAL "
              "require organisational evidence. The obligation mapping is a draft pending legal review.")


def run_scan(repo_url=None, token=None, site_url=None, progress=lambda m: None, allow_local=False) -> dict:
    results, inventory, errors, stats = {}, {}, [], {}
    if repo_url:
        progress("Cloning and scanning repository…")
        try:
            r = scan_repo(repo_url, token, allow_local)
            results["repo"] = r
            inventory["repo"] = r["inventory"]
            stats["repo"] = r["stats"]
            errors += r["errors"]
        except Exception as e:
            errors.append(f"Repository scan failed: {e}")
    if site_url:
        progress("Loading website in headless browser…")
        try:
            w = scan_website(site_url)
            results["website"] = w
            inventory["website"] = w["inventory"]
            errors += w["errors"]
        except Exception as e:
            errors.append(f"Website scan failed: {e}")
    progress("Applying DPDP rules…")
    ev = engine.evaluate(results)
    return {
        "meta": {"repo_url": repo_url, "site_url": site_url, "tool_version": __version__,
                 "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                 "targets": list(results)},
        **ev, "inventory": inventory, "stats": stats, "errors": errors, "disclaimer": DISCLAIMER,
    }


def render_html(report: dict, scan_id: str | None = None, printable=False) -> str:
    return env.get_template("report.html").render(r=report, scan_id=scan_id, printable=printable)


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
    """JSON export without the screenshot blob; sets -> lists."""
    import copy
    r = copy.deepcopy(report)
    if "website" in r.get("inventory", {}):
        r["inventory"]["website"].pop("screenshot", None)
    return r
