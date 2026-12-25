"""The journey of a kind of data and what is new, from real scans of made-up code and a made-up database."""

import copy
import json
import sqlite3

import pytest

from bench.corpus import aadhaar
from dpdp_guard import journey
from dpdp_guard.report import run_scan

CODE = """import logging, requests
from flask import Flask, request
app = Flask(__name__)
log = logging.getLogger(__name__)
@app.post("/signup")
def signup():
    phone = request.form["phone"]
    aadhaar_no = request.form["aadhaar_no"]
    log.info("new user %s", phone)
    requests.post("https://api.sms.example/send", json={"to": phone})
    db.execute("INSERT INTO people(phone, aadhaar_no) VALUES(?, ?)", (phone, aadhaar_no))
    return "ok"
"""


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    import random

    d, rng = tmp_path_factory.mktemp("j"), random.Random(5)
    (d / "app").mkdir()
    (d / "app" / "app.py").write_text(CODE, encoding="utf-8")
    values = [aadhaar(rng).replace(" ", "") for _ in range(30)]
    c = sqlite3.connect(d / "s.db")
    c.execute(
        "CREATE TABLE people(id INTEGER PRIMARY KEY, full_name TEXT, phone TEXT, aadhaar_no TEXT, created_at TEXT)"
    )
    c.executemany(
        "INSERT INTO people VALUES(?,?,?,?,?)",
        [(i, "Asha Verma", f"98{i:08d}", v, "2026-01-01") for i, v in enumerate(values)],
    )
    c.commit()
    code = run_scan(repo_url=str(d / "app"), allow_local=True)
    db = run_scan(db_url=f"sqlite:///{d / 's.db'}")
    (d / "files").mkdir()
    lines = [f"Asha Verma,98{i:08d},{v}" for i, v in enumerate(values)]
    (d / "files" / "export.csv").write_text("\n".join(["name,mobile,aadhaar", *lines]) + "\n", encoding="utf-8")
    files = run_scan(files=(str(d / "files"), "Office"))
    web = copy.deepcopy(code)
    web["inventory"] = {
        "website": {"forms": [{"url": "https://shop.example/join?x=1", "types": ["PHONE"]}], "trackers": []}
    }
    return {"code": code, "db": db, "web": web, "files": files, "values": values}


def entries(reports, *names):
    return [{"source": {"id": n, "name": n}, "scan": {"id": n}, "report": reports[n]} for n in names]


def step(J, type_, key):
    t = next(t for t in J["types"] if t["key"] == type_)
    return next(s for s in t["steps"] if s["key"] == key)


def test_one_kind_of_data_is_followed_through_all_places(reports):
    J = journey.journeys(entries(reports, "web", "code", "db"))
    assert [s["key"] for s in J["types"][0]["steps"]] == ["form", "code", "log", "sent", "database", "files"]
    assert step(J, "PHONE", "form")["stops"][0]["at"].endswith("/join")
    assert step(J, "PHONE", "code")["stops"][0]["at"] == "app.py"
    assert step(J, "PHONE", "log")["state"] == "check" and step(J, "PHONE", "log")["stops"][0]["at"] == "app.py:9"
    assert step(J, "PHONE", "sent")["stops"][0]["at"] == "app.py:10"
    assert step(J, "PHONE", "database")["stops"][0]["at"] == "people.phone"


def test_the_worst_comes_first_and_agrees_with_the_result_page(reports):
    J = journey.journeys(entries(reports, "code", "db"))
    assert J["types"][0]["key"] == "AADHAAR" and J["types"][0]["fix"] == 1
    assert step(J, "AADHAAR", "database")["state"] == "fix"
    assert reports["db"]["checks"]["DB-SEC-001"]["outcome"] == "Failed"


def test_what_nobody_looked_at_is_never_called_empty(reports):
    J = journey.journeys(entries(reports, "db"))
    assert {k: step(J, "PHONE", k)["state"] for k in ("form", "code", "log", "sent", "files")} == dict.fromkeys(
        ("form", "code", "log", "sent", "files"), "unseen"
    )
    J = journey.journeys(entries(reports, "code", "db"))
    assert step(J, "AADHAAR", "log")["state"] == "none"  # the code was read to its end: nothing there


@pytest.mark.parametrize("cut", ["quick", "stopped"])
def test_a_scan_that_read_a_part_does_not_say_not_found(reports, cut):
    part = copy.deepcopy(reports["code"])
    if cut == "quick":
        part["meta"]["scan_mode"] = "quick"
    else:
        part["meta"]["run_state"] = "partial"
    J = journey.journeys(entries({"code": part}, "code"))
    assert step(J, "AADHAAR", "log")["state"] == "part"
    J = journey.journeys(entries({"code": part, "whole": reports["code"]}, "code", "whole"))
    assert step(J, "AADHAAR", "log")["state"] == "none"  # another source of this kind was read to its end


def test_no_value_and_no_password_is_in_a_journey(reports):
    said = json.dumps([journey.journeys(entries(reports, "code", "db")), journey.news(reports["db"], reports["db"])])
    assert not [v for v in reports["values"] if v in said]
    r = copy.deepcopy(reports["code"])
    r["inventory"]["repo"]["pii_fields"].append({"category": "CREDENTIAL", "files": ["a.py"], "fields": ["pw"]})
    assert "CREDENTIAL" not in json.dumps(journey.journeys(entries({"code": r}, "code")))


# ---------------------------------------------------------------- what is new
def with_column(report, name="alt_phone", **more):
    r = copy.deepcopy(report)
    table = r["inventory"]["database"]["tables"][0]
    table["columns"].append({"name": name, "category": "PHONE", "values": {}, "protection": None} | more)
    r["inventory"]["database"]["columns"].append({"table": table["name"], "column": name})
    return r


def test_a_new_column_is_news_and_the_same_scan_is_not(reports):
    assert journey.news(reports["db"], reports["db"])["count"] == 0
    N = journey.news(reports["db"], with_column(reports["db"]))
    assert [(x["what"], x["places"], x["sample"]) for x in N["new"]] == [("Phone number", ["people.alt_phone"], False)]
    N = journey.news(with_column(reports["db"]), reports["db"])
    assert N["count"] == 0 and N["gone"][0]["places"] == ["people.alt_phone"]


def test_a_rare_value_in_an_old_column_says_that_a_sample_is_random(reports):
    before = with_column(reports["db"], "remarks", category=None)
    now = with_column(reports["db"], "remarks", category=None, values={"PAN": {}})
    assert [(x["what"], x["sample"]) for x in journey.news(before, now)["new"]] == [("PAN", True)]


def test_a_new_company_is_news(reports):
    now = copy.deepcopy(reports["web"])
    now["inventory"]["website"]["trackers"] = [{"name": "Meta Pixel", "host": "connect.facebook.net"}]
    assert [x["what"] for x in journey.news(reports["web"], now)["new"]] == ["Meta Pixel"]


def test_code_that_only_moved_is_no_news(reports):
    now = copy.deepcopy(reports["code"])
    for f in now["inventory"]["repo"]["flows"]:
        f["line"] += 7
    assert journey.news(reports["code"], now)["count"] == 0


@pytest.mark.parametrize("change", ["mode", "stopped", "rules"])
def test_scans_that_differ_are_not_compared(reports, change):
    """A scan that saw less would otherwise show data as gone, and one that saw more would show old data as new."""
    now = with_column(reports["db"])
    if change == "mode":
        now["meta"]["scan_mode"] = "quick"
    elif change == "stopped":
        now["meta"]["run_state"] = "partial"
    else:
        now["rulepack_version"] = "0.0.1"
    N = journey.news(reports["db"], now)
    assert N["why_not"] and not N["new"] and not N["gone"]


def test_the_first_scan_has_nothing_to_compare(reports):
    assert journey.news(None, reports["db"]) == {"first": True, "why_not": "", "new": [], "gone": [], "count": 0}


def test_the_journey_and_the_result_page_never_disagree(reports):
    """Each open place about a type is open in the journey with the same word, and nothing else is."""
    from dpdp_guard import places

    n = 0
    for name in ("code", "db", "files"):
        said = {(p["key"], p["type"]): p["state"] for p in journey.places(reports[name]) if p["key"]}
        listed = {
            (p["key"], t): p["status"] for b in places.builds(reports[name]) for p in b["places"] for t in p["types"]
        }
        shown = {k: v for k, v in listed.items() if k[1] != "CREDENTIAL"}
        assert {k: v for k, v in said.items() if k in shown} == shown
        n += len(shown)
    assert n >= 5  # among them a column whose type somebody must confirm
