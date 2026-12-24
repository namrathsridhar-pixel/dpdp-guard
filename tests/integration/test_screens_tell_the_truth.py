"""What a page says must be true: an older report keeps the numbers of its day, a wrong address gets a page in plain words, and
a link leads somewhere."""

import html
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


# ---------------------------------------------------------------- the first page of the PDF of an older report
def words(page: str) -> str:
    page = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", page, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def first_page(r) -> str:
    page = report.render_html(r, printable=True)
    return words(page[page.index('<section class="board">') : page.index("</section>")])


@pytest.fixture(params=["website", "code", "database", "files"])
def scanned(request, tmp_path, monkeypatch):
    """One scan of each kind, with issues."""
    if request.param == "website":
        import copy

        from test_points import OBS, build_result

        o = copy.deepcopy(OBS)
        o["notice_docs"] = []
        for page in o["pages"]:
            page["links"] = []
        monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(o), "fixture"))
        return report.run_scan(site_url="https://acme.example/")
    if request.param == "code":
        monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: [])
        (tmp_path / "a.py").write_text(
            'pan_number = "ABCPK' + "1234F" + '"\nimport logging\nlogging.info(pan_number)\n'
        )
        return report.run_scan(str(tmp_path), allow_local=True)
    rows = [(i, f"ABCP{chr(65 + i)}12{30 + i}F", "Asha") for i in range(20)]
    if request.param == "files":
        (tmp_path / "f").mkdir()
        lines = ["id,pan_no,full_name", *(",".join(map(str, x)) for x in rows)]
        (tmp_path / "f" / "people.csv").write_text("\n".join(lines))
        return report.run_scan(files=(str(tmp_path / "f"), "files:///f"))
    import sqlite3

    with sqlite3.connect(tmp_path / "x.db") as c:
        c.execute("CREATE TABLE people (id INTEGER PRIMARY KEY, pan_no TEXT, full_name TEXT)")
        c.executemany("INSERT INTO people VALUES (?,?,?)", rows)
    c.close()
    return report.run_scan(db_url=f"sqlite:///{tmp_path / 'x.db'}")


def test_the_first_page_of_an_older_pdf_agrees_with_itself(scanned):
    """It said "Issues to fix 1" and right below "No failed check in this scan"."""
    from dpdp_guard import places_files

    older = {**scanned, "rulepack_version": "0.9.0"}
    then = points.compute(older)["then"]
    places_files.reword(older, then)
    assert then["failed"]
    said = first_page(older)
    n, review = len(then["failed"]), then["review"]
    assert re.search(rf"Issues at that time {n}\b", said)
    assert "No failed check" not in said and "Top 0" not in said
    for x in then["failed"][:3]:
        assert x["title"] in said and x["rule_id"] in said, x
    assert (f"and {n - 3} more" in said) == (n > 3)
    assert re.search(rf"\b{review} (?:check|checks) needed a person", said)
    # the areas are not judged again, so nothing may be said about them as if they were
    for claim in ("No criteria could be checked", "0 of 0", "Not covered by this scan", "0 not met"):
        assert claim not in said, claim
    # the web page names every one of them, and the same number to review
    page = words(report.render_html(older, scan_id="x"))
    assert all(x["title"] in page for x in then["failed"])
    assert re.search(rf"\b{review} needs? review", page) and "No failed check" not in page


def test_an_older_pdf_without_an_issue_says_so(tmp_path):
    (tmp_path / "cities.csv").write_text("city,shops\nPune,3\nKochi,5\nSurat,2\n")
    r = {**report.run_scan(files=(str(tmp_path), "files:///f")), "rulepack_version": "0.9.0"}
    then = points.compute(r)["then"]
    assert then["failed"] == [] and then["review"] == 1
    said = first_page(r)
    assert "No failed check in this scan. 1 check needed a person" in said and "Issues at that time 0" in said


def test_the_first_page_of_a_current_pdf_is_as_before(scanned):
    said = first_page(scanned)
    assert re.search(r"Issues to fix [1-9]", said) and re.search(r"Top [1-3] risks? to act on 1\. ", said)
    assert "Areas of the Act and Rules" in said and "at that time" not in said
