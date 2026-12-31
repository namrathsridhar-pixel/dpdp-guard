"""Regression checks for role-aware scan entry and live website feedback."""

from helpers import as_user, member


def test_workspace_controls_follow_role(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    site = storage.save_source(None, "website", "Store", "https://shop.example.in", {}, "asha")
    client = as_user(env, admin["id"])
    assert 'id="scanform"' in client.get("/systems/new").text
    assert 'name="secret"' not in client.get(f"/sources/{site}").text
    for role in ("compliance_manager", "contributor", "viewer", "engineering_manager"):
        user = member(storage, role, [role])
        html = as_user(env, user["id"]).get("/systems/new").text
        assert ('id="scanform"' in html) == (role != "viewer")  # anyone who scans can check a website
        assert ('name="scan_type" value="org"' in html) == (role == "engineering_manager")  # own targets: source.manage
        assert 'href="/admin/users"' not in html
        if role == "viewer":
            assert "Run scan" not in html
        if role == "compliance_manager":
            assert f"/sources/{site}/run" in html
    html = client.get("/admin/users").text
    assert 'id="invite"' in html and 'aria-label="Search members"' in html
    assert f"/admin/users/{admin['id']}/roles" not in html


def test_live_scan_activity_survives_refresh(env):
    _, _, storage = env
    admin = member(storage, "asha", [])
    client = as_user(env, admin["id"])
    storage.create_scan("w", "", "https://shop.example.in", "Store")
    detail = "Opening page 3 of 5 · privacy · 2 loaded"
    storage.update_scan("w", step="Crawling website", activity=detail)
    assert client.get("/scan/w/status").json()["activity"] == detail
    page = client.get("/scan/w").text
    assert detail in page and "shop.example.in" in page


def test_untested_rejection_is_not_done(monkeypatch):
    from dpdp_guard import report

    def visit(url, detail, settings):
        detail("Opening the first page")
        return {
            "inventory": {"pages": [{"url": url}], "scope": {"failed": 1, "inspected": 1}},
            "state": "Partial",
            "reason": "Page unavailable",
            "website": {"observations": {}},
            "errors": ["Page unavailable"],
            "signals": [],
            "skipped": set(),
        }

    events, steps = [], {}
    monkeypatch.setattr(report, "scan_website", visit)
    report.run_scan(site_url="https://shop.example.in", outcome=steps.__setitem__, detail=events.append)
    assert events == ["Connecting to the first page"]
    assert steps["Testing consent banner"] == "untested"
    assert steps["Crawling website"] == "partial"
