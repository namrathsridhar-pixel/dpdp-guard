"""The score and the verdict never contradict each other, and a typed address of a saved source is that source.

Found on the laptop (20 Dec 2026): the Learner portal API report showed "100 · Strong" beside "Not compliant in 3 of
9 areas", because the failed data-register and policy checks did not count in the score.
"""

import copy
import importlib
import json
import re
from pathlib import Path

import pytest
from helpers import as_user, member, whole

from dpdp_guard import points
from dpdp_guard.scanners.website import build_result

ROOT = Path(__file__).resolve().parents[2]
OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    return TestClient(app_mod.app), storage, app_mod


def site_obs(failing=False):
    o = copy.deepcopy(OBS)
    if failing:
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
    return o


@pytest.fixture
def website(monkeypatch):
    from dpdp_guard import report

    def run(failing=False):
        monkeypatch.setattr(report, "scan_website", lambda *a: build_result(site_obs(failing), "fixture"))
        return report.run_scan(site_url="https://acme.example/")

    return run


def stored(storage, scan_id, report, source_id=""):
    storage.create_scan(
        scan_id,
        report["meta"].get("repo_url") or "",
        report["meta"].get("site_url") or "",
        scan_id,
        scan_type="org",
        source_id=source_id,
    )
    storage.update_scan(scan_id, status="done", step="Done", report=report)


def live(app_mod, storage, scan_id):
    from dpdp_guard.report import UI_COPY

    r = app_mod._reviewed(storage.get_scan(scan_id))
    return points.compute(r, r.get("assessment"), UI_COPY.get("manual_review", {}))


def as_role(monkeypatch, app_mod, role):
    monkeypatch.setattr(app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user(role))


# ---------------------------------------------------------------- score and verdict agree
@pytest.mark.parametrize(
    "case", ["own_clean_site", "own_failing_site", "public_failing_site", "own_repo", "own_with_policy_gaps"]
)
def test_a_report_with_a_not_met_area_never_shows_100_or_grade_a(case, app, website, monkeypatch):
    c, storage, app_mod = app
    if case == "own_with_policy_gaps":
        storage.policy_save("contacts", {"dpo_name": "", "dpo_email": "", "response_days": 200}, "Priya Menon")
    if case == "own_repo":
        from dpdp_guard.report import run_scan

        rep = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
        sid = storage.save_source(None, "repo", "Sample app", str(ROOT / "demo/sample-app"), {}, "test")
    else:
        rep = website(failing="failing" in case)
        sid = storage.save_source(None, "website", "Acme", "https://acme.example/", {}, "test")
    stored(storage, case, rep, "" if case.startswith("public") else sid)
    P = live(app_mod, storage, case)
    assert P["criteria"]["not_met"] >= 1, "every case here has a failed check"
    X = P["explain"]
    assert P["score"] != 100 and X["grade"] != "A" and P["rating"] != "Strong", (P["score"], X["grade"], P["rating"])
    assert not (X["headline"] or "").endswith("100")
    as_role(monkeypatch, app_mod, "compliance_manager")
    html = whole(c, case)
    found = int(re.search(r'<b class="f">([\d,]+)</b>to fix', html)[1])
    assert found or case in (
        "own_clean_site",
        "own_with_policy_gaps",
    )  # an answer in your records is no result of a scan
    assert not re.search(r"<b>A</b><span><em>\d+</em>/100", html) and "<em>100</em>/100" not in html


def test_register_and_policy_checks_count_with_their_normal_weights(app, website):
    """The laptop case: a clean website (100 on its DPDP checks) of our own source with an undeclared category."""
    c, storage, app_mod = app
    clean = points.compute(website())
    assert clean["score"] == 100
    sid = storage.save_source(None, "website", "Acme", "https://acme.example/", {}, "test")
    stored(storage, "ours", website(), sid)
    P = live(app_mod, storage, "ours")
    reg = next(i for i in P["checks"] if i["rule_id"] == "REG-001")
    assert reg["state"] == "fix" and reg["in_k"] and reg["points"] == points.PTS[reg["severity"]]
    assert P["decided"] == clean["decided"] + reg["points"] and P["earned"] == clean["earned"]
    assert P["score"] < 100 and P["known"] > clean["known"]
    steps = {s["rule_id"]: s for s in P["explain"]["steps"]}
    assert steps["REG-001"]["result"] == "Failed" and steps["REG-001"]["points"] == reg["points"]
    assert any("data-register (REG) and policy (POL) checks count" in line for line in P["explain"]["rules"])
    # declaring the category for this system turns it Passed and the score updates live
    from dpdp_guard import register

    for k, _label, _ in register.options():
        storage.register_save(
            {
                "category": k,
                "purpose": "Service",
                "basis": "Consent",
                "retention": "1 year",
                "shared_with": "",
                "collected_at": "Sign-up",
            },
            "test",
        )
    P2 = live(app_mod, storage, "ours")
    reg = next(i for i in P2["checks"] if i["rule_id"] == "REG-001")
    assert reg["state"] == "review"  # an older entry does not say in which system the data is
    from dpdp_guard import activities, activity_form

    for p in activities.proposals(activities.waiting()):
        body = activity_form.empty(**{k: p[k] for k in ("purpose", "data", "basis", "keep")})
        activities.confirm(p["ids"], body | {"name": "Service", "systems": [sid]}, "test")
    P2 = live(app_mod, storage, "ours")
    assert next(i for i in P2["checks"] if i["rule_id"] == "REG-001")["state"] == "done"
    assert P2["score"] > P["score"]


def test_a_public_check_score_is_unchanged(app, website):
    c, storage, app_mod = app
    storage.save_source(None, "website", "Other", "https://other.example/", {}, "test")
    rep = website(failing=True)
    stored(storage, "pub", rep)
    P = live(app_mod, storage, "pub")
    assert P["public"] and not any(i["rule_id"].startswith(("REG", "POL")) for i in P["checks"])
    assert (P["score"], P["decided"], P["known"]) == (lambda q: (q["score"], q["decided"], q["known"]))(
        points.compute(rep)
    )
    # even if register checks were attached to a public report, they never count
    leaked = {
        **copy.deepcopy(rep),
        "register_checks": [points.control("REG-001", "register", "Failed", "MAJOR", evidence=["x"])],
    }
    leaked["meta"]["scan_type"] = "public"
    assert points.compute(leaked)["score"] == points.compute(rep)["score"]


def test_the_stored_score_includes_register_checks(app, website, monkeypatch):
    """The worker stores the same score the report shows (home table, trend, What changed)."""
    c, storage, app_mod = app
    sid = storage.save_source(None, "website", "Acme", "https://acme.example/", {}, "test")
    rep = website()
    monkeypatch.setattr(app_mod, "run_scan", lambda *a, **k: copy.deepcopy(rep))
    storage.create_scan("w1", "", "https://acme.example/", "Acme", scan_type="org", source_id=sid)
    app_mod._work("w1", None, None, "https://acme.example/")
    row = storage.get_scan("w1")
    assert row["status"] == "done" and row["score"] == live(app_mod, storage, "w1")["score"] < 100


def test_any_failure_keeps_the_grade_below_a():
    passes = [points.control(f"X-{n:03}", "website", "Passed", "MAJOR", evidence=["ok"]) for n in range(20)]
    minor = points.control("X-999", "website", "Failed", "MINOR", evidence=["no"])
    A = points.assess_controls(passes + [minor])
    assert A["score"] == 98 and A["rating"] == "Good"  # 120 of 123 points: Strong by number, shown as B
    P = {
        "score": A["score"],
        "exact": A["exact"],
        "rating": A["rating"],
        "decided": A["decided"],
        "earned": A["earned"],
        "checks": A["items"],
        "conclusive": A["conclusive"],
        "known": A["known"],
    }
    X = points.explain(P)
    assert X["grade"] == "B" and X["cap"].startswith("Shown as B: 1 check failed")
    assert points.assess_controls(passes)["rating"] == "Strong"  # nothing failed: A stays possible


# ---------------------------------------------------------------- typed address of a saved source
@pytest.fixture
def people(env, monkeypatch):
    import dpdp_guard.app as app_mod

    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)  # never start a real scan
    _, _, storage = env
    admin = member(storage, "asha", [])
    out = {
        "admin": admin,
        **{r: member(storage, r, [r]) for r in ("compliance_manager", "engineering_manager", "contributor")},
    }
    out["sources"] = {
        "repo": storage.save_source(None, "repo", "Learner portal API", "https://github.com/acme/portal", {}, "asha"),
        "site": storage.save_source(None, "website", "Acme website", "https://example.in/", {}, "asha"),
        "a": storage.save_source(None, "website", "Shop A", "https://shop.example.in/a/", {}, "asha"),
        "b": storage.save_source(None, "website", "Shop B", "https://shop.example.in/b/", {}, "asha"),
    }
    return out


def new_scan(env, user, **form):
    c = as_user(env, user["id"])
    r = c.post("/scan", data=form, follow_redirects=False)
    sid = r.headers["location"].rsplit("/", 1)[-1] if r.status_code == 303 else None
    return c, r, sid


def test_a_typed_address_of_a_saved_source_runs_as_that_source(env, people):
    _, _, storage = env
    # asked for as ours: our own website host, typed differently, is that source
    c, r, sid = new_scan(
        env, people["compliance_manager"], mode="website", site_url="www.example.in/pricing", scan_type="org"
    )
    row = storage.get_scan(sid)
    assert (row["source_id"], row["scan_type"], row["matched_source"]) == (
        people["sources"]["site"],
        "org",
        "Acme website",
    )
    assert "Matched to saved source: <b>Acme website</b>" in whole(c, sid)
    assert any("matched to saved source Acme website" in a["target"] for a in storage.audit_log())
    # the same repository with other case and .git
    c, r, sid = new_scan(
        env, people["engineering_manager"], mode="repo", repo_url="https://github.com/ACME/Portal.git", scan_type="org"
    )
    row = storage.get_scan(sid)
    assert (row["source_id"], row["scan_type"], row["matched_source"]) == (
        people["sources"]["repo"],
        "org",
        "Learner portal API",
    )
    # several sources on one host: the longest path prefix wins; no prefix, no match
    _, _, sid = new_scan(
        env, people["compliance_manager"], mode="website", site_url="https://shop.example.in/b/cart", scan_type="org"
    )
    assert storage.get_scan(sid)["source_id"] == people["sources"]["b"]
    _, _, sid = new_scan(
        env, people["compliance_manager"], mode="website", site_url="https://shop.example.in/", scan_type="public"
    )
    assert (storage.get_scan(sid)["source_id"], storage.get_scan(sid)["scan_type"]) == ("", "public")


def test_a_quick_check_of_a_saved_address_stays_a_quick_check(env, people):
    """Owner decision of 31 December 2026, instead of the rule of 20 December: nothing changes sides by itself."""
    _, _, storage = env
    for form in (
        {"mode": "website", "site_url": "www.example.in/pricing", "scan_type": "public"},
        {"mode": "repo", "repo_url": "https://github.com/ACME/Portal.git"},
    ):
        _, r, sid = new_scan(env, people["engineering_manager"], **form)
        row = storage.get_scan(sid)
        assert (row["source_id"], row["scan_type"], row["matched_source"]) == ("", "public", "")


def test_an_unknown_address_or_a_person_who_cannot_run_the_source_stays_a_public_check(env, people):
    _, _, storage = env
    _, r, sid = new_scan(
        env, people["compliance_manager"], mode="website", site_url="https://unknown.example.in/", scan_type="public"
    )
    row = storage.get_scan(sid)
    assert (row["source_id"], row["scan_type"], row["matched_source"]) == ("", "public", "")
    # a Contributor with no grant on the source keeps a private public check
    _, r, sid = new_scan(env, people["contributor"], mode="website", site_url="example.in", scan_type="public")
    assert (storage.get_scan(sid)["source_id"], storage.get_scan(sid)["scan_type"]) == ("", "public")
    # an organisation scan of a new target still needs source.manage
    _, r, _ = new_scan(
        env, people["compliance_manager"], mode="website", site_url="https://unknown.example.in/", scan_type="org"
    )
    assert r.status_code == 403
    # a Compliance manager may run a matched source as the organisation
    _, r, sid = new_scan(env, people["compliance_manager"], mode="website", site_url="example.in", scan_type="org")
    assert r.status_code == 303 and storage.get_scan(sid)["source_id"] == people["sources"]["site"]
