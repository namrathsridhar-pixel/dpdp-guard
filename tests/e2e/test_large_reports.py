"""1,000+ findings (brief §11): the report page stays under a second, and the PDF and CSV exports complete."""

import copy
import csv
import io
import re
import time
from pathlib import Path

import pytest
from helpers import as_user, member

from dpdp_guard.report import render_pdf, run_scan

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test

ROOT = Path(__file__).resolve().parents[2]


def big_report(n=1500):
    r = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
    base = [f for f in r["findings"] if f["rule_id"] in ("CODE-SEC-002", "CODE-SEC-001", "CODE-TP-001")]
    for k in range(n):
        f = copy.deepcopy(base[k % len(base)])
        f["evidence"] = {**f["evidence"], "file": f"app/module{k // 50}.py", "line": k % 50 + 1}
        f["fingerprint"], f["instance_id"] = f"big{k:05d}", f"inst{k:05d}"
        r["findings"].append(f)
    r["meta"]["scan_type"] = "org"
    return r


def test_report_with_1500_findings_is_fast_and_exports_complete(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    r = big_report()
    n = len(r["findings"])
    assert n > 1000
    storage.create_scan("big", str(ROOT / "demo/sample-app"), "", "big", scan_type="org")
    storage.update_scan("big", status="done", report=r, score=r.get("score"))
    c = as_user(env, admin["id"])
    c.get("/scan/big")  # warm the template cache
    t = time.perf_counter()
    page = c.get("/scan/big")
    took = time.perf_counter() - t
    assert page.status_code == 200 and took < 1.0, took
    assert re.search(r"[\d,]+ more\. ", page.text) and len(page.content) < 1_500_000
    assert c.get("/scan/big?matches=CODE-SEC-002").status_code == 200
    rows = list(csv.reader(io.StringIO(c.get("/scan/big/findings.csv").content.decode("utf-8-sig"))))
    assert len(rows) - 1 >= n  # one row per match
    t = time.perf_counter()
    pdf = render_pdf(r)
    assert pdf[:4] == b"%PDF" and time.perf_counter() - t < 120
