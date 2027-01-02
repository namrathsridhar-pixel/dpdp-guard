"""The Summary and the page of one finding: plain words for every check, the right page of the law, and never a claim
the scan cannot support."""

import re

import pytest

from dpdp_guard import findings, joined, policy, register, rulepack, scope

RULES = rulepack.load()["rules"]
WORDS = findings.words()["rules"]
COUNTED = {rid for rid, r in RULES.items() if r["severity"] != "INFO"}


def test_every_check_that_can_need_work_has_plain_words():
    every = COUNTED | set(policy.CHECKS) | set(register.CHECKS) | set(joined.CHECKS)
    assert set(WORDS) == every
    for rid, w in WORDS.items():
        assert w.get("gap") and w.get("say") and w.get("good"), rid
        if rid in RULES:
            assert w.get("check") and w.get("why") and w.get("fix") and w.get("pick"), rid


def test_the_words_never_overclaim():
    text = (findings.Path(findings.__file__).parent / "plain.yaml").read_text(encoding="utf-8")
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"\bcomplian|\bcertif|\bcrore\b|\bpenalt|\bfine of\b|₹|\bscore\b", text, re.I)


@pytest.mark.parametrize("rid", sorted(WORDS))
def test_every_finding_shows_one_provision_with_its_page(rid):
    refs = (policy.CHECKS.get(rid) or register.CHECKS.get(rid) or joined.CHECKS.get(rid) or {}).get("ref", [])
    law = findings.law(rid, refs)
    assert law and law["url"].endswith(f"#page={law['page']}") and law["short"] in law["name"]
    if RULES.get(rid, {}).get("obligations"):
        assert law["quote"], rid  # a check that rests on a duty always quotes it


def test_quotes_stand_on_the_page_the_link_opens():
    from pypdf import PdfReader

    squash = lambda t: re.sub(r"[^a-z]", "", t.lower())
    pages = {
        d: [squash(p.extract_text() or "") for p in PdfReader(rulepack.ROOT / "legal" / f"{d}.pdf").pages]
        for d in ("act", "rules")
    }
    wrong = []
    for rid in sorted(COUNTED):
        law = findings.law(rid)
        text = pages["act" if "Act" in law["doc"] else "rules"]
        parts = [squash(x) for x in re.split(r"…|\.\.\.", law["quote"])]
        at = [n + 1 for n, t in enumerate(text) for x in parts if len(x) > 25 and x[:45] in t]
        if at and min(abs(n - law["page"]) for n in at) > 1:  # a sentence may start or end on the page beside it
            wrong.append((rid, law["name"], law["page"], at))
    assert not wrong


def item(rid, state, section="website"):
    return {"rule_id": rid, "state": state, "severity": "MAJOR", "section": section, "issue": rid, "title": rid} | {
        "reason": "",
        "remediation": "",
        "ref": ["s.6(1)"],
        "evidence": [],
    }


def summary(*todo, passed=(), left_out=()):
    pts = {"todo": list(todo), "passed": list(passed), "untested": [t for t in todo if t["state"] == "untested"]}
    pts["criteria"] = {
        "criteria": [{"key": "consent", "label": "Consent"}, {"key": "notice", "label": "Privacy notice"}]
    }
    report = {"inventory": {"website": {"x": 1}}, "meta": {"left_out": list(left_out)}, "findings": []}
    return findings.build(report, pts)


def test_a_gap_is_claimed_only_on_clear_evidence():
    s = summary(item("WEB-CON-001", "review"))
    assert s["title"] == "1 possible gap in consent" and "cannot be certain" in s["sub"]
    assert s["items"][0]["gap"] == WORDS["WEB-CON-001"]["maybe"]["gap"]  # never "Trackers load before people choose"
    s = summary(item("WEB-CON-001", "fix"))
    assert s["title"] == "1 gap to fix in consent" and s["items"][0]["gap"] == "Trackers load before people choose"


def test_clear_gaps_come_first_and_are_counted_apart():
    s = summary(item("WEB-CON-005", "review"), item("WEB-CON-001", "fix"), item("WEB-CON-002", "fix"))
    assert [i["rule_id"] for i in s["items"]] == ["WEB-CON-001", "WEB-CON-002", "WEB-CON-005"]
    assert s["title"] == "2 gaps to fix, 1 to check"


def test_policy_answers_are_listed_apart_and_never_counted_as_found_by_the_scan():
    s = summary(
        item("POL-003", "review", "register"), item("POL-001", "fix", "register"), item("WEB-CON-005", "review")
    )
    assert [(i["rule_id"], i["policy"]) for i in s["items"]] == [("WEB-CON-005", False), ("POL-001", True)]
    assert s["title"] == "1 possible gap in consent" and s["policy_open"] == 1
    ok = [{"rule_id": "WEB-SEC-001", "title": "x"}, {"rule_id": "POL-011", "title": "y"}]
    only = summary(item("POL-001", "fix", "register"), passed=ok)
    assert only["good"] == [WORDS["WEB-SEC-001"]["good"]] and only["policy_ok"] == 1  # an answer is not evidence
    assert only["title"] == "No problem found in the 1 check we ran" and len(only["items"]) == 1


def test_no_gaps_is_never_called_ready():
    ok = [{"rule_id": r, "title": r} for r in ("WEB-SEC-001", "WEB-CON-002")]
    s = summary(passed=ok)
    assert s["title"] == "No problem found in the 2 checks we ran" and s["clean"]
    assert s["sub"] == "A clean scan is a good sign, not proof."
    part = summary(item("WEB-CON-003", "untested"), passed=ok)  # "all" only when every check ran
    assert part["title"] == "2 checks passed, 1 not checked" and not part["clean"]
    left = summary(item("WEB-CON-003", "untested"), passed=ok, left_out=["WEB-CON-003"])
    assert left["title"] == "2 checks passed, 1 not checked" and not left["clean"]
    assert summary()["title"] == "Nothing could be checked" and not summary()["clean"]
    for x in (s, part, left):
        assert not re.search(r"complian|ready|safe|secure", x["title"] + x["sub"], re.I)


def test_a_clean_result_says_how_much_was_looked_at():
    look = lambda **r: findings._looked_at(r)
    assert look(stats={"database": {"tables_scanned": 8, "values_sampled": 3200}}) == (
        "We looked at 8 tables and a sample of 3,200 values. "
    )
    assert look(inventory={"website": {"scope": {"inspected": 1}}}) == "We looked at 1 page. "
    assert look(stats={"repo": {"files_scanned": 1240}}) == "We looked at 1,240 files. " and look() == ""


def test_a_check_left_out_is_named_as_left_out():
    s = summary(item("WEB-SEC-001", "untested"), item("WEB-CON-003", "untested"), left_out=["WEB-SEC-001"])
    assert s["left_out"] == [WORDS["WEB-SEC-001"]["check"]] and s["unseen"] == [WORDS["WEB-CON-003"]["check"]]


# ---------------------------------------------------------------- what to check (scope.py)
@pytest.mark.parametrize("kind", ["website", "repo", "database"])
def test_the_start_screen_offers_every_counted_check_once(kind):
    shown = [c["id"] for g in scope.groups(kind) for c in g["checks"]]
    assert sorted(shown) == sorted(rid for rid in COUNTED if RULES[rid]["target"] == kind)
    assert all(g["ask"].endswith("?") for g in scope.groups(kind))


def test_the_start_screen_names_everything_a_scan_looks_at():
    from dpdp_guard import datatypes

    info = {rid for rid, r in RULES.items() if r["severity"] == "INFO"}
    assert set(findings.words()["info"]) == info
    assert sum(len(scope.information(k)) for k in ("website", "repo", "database")) == len(info)
    shown = [t for g in scope.looked_for() for t in g["types"]]
    assert sorted(shown) == sorted(x["label"] for x in datatypes.catalogue()) and "Name" in shown


def test_pages_left_out_are_named_and_hold_back_only_the_release_decision():
    from dpdp_guard import points

    seen = {"attempted": 33, "omitted": ["x"] * 57, "time_cut": 17}
    report = {"website": {"observations": {"scope": seen}}}
    assert findings._unread(report) == [
        "17 pages that did not fit in the time limit",
        "40 more pages on this website, beyond the 33 this scan reads",
    ]
    done = [points.control("WEB-SEC-001", "website", "Passed", "MAJOR", evidence=["x"])]
    assert points.assess_controls(done, unread_pages=0)["gate"]["status"] == "Pass"
    held = points.assess_controls(done, unread_pages=17)
    assert held["gate"]["status"] == "Insufficient evidence" and held["score"] is not None


def test_left_out_needs_one_check_and_ignores_unknown_ones():
    with pytest.raises(ValueError):
        scope.left_out("website", [])
    with pytest.raises(ValueError):
        scope.left_out("website", ["DB-SEC-001", "<script>"])
    off = scope.left_out("website", ["WEB-NOT-001", "nonsense"])
    assert "WEB-NOT-001" not in off and len(off) == len(scope.checks("website")) - 1
    assert scope.left_out("website", scope.checks("website")) == []


def test_a_left_out_check_is_not_tested_whatever_the_scan_saw():
    from dpdp_guard import engine

    seen = {
        "rule_id": "DB-SEC-001",
        "evidence": {"table": "t", "column": "c", "snippet": "x"},
        "confidence": "Confirmed",
    }
    scan = lambda: {"database": {"signals": [dict(seen)], "executed": {"DB-SEC-003": "ran"}}}
    assert engine.evaluate(scan(), {"database": "d"})["checks"]["DB-SEC-001"]["outcome"] == "Failed"
    res = scan()
    scope.apply(res, ["DB-SEC-001", "DB-SEC-003"])
    ev = engine.evaluate(res, {"database": "d"})
    for rid in ("DB-SEC-001", "DB-SEC-003"):  # one would have failed, the other passed
        assert ev["checks"][rid]["outcome"] == "Not Tested"
        assert ev["checks"][rid]["evidence"] == [scope.TEXT]
    assert not ev["findings"]
