"""The records of the demo company (demo_company.py): complete where they should be, open where the story needs it, every
day counted from today, and every gap between the records and the systems found by a real scan."""

import re
import time
from datetime import date, timedelta

import pytest
from helpers import as_user, member

from dpdp_guard import activities, demo, demo_company, demo_data, notices, register, storage, topics, vendors

DAY = 86400


@pytest.fixture
def company(env, monkeypatch):
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    made = demo.seed_records(env[2], lambda line: None)
    return made["sources"]


def scan(sid: str, folder, at: float = 0.0) -> dict:
    """A real scan of a folder, stored for this system."""
    import sys

    src = storage.get_source(sid)
    demo._run(storage, sys.modules["dpdp_guard.app"], src, "run", when=at or time.time(), repo=str(folder))


def asked(name: str) -> list[dict]:
    from dpdp_guard import issues

    sid = next(s["id"] for s in storage.list_sources() if s["name"] == name)
    return [i for i in issues.every("default") if i["life"] in issues.OPEN and i.get("source_id") == sid]


# ---------------------------------------------------------------- the register
def test_six_activities_each_with_its_systems(company):
    acts = {a["name"]: a for a in activities.every()}
    assert set(acts) == {
        "Enrol learners", "Take course payments", "Send course updates", "Answer questions", "Issue certificates", "Pay staff",
    }  # fmt: skip
    names = {s["id"]: s["name"] for s in storage.list_sources()}
    systems = {names[s] for s in acts["Enrol learners"]["systems"]}
    assert systems >= {"Learner app", "Learner API", "Academy database (reporting copy)"}
    for a in acts.values():
        assert a["systems"] or a["nowhere"], a["name"]
        assert activities.to_explain(a) == [], a["name"]
    assert {n: activities.missing(a) for n, a in acts.items() if activities.missing(a)} == {
        "Issue certificates": ["How long is missing"]  # open on purpose
    }


def test_the_school_teaches_adults_only(company):
    profile = storage.policy_get()["profile"]
    assert profile["people"] == ["customers", "employees"]
    for a in activities.every():
        assert not {"children", "guardian"} & set(a["people"]) and "CHILD" not in {d["category"] for d in a["data"]}
    assert "children" not in topics.every()


def test_one_contract_ends_in_20_days_and_one_is_missing(company):
    open_ = {v["name"]: vendors.missing(v) for v in vendors.every() if vendors.missing(v)}
    assert open_ == {"Dakvani Mail": ["Contract ends in 20 days"], "Sahayo Helpdesk": ["No contract"]}
    assert len(vendors.every()) == 6


def test_one_notice_in_two_versions_and_its_text_is_read(company):
    new, old = sorted(notices.every(), key=lambda n: n["valid_from"], reverse=True)
    assert new["name"] == old["name"] and [new["version"], old["version"]] == ["Version 2", "Version 1"]
    states = lambda n: {p["id"]: p["state"] for p in notices.shown(n)}
    assert set(states(new).values()) == {"found"}  # the words of the website after the fix
    assert states(old)["WEB-NOT-003"] == "missing" and states(old)["WEB-NOT-005"] == "missing"
    assert [n["id"] for n in notices.valid()] == [new["id"]]
    assert {a["notice"] for a in activities.every() if activities.by_consent(a)} == {new["id"]}


def test_the_policies_are_facts_and_not_the_older_steps(company):
    assert set(topics.every()) == {"requests", "consent", "security", "breach", "deleting"}
    assert [r[0] for r in storage.db().execute("SELECT section FROM policy_profile").fetchall()] == ["profile"]
    facts = topics.every()["requests"]["facts"]
    assert facts["contact_name"]["v"] == "Priya Menon" and facts["nominate"]["pick"] == "not"


def test_every_fact_would_be_accepted_by_its_own_form(company):
    """The demo writes past the form, so its answers go through the reader of the form here."""
    from starlette.datastructures import FormData

    systems = storage.list_sources()
    for given in demo_company.company_policies(company).values():
        form = {}
        for fid, x in given.items():
            if fid == "deletes":
                for sid, how in x["v"].items():
                    form |= {f"how-{sid}": how["how"]} | ({f"on-{sid}": how["on"]} if "on" in how else {})
                continue
            form[fid] = x.get("pick") or x["v"]
            if x.get("who"):
                form[f"{fid}-who"] = x["who"]
        pairs = [(k, str(v)) for k, vs in form.items() for v in (vs if isinstance(vs, list) else [vs])]
        for fid, x in given.items():
            f = topics.FIELD[fid]
            if x.get("pick"):
                assert x["pick"] in f["picks"] or f["kind"] == "way", fid
                continue
            got, wrong = (topics._systems if fid == "deletes" else lambda form, s, f=f: topics._one(f, form, s))(
                FormData(pairs), systems
            )
            assert not wrong, (fid, wrong)
            assert got["v"] == x["v"], fid


# ---------------------------------------------------------------- every day is counted from today
def test_every_day_is_counted_from_today(company):
    """A demo of next year must not say that its contracts ended long ago."""
    today = date.today()
    v = {x["name"]: x for x in vendors.every()}
    assert v["Dakvani Mail"]["ends_on"] == (today + timedelta(days=20)).isoformat()
    assert all(x["signed_on"] < today.isoformat() < x["ends_on"] for x in v.values() if x["contract"] == "signed")
    days = re.findall(r"20\d\d-\d\d-\d\d", str([topics.every(), storage.policy_get()["profile"], notices.every()]))
    assert days and all(today - timedelta(days=440) <= date.fromisoformat(d) <= today for d in days)
    import inspect

    fixed = r"\b20[23]\d\b|20\d\d-\d\d"
    law = "Companies Act 2013"
    assert not re.findall(fixed, inspect.getsource(demo_company).replace(law, ""))
    assert not re.findall(fixed, inspect.getsource(demo.write_database))


def test_the_database_holds_the_same_ages_on_every_day(tmp_path):
    import sqlite3
    from contextlib import closing

    path = demo.write_database(tmp_path / "x.db", n=50)
    with closing(sqlite3.connect(path)) as c:
        (sent,), (taken_back,) = (
            c.execute("SELECT MIN(scheduled_at) FROM notification_queue").fetchone(),
            c.execute("SELECT MIN(withdrawn_at) FROM consent_records").fetchone(),
        )
    assert taken_back < sent < date.today().isoformat()
    assert date.fromisoformat(sent) == date.today() - timedelta(days=548)


# ---------------------------------------------------------------- requests, and the breach exercise
def test_two_requests_with_days_and_one_closed_breach_exercise(company):
    cases = {c["type"]: storage.get_case(c["id"]) for c in storage.list_cases()}
    assert set(cases) == {"rights_access", "rights_correction", "breach"}
    now = time.time()
    see, correct, breach = cases["rights_access"], cases["rights_correction"], cases["breach"]
    assert (
        round((see["due_at"] - now) / DAY) == 6 and round((correct["due_at"] - now) / DAY) == 24
    )  # 30 days, own promise
    assert see["status"] == correct["status"] == "open" and see["data"]["own_days"] == 30
    assert breach["status"] == "closed" and "Exercise" in breach["title"]
    assert breach["closed_at"] < breach["due_at"] and breach["closed_at"] - breach["aware_at"] < 72 * 3600
    for c in cases.values():
        at = [e["at"] for e in c["events"]]
        assert at == sorted(at) and at[0] == c["opened_at"] and at[-1] <= now, c["title"]
    assert [e["kind"] for e in breach["events"]][-1] == "closed"
    day = topics.every()["breach"]["facts"]["plan_tested"]["v"]
    assert date.fromtimestamp(breach["opened_at"]).isoformat() == day
    from dpdp_guard import dates

    plan = storage.get_evidence(next(e["id"] for e in storage.list_evidence() if e["title"] == demo.DOCUMENT[0]))
    assert dates.day(day) in bytes(plan["content"]).decode()


# ---------------------------------------------------------------- the records beside the systems, from real scans
def test_the_scan_of_the_database_finds_data_that_no_activity_names(company):
    import sys

    from dpdp_guard import issues

    src = storage.get_source(company[4])
    url = f"sqlite:///{demo.data_dir() / 'academy-reporting.db'}"
    demo._run(storage, sys.modules["dpdp_guard.app"], src, "run", when=time.time(), db_url=url)
    found = {i["title"]: i["lead"] for i in issues.every("default") if i["life"] in issues.OPEN}
    assert found["Device / online identifier was found, but it is not in your records"] == "REG-001"
    assert not [t for t, rid in found.items() if rid == "REG-001" and not t.startswith("Device")]


@pytest.mark.parametrize("version", [1, 2, 3])
def test_the_app_asks_about_the_record_of_consent_in_the_learner_api(company, tmp_path, version):
    """Priya answers it in the video, so nobody has answered it yet."""
    scan(company[3], demo.write_api(tmp_path / "api"))
    scan(company[2], demo.write_repo(tmp_path / "app", version))
    titles = [i["title"] for i in asked("Learner app")]
    assert "Learner API has a record of consent. Does it cover this code too?" in titles
    assert not [t for t in titles if t.startswith("No record of consent")]
    assert storage.db().execute("SELECT COUNT(*) FROM product_links").fetchone()[0] == 0


def test_clean_code_names_no_type_of_data_that_the_school_does_not_hold(company, tmp_path):
    """The words "email address" on a page were read as a postal address, and the register was asked for it."""
    scan(company[3], demo.write_api(tmp_path / "api"))
    scan(company[2], demo.write_repo(tmp_path / "app", 2))
    seen = {s["name"]: set(s["types"]) for s in activities.seen(storage.list_sources()) if s["types"]}
    held = {d["category"] for a in activities.every() for d in a["data"]}
    assert seen and all(types <= held for types in seen.values()), seen


# ---------------------------------------------------------------- loading twice, and taking it out again
def test_loading_twice_changes_nothing(company):
    names = lambda: [sorted(x["id"] for x in y) for y in (activities.every(), vendors.every(), notices.every())]
    before = names(), topics.every()
    assert demo.load_demo_data("register", "asha") == {"added": 0, "kept": 14}
    assert demo.load_demo_data("policy", "asha") == {"added": 0, "kept": 6}
    assert (names(), topics.every()) == before


def test_remove_takes_out_every_record_and_leaves_own_ones(company):
    own = vendors.save({**vendors.named("Our own vendor")}, "vera")
    plan = demo_data.plan()
    assert plan["gone"][:5] == [
        "6 activities", "6 vendors", "2 notices", "3 requests and breaches", "answers about 6 topics",
    ]  # fmt: skip
    demo_data.remove("asha")
    assert [v["id"] for v in vendors.every()] == [own]
    assert not activities.every() and not notices.every() and not topics.every() and not storage.list_cases()
    assert set(storage.policy_get()) >= {"_meta"} and "profile" not in storage.policy_get()


def test_what_a_person_changed_stays_until_it_is_ticked(company):
    facts = {
        k: {x: y for x, y in v.items() if x not in ("by", "at")} for k, v in topics.every()["breach"]["facts"].items()
    }
    topics.save("breach", facts | {"leads": {"v": "Our own head"}}, "vera")
    case = next(c for c in storage.list_cases() if c["type"] == "rights_access")
    storage.case_event(case["id"], "vera", "step.done", "Answer sent")
    plan = demo_data.plan()
    assert sorted(x["name"] for x in plan["changed"]) == ["A learner asks to see their data", "Breach"]
    demo_data.remove("asha")
    assert topics.every()["breach"]["facts"]["leads"]["v"] == "Our own head"
    assert [c["id"] for c in storage.list_cases()] == [case["id"]]
    demo_data.remove("asha", changed=[x["key"] for x in plan["changed"]])
    assert not topics.every() and not storage.list_cases()


def test_own_facts_come_back_after_the_demo_replaced_them(env):
    topics.save("breach", {"leads": {"v": "Our own head"}}, "vera")
    before = storage.db().execute("SELECT * FROM policy_facts").fetchall()
    assert demo.load_demo_data("policy", "asha")["kept"] == 1
    assert topics.every()["breach"]["facts"]["leads"]["v"] == "Our own head"
    demo.load_demo_data("policy", "asha", replace=True)
    assert topics.every()["breach"]["facts"]["leads"]["v"] == "Head of Security"
    res = demo_data.remove("asha")
    assert res["back"] == ["your answers about 1 topic"]
    assert list(map(tuple, storage.db().execute("SELECT * FROM policy_facts").fetchall())) == list(map(tuple, before))


def test_due_soon_says_in_words_why_a_request_has_its_day(env):
    member(env[2], "first", [])  # whoever signs in first is the Admin
    demo.seed_records(env[2], lambda line: None)
    c = as_user(env, member(env[2], "vera", ["compliance_manager"])["id"])
    table = re.search(r'<table class="due">.*?</table>', c.get("/home").text, re.S)[0]
    why = re.findall(r"<tr><td>.*?</td><td>(.*?)</td>", table, re.S)
    assert why.count("Your target") == 2 and "policy" not in why and "law" not in why


def test_no_real_name_and_no_value_of_a_person():
    import inspect

    text = inspect.getsource(demo_company) + str(demo_company.company_vendors())
    for name in ("Google", "MailRelay", "CloudHost", "Payments Partner"):
        assert name not in text
    assert all(a.endswith(".example") for a in re.findall(r"[\w.+-]+@([\w.-]+)", text))
    assert not re.search(r"\d{9,}", text)
    assert register.BASES[3].startswith("Employment")


@pytest.mark.parametrize("way", ["scenario", "database"])
def test_ravi_can_open_a_demo_database_that_is_loaded_later(env, monkeypatch, way):
    """Ravi repairs the demo database in the story, so it is shared with Ravi like the seeded systems. Dev sees only the code,
    and a real person gets nothing."""
    from dpdp_guard import demo_db, scenarios

    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 300))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo.seed_records(env[2], lambda line: None)
    real = member(env[2], "someone", ["contributor"])["id"]
    sub = {u["sub"]: u["id"] for u in storage.list_users()}
    made = scenarios.load("negative", "Asha Rao") if way == "scenario" else demo_db.prepare("negative", "Asha Rao")
    status = lambda uid: as_user(env, uid).get(f"/systems/{made['source_id']}").status_code  # noqa: E731
    assert status(sub["demo-eng"]) == 200
    assert status(sub["demo-dev"]) == 403 and status(real) == 403
    demo_data.remove("asha")
    assert not storage.get_source(made["source_id"])  # the sharing of the demo is no decision of a person


def test_the_demo_database_leaves_the_activities_of_the_register_alone(env, monkeypatch):
    from dpdp_guard import demo_db, scenarios

    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 300))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo.load_demo_data("register", "asha")
    assert demo_db.prepare("negative", "asha")["records"] is False
    assert len(activities.every()) == 6 and not storage.as_it_stands(storage.db(), "data_register", "default")


def test_the_breach_plan_waits_and_holds_what_the_law_asks_for(company):
    """Status "submitted" is what the page shows with the form to accept it. A day without a time, so that it can end."""
    from dpdp_guard import app

    (plan,) = [e for e in storage.list_evidence() if e["title"] == demo.DOCUMENT[0]]
    assert plan["status"] == "submitted" and date.fromisoformat(plan["expires_at"]) > date.today()
    text = storage.get_evidence(plan["id"])["content"].decode("utf-8")
    for part in ("decides that a breach happened", "Message to each affected person", "First notice to the Board", "Detailed report to the Board", "All our products, systems and vendors"):  # fmt: skip
        assert part in text
    assert "within 72 hours" in " ".join(app.evidence_guide("B3")["items"])


def proof_of(oid: str) -> dict:
    from dpdp_guard import issues, policy, steps

    every = issues.every("default")
    seen = steps.systems(storage.list_sources())
    return next(
        d for d in steps.duties("default", policy.upgraded(storage.policy_get()), every, seen) if d["id"] == oid
    )


def test_two_documents_were_handed_in_by_one_person_and_accepted_by_another(company):
    from dpdp_guard import app, auth

    who = {u["id"]: u["name"] for u in storage.list_users()}
    done = [storage.get_evidence(e["id"]) for e in storage.list_evidence() if e["status"] == "accepted"]
    assert sorted(e["obligation_id"] for e in done) == ["N8", "S7"]
    for e in done:
        assert (who[e["created_by_id"]], who[e["reviewed_by_id"]]) == ("Nila Das", "Priya Menon") and not e["alone"]
        assert auth.can(storage.get_user(e["created_by_id"]), "evidence.submit")
        assert e["created_at"] < e["reviewed_at"] < time.time()
        duty = proof_of(e["obligation_id"])
        assert duty["state"] == "proof" and duty["issues"] == 0 and duty["by"] == "An accepted document"
        text = storage.get_evidence(e["id"])["content"].decode("utf-8")
        held = re.findall(r"(?m)^\d+\. ", text)  # one part for each line that the form asks to tick
        assert len(held) == len(app.evidence_guide(e["obligation_id"])["items"])
        assert f"[checked: {len(held)} items]" in e["review_note"]
        assert "made-up school" in text and demo.ORG in text


def test_priya_accepts_the_breach_plan_live_and_nila_may_not(company, env):
    from dpdp_guard import app

    (plan,) = [e for e in storage.list_evidence() if e["status"] == "submitted"]
    assert proof_of("B3")["state"] == "open" and proof_of("B3")["waiting"] == 1
    user = {u["name"]: u["id"] for u in storage.list_users()}
    ticks = {f"check__{n}": "on" for n, _ in enumerate(app.evidence_guide("B3")["items"], 1)}
    press = lambda name: as_user(env, user[name]).post(  # noqa: E731
        f"/evidence/{plan['id']}/review", data={"decision": "accepted", **ticks}, follow_redirects=False
    )
    assert press("Nila Das").status_code == 403  # whoever handed it in
    assert press("Ravi Kumar").status_code == 403
    assert press("Priya Menon").status_code == 303
    assert proof_of("B3")["state"] == "proof"
