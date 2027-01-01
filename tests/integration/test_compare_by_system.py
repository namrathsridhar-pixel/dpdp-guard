"""Is this data recorded for this system? An activity says where it happens and how long the data is kept, and a scan of a
system is compared with the activities of that system. Another law keeps data for its own purpose only. Made-up data only."""

import io
import json
import sqlite3
import uuid
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook
from test_activity_pages import CONSENT, Shop, fields, text

from dpdp_guard import (
    activities,
    activity_file,
    activity_form,
    findings,
    issues,
    places,
    policy,
    register,
    report,
    result,
)
from dpdp_guard import storage as st

RET = "DB-RET-002"
AGO = lambda days: (date.today() - timedelta(days=days)).isoformat()  # noqa: E731
LAW = "CGST Act, section 36"


@pytest.fixture
def shop(env):
    return Shop(env)


def system(name, kind="website"):
    return st.save_source(None, kind, name, f"https://{uuid.uuid4().hex[:8]}.example", {}, "Asha")


def form_asks(*pii):
    """The report of a website with a newsletter form."""
    web = {"forms": [{"url": "https://shop.example/newsletter", "pii": list(pii)}]}
    return {"inventory": {"website": web}, "meta": {"scan_type": "org"}}


def scanned(sid, rep):
    no = uuid.uuid4().hex[:12]
    st.create_scan(no, "", "https://shop.example", "Shop", source_id=sid)
    st.update_scan(no, status="done", report=rep)
    return no


def activity(name, data, systems=(), years=3, **more):
    keep = more.pop("keep", None) or activities.period(f"{years} years after the last order")
    data = [activity_form.item(c) for c in data]
    given = {"name": name, "purpose": name, "people": ["customers"], "basis": CONSENT, "nobody": True, "keep": keep}
    return activities.save(activity_form.empty(**given | {"data": data, "systems": list(systems)} | more), "Asha")


def reg(sid, rep, rid="REG-001"):
    found = register.compare(rep, st.register_rows(), (), (), sid)
    return next((i for i in found if i["rule_id"] == rid), None)


def mine(rid="REG-001"):
    return [i for i in issues.every() if i["rules"] == [rid] and i["open"]]


# ---------------------------------------------------------------- is it recorded for this system?
def test_a_newsletter_is_not_covered_by_delivery_and_advertising(shop):
    """The phone number is recorded for the delivery and for advertising in the shop. The newsletter form on the website was
    never recorded, and it was "Passed"."""
    app, web = system("Shop app"), system("Website")
    activity("Deliver orders", ["PHONE"], [app])
    activity("Advertising", ["PHONE"], [app], 8)
    rep = form_asks("phone")
    scanned(web, rep)
    it = reg(web, rep)
    assert it["outcome"] == "Needs Review" and "not for this system" in it["evidence"][0]
    (i,) = mine()
    assert i["result"] == "review" and i["title"] == "Phone number is in your records, but not for Website"
    page = text(shop.c.get(f"/issues/{i['id']}").text)
    assert "Found in Website. Your records name it for: " in page and "Deliver orders (Shop app)" in page
    assert "Name the type of data and this system" in page and "Add each type" not in page
    activity("Send the newsletter", ["PHONE"], [web])
    assert reg(web, rep)["outcome"] == "Passed" and not mine()


def test_the_same_example_with_older_entries_is_one_question(shop):
    shop.entry("PHONE", "Delivery", CONSENT, "3 years")
    shop.entry("PHONE", "Advertising", CONSENT, "8 years", "Meta")
    shop.entry("EMAIL", "Delivery", CONSENT, "3 years")
    web, rep = system("Website"), form_asks("phone", "email")
    scanned(web, rep)
    assert reg(web, rep)["outcome"] == "Needs Review"
    (i,) = mine()
    assert i["title"] == "Your older entries do not say in which systems the data is" and i["result"] == "review"
    assert "/records/register/older" in shop.c.get(f"/issues/{i['id']}").text


def test_an_activity_without_a_system_is_asked_once(shop):
    kinds = ["NAME", "EMAIL", "PHONE", "ADDRESS", "DOB", "GENDER"]
    sid = activity("Enrol learners", kinds)
    activity("Pay salaries", ["BANK"])  # nothing of it was found, so nobody is asked about it
    rep = form_asks("name", "email", "phone", "address", "dob", "gender")
    for name in ("Website", "Course app"):
        scanned(system(name), rep)
    (i,) = mine()
    assert i["title"] == "Enrol learners: which systems is this used in?" and sorted(i["seen_in"]) == [
        "Course app",
        "Website",
    ]
    assert f"/records/register/{sid}#q-systems" in shop.c.get(f"/issues/{i['id']}").text
    assert "Phone number" in i["say"] and "Website" in i["say"]


def test_the_answer_none_of_these_is_an_answer(shop):
    web = system("Website")
    activity("Paper forms", ["PHONE"], nowhere=True)
    scanned(web, form_asks("phone"))
    (i,) = mine()
    assert i["title"] == "Phone number is in your records, but not for Website"
    assert "Paper forms (no connected system)" in i["say"]


def test_it_stays_the_same_issue(shop):
    app, web = system("Shop app"), system("Website")
    activity("Pay salaries", ["BANK"], [app])
    scanned(web, form_asks("phone"))
    (before,) = mine()
    assert before["result"] == "fix"
    activity("Deliver orders", ["PHONE"], [app])
    (after,) = mine()
    assert after["id"] == before["id"] and after["result"] == "review"


def test_only_the_systems_that_are_missing_are_named(shop):
    app, web = system("Shop app"), system("Website")
    activity("Deliver orders", ["PHONE"], [app])
    for sid in (app, web):
        scanned(sid, form_asks("phone"))
    (i,) = mine()
    assert i["seen_in"] == ["Website"]


def test_two_systems_with_one_name_are_two_systems(shop):
    one, two = system("Website"), system("Website")
    activity("Deliver orders", ["PHONE"], [one])
    scanned(one, form_asks("phone"))
    assert not mine()
    scanned(two, form_asks("phone"))
    assert len(mine()) == 1


def test_without_a_system_the_type_alone_is_compared(shop):
    activity("Deliver orders", ["PHONE"], [system("Shop app")])
    assert reg("", form_asks("phone"))["outcome"] == "Passed"


def test_a_system_that_is_gone_says_nothing(shop):
    app, web = system("Shop app"), system("Website")
    activity("Deliver orders", ["PHONE"], [app])
    with st.together() as conn:
        st.source_drop(conn, app)
    assert reg(web, form_asks("phone"))["evidence"][0].startswith("Deliver orders: which systems is this used in?")


def test_a_group_of_types_needs_each_of_them_for_the_system(shop):
    app, web = system("Shop app"), system("Website")
    group = register.WEB_CATEGORY["government_id"]
    activity("Check identity", group[:1], [web])
    assert "which ones?" in reg(web, form_asks("government_id"))["evidence"][0]
    activity("Check identity again", group[1:], [app])
    assert "not for this system" in reg(web, form_asks("government_id"))["evidence"][0]


# ---------------------------------------------------------------- how long, for each system
def database(tmp_path, *ages):
    path = tmp_path / f"{uuid.uuid4().hex[:6]}.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE customers(id INTEGER PRIMARY KEY, phone TEXT, created_at DATE)")
        rows = [(i, f"98{i:08d}", AGO(ages[i % len(ages)])) for i in range(20)]
        c.executemany("INSERT INTO customers VALUES (?,?,?)", rows)
    return f"sqlite:///{path}"


def scan(url, sid):
    rep = report.run_scan(db_url=url, db_policy=policy.database_policy({"id": sid, "settings": {}}))
    return rep, rep["checks"][RET]


def advice(rep):
    f = [f for f in rep["findings"] if f["rule_id"] == RET]
    (row,) = [r for r in result.rows(rep) if r["rule"] == RET]
    it = result.issue(rep, row["no"])
    block = findings.words()["rules"][RET].get(findings.told_apart([f[0]["evidence"]]), {})
    if block:  # the page asks and explains in the words of this reason
        assert it["ask"]["text"] == block["ask"][1] and it["why"] == block["why"]
        assert "Check first whether the purpose" not in it["sure"]["text"]
    return " ".join(s for w in places.fixes({"lead": RET, "types": [], "findings": f}) for s in w["steps"])


def test_each_system_is_compared_with_its_own_period(shop, tmp_path):
    shopdb, mails, both = (system(n, "database") for n in ("Invoices", "Campaigns", "All in one"))
    activity("Invoices", ["PHONE"], [shopdb, both], 8)
    activity("Advertising", ["PHONE"], [mails, both], 1)
    url = database(tmp_path, 800, 10)
    assert scan(url, shopdb)[1]["outcome"] == "Passed"
    rep, check = scan(url, mails)
    assert check["outcome"] == "Needs Review" and "older than the declared retention of 365 days" in str(check)
    assert "Delete these rows" in advice(rep)
    rep, check = scan(url, both)  # one table for both uses: nobody can tell which use a row belongs to
    assert check["outcome"] == "Needs Review" and "which use" in advice(rep) and "Delete these rows" not in advice(rep)


def test_an_activity_that_does_not_say_its_system_counts_as_well(shop, tmp_path):
    mails = system("Campaigns", "database")
    activity("Advertising", ["PHONE"], [mails], 1)
    activity("Invoices", ["PHONE"], years=8)
    rep, check = scan(database(tmp_path, 800, 10), mails)
    assert check["outcome"] == "Needs Review" and "Delete these rows" not in advice(rep)


def test_the_period_of_another_system_is_no_reason_to_pass(shop, tmp_path):
    activity("Invoices", ["PHONE"], [system("Invoices", "database")], 8)
    mails = system("Campaigns", "database")
    _, check = scan(database(tmp_path, 800, 10), mails)
    assert check["outcome"] == "Not Tested" and "recorded for other systems only" in json.dumps(check)
    _, check = scan(database(tmp_path, 4000, 10), mails)  # too old even for that period: still found
    assert check["outcome"] == "Needs Review"


def test_a_law_keeps_the_rows_for_its_own_purpose_only(shop, tmp_path):
    db = system("Shop", "database")
    law = {"longer": LAW, "longer_keep": activities.period("8 years after the invoice")}
    activity("Deliver orders", ["PHONE"], [db], 1, **law)
    rep, check = scan(database(tmp_path, 800, 10), db)
    assert check["outcome"] == "Needs Review" and "because of CGST Act, section 36" in str(check["evidence"])
    assert "Stop using these rows for anything but what the law asks for" in advice(rep)
    assert "Delete these rows, or" not in advice(rep)
    rep, _ = scan(database(tmp_path, 4000, 10), db)  # older than the law asks for
    assert "Delete these rows, or" in advice(rep)
    assert scan(database(tmp_path, 300, 10), db)[1]["outcome"] == "Passed"


def test_a_law_that_ends_earlier_changes_nothing(shop):
    db = system("Shop", "database")
    activity("Deliver orders", ["PHONE"], [db], 5, longer=LAW, longer_keep=activities.period("2 years"))
    p = policy.database_policy({"id": db, "settings": {}})
    assert p["retention_days"] == {"PHONE": 1825} and "retention_uses" not in p


@pytest.mark.parametrize(
    ("since", "until", "state"),
    [(5, None, "now"), (5, -5, "now"), (5, 0, "now"), (None, None, "now"), (9, 1, "over"), (-3, None, "later")],
)
def test_when_a_legal_hold_counts(since, until, state):
    hold = {"why": "claim"} | {k: AGO(n) for k, n in (("since", since), ("until", until)) if n is not None}
    assert activities.held(hold) == state and activities.held({}) == ""


def test_nobody_is_told_to_delete_what_a_legal_hold_covers(shop, tmp_path):
    db, url = system("Shop", "database"), database(tmp_path, 4000, 10)
    hold = {"why": "claim", "since": AGO(100), "until": AGO(-100), "who": "Head of legal"}
    a = activity("Deliver orders", ["PHONE"], [db], 1, hold=hold)
    rep, check = scan(url, db)
    assert check["outcome"] == "Needs Review" and "A legal hold keeps this data: A legal claim, since" in str(check)
    assert "Do not delete these rows while the legal hold lasts" in advice(rep)
    assert "Delete these rows, or" not in json.dumps(rep["findings"])
    now = activities.one(a)
    activities.save({**now, "hold": {**hold, "until": AGO(1)}}, "Asha", aid=a)
    assert "Delete these rows, or" in advice(scan(url, db)[0])
    (i,) = mine("REG-002")
    assert "Deliver orders: the legal hold is over" in i["title"] and i["result"] == "review"


def test_two_legal_holds_are_both_named(shop):
    db = system("Shop", "database")
    for why in ("claim", "order"):
        activity(f"Work {why}", ["PHONE"], [db], hold={"why": why})
    held = policy.database_policy({"id": db, "settings": {}})["holds"]
    assert held == {"PHONE": "A legal claim; An order of a court or an authority"}


def test_a_law_without_a_period_is_a_question(shop):
    activity("Deliver orders", ["PHONE"], longer=LAW)
    (i,) = mine("REG-002")
    assert i["title"] == "Deliver orders: a law asks you to keep it longer, but how long is not said"


def test_the_words_exist():
    words = findings.words()["rules"][RET]
    assert "its own purpose only" in words["for_law"]["why"] and "Do not delete" in words["hold"]["fix"]


# ---------------------------------------------------------------- the form, the history and the file
def send(shop, aid, **given):
    data = fields(shop.c.get(f"/records/register/{aid}").text)
    data |= {k: v if isinstance(v, list) else [v] for k, v in given.items()}
    return shop.c.post(f"/records/register/{aid}", data=data, follow_redirects=False)


HOLD = {"hold": "order", "hold_since": "2026-03-03", "hold_until": "2028-03-03", "hold_who": "Head of legal"}


def test_the_form_keeps_the_law_the_hold_and_none_of_these(shop):
    system("Website")
    aid = activity("Deliver orders", ["PHONE"])
    r = send(shop, aid, longer=LAW, law_n="8", law_unit="year", law_start="the invoice", nowhere="1", **HOLD)
    assert r.status_code == 303
    a = activities.one(aid)
    assert a["longer"] == LAW and activities.said(a["longer_keep"]) == "8 years after the invoice" and a["nowhere"]
    assert a["hold"] == {"why": "order", "since": "2026-03-03", "until": "2028-03-03", "who": "Head of legal"}
    page = text(shop.c.get(f"/records/register/{aid}").text)
    assert "An order of a court or an authority, since 3 March 2026, until 3 March 2028, Head of legal" in page
    assert "None of these systems" in page and "of 10 filled in" in page
    assert send(shop, aid).status_code == 303 and activities.one(aid)["mark"] == a["mark"]  # nothing is lost on the way
    assert send(shop, aid, hold="").status_code == 303 and not activities.one(aid).get("hold")


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({"law_n": "8"}, "Write which law asks for it"),
        ({"longer": LAW, "law_n": "eight"}, "Write a whole number"),
        ({**HOLD, "hold_until": "2025-01-01"}, "The end is before the start"),
        ({**HOLD, "hold_since": "soon"}, "Write a day"),
        ({**HOLD, "hold_who": "91" + "23467805"}, "phone number"),
    ],
    ids=["no law", "no number", "end before start", "no day", "a phone number"],
)
def test_what_cannot_be_right_is_asked_again(shop, given, said):
    aid = activity("Deliver orders", ["PHONE"])
    r = send(shop, aid, **given)
    assert r.status_code == 400 and said in text(r.text) and "91" + "23467805" not in r.text
    assert not activities.one(aid).get("hold") and not activities.one(aid).get("longer")


def test_a_system_and_none_of_these_do_not_go_together(shop):
    web = system("Website")
    aid = activity("Deliver orders", ["PHONE"])
    r = send(shop, aid, systems=[web], nowhere="1")
    assert r.status_code == 400 and "but not both" in text(r.text)


def around(shop):
    from dpdp_guard import routes_records

    return routes_records.around(st.get_user(shop.ids["priya"]))


def test_the_file_goes_out_and_in_again(shop):
    system("Website")
    hold = {"why": "claim", "since": "2026-03-03", "until": "2028-03-03", "who": "Head of legal, Pune"}
    more = {"longer": LAW, "longer_keep": activities.period("8 years after the invoice"), "hold": hold, "nowhere": True}
    aid = activity("Deliver orders", ["PHONE"], **more)
    x, now = around(shop), activities.one(aid)
    table = [
        list(r) for r in load_workbook(io.BytesIO(activity_file.workbook([now], x))).active.iter_rows(values_only=True)
    ]
    plan = activity_file.plan(table, x)
    assert [i["state"] for i in plan["items"]] == ["unchanged"] and not plan["problems"]
    table[1][0] = "Another name"
    (new,) = activity_file.plan(table, x)["items"]
    assert {k: new["body"][k] for k in more} == more


@pytest.mark.parametrize("words", ["until then", "A legal claim, since soon", "A legal claim, 91" + "23467805"])
def test_a_hold_that_is_not_understood_is_not_guessed(shop, words):
    body, wrong = {}, []
    activity_file._hold(words, body, wrong)
    assert "hold" not in body and "This cell was not read" in wrong[0] and "91" + "23467805" not in wrong[0]


def test_a_phone_number_in_the_hold_cell_never_reaches_the_page(shop):
    head = activity_file.HEADS["hold"][0]
    table = activity_file.readable([["Activity", head], ["Deliver orders", "A legal claim, 91" + "23467805"]])
    assert table[1] == ["Deliver orders", ""]


def test_the_register_offers_what_is_recorded_for_other_systems_only(shop):
    web = system("Website")
    activity("Deliver orders", ["PHONE"], [system("Shop app")])
    scanned(web, form_asks("phone"))
    page = text(shop.c.get("/records/register").text)
    assert "in no activity of this system" in page and "Website : Phone number" in page
    chosen = fields(shop.c.get(f"/records/register/new?system={web}").text)
    assert chosen["data"] == ["PHONE"] and chosen["systems"] == [web]
