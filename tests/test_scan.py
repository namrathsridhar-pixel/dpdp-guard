import json
from pathlib import Path

from dpdp_guard import engine
from dpdp_guard.report import public_json
from dpdp_guard.scanners.repo import scan_repo

ROOT = Path(__file__).resolve().parents[1]


def test_obligation_register():
    from dpdp_guard import rulepack

    rp = rulepack.load()
    ids = {o["id"] for o in rp["obligations"]}
    assert len(ids) == 52
    for r in rp["rules"].values():  # every rule cites a clause and valid obligations (constitution 2)
        assert r["ref"] and set(r["obligations"]) <= ids


def test_sample_app_ac1():
    res = scan_repo(str(ROOT / "demo/sample-app"), allow_local=True)
    rules = {s["rule_id"] for s in res["signals"]}
    expected = {
        "CODE-SEC-001",
        "CODE-SEC-002",
        "CODE-SEC-004",
        "CODE-SEC-005",
        "CODE-SEC-006",
        "CODE-SEC-007",
        "CODE-CON-001",
        "CODE-CON-002",
        "CODE-RET-001",
        "CODE-DPR-001",
        "CODE-DPR-002",
        "CODE-DPR-003",
        "CODE-DPR-004",
        "CODE-CHD-001",
        "CODE-CHD-002",
        "CODE-TP-001",
    }
    assert expected <= rules
    report = engine.evaluate({"repo": res})
    assert (
        report["score"] is not None or report["assessment_snapshot"]["limited"]
    )  # decision 2: withheld below 80% coverage
    # AC-4: no raw identifiers in output
    blob = json.dumps(public_json({"findings": report["findings"], "inventory": {}}), default=list)
    assert "4987 5632 1010" not in blob and "ABCPE1234F" not in blob


def test_every_notice_phrase_set_has_a_rule():
    from dpdp_guard import rulepack

    rp = rulepack.load()
    assert set(rp["website"]["notice_phrases"]) <= set(rp["rules"])
