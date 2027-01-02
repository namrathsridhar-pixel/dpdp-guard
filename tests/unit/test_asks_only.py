"""Checks that only ask a person: they never pass, never fail, and count only when they have something to ask."""

import copy
import json
import sqlite3
from pathlib import Path

import pytest

from dpdp_guard import engine, findings, points, report, rulepack
from dpdp_guard.scanners import website_rules as wr
from dpdp_guard.scanners.website import build_result

RULES = {rid: r for rid, r in rulepack.load()["rules"].items() if r.get("asks_only")}
OBS = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


def web(o, monkeypatch):
    monkeypatch.setattr(report, "scan_website", lambda *a: build_result(copy.deepcopy(o), "fixture"))
    return report.run_scan(site_url="https://acme.example/")


def test_seventeen_checks_only_ask():
    assert len(RULES) == 17 and all(r["confidence"] == "Possible" for r in RULES.values())
    words = findings.words()["rules"]
    for rid in RULES:
        assert all(words[rid].get(k) for k in ("pick", "good", "check", "gap", "say", "why", "fix", "steps")), rid


def test_a_clean_website_stays_clean_and_says_what_was_looked_for(monkeypatch):
    r = web(OBS, monkeypatch)
    p = points.compute(r)
    mine = [i for i in p["checks"] if i["rule_id"] in RULES]
    assert len(mine) == 5 and {(i["state"], i["points"], i["how"]) for i in mine} == {
        ("excluded", 0, "Nothing seen to ask about")
    }
    s = findings.build(r, p)
    assert s["clean"] and len(s["quiet"]) == 5 and not [x for x in s["good"] if x in {q["text"] for q in s["quiet"]}]
    assert "Also looked for, and not seen (5)" in report.render_html(r, "w1")


def test_something_to_ask_is_counted(monkeypatch):
    o = copy.deepcopy(OBS)
    o["notice_docs"][0]["scriptless_chars"] = 0
    p = points.compute(web(o, monkeypatch))
    assert [i["rule_id"] for i in p["reviews"]] == ["WEB-NOT-015"] and p["score"] == 99


def test_what_could_not_be_checked_stays_open(monkeypatch):
    o = copy.deepcopy(OBS)
    del o["notice_docs"][0]["scriptless_chars"]
    p = points.compute(web(o, monkeypatch))
    assert [i["rule_id"] for i in p["untested"]] == ["WEB-NOT-015"]


@pytest.mark.parametrize("target,rid", [("repo", "CODE-SEC-011"), ("database", "DB-INV-004")])
def test_a_check_left_out_by_the_user_is_never_called_not_seen(target, rid):
    res = {"signals": [], "skipped": [], "unproven": {rid: "Nothing."}, "nothing_to_ask": [rid], "left_out": [rid]}
    c = engine.evaluate({target: res})["checks"][rid]
    assert c["outcome"] == "Not Tested" and "nothing_to_ask" not in c and "Left out by you" in c["evidence"][0]


def test_code_with_an_open_question_stays_open(tmp_path):
    (tmp_path / "q.tf").write_text('resource "aws_sqs_queue" "jobs" {\n  name = "jobs"\n}\n')
    c = report.run_scan(repo_url=str(tmp_path), allow_local=True)["checks"]
    assert "Could not confirm" in c["CODE-SEC-011"]["evidence"][0] and "nothing_to_ask" not in c["CODE-SEC-011"]
    assert c["CODE-TP-003"]["nothing_to_ask"] and c["CODE-XB-001"]["nothing_to_ask"]


def test_a_library_is_not_asked_about_consent(tmp_path):
    (tmp_path / "setup.py").write_text("from setuptools import setup\nsetup(name='acme')\n")
    (tmp_path / "acme").mkdir()
    (tmp_path / "acme/customer.py").write_text("class Customer:\n    def create(self, email):\n        return email\n")
    r = report.run_scan(repo_url=str(tmp_path), allow_local=True)
    if r["stats"]["repo"]["repo_kind"]["kind"] == "library":
        assert r["checks"]["CODE-CON-003"]["outcome"] == "Not Applicable"


def test_a_database_with_care_data_asks_and_one_without_is_quiet(tmp_path):
    out = {}
    for name, extra in (("plain", "city text"), ("care", "caste text")):
        c = sqlite3.connect(tmp_path / f"{name}.db")
        c.execute(f"create table students(id integer primary key, full_name text, email text, {extra})")
        c.executemany(
            "insert into students values(?,?,?,?)", [(i, "Asha Verma", f"a{i}@example.in", "x") for i in range(40)]
        )
        c.commit()
        out[name] = report.run_scan(db_url=f"sqlite:///{tmp_path / f'{name}.db'}")["checks"]["DB-INV-004"]
    assert out["plain"]["nothing_to_ask"] and out["plain"]["outcome"] == "Not Tested"
    assert out["care"]["outcome"] == "Needs Review"


def test_the_website_marks_only_silence_as_quiet():
    o = copy.deepcopy(OBS)
    o["pages"][0]["error_reporting"] = [{"tool": "LogRocket", "read": False}]
    row = wr.evaluate(o)["rules"]["WEB-SEC-003"]["instances"][0]
    assert row["applicability"] == "applies" and "could not be read" in row["observed"]
