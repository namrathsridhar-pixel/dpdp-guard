"""What a page says must be true: an older report keeps the numbers of its day, a wrong address gets a page in plain words, and
a link leads somewhere."""

import json
import re

import pytest
from helpers import as_user, member

from dpdp_guard import dashboard, points, report
from dpdp_guard.scanners import repo


@pytest.fixture
def client(env):
    return as_user(env, member(env[2], "asha", ["admin"])["id"])


def old_report(**failed):
    checks = {
        "DB-SEC-001": {"outcome": "Failed", "title": "Readable identifiers", "evidence": ["pan_no"]},
        "DB-INV-003": {"outcome": "Needs Review"},
    }
    checks |= {
        "DB-SEC-002": {"outcome": "Passed", "evidence": ["masked"]},
        "DB-SEC-003": {"outcome": "Not Tested"},
    } | failed
    finding = {
        "rule_id": "DB-SEC-001",
        "title": "Readable identifiers",
        "severity": "BLOCKER",
        "confidence": "Confirmed",
    }
    finding |= {"evidence": {"file": "x", "snippet": "customers.pan_no"}, "section": "database"}
    return {"rulepack_version": "1.0.0", "model_version": points.VERSION, "checks": checks, "findings": [finding, dict(finding)],
            "meta": {"run_state": "complete", "db_label": "sqlite:///x.db", "scan_type": "org"}, "stats": {}, "errors": []}  # fmt: skip


def test_an_older_report_keeps_its_numbers():
    h = dashboard.areas_and_issues(points.compute(old_report()))
    assert h["issues"] == {"critical": 1, "major": 0, "minor": 0} and h["issues_total"] == 1
    assert (h["checks_clear"], h["checks_review"], h["checks_known"]) == (2, 1, 4)
    assert h["older"] and h["areas_met"] is None  # nothing is judged again


def test_an_update_of_the_rules_hides_nothing(tmp_path, monkeypatch):
    """The same report before and after an update of the rule pack: after it, every issue had disappeared."""
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: [])
    (tmp_path / "a.py").write_text('pan_number = "ABCPK' + "1234F" + '"\n')
    r = report.run_scan(str(tmp_path), allow_local=True)
    now = dashboard.areas_and_issues(points.compute(r))
    later = dashboard.areas_and_issues(points.compute({**r, "rulepack_version": "0.9.0"}))
    assert now["issues_total"] >= 1 and later["issues"] == now["issues"] and later["older"] and not now["older"]
    assert "0 issue" not in report.render_html({**r, "rulepack_version": "0.9.0"})


@pytest.mark.parametrize(
    "accept,page", [("text/html,application/xhtml+xml", True), ("application/json", False), ("*/*", False)]
)
def test_a_wrong_address(client, accept, page):
    r = client.get("/nothing-here", headers={"accept": accept})
    assert r.status_code == 404
    if page:
        assert "This page does not exist" in r.text and "Go to Scans" in r.text and '{"detail"' not in r.text
    else:
        assert r.json() == {"detail": "Not Found"}


def test_a_message_of_the_app_is_shown_safely(client):
    r = client.get("/scan/<img src=x onerror=alert(1)>", headers={"accept": "text/html"})
    assert r.status_code == 404 and "<img src=x" not in r.text


def test_no_link_to_a_place_that_is_not_there():
    from pathlib import Path

    folder = Path(report.__file__).parent / "templates"
    for name in ("report.html", "_every_column.html"):
        text = (folder / name).read_text(encoding="utf-8")
        assert not re.findall(r'href="#f-\{\{', text), name  # each finding has a page of its own


def test_the_json_report_of_an_older_scan(monkeypatch):
    said = json.dumps(report.public_json(old_report()))
    assert '"met": null' in said or '"met"' not in said


NUMBERS = ("issues", "issues_total", "checks_clear", "checks_known", "checks_review")


def same_after_an_update(r):
    now = dashboard.areas_and_issues(points.compute(r))
    later = dashboard.areas_and_issues(points.compute({**r, "rulepack_version": "0.9.0"}))
    assert later["older"] and not now["older"]
    assert {k: later[k] for k in NUMBERS} == {k: now[k] for k in NUMBERS}
    return now


@pytest.mark.parametrize("notice", [True, False])
def test_an_older_website_report_counts_like_on_its_day(notice, monkeypatch):
    """Without a privacy notice, everything it should say counts as missing: 12 issues once became 2."""
    import copy

    from test_points import OBS, build_result

    o = copy.deepcopy(OBS)
    if not notice:
        o["notice_docs"] = []
        for page in o["pages"]:
            page["links"] = []
    monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(o), "fixture"))
    r = report.run_scan(site_url="https://acme.example/")
    n = same_after_an_update(r)["issues_total"]
    failed = sum(c["outcome"] == "Failed" for c in r["checks"].values())
    assert n == 0 if notice else n > failed > 0  # more than the failed checks alone


def test_an_older_code_report_counts_like_on_its_day(tmp_path, monkeypatch):
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: [])
    (tmp_path / "a.py").write_text('pan_number = "ABCPK' + "1234F" + '"\nimport logging\nlogging.info(pan_number)\n')
    same_after_an_update(report.run_scan(str(tmp_path), allow_local=True))


def test_an_older_database_report_counts_like_on_its_day(tmp_path):
    import sqlite3

    with sqlite3.connect(tmp_path / "x.db") as c:
        c.execute("CREATE TABLE people (id INTEGER PRIMARY KEY, pan_no TEXT, full_name TEXT)")
        c.executemany(
            "INSERT INTO people VALUES (?,?,?)", [(i, f"ABCP{chr(65 + i)}12{30 + i}F", "Asha") for i in range(20)]
        )
    c.close()
    assert same_after_an_update(report.run_scan(db_url=f"sqlite:///{tmp_path / 'x.db'}"))["issues_total"] >= 1


def test_a_check_that_the_rules_no_longer_have_is_not_lost():
    r = old_report()
    r["checks"]["DB-OLD-001"] = {"outcome": "Failed", "title": "An old check", "severity": "MAJOR"}
    assert "An old check" in [x["title"] for x in points.compute(r)["then"]["failed"]]
