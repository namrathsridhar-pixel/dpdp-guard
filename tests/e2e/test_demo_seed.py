"""Demo organisation (brief §10, §13.1): one command gives a complete, realistic demo with no empty screens."""

import importlib
import socket
import time

import pytest
from helpers import whole

from dpdp_guard import policy

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture()
def seeded(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "data" / "dpdp-guard.db"))
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setenv("DPDP_DEMO_PORT", str(free_port()))
    monkeypatch.setenv("DPDP_SINGLE_USER", "0")  # these walk-throughs sign in as roles, so the role picker is on
    for page in ("PRODUCTS", "LEARN", "USERS"):  # hidden in v3 by default; their code is kept and checked here
        monkeypatch.setenv(f"DPDP_SHOW_{page}", "1")
    monkeypatch.setenv("DPDP_LOCAL_LOGIN", "1")
    monkeypatch.setenv("DPDP_SESSION_HTTPS_ONLY", "0")
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    import dpdp_guard.app as app_mod

    importlib.reload(app_mod)
    from dpdp_guard import demo

    lines = []
    res = demo.seed(website=False, say=lines.append)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app)
    assert c.post("/login/local", data={"role": "full"}, follow_redirects=False).status_code == 303
    return storage, c, res, lines


def test_seed_creates_a_complete_organisation_and_every_page_has_content(seeded):
    storage, c, res, lines = seeded
    assert len(res["sources"]) == 6 and len(res["products"]) == 2
    assert {u["name"] for u in storage.list_users()} >= {
        "Asha Rao",
        "Priya Menon",
        "Ravi Kumar",
        "Dev Singh",
        "Meera Iyer",
    }
    roles = {r for u in storage.list_users() for r in u["roles"]}
    assert roles == {"admin", "compliance_manager", "team_member", "viewer"}
    # the records are there from the start: a page of the demo is never empty
    from dpdp_guard import activities, notices, vendors

    assert (len(activities.every()), len(vendors.every()), len(notices.every()), len(storage.list_cases())) == (
        6,
        6,
        2,
        3,
    )
    prof = storage.policy_get()
    assert len(prof["processors"]) == 6 and prof["contacts"]["response_days"] == 30
    # three scans of history for every demo source that has one, improving
    by_source = {}
    for s in storage.list_scans(100):
        by_source.setdefault(s["source_id"], []).append(s)
    names = {s["id"]: s["name"] for s in storage.list_sources()}
    history = {names[k]: sorted(v, key=lambda s: s["created_at"]) for k, v in by_source.items()}
    assert {n: len(v) for n, v in history.items()} == {
        "Learner app": 3,
        "Learner API": 2,
        "Academy database (reporting copy)": 3,
    }
    db = [s["score"] for s in history["Academy database (reporting copy)"]]
    # Quick reads metadata only, so its score rests on the organisation's register and policy checks (they count
    # since 20 Dec 2026) and is never rated beyond "Limited assessment"; the remediation then raises the score.
    quick = storage.get_scan(history["Academy database (reporting copy)"][0]["id"])["report"]["assessment_snapshot"]
    assert quick["rating"] == "Limited assessment" and db[1] < db[2]
    assert history["Learner app"][0]["score"] < history["Learner app"][-1]["score"]
    for name in history:  # what the last scan saw is what is there now, only the learner app was repaired since
        assert history[name][-1]["created_at"] > time.time() - 8 * 86400, name

    pages = (
        [
            "/",
            "/sources",
            "/products",
            "/register",
            "/records/vendors",
            "/records/notices",
            "/policy",
            "/requests",
            "/home",
            "/fix",
            "/prove",
            "/what-we-check",
            "/how-we-test",
            "/glossary",
            "/audit",
            "/admin/users",
        ]
        + [f"/sources/{sid}" for sid in res["sources"]]
        + [f"/scan/{s['id']}" for s in storage.list_scans(100)]
    )
    for p in pages:
        r = c.get(p)
        assert r.status_code == 200, p
        for word in ("Traceback", "TODO", "lorem", "coming soon", " pts"):
            assert word not in r.text, (p, word)
    home = c.get("/systems").text
    assert "Academy" in home
    prods = c.get("/products").text
    assert "Learner portal" in prods and "Training records" in prods and " ready · " in prods
    reg = c.get("/records/register/entries").text
    assert "Identifier you issue" in reg
    assert "Website history" not in " ".join(lines)  # skipped here; covered by test_demo_website_scan
    said = str([x["evidence"] for x in policy.checks(storage.policy_get())])
    assert "Sahayo Helpdesk: No contract" in said
    from dpdp_guard import issues

    found = {i["lead"] for i in issues.every("default") if i["life"] in issues.OPEN}
    assert {"REG-001", "REG-002"} <= found  # the scans were compared with the records


def test_seed_shares_two_or_three_reports_with_viewers(seeded, monkeypatch):
    """Viewer (docs/dev/verification.md step 16): the demo shares the latest repository, database and, when the browser
    is available, website-after-fix reports. A Viewer sees exactly those, read-only."""
    import sys

    storage, c, res, lines = seeded
    shared = {s["id"] for s in storage.list_scans(100) if s["shared_viewers"]}
    assert shared == set(res["shared"]) and 2 <= len(shared) <= 3
    assert sum(a["action"] == "scan.shared" for a in storage.audit_log()) == len(shared)
    app_mod = sys.modules["dpdp_guard.app"]
    monkeypatch.setattr(app_mod, "DEMO_ROLES", True)
    monkeypatch.setattr(app_mod, "LOCAL_ROLES", {"viewer": "Viewer"})
    c.get("/logout")
    assert c.post("/login/local", data={"role": "viewer"}, follow_redirects=False).status_code == 303
    home = c.get("/systems").text
    for s in storage.list_scans(100):
        if s["id"] not in shared:
            assert f"/scan/{s['id']}" not in home
        assert c.get(f"/scan/{s['id']}").status_code == (200 if s["id"] in shared else 404)
    assert any(f"/scan/{sid}" in home for sid in shared)
    for sid in shared:
        page = whole(c, sid)
        assert "Shared for reading." in page and "Share for reading" not in page
        assert c.post(f"/scan/{sid}/rescan").status_code == 403


def test_demo_site_is_served_only_in_demo_mode(seeded, monkeypatch):
    storage, c, res, lines = seeded
    assert "Learn at your own pace" in c.get("/demo-site/before/").text
    assert c.get("/demo-site/after/privacy.html").status_code == 200
    assert c.get("/demo-site/before/../../app.py").status_code == 404
    assert c.get("/analytics.js").status_code == 200
    monkeypatch.setenv("DPDP_DEMO_SITE", "0")
    assert c.get("/demo-site/before/").status_code == 404 and c.get("/analytics.js").status_code == 404


def test_demo_website_scan_reaches_only_the_demo_site(seeded):
    """A real browser scan of the demo site through the narrow demo exemption (website history in the seed)."""
    import os

    from dpdp_guard import demo
    from dpdp_guard.report import run_scan
    from dpdp_guard.scanners.website import destination_decision, is_demo_site

    port = int(os.environ["DPDP_DEMO_PORT"])
    server = demo._serve_demo_site(port)
    try:
        r = run_scan(site_url=f"http://127.0.0.1:{port}/demo-site/before/", mode="quick")
    finally:
        server.should_exit = True
    assert r["checks"]["WEB-CON-001"]["outcome"] == "Failed"  # Google Analytics before any choice
    assert {t["name"] for t in r["inventory"]["website"]["trackers"]} >= {"Google Analytics"}
    assert is_demo_site(f"http://127.0.0.1:{port}/demo-site/after/")
    assert not is_demo_site(f"http://127.0.0.1:{port}/admin/users")  # only the demo path
    assert not is_demo_site(f"http://127.0.0.1:{port + 1}/demo-site/after/")  # only the app's own port
    assert destination_decision("http://10.0.0.5/demo-site/x", set(), False)  # other private hosts stay blocked


def test_real_open_issues_have_an_owner_and_a_day(seeded):
    """Given out through issues.assign, as on the page of an issue. The last day of each is counted from today."""
    from datetime import date, timedelta

    from dpdp_guard import issues

    day = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731
    owned = {"Ravi Kumar": [], "Dev Singh": []}
    for i in issues.every("default"):
        if i["open"] and i["owner"]:
            owned[i["owner"]].append(i)
    ravi, dev = owned["Ravi Kumar"], owned["Dev Singh"]
    assert len(ravi) == 3 and len(dev) == 2
    assert sorted(i["due"] for i in ravi)[0] == day(-2)
    assert day(0) < sorted(i["due"] for i in ravi)[1] <= day(6)
    assert sum(i["due"] < day(0) for i in [*ravi, *dev]) == 1  # one is late, not more
    assert {i["kind"] for i in dev} == {"code"}
    for i in [*ravi, *dev]:
        given = [h for h in issues.history(i, "default") if h["what"] == "Assigned"]
        assert [h["who"] for h in given] == ["Priya Menon"]
        assert i["first"] < given[0]["at"] < time.time()  # found first, then given to somebody
        assert i["due"] > date.fromtimestamp(given[0]["at"]).isoformat()
    assert not [i for i in issues.every("default") if "Aadhaar" in i["title"] and i["owner"] and i["open"]]


def test_one_repair_of_ravi_waits_for_priya(seeded, monkeypatch):
    """Ravi marked it as repaired between two scans, and the later scan, a real one, did not find it any more."""
    from dpdp_guard import issues

    monkeypatch.setenv("DPDP_DEMO_ROLES", "1")  # each person signs in alone, as in the demo
    storage = seeded[0]
    who = {u["name"]: storage.get_user(u["id"]) for u in storage.list_users()}
    (i,) = [x for x in issues.every("default") if x["note"].get("repaired_by")]
    assert i["state"] == "checked" and i["life"] == "fixed" and i["owner"] == "Ravi Kumar"
    told = [h["what"] for h in reversed(issues.history(i, "default"))]
    assert told == ["Found by a scan", "Assigned", "Marked as repaired", "A scan did not find it any more"]
    with pytest.raises(issues.Refused):
        issues.accept(i, who["Ravi Kumar"])
    issues.accept(i, who["Priya Menon"])
    assert next(x for x in issues.every("default") if x["id"] == i["id"])["state"] == "accepted"
