"""A website, a repository and a database in one scan: one list of places, one set of numbers, a Data map for each."""

import re

import pytest
from helpers import as_user, member, whole

from dpdp_guard import engine, points, scenarios
from dpdp_guard.report import places_of, run_scan


@pytest.fixture
def together(env, monkeypatch, tmp_path):
    import test_simple_screens as site

    from dpdp_guard import app

    root = tmp_path / "repo"
    root.mkdir()
    (root / "main.py").write_text(
        'import logging\nlog = logging.getLogger("x")\n\ndef register(email, aadhaar_number):\n    log.info(f"{aadhaar_number} {email}")\n',
        encoding="utf-8",
    )
    db = tmp_path / "n.db"
    scenarios.write_database(db, "negative")
    monkeypatch.setattr(site.report, "scan_website", lambda *a, **k: site.sample())
    r = run_scan(str(root), site_url="https://acme.example/", db_url=f"sqlite:///{db}", allow_local=True)
    for rid, outcome in (("WEB-SEC-001", "Failed"), ("WEB-DPR-004", "Needs Review")):
        for i in r["website"]["rules"][rid]["instances"]:
            i["outcome"] = outcome
        r["website"]["rules"][rid]["summary"].update(outcome=outcome)
        r["checks"][rid].update(outcome=outcome, evidence=["seen"])
    storage = env[2]
    c = as_user(env, member(storage, "asha", [])["id"])
    storage.create_scan("t1", str(root), "https://acme.example/", "Acme", db_label="x", scan_type="org")
    r["meta"]["scan_id"] = "t1"
    storage.update_scan("t1", status="done", report=r)
    assert app is not None
    return c, r


def test_one_list_for_everything(together):
    c, report = together
    r = engine.reviewed(report, {})
    screen = places_of(r, "t1")
    kinds = {p["kind"] for p in screen["places"]}
    assert kinds == {"website", "code", "database"} and screen["fix"] + screen["check"] == len(screen["places"])
    assert len({(p["kind"], p["key"]) for p in screen["places"]}) == len(screen["places"])
    for i in points.compute(r)["todo"]:
        if i["rule_id"].startswith(("WEB-", "DB-", "CODE-")) and i["state"] in ("fix", "review"):
            shown = {x for p in screen["places"] for x in p["rules"]} | {
                x["rule_id"] for x in screen["asks"] + screen["checklist"]
            }
            assert i["rule_id"] in shown, i["rule_id"]
    page = whole(c, "t1")
    from dpdp_guard import issues

    n = issues.in_report(r)
    assert f'<b class="f">{n["fix"]}</b>to fix' in page and f'<b class="r">{n["review"]}</b>' in page
    assert n["fix"] >= screen["fix"] and n["open"] >= len(screen["places"])
    for part in ('id="pl-map"', 'id="pl-codemap"', "What the forms ask for", "Companies that receive data"):
        assert part in page
    links = set(re.findall(r'href="(/issues/\w+)"', page))
    assert len(links) == n["open"]
    for href in links:
        assert c.get(href, follow_redirects=False).status_code == 200, href


def test_owner_plan_and_lists(together):
    c, _ = together
    for group in ("learners", "main.py", "Connection"):
        assert "Team A" in c.post("/scan/t1/place/work", data={"group": group, "owner": "Team A"}).text
    plan = c.get("/scan/t1/plan.csv").text
    assert "learners.aadhaar_number" in plan and "main.py:5" in plan and plan.count("Team A") >= 3
    assert "learners" in c.get("/scan/t1/columns.csv").text
