"""Two kinds of scan and who sees them (specs/06-points.md sections 1 and 7)."""

import copy
import json
from pathlib import Path

import pytest

OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))
_REPORT = {}


def real_report():
    if not _REPORT:
        import dpdp_guard.report as report
        from dpdp_guard.scanners.website import build_result

        orig = report.scan_website
        report.scan_website = lambda *a, **k: build_result(copy.deepcopy(OBS), "t")
        try:
            _REPORT["r"] = report.run_scan(site_url="https://acme.example/")
        finally:
            report.scan_website = orig
    return copy.deepcopy(_REPORT["r"])


from helpers import as_user, member, whole


def scan(storage, sid, site, user, scan_type="org", source_id=""):
    storage.create_scan(
        sid,
        "",
        site,
        site,
        run_kind="run",
        initiated_by=user["id"],
        initiator=user["name"],
        scan_type=scan_type,
        source_id=source_id,
    )
    r = real_report()
    r["meta"]["site_url"] = site
    storage.update_scan(sid, status="done", report=r)


@pytest.fixture
def people(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    return {
        "admin": admin,
        **{r: member(storage, r, [r]) for r in ("compliance_manager", "engineering_manager", "contributor", "viewer")},
    }


def test_every_role_but_viewer_can_check_any_website(env, people, monkeypatch):
    import dpdp_guard.app as app_mod

    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)  # do not start a browser
    for role, u in people.items():
        r = as_user(env, u["id"]).post(
            "/scan", data={"mode": "website", "site_url": "example.in", "scan_type": "public"}, follow_redirects=False
        )
        assert (r.status_code == 303) == (role != "viewer"), role


def test_only_source_managers_scan_as_the_organisation(env, people, monkeypatch):
    import dpdp_guard.app as app_mod

    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)
    for role, u in people.items():  # a new address each time: "Owned by our organisation" saves it as a data source
        site = role.replace("_", "-") + ".example.in"
        r = as_user(env, u["id"]).post(
            "/scan", data={"mode": "website", "site_url": site, "scan_type": "org"}, follow_redirects=False
        )
        assert (r.status_code == 303) == (role in ("admin", "engineering_manager")), role


def test_a_public_check_is_seen_only_by_who_ran_it(env, people):
    _, _, storage = env
    scan(storage, "p1", "https://college.example/", people["contributor"], "public")
    for role, u in people.items():
        c = as_user(env, u["id"])
        visible = role == "contributor"  # not even an Admin
        assert (c.get("/scan/p1").status_code == 200) == visible, role
        assert "/scan/p1" not in c.get("/systems/new").text, role  # it is no scan of the organisation
        if not visible:
            assert c.get("/scan/p1/status").status_code == 404, role  # hidden, not "forbidden"
            for path in ("/scan/p1/report.json", "/scan/p1/report.sarif", "/scan/p1/pack.zip"):
                assert c.get(path).status_code in (403, 404), (role, path)  # 403 only for roles that never may export


def test_organisation_scans_follow_roles_and_grants(env, people):
    _, _, storage = env
    a = storage.save_source(None, "website", "Shop", "https://shop.example.in", {}, "asha")
    b = storage.save_source(None, "website", "Blog", "https://blog.example.in", {}, "asha")
    scan(storage, "o1", "https://shop.example.in/", people["admin"], source_id=a)
    scan(storage, "o2", "https://blog.example.in/", people["admin"], source_id=b)
    storage.grant_on_source(people["viewer"]["id"], "viewer", a, people["admin"])
    storage.grant_on_source(people["contributor"]["id"], "contributor", b, people["admin"])
    see = lambda role, sid: as_user(env, people[role]["id"]).get(f"/scan/{sid}").status_code == 200
    assert see("compliance_manager", "o1") and see("compliance_manager", "o2")
    assert see("engineering_manager", "o1") and see("engineering_manager", "o2")
    assert see("viewer", "o1") and not see("viewer", "o2")  # only the granted source
    assert see("contributor", "o2") and not see("contributor", "o1")


def test_viewer_without_grants_sees_no_scans(env, people):
    _, _, storage = env
    scan(storage, "o1", "https://shop.example.in/", people["admin"])
    html = as_user(env, people["viewer"]["id"]).get("/systems/new").text
    assert "/scan/o1" not in html


def test_public_checks_stay_out_of_the_dashboard_and_reviews(env, people):
    _, _, storage = env
    import dpdp_guard.app as app_mod

    scan(storage, "p1", "https://acme.example/", people["admin"], "public")
    scan(storage, "o1", "https://acme.example/", people["admin"])
    rows = list(storage.list_scans())
    dash = app_mod._dashboard(rows)
    assert dash["scored"] == 1 and len(dash["sources"]) == 1  # only the organisation scan counts
    assert len(dash["quick"]) == 1 and dash["quick"][0]["public"]  # the public check is listed apart, never counted
    pub = app_mod._tag(storage.get_scan("p1"))["report"]
    org = app_mod._tag(storage.get_scan("o1"))["report"]
    assert pub and org
    storage.save_review(
        "default", "p1", "obs-1", "WEB-SEC-002", "not_issue", "Synthetic test data", people["admin"]["id"]
    )
    assert storage.reviews("p1") and not storage.reviews(
        "o1"
    )  # decisions bind to one scan: a public check never changes ours


def test_home_groups_one_issue_across_sources(env, people):
    _, _, storage = env
    import dpdp_guard.app as app_mod

    scan(storage, "o1", "https://shop.example/", people["admin"])
    scan(storage, "o2", "https://blog.example/", people["admin"])
    dash = app_mod._dashboard(storage.list_scans())
    keys = [(a["state"], a["rule_id"]) for a in dash["issues"]]
    assert len(keys) == len(set(keys))  # one row per check, never one per site
    assert all(len(a["sources"]) == 2 for a in dash["issues"])  # both sites fail the same checks
    assert dash["to_fix"] == sum(r["to_fix"] for r in dash["sources"])
    html = as_user(env, people["admin"]["id"]).get("/systems/new").text
    for a in dash["issues"][:3]:
        assert (
            f"/scan/o1#f-{a['rule_id']}" in html or f"/scan/o2#f-{a['rule_id']}" in html
        )  # every row opens its finding


def test_alerts_never_name_scans_a_person_cannot_see(env, people):
    _, _, storage = env
    import dpdp_guard.app as app_mod

    scan(storage, "o1", "https://secret.example/", people["admin"])
    r = storage.get_scan("o1")["report"]
    r["meta"]["run_state"] = "partial"
    storage.update_scan("o1", report=r)
    assert any(a.get("scan_id") == "o1" for a in app_mod.alerts(people["admin"]))
    for role in ("contributor", "viewer"):
        assert not any(a.get("scan_id") == "o1" for a in app_mod.alerts(people[role])), role
        assert "secret.example" not in as_user(env, people[role]["id"]).get("/alerts.json").text, role


def test_report_findings_show_where_law_and_fix(env, people):
    _, _, storage = env
    scan(storage, "o1", "https://shop.example/", people["admin"])
    r = storage.get_scan("o1")["report"]
    sec = r["website"]["rules"]["WEB-SEC-001"]
    sec["summary"].update(outcome="Failed", severity="MAJOR")
    for i in sec["instances"]:
        i["outcome"] = "Failed"
    r["checks"]["WEB-SEC-001"].update(outcome="Failed", status="FAIL", evidence=["Landing page served over plain HTTP"])
    storage.update_scan("o1", report=r)
    html = whole(as_user(env, people["admin"]["id"]), "o1")
    assert 'class="rt fix"' in html
    issue = as_user(env, people["admin"]["id"]).get("/scan/o1/finding/WEB-SEC-001").text
    for s in ("What we saw", "What should be there", "Why", "/legal/", "Open the official text"):
        assert s in issue, s
