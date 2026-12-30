"""The correction of December 2025, and the standards for a government body that gives a benefit (Rule 5, Second
Schedule). Made-up answers only."""

import functools
import importlib
import re

import pytest
import yaml
from starlette.testclient import TestClient

from dpdp_guard import assurance, policy, record, rulepack

DUTY = "L3"
plain = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())  # noqa: E731


@pytest.fixture(scope="module")
def pack():
    return rulepack.load()


@pytest.fixture
def client(tmp_path, monkeypatch):
    from dpdp_guard import app as app_mod
    from dpdp_guard import storage

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    importlib.reload(storage)
    importlib.reload(app_mod)
    yield TestClient(app_mod.app, base_url="http://127.0.0.1", follow_redirects=False)
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


@functools.lru_cache
def words(name):
    from pypdf import PdfReader

    return plain(" ".join(p.extract_text() or "" for p in PdfReader(rulepack.ROOT / "legal" / f"{name}.pdf").pages))


# ---------------------------------------------------------------- the correction
CORRECTED = ("of this Gazette", "given in such", "everybody corporate", "18 or 2013")


def test_the_correction_opens_and_stands_beside_the_act_and_the_rules(client):
    pdf = client.get("/legal/corrigenda.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and "gsr892e" in words("corrigenda")
    page = client.get("/controls").text
    assert "Correction of 10 December 2025: only words change. No duty and no date changes." in page
    assert all(f'href="/legal/{n}.pdf"' in page for n in ("act", "rules", "order", "corrigenda"))


def test_none_of_our_quotes_holds_a_word_that_was_corrected(pack):
    for o in pack["obligations"]:
        for w in CORRECTED:
            assert plain(w) not in plain(o["quote"]) and plain(w) in words("rules")


# ---------------------------------------------------------------- the duty
def test_the_duty_stands_in_the_pack_with_the_official_words(pack):
    (o,) = [o for o in pack["obligations"] if o["id"] == DUTY]
    assert (o["ref"], o["effective"], o["check"]) == ("s.7(b), Rule 5, Second Schedule", "2027-05-13", "manual")
    assert plain(o["quote"]) in words("rules") and len(pack["obligations"]) == 59
    assert "Rule 5(1)" in o["source"] and o["evidence_reason"]


@pytest.mark.parametrize("said, state", [({}, "unknown"), ("no", "not_applicable"), ("yes", "applies")])
def test_one_answer_decides_whether_it_applies(said, state):
    base = {"in_scope": "yes", "research_only": "no"}
    assert assurance.applicability(DUTY, {**base, **({"state_benefits": said} if said else {})})["state"] == state


def test_the_older_question_about_a_state_body_does_not_answer_it():
    base = {"in_scope": "yes", "research_only": "no", "state_or_notified": "no"}
    assert assurance.applicability(DUTY, base)["state"] == "unknown"


def test_the_profile_of_other_companies_stays_complete():
    done = {q["id"]: "no" for q in assurance.questions() if q["id"] != "state_benefits"}
    full = lambda a: assurance.assess({}, a)["coverage"]["profile_complete"]  # noqa: E731
    assert full({**done, "sector": "health"}) and not full({**done, "sector": "government"})


def test_a_page_of_the_rules_is_linked(pack):
    from dpdp_guard import report

    (o,) = [o for o in pack["obligations"] if o["id"] == DUTY]
    urls = [r["url"] for r in report.cite(o["ref"])]
    assert "/legal/act.pdf#page=6" in urls and "/legal/rules.pdf#page=25" in urls


# ---------------------------------------------------------------- the questionnaire
def standards():
    return [q for q in policy.STEP["consent"]["questions"] if DUTY in (q.get("ob") or [])]


def said(**answers):
    return {"organisation": answers}


def test_the_standards_are_asked_only_when_it_applies():
    assert len(standards()) == 6
    for q in standards():
        assert not policy.applies(q, {}, said()) and not policy.applies(q, {}, said(state_benefits="No"))
        assert policy.applies(q, {}, said(state_benefits="Yes"))


def test_what_other_questions_cover_is_linked_and_not_asked_twice(client):
    page = client.get("/controls").text
    part = page[page.index(f'<div class="req" id="{DUTY}"') :]
    part = part[: part.find('<div class="req"', 10)]
    assert all(f"/policy?step={s}" in part for s in ("consent", "security", "retention"))


def answered(**more):
    data = {q["id"]: "Yes" for q in policy.STEP["consent"]["questions"] if q["kind"] == "yn" and not q.get("extra")}
    return {**data, **more}


def result(profile):
    return next(c for c in policy.checks(profile) if c["rule_id"] == "POL-009")


@pytest.mark.parametrize("gate", [{}, {"state_benefits": "No"}, {"state_benefits": "Not sure"}])
def test_a_company_that_it_does_not_concern_keeps_its_result(gate):
    before = result({"consent": answered()})
    after = result({"consent": answered(), **said(**gate)})
    assert before["outcome"] == after["outcome"] and before["evidence"] == after["evidence"]


def test_a_missing_answer_keeps_it_open_and_a_no_is_named():
    who = said(state_benefits="Yes")
    c = result({"consent": answered(), **who})
    assert c["outcome"] == "Needs Review" and not c.get("stated") and "Second Schedule" in str(c["evidence"])
    all_yes = {q["id"]: "Yes" for q in standards()}
    c = result({"consent": answered(**all_yes), **who})
    assert c["stated"] and c["outcome"] != "Passed" and policy.STATED in str(c["evidence"])  # an answer is no proof
    c = result({"consent": answered(**{**all_yes, "benefit_told": "No"}), **who})
    assert c["outcome"] == "Failed" and "Second Schedule" in str(c["evidence"])


def test_the_questionnaire_and_the_profile_ask_once(client):
    """An answer in the questionnaire also decides whether the duty applies. "Yes" in one of the two places counts."""
    from dpdp_guard import app as app_mod
    from dpdp_guard import storage

    assert "state_benefits" not in app_mod._facts()
    storage.policy_save("organisation", {"state_benefits": "No"}, "Meera")
    assert app_mod._facts()["state_benefits"] == "no"
    storage.set_answer("state_benefits", "yes", "", "Meera")
    assert app_mod._facts()["state_benefits"] == "yes"
    storage.set_answer("state_benefits", "no", "", "Meera")
    storage.policy_save("organisation", {"state_benefits": "Yes"}, "Meera")
    assert app_mod._facts()["state_benefits"] == "yes"


def test_a_government_body_sees_the_question_first(client):
    from dpdp_guard import storage

    first = lambda: re.findall(r'<label for="(\w+)"', client.get("/setup").text)[0]  # noqa: E731
    ask = lambda: re.findall(r'name="(\w+)"', client.get("/policy?step=organisation").text)  # noqa: E731
    text = "Does a government body, or somebody for it, use this data to give a subsidy, benefit, service, certificate, licence or permit?"
    assert (
        first() == "in_scope"
        and text in client.get("/setup").text
        and text in client.get("/policy?step=organisation").text
    )
    assert ask().index("state_benefits") > ask().index("principals")
    storage.set_answer("sector", "government", "", "Meera")
    assert first() == "state_benefits"
    storage.policy_save("organisation", {"sectors": ["government"]}, "Meera")
    assert ask().index("state_benefits") < ask().index("principals")


# ---------------------------------------------------------------- older scans
def test_a_scan_of_the_older_pack_still_opens_and_nothing_is_fixed_by_the_new_version(client, tmp_path):
    import sqlite3

    from dpdp_guard import storage
    from dpdp_guard.report import run_scan

    db = tmp_path / "s.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE people(id INTEGER, email TEXT)")
    rep = run_scan(db_url=f"sqlite:///{db}")
    rep["obligations"] = [o for o in rep["obligations"] if o["id"] != DUTY]
    rep["rulepack_version"] = "1.16.2"
    storage.create_scan("a123456789", "", "", "people", scan_type="org")
    storage.update_scan("a123456789", status="done", report=rep)
    assert len(rep["obligations"]) == 58 and client.get("/scan/a123456789").status_code == 200
    assert client.get("/readiness").status_code == 200 and client.get("/history").status_code == 200

    def entry(n, pack, state):
        found = {"CODE-SEC-001": {"s": state, "v": "MAJOR", "n": 1, "w": ["a.py:1"]}}
        said = {"v": 2, "mode": "standard", "state": "complete", "short": False, "pack": pack, "tool": "", "read": {}}
        return {**said, "results": found, "id": str(n), "at": 1_800_000_000 + n, "by": "", "target": "source:s"}

    gaps = record.gaps([entry(1, "1.16.2", "fix"), entry(2, rulepack.load()["version"], "pass")])
    assert [g["status"] for g in gaps] == ["changed"]


def test_the_version_is_new_everywhere(pack):
    assert pack["version"] != "1.16.2"
    assert str(yaml.safe_load((rulepack.ROOT / "rules.yaml").read_text())["version"]) == pack["version"]
