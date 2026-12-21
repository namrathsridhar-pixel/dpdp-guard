"""Release tests from the external production review: a clean keyword/pattern scan is never proof."""

from pathlib import Path

import yaml

from dpdp_guard import assurance, engine, rulepack
from dpdp_guard.report import run_scan

ROOT = Path(__file__).resolve().parents[1]
ALL_YES = {
    "in_scope": "yes",
    "sdf": "no",
    "children": "yes",
    "disability_guardian": "no",
    "sector": "ecommerce",
    "users_in_india": "under_50_lakh",
    "processors": "yes",
    "consent_manager": "no",
    "transfers_abroad": "no",
    "exemptions": "no",
    "research_only": "no",
    "state_or_notified": "no",
}


def test_consent_comment_does_not_prove_c7(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a/mini.py").write_text("email = None\n")
    (tmp_path / "b/mini.py").write_text("email = None  # consent\n")
    a = assurance.assess(run_scan(repo_url=str(tmp_path / "a"), allow_local=True), ALL_YES)["duties"]["C7"]
    b = assurance.assess(run_scan(repo_url=str(tmp_path / "b"), allow_local=True), ALL_YES)["duties"]["C7"]
    assert a["status"] == b["status"] == "Needs evidence"
    assert not a["scan_clean"] and not b["scan_clean"]


def test_empty_folder_is_incomplete_and_proves_nothing(tmp_path):
    r = run_scan(repo_url=str(tmp_path), allow_local=True)
    assert r["risk"] == "INCOMPLETE"
    assert not any(d["status"].startswith("Proved") for d in assurance.assess(r, ALL_YES)["duties"].values())


def test_one_clean_keyword_check_proves_nothing():
    """Only WEB-NOT-004 ran, with no match (the 'correct browser version' case)."""
    rules = rulepack.load()["rules"]
    skipped = {rid for rid, r in rules.items() if r["target"] == "website" and rid != "WEB-NOT-004"}
    rep = engine.evaluate({"website": {"signals": [], "skipped": skipped}}, {"website": "https://x.test"})
    rep.setdefault("meta", {})["run_state"] = "complete"
    duties = assurance.assess(rep, ALL_YES)["duties"]
    assert not any(d["status"].startswith("Proved") for d in duties.values())
    assert not duties["N4"]["scan_clean"]  # no observations at all
    for oid in ("P1", "P2", "P5"):  # no longer driven by notice wording
        assert "WEB-NOT-004" not in next(o for o in rep["obligations"] if o["id"] == oid)["rules"]


def test_rights_keyword_not_triggered_by_unrelated_wording():
    words = yaml.safe_load((ROOT / "rulepack/dictionaries/website.yaml").read_text(encoding="utf-8"))["notice_phrases"][
        "WEB-NOT-004"
    ]
    assert not any(w in "use the correct browser version." for w in words)


def test_proof_rules_only_behavioural():
    rules = rulepack.load()["rules"]
    assert {rid for rid, r in rules.items() if r.get("proof")} == {"WEB-SEC-001", "WEB-CON-001", "WEB-CON-004"}
