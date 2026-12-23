"""Exports (brief §11): a board summary first in the printed report, findings as CSV, top actions in the live report."""

import csv
import io
from pathlib import Path

from helpers import as_user, member

from dpdp_guard.report import render_html, run_scan

ROOT = Path(__file__).resolve().parents[2]


def test_printable_report_opens_with_a_board_summary():
    r = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
    html = render_html(r, printable=True)
    board = html.index("Board summary")

    assert board < html.index(
        "Results by area"
    )  # v3: the board leads, then the areas (no score panel) and re.search(r"Top \d risks? to act on", html)
    assert "until 13 May 2027" in html and "Areas of the Act and Rules" in html
    live = render_html(r, scan_id="x")
    assert (
        "Fix these first" in live and "Do these first" not in live
    )  # the Summary leads; All checks does not repeat it
    assert (
        "The same result as the Overview, in full." in live
        and "Top 1 risk" not in live
        and "Areas of the Act and Rules" not in live
    )


def test_findings_csv(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    r = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
    r["meta"]["scan_type"] = "org"
    storage.create_scan("c1", str(ROOT / "demo/sample-app"), "", "sample", scan_type="org")
    storage.update_scan("c1", status="done", report=r, score=r.get("score"))
    c = as_user(env, admin["id"])
    res = c.get("/scan/c1/findings.csv")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(res.content.decode("utf-8-sig"))))
    assert rows[0][:4] == ["Check", "Title", "Result", "Severity"]
    by = {x[0]: x for x in rows[1:]}
    assert by["CODE-SEC-001"][2] == "Failed" and "app/main.py" in by["CODE-SEC-001"][6]
    assert {x[2] for x in rows[1:]} <= {
        "Passed",
        "Failed",
        "Needs review",
        "Not tested",
        "Not applicable",
        "For information",
    }
    blob = res.content.decode("utf-8-sig")
    assert "4987 5632 1010" not in blob and "Pr0d-Xq9" not in blob  # seeded values never leave masked
    viewer = member(storage, "vik", ["viewer"])
    assert as_user(env, viewer["id"]).get("/scan/c1/findings.csv").status_code in (403, 404)
