"""The two scenarios in the form in which the app keeps its records now: activities, vendors, a notice and facts.

The older form of the same scenarios (scenarios.REGISTER and scenarios.POLICY) stays in the code, because an app that was
updated can still hold it."""

import json
from datetime import date

import pytest
from helpers import older_scenario
from test_demo_remove import content, own

from dpdp_guard import activities, demo, demo_data, demo_db, notices, policy, scenarios, storage, topics, vendors

KINDS = pytest.mark.parametrize("kind", ["positive", "negative"])


@pytest.fixture()
def app(env, monkeypatch):
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 300))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    return env[2]


def older_rows(store) -> list:
    return store.as_it_stands(store.db(), "data_register", "default")


def opened() -> set[str]:
    return {str(x) for c in policy.checks(storage.policy_get()) for x in c["evidence"] if "Not answered" in str(x)}


def states() -> dict[str, str]:
    return {c["rule_id"]: c["state"] for c in policy.checks(storage.policy_get())}


@KINDS
def test_nothing_of_the_older_form_is_written(app, kind):
    scenarios.load(kind, "asha")
    assert not older_rows(app)
    assert set(app.policy_raw()) - {"_meta"} <= {"profile", "protection"}
    assert len(activities.every()) >= 6 and len(vendors.every()) == 4 and len(notices.every()) == 1
    assert set(topics.every()) == {"requests", "consent", "security", "breach", "deleting"}
    assert not activities.waiting() and all(v["looked_at"] for v in vendors.every())


@KINDS
def test_the_same_types_for_the_same_periods_are_declared(app, kind):
    """What a scan is compared with is the same as in the older form, so the results of the databases stay."""
    sid = scenarios.load(kind, "asha")["source_id"]
    now = policy.database_policy(storage.get_source(sid))
    old = scenarios.register_rows(kind)
    assert now["declared"] == sorted({r["category"] for r in old})
    assert now["retention_days"] == policy.declared_retention(old)


def test_positive_has_no_gap(app):
    scenarios.load("positive", "asha")
    assert "fix" not in states().values()
    assert opened() == {
        "Not answered or not sure: Standalone, plain-language notice, English or a Schedule 8 language",
        "Not answered or not sure: Encryption, masking or tokens",
    }
    # No page of the app asks the first one. The language is read from the page of the demo website, which does not run in
    # this test. Only a scan can say the last one


def test_negative_has_the_gaps_that_the_demo_script_lists(app):
    scenarios.load("negative", "asha")
    said = json.dumps([c["evidence"] for c in policy.checks(storage.policy_get())])
    for gap in ("Schedule 8 language", "No: Nomination", "No: Processing stops after withdrawal", "Helpdesk: No contract", "does not ask for safeguards",
                "No: Erased when purpose served", "answered within 120 days", "Withdrawal as easy as consent", "Encryption"):  # fmt: skip
        assert gap in said, gap
    prof = storage.policy_get()
    assert prof["consent"]["stop_on_withdrawal"] == "No" and prof["consent"]["easy_withdrawal"] != "Yes"
    assert prof["security"].get("encryption") != "Yes"  # only a scan can say it, and the scan of its database does
    old = {c["rule_id"] for c in policy.checks(scenarios.POLICY["negative"]) if c["state"] == "fix"}
    # These cannot be a plain "No" any more, they are open: a reply that names the contact, the notice of an activity, and the
    # language of a notice. Encryption is a question for the scan
    assert old - {r for r, s in states().items() if s == "fix"} == {"POL-002", "POL-006", "POL-008", "POL-011"}


@KINDS
def test_every_day_is_counted_from_today(app, kind):
    scenarios.load(kind, "asha")
    today = date.today().isoformat()
    days = [v[k] for v in vendors.every() for k in ("signed_on",) if v[k]] + [n["valid_from"] for n in notices.every()]
    days += [x["v"] for t in topics.every().values() for k, x in t["facts"].items() if k.endswith(("_on", "_tested", "_checked")) and x.get("v")]  # fmt: skip
    assert days and all(d < today for d in days)
    assert all(v["ends_on"] > today for v in vendors.every() if v["contract"] == "signed")


@pytest.mark.parametrize("before", ["nothing", "own entries", "own records", "older scenario", "the school"])
@KINDS
def test_remove_brings_back_what_was_there(app, kind, before):
    if before in ("own entries", "own records"):
        own(app)
    if before == "own records":
        vid = vendors.save({**vendors.named("Our printer"), "does": "Prints"}, "vera")
        from dpdp_guard import activity_form

        data = [activity_form.item("NAME")]
        activities.save(activity_form.empty(name="Our own", data=data, vendors=[{"id": vid, "gets": ["NAME"]}]), "vera")
        topics.save("breach", {"leads": {"v": "Our own leader"}}, "vera")
        topics.save("children", {"parent_how": {"v": "Our own way"}}, "vera")
    was = content(app)
    if before == "older scenario":
        older_scenario("negative")
    if before == "the school":
        for part in ("register", "policy"):
            demo.load_demo_data(part, "asha")
    scenarios.load(kind, "asha")
    assert not older_rows(app) and "contacts" not in app.policy_raw()
    demo_data.remove("asha")
    assert content(app) == was and not demo_data.plan()["any"]


def test_an_updated_app_that_holds_the_older_entries_keeps_working(app):
    """Both scenarios as an earlier version loaded them: they count, they can be removed, and a new load takes their place."""
    for kind in ("negative", "positive"):
        older_scenario(kind)
        assert len(storage.register_rows()) == len(scenarios.register_rows(kind)) == len(older_rows(app))
        assert storage.policy_get()["rights"]["nomination"] == scenarios.POLICY[kind]["rights"]["nomination"]
    was = {**demo_data.plan()}
    assert was["register"] and was["policy"] and not was["changed"]
    assert demo_db.prepare("negative", "asha")["records"] is True
    assert not older_rows(app) and storage.policy_get()["rights"]["nomination"] == "No"
    demo_data.remove("asha")
    assert storage.register_rows() == [] and set(storage.policy_get()) == {"_meta"}


def test_an_own_answer_given_meanwhile_is_not_written_over(app):
    """The owner had answers in the older form, a scenario covered them, and somebody saved the same step again."""
    app.policy_save("contacts", {"dpo_name": "Before the demo"}, "vera")
    scenarios.load("negative", "asha")
    app.policy_save("contacts", {"dpo_name": "During the demo"}, "vera")
    gone = demo_data.remove("asha")
    assert app.policy_raw()["contacts"] == {"dpo_name": "During the demo"} and gone["own_newer"] == 1


def test_a_vendor_that_the_owner_deleted_stays_deleted(app):
    """It stood in the older questionnaire, so its name is still in the answers."""
    app.policy_save("processors", [{"name": "Gone long ago", "service": "Post"}], "vera")
    vendors.delete(vendors.every()[0]["id"], "vera")
    was = content(app)
    scenarios.load("positive", "asha")
    demo_data.remove("asha")
    assert vendors.every() == [] and content(app) == was


def test_the_scenario_database_fills_the_records_only_when_nobody_wrote_some(app):
    fill = lambda kind: demo_db.prepare(kind, "asha")["records"]  # noqa: E731
    assert fill("negative") is True
    assert fill("positive") is True and not [v for v in vendors.every() if v["contract"] == "none"]
    a = activities.every()[0]
    activities.save({**a, "purpose": "Changed by us"}, "vera", aid=a["id"])
    records = lambda: {k: v for k, v in content(app).items() if not k.startswith("source")}  # noqa: E731
    was = records()
    assert fill("negative") is False and records() == was


def test_a_fact_changed_during_the_demo_stays(app):
    demo_db.prepare("negative", "asha")
    facts = {k: {x: y for x, y in f.items() if x not in ("by", "at")} for k, f in topics.every()["requests"]["facts"].items()}  # fmt: skip
    topics.save("requests", facts | {"reply_days": {"v": 14}}, "vera")
    assert demo_db.prepare("positive", "asha")["records"] is True
    assert storage.policy_get()["contacts"]["response_days"] == 14  # the person's own
    assert storage.policy_get()["consent"]["stop_on_withdrawal"] == "Yes"  # the rest follows the demo


def test_a_record_that_a_person_changed_stays_unless_it_is_ticked(app):
    own(app)
    was = content(app)
    scenarios.load("negative", "asha")
    a = next(x for x in activities.every() if x["name"] == "Course updates")
    activities.save({**a, "purpose": "Changed by us"}, "vera", aid=a["id"])
    v = next(x for x in vendors.every() if x["contract"] == "none")
    vendors.save({**v, "country": "India"}, "vera", vid=v["id"])
    assert len(demo_data.plan()["changed"]) == 2 and demo_data.remove("asha")["stay"] == 2
    assert [x["name"] for x in activities.every()] == ["Course updates"] and [x["name"] for x in vendors.every()] == [
        v["name"]
    ]
    demo_data.remove("asha", changed=[x["key"] for x in demo_data.plan()["changed"]])
    assert content(app) == was


def test_nothing_of_the_history_is_rewritten(app):
    own(app)
    scenarios.load("negative", "asha")
    tables = ("audit", "register_history", "policy_history", "records_history")
    rows = lambda t: [tuple(r) for r in app.db().execute(f"SELECT * FROM {t} ORDER BY rowid")]  # noqa: E731
    was = {t: rows(t) for t in tables}
    demo_data.remove("asha")
    assert all(rows(t)[: len(was[t])] == was[t] for t in tables)
    assert [r["action"] for r in app.audit_log()].count("demo.removed") == 1
