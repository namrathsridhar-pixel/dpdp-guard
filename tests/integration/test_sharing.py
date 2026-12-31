"""Sharing reports with viewers, public checks of third-party code, and where "Not compliant" comes from.

Found on the laptop (docs/dev/verification.md step 16, docs/dev/real-world-validation.md):
- a Viewer saw nothing at all, because no report could be shared with them;
- a New scan of Service B said "Not compliant in 3 of 9 areas" only because the Academy's data register and
  policy profile were compared with someone else's code.
"""

import copy
import importlib
import json
import re
from pathlib import Path

import pytest

from dpdp_guard.scanners.website import build_result

ROOT = Path(__file__).resolve().parents[2]
OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SINGLE_USER", "0")  # sharing is between roles; single-user mode hides it (v3)
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage, app_mod


@pytest.fixture
def website(monkeypatch):
    from dpdp_guard import report

    def run(o=None):
        monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(o or OBS), "fixture"))
        return report.run_scan(site_url="https://acme.example/")

    return run


def as_role(monkeypatch, app_mod, role):
    monkeypatch.setattr(app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user(role))


def done(storage, scan_id, report, **run):
    run.setdefault("scan_type", "org")
    storage.create_scan(
        scan_id, report["meta"].get("repo_url") or "", report["meta"].get("site_url") or "", scan_id, **run
    )
    storage.update_scan(scan_id, status="done", step="Done", report=report)


def own_source(storage, url="https://acme.example/"):
    return storage.save_source(None, "website", "Acme website", url, {}, "Priya Menon")


# ---------------------------------------------------------------- share with viewers
@pytest.mark.parametrize(
    "role,allowed",
    [
        ("admin", True),
        ("compliance_manager", True),
        ("engineering_manager", False),
        ("contributor", False),
        ("viewer", False),
    ],
)
def test_only_compliance_manager_and_admin_can_share(role, allowed, app, website, monkeypatch):
    c, storage, app_mod = app
    done(storage, "s1", website())
    as_role(monkeypatch, app_mod, role)
    r = c.post("/scan/s1/share", data={"on": "1"}, follow_redirects=False)
    assert r.status_code == (303 if allowed else 403)
    assert bool(storage.get_scan("s1")["shared_viewers"]) is allowed
    assert sum(a["action"] == "scan.shared" for a in storage.audit_log()) == int(allowed)


def test_reports_are_not_shared_by_default_and_a_viewer_sees_none(app, website, monkeypatch):
    c, storage, app_mod = app
    done(storage, "s1", website())
    assert not storage.get_scan("s1")["shared_viewers"]
    as_role(monkeypatch, app_mod, "viewer")
    assert c.get("/scan/s1").status_code == 404
    home = c.get("/systems/new").text
    assert "/scan/s1" not in home and "None is shared yet" in home
    as_role(monkeypatch, app_mod, "compliance_manager")
    page = c.get("/scan/s1").text
    assert "Share with viewers" in page and "Shared with viewers (read-only)" not in page


def test_a_viewer_sees_only_shared_reports_read_only(app, website, monkeypatch):
    c, storage, app_mod = app
    done(storage, "shared", website())
    done(storage, "private", website())
    as_role(monkeypatch, app_mod, "compliance_manager")
    assert c.post("/scan/shared/share", data={"on": "1"}, follow_redirects=False).status_code == 303
    as_role(monkeypatch, app_mod, "viewer")
    page = c.get("/scan/shared")
    assert page.status_code == 200 and "Shared with viewers (read-only)" in page.text
    for control in (
        "Stop sharing with viewers",
        'action="/scan/shared/rescan"',
        'action="/scan/shared/decision"',
        'action="/scan/shared/resolution"',
        "/scan/shared/report.pdf",
        "/scan/shared/findings.csv",
    ):
        assert control not in page.text, control
    assert c.get("/scan/private").status_code == 404
    home = c.get("/systems/new").text
    assert "/scan/shared" in home and "/scan/private" not in home
    assert 'id="viewer-note"' in home  # no setup steps or Connect tiles a viewer cannot use
    assert "Get set up" not in home and "Connect a repository" not in home
    assert 'data-nav="/products"' not in home  # readiness needs every source, which a viewer cannot see
    monkeypatch.setitem(app_mod.SHOW, "products", True)  # hidden in v3 by default (DPDP_SHOW_PRODUCTS); kept
    assert 'data-nav="/products"' not in c.get("/systems/new").text  # still not for a viewer
    products = c.get("/products").text
    assert 'id="viewer-products"' in products and "No completed organisation scan yet" not in products
    # read-only: every action and export answers 403
    item = storage.get_scan("shared")["report"]["website"]["reviews"]
    assert c.post("/scan/shared/share", data={"on": ""}).status_code == 403
    assert c.post("/scan/shared/rescan").status_code == 403
    assert (
        c.post(
            "/scan/shared/decision",
            data={
                "rule_id": "WEB-SEC-002",
                "decision": "not_issue",
                "instance_id": item[0]["instance_id"] if item else "",
                "reason": "x",
            },
        ).status_code
        == 403
    )
    assert c.get("/scan/shared/report.pdf").status_code == 403
    assert c.get("/scan/shared/findings.csv").status_code == 403
    assert storage.get_scan("shared")["shared_viewers"]


def test_stop_sharing_hides_the_report_again(app, website, monkeypatch):
    c, storage, app_mod = app
    done(storage, "s1", website())
    as_role(monkeypatch, app_mod, "admin")
    c.post("/scan/s1/share", data={"on": "1"})
    assert "Stop sharing with viewers" in c.get("/scan/s1").text
    c.post("/scan/s1/share", data={"on": ""})
    assert not storage.get_scan("s1")["shared_viewers"]
    assert [a["action"] for a in storage.audit_log() if a["action"].startswith("scan.")][-2:] in (
        ["scan.shared", "scan.unshared"],
        ["scan.unshared", "scan.shared"],
    )
    as_role(monkeypatch, app_mod, "viewer")
    assert c.get("/scan/s1").status_code == 404


def test_public_checks_and_unfinished_scans_cannot_be_shared(app, website, monkeypatch):
    c, storage, app_mod = app
    as_role(monkeypatch, app_mod, "admin")
    done(storage, "pub", website(), scan_type="public", initiator="Admin")
    assert c.post("/scan/pub/share", data={"on": "1"}).status_code == 400
    storage.create_scan("run", "", "https://acme.example/", "acme", scan_type="org")
    assert c.post("/scan/run/share", data={"on": "1"}).status_code == 409
    # even if a flag were set on a public check by hand, a viewer never sees it
    storage.set_shared("pub", True)
    as_role(monkeypatch, app_mod, "viewer")
    assert c.get("/scan/pub").status_code == 404


# ---------------------------------------------------------------- public check: DPDP Act and Rules only
def test_a_new_scan_of_another_target_is_a_public_check_with_no_register_or_policy(app, website, monkeypatch):
    c, storage, app_mod = app
    storage.policy_save("contacts", {"dpo_name": "", "dpo_email": ""}, "Priya Menon")  # would fail policy checks
    done(storage, "third", website())  # an organisation scan, but of no saved source (a New scan)
    r = app_mod._reviewed(storage.get_scan("third"))
    assert r["register_checks"] == [] and r["meta"]["public_check"]
    as_role(monkeypatch, app_mod, "compliance_manager")
    page = c.get("/scan/third").text
    assert "External check · DPDP Act and Rules only" in page and 'id="public-check"' in page
    assert not re.search(r'id="f-(REG|POL)-', page)
    assert "Needs your documents" not in page
    csv = c.get("/scan/third/findings.csv").text
    assert not re.search(r"\b(REG|POL)-\d", csv)


def test_a_scan_of_our_own_saved_source_compares_with_our_register(app, website, monkeypatch):
    c, storage, app_mod = app
    sid = own_source(storage)
    done(storage, "ours", website(), source_id=sid)
    r = app_mod._reviewed(storage.get_scan("ours"))
    assert not r["meta"].get("public_check")
    assert any(i["rule_id"] == "REG-001" and i["state"] == "fix" for i in r["register_checks"])  # nothing declared yet
    as_role(monkeypatch, app_mod, "compliance_manager")
    page = c.get("/scan/ours").text
    assert "Organisation source · in scope" in page and 'id="public-check"' not in page and 'id="f-REG-001"' in page


def test_a_source_of_another_organisation_or_a_deleted_source_is_not_ours(app, website):
    c, storage, app_mod = app
    done(storage, "ghost", website(), source_id="no-such-source")
    assert app_mod._reviewed(storage.get_scan("ghost"))["meta"]["public_check"]
    assert not app_mod.own_source({"scan_type": "public", "source_id": own_source(storage)})


# ---------------------------------------------------------------- "Not compliant" comes from a visible failed check
def crit_sections(html):
    """Each rendered area: its status and the check cards inside it."""
    body = html.split('id="cfnone"')[0]
    parts = body.split('<details class="crit" id="c-')[1:]
    out = {}
    for p in parts:
        key, data_c = re.match(r'([a-z]+)" data-c="([a-z]+)"', p).groups()
        out[key] = {"status": data_c, "failed": re.findall(r'<details class="act" id="f-([A-Z0-9-]+)" data-s="fix"', p)}
    return out


def verdict_of(html):
    m = re.search(r"Not met in (\d+) of the (\d+) areas", html)  # v3 wording of the old "Not compliant in"
    return (int(m.group(1)), int(m.group(2))) if m else None


def failing_site():
    """Google Analytics loads before any choice (WEB-CON-001 Failed) and a form posts over http."""
    o = copy.deepcopy(OBS)
    o["journeys"]["before_choice"]["services"] = [
        {
            "name": "Google Analytics",
            "host": "www.google-analytics.com",
            "category": "analytics",
            "phase": "before_choice",
            "page": "https://acme.example/",
            "completed": True,
        }
    ]
    o["pages"][3]["forms"][0]["action_scheme"] = "http"
    return o


@pytest.mark.parametrize("case", ["own_site", "public_site", "public_failing_site", "own_failing_site", "repo"])
def test_not_compliant_always_comes_from_at_least_one_visible_failed_check(case, app, website, monkeypatch):
    c, storage, app_mod = app
    if case == "repo":
        from dpdp_guard.report import run_scan

        rep = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
        done(storage, case, rep)
    else:
        rep = website(failing_site() if "failing" in case else None)
        done(storage, case, rep, **({"source_id": own_source(storage)} if case.startswith("own") else {}))
    as_role(monkeypatch, app_mod, "compliance_manager")
    html = c.get(f"/scan/{case}").text
    areas = crit_sections(html)
    failed_areas = {k: v for k, v in areas.items() if v["status"] == "fail"}
    verdict = verdict_of(html)
    assert bool(verdict) is (case != "public_site")  # the clean public check has nothing failed, so no verdict of it
    if verdict:
        assert verdict[0] == len(failed_areas) >= 1, (verdict, areas)
    else:
        assert not failed_areas, failed_areas
    for key, a in failed_areas.items():
        assert a["failed"], f"area {key} is Not met but shows no failed check"
    # the same holds for the data behind it, in every export
    r = app_mod._reviewed(storage.get_scan(case))
    from dpdp_guard import points
    from dpdp_guard.report import UI_COPY

    P = points.compute(r, r.get("assessment"), UI_COPY.get("manual_review", {}))
    for crit in P["criteria"]["criteria"]:
        if crit["status"] == "Not met":
            assert any(ch["state"] == "fix" and ch.get("in_k") for ch in crit["checks"]), crit["key"]
    if P["criteria"]["verdict"]["tone"] == "bad":
        assert P["criteria"]["not_met"] >= 1


def test_frappe_style_library_scan_is_not_failed_by_our_register(app, website, monkeypatch):
    """The laptop case: a New scan of third-party code had no failed DPDP check, yet said Not compliant because of
    REG-001 and POL checks against the Academy's records. Now it is a public check, and REG/POL never appear."""
    c, storage, app_mod = app
    storage.policy_save("contacts", {"dpo_name": "", "dpo_email": ""}, "Priya Menon")
    rep = website()
    done(storage, "hrms", rep)
    as_role(monkeypatch, app_mod, "engineering_manager")
    html = c.get("/scan/hrms").text
    assert not any(k.startswith(("REG", "POL")) for a in crit_sections(html).values() for k in a["failed"])
    if not any(a["failed"] for a in crit_sections(html).values()):
        assert verdict_of(html) is None
