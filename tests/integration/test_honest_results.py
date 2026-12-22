"""Step 14: honest and safe results (empty/failed scans, exit codes, masking, page links, symlinks, site checks)."""

import json
import os
from pathlib import Path

from dpdp_guard.report import cite, exit_code, public_json, render_html, run_scan, to_sarif
from dpdp_guard.scanners import website
from dpdp_guard.scanners.repo import scan_repo

ROOT = Path(__file__).resolve().parents[2]


def test_empty_folder_gives_no_score(tmp_path):
    r = run_scan(str(tmp_path), allow_local=True)
    assert r["meta"]["run_state"] == "failed"
    assert r["score"] is None and r["risk"] == "INCOMPLETE"
    assert r["summary"][0].startswith("Scan failed")
    assert exit_code(r, None) == 2 and exit_code(r, "CRITICAL") == 2
    assert "Scan failed" in render_html(r)


def test_missing_target_exits_2(tmp_path):
    r = run_scan(str(tmp_path / "does-not-exist"), allow_local=True)
    assert r["meta"]["target_status"]["repo"]["state"] == "failed"
    assert exit_code(r, "CRITICAL") == 2


def test_complete_scan_exit_codes():
    r = run_scan(str(ROOT / "demo/sample-app"), allow_local=True)
    snap = r["assessment_snapshot"]
    assert r["meta"]["run_state"] == "complete" and (r["score"] is not None or snap["limited"])  # decision 2
    status = r["readiness"]["gate"]["status"]  # model 4.0: without a threshold the Release Gate decides
    assert exit_code(r, None) == {"Fail": 1, "Pass": 0}.get(status, 2)
    assert exit_code(r, "MINOR") == 1


def test_formatted_phone_never_reaches_outputs(tmp_path):
    phone = "+91 98765 43210"
    (tmp_path / "app.py").write_text(f'def notify(user):\n    logger.info("calling {phone}", user.phone)\n')
    r = run_scan(str(tmp_path), allow_local=True)
    blobs = [json.dumps(public_json(r), default=list), json.dumps(to_sarif(r)), render_html(r)]
    for b in blobs:
        assert "98765" not in b and "43210" not in b


def test_citation_pages_match_the_gazette():
    page = lambda ref: cite(ref)[0]["page"]
    assert page("Rule 11") == 28
    assert page("s.10(2)(a)") == 9
    assert page("Rule 14(3)") == 30
    assert page("Rule 14(1)") == 29
    assert page("Rule 14(1)(a)") == 30  # the sentence starts on page 29; its items are printed on the next page
    assert page("Rule 3(c)(iii)") == 25 and page("Rule 3(b)") == 24
    assert page("s.8(10)") == 8 and page("s.8(7)") == 7 and page("s.6(10)") == 6 and page("s.5(3)") == 5
    assert page("s.8(5)") == 7


def test_symlinks_out_of_scan_root_are_skipped(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text('aadhaar = "4987 5632 1010"\n')
    root = tmp_path / "repo"
    root.mkdir()
    (root / "main.py").write_text("print('hello')\n")
    try:
        os.symlink(outside / "secret.py", root / "linked.py")
        os.symlink(outside, root / "linked_dir", target_is_directory=True)
    except OSError:  # Windows without Developer Mode or admin rights cannot create symlinks at all
        import pytest

        pytest.skip("this account cannot create symbolic links")
    res = scan_repo(str(root), allow_local=True)
    assert res["stats"]["files_scanned"] == 1
    assert not any(s["rule_id"] == "CODE-SEC-001" for s in res["signals"])


def test_site_comparison_and_private_hosts(monkeypatch):
    assert website._site("shop.example.co.in") == "example.co.in"
    assert website._site("other.co.in") != website._site("example.co.in")
    assert website._site("www.example.com") == "example.com"
    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    website._PUBLIC_CACHE.clear()
    assert website._is_public("127.0.0.1") is False
    assert website._is_public("localhost") is False
