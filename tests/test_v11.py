import json
from datetime import date
from pathlib import Path

from dpdp_guard import engine
from dpdp_guard.report import gate, to_sarif
from dpdp_guard.scanners.repo import scan_repo

ROOT = Path(__file__).resolve().parents[1]


def _sample():
    return {"repo": scan_repo(str(ROOT / "demo/sample-app"), allow_local=True)}


def test_risk_summary_topfixes_countdown():
    r = engine.evaluate(_sample(), {"repo": "demo/sample-app"}, today=date(2026, 12, 17))
    assert r["risk"] in ("HIGH", "CRITICAL")
    assert r["top_fixes"] and all(r["rule_status"][x["rule_id"]] == "FAIL" for x in r["top_fixes"])
    assert r["rule_status"]["CODE-CHD-002"] == "REVIEW"
    assert "CODE-CHD-002" not in {x["rule_id"] for x in r["top_fixes"]}
    assert r["effective"]["date"] == "2027-05-13" and r["effective"]["days_left"] == 147
    assert any("days" in s for s in r["summary"])


def test_suppression_and_comparison():
    res = _sample()
    first = engine.evaluate(res, {"repo": "x"})
    target = next(f for f in first["findings"] if f["rule_id"] == "CODE-SEC-004")
    second = engine.evaluate(res, {"repo": "x"}, suppressed={target["fingerprint"]: {"reason": "test"}})
    assert target["fingerprint"] not in {f["fingerprint"] for f in second["findings"]}
    assert second["suppressed"][0]["suppression_reason"] == "test"
    cmp = engine.compare(second, first)
    assert cmp["fixed"] == [] and len(cmp["excluded"]) == 1 and cmp["new"] == []  # an exclusion is not a fix


def test_sarif_and_gate():
    r = engine.evaluate(_sample(), {"repo": "x"})
    s = to_sarif(r)
    assert s["version"] == "2.1.0" and s["runs"][0]["results"]
    assert all(res["ruleId"] for res in s["runs"][0]["results"])
    json.dumps(s)
    assert gate(r, "CRITICAL") and not gate({"findings": []}, "MINOR")


def test_multiline_log():
    res = scan_repo(str(ROOT / "demo/sample-app"), allow_local=True)
    assert any(
        s["rule_id"] == "CODE-SEC-002" and "PHONE" in s["evidence"]["categories"] and s["evidence"]["line"] == 32
        for s in res["signals"]
    )
