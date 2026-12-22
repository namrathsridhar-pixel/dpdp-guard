"""You said, we found: an answer is only ever as strong as the check behind it."""

from dpdp_guard import claims, findings, policy, rulepack


def pts(**state):
    g = {"todo": [], "passed": [], "untested": []}
    for rid, s in state.items():
        group = {"done": "passed", "untested": "untested"}.get(s, "todo")
        g[group].append({"rule_id": rid.replace("_", "-"), "state": s})
    return g


def said(profile, **state):
    c = claims.compare({"answers": claims.answers(profile), "inventory": {}}, pts(**state))
    return {(r["said"], r["status"]) for r in c["rows"]}, c


ENC = {"security": {"encryption": "Yes"}}
WORDS = "Personal data is encrypted, masked or tokenised"


def test_every_claim_names_a_real_question_and_real_checks():
    rules, worded = rulepack.load()["rules"], findings.words()["rules"]
    for section, q, _, against, support in claims.CLAIMS:
        assert any(x["id"] == q and x["kind"] == "yn" for x in policy.questions(section)), q
        assert set(support) <= set(against), q
        for r in against:
            assert r in rules and worded[r].get("gap") and worded[r].get("good"), r


def test_clear_evidence_does_not_match_and_a_sign_is_only_to_check():
    assert said(ENC, DB_SEC_001="fix", DB_SEC_002="review")[0] == {(WORDS, "mismatch")}
    assert said(ENC, DB_SEC_001="done", DB_SEC_002="review", DB_SEC_003="done")[0] == {(WORDS, "check")}


def test_supported_needs_every_check_that_speaks_for_it():
    assert said(ENC, DB_SEC_001="done", DB_SEC_003="done")[0] == {(WORDS, "supported")}
    rows, c = said(ENC, DB_SEC_001="done", DB_SEC_003="untested")
    assert not rows and c["word_only"] == 1
    assert not said(ENC, CODE_SEC_001="done")[0]  # clean source code says nothing about the database


def test_an_honest_no_is_not_a_claim():
    assert (
        claims.compare({"answers": claims.answers({"security": {"encryption": "No"}})}, pts(DB_SEC_001="fix")) is None
    )


def test_child_data_against_no_children():
    p = {"children": {"processes_children": "No"}}
    r = {
        "answers": claims.answers(p),
        "inventory": {"repo": {"pii_fields": [{"category": "CHILD", "files": ["a.py"]}]}},
    }
    assert [x["status"] for x in claims.compare(r, pts())["rows"]] == ["check"]
    assert not claims.compare({**r, "inventory": {}}, pts())["rows"]


def test_only_the_claims_are_kept_never_a_name_or_an_address():
    a = claims.answers({"contacts": {"published": "Yes", "dpo_name": "Priya", "dpo_email": "dpo@example.in"}, **ENC})
    assert a == {"made": ["security.encryption", "contacts.published"], "total": 2}
