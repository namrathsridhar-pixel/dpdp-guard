"""v2 reference pages (brief §6.2, §7, §13.4-5): What we check, How we test, Glossary, and the coverage map."""

from helpers import as_user, member

from dpdp_guard import coverage, rulepack, vocab


def test_coverage_map_is_complete_and_honest():
    M = coverage.build()
    rp = rulepack.load()
    assert M["count"] == len(rp["obligations"]) and all(r["checked_by"] for r in M["rows"])
    target = {"repo": "code", "website": "website", "database": "database"}
    for o in rp["obligations"]:
        declared = set(str(o["check"]).split("+")) - {"manual"}
        actual = {target[r["target"]] for r in rp["rules"].values() if o["id"] in (r.get("obligations") or [])}
        # the pack's declared "check" never claims a scan that no rule performs (and vice versa)
        assert declared <= actual, (o["id"], declared, actual)
        if declared:
            assert declared == actual, (o["id"], declared, actual)
    row = next(r for r in M["rows"] if r["id"] == "C4")
    assert row["checked_by"] == ["Database scan", "Documents"] and row["rules"][0]["id"] == "DB-CON-001"


def test_every_rule_cites_a_rule_when_its_duties_do():
    rp = rulepack.load()
    duties = {o["id"]: o for o in rp["obligations"]}
    for r in rp["rules"].values():
        duty_rules = [c for d in r.get("obligations") or [] for c in str(duties[d]["ref"]).split(",") if "Rule" in c]
        if duty_rules:
            assert any(c.startswith("Rule") for c in r["ref"]), r["id"]


def test_glossary_covers_the_brief_vocabulary():
    terms = {t for t, *_ in vocab.GLOSSARY}
    assert {"Verdict", "Criterion status", "Check result", "Severity", "Confidence"} <= terms
    values = {t: v for t, _, v in vocab.GLOSSARY}
    assert values["Verdict"] == ["Met in the areas checked", "Not met", "Needs decision"]  # v3: no "compliant"
    assert values["Criterion status"] == ["Met", "Not met", "Needs review", "Partly checked", "Not checked"]
    assert values["Check result"] == ["Passed", "Failed", "Needs review", "Not tested", "Not applicable"]
    assert values["Confidence"] == ["Confirmed", "Likely", "Possible"]


def test_reference_pages_render_for_every_role(env, monkeypatch):
    _, _, storage = env
    import dpdp_guard.app as app_mod

    monkeypatch.setitem(app_mod.SHOW, "learn", True)  # hidden in v3 by default (DPDP_SHOW_LEARN); the pages are kept
    admin = member(storage, "asha", [])
    viewer = member(storage, "vik", ["viewer"])
    for uid in (admin["id"], viewer["id"]):
        c = as_user(env, uid)
        html = c.get("/what-we-check").text
        assert "What we check" in html and "DB-CON-001" in html and "Database scan" in html
        assert "certified" not in html.lower() and "100% compliant" not in html.lower()
        html = c.get("/how-we-test").text
        assert "How we test" in html and "Blind set" in html and "Why a scanner, not a chat" in html
        import re

        visible = re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", html, flags=re.S))
        assert "100%" not in visible and "100.0%" not in visible  # counts with a bound, never a perfect-score claim
        assert (
            "An open model on the computer that runs DPDP Guard can add suggestions, if the owner installs it"
            in visible
        )
        assert "It never decides a result, and what it reads never leaves that computer" in visible
        html = c.get("/glossary").text
        assert "Needs decision" in html and "Likely" in html


def test_report_uses_one_vocabulary():
    """No leftovers from earlier screens (brief §6.2): results read Passed / Failed / Needs review / Not tested."""
    from pathlib import Path

    from dpdp_guard.report import render_html, run_scan

    root = Path(__file__).resolve().parents[2]
    r = run_scan(repo_url=str(root / "demo/sample-app"), allow_local=True)
    html = render_html(r, scan_id="x")
    for retired in vocab.RETIRED:
        assert retired not in html, retired
    assert "Verdict · " in html and "areas met" in html and "How this score works" not in html  # v3: no score
