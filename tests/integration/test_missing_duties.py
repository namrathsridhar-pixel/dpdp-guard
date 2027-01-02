"""The duties that were missing in the list (law audit, a1 to a5): the exact words and the page, a question that asks for a
name, and the two letters that have a clock of their own. Made-up data only."""

import re
from datetime import date, timedelta
from functools import lru_cache

import pytest
from test_activity_pages import Shop, fields, text

from dpdp_guard import activities, activity_form, policy, proof, register, report, rulepack, storage, vendors
from dpdp_guard.dates import day, local

DUTY = {o["id"]: o for o in rulepack.load()["obligations"]}
plain = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())  # noqa: E731


@pytest.fixture
def shop(env):
    return Shop(env)


@lru_cache
def pages(name):
    from pypdf import PdfReader

    return [plain(p.extract_text() or "") for p in PdfReader(rulepack.ROOT / f"legal/{name}.pdf").pages]


QUOTES = [(o, DUTY[o]["ref"], DUTY[o]["quote"]) for o in ("L4", "G6", "G7", "R4")]
QUOTES += [(o, x["ref"], x["quote"]) for o in DUTY for x in DUTY[o].get("further") or ()]


@pytest.mark.parametrize("oid, ref, quote", QUOTES, ids=[f"{o} {r}" for o, r, _ in QUOTES])
def test_the_exact_words_stand_on_the_page_that_the_app_opens(oid, ref, quote):
    link = report.cite(ref)[0]
    book, n = pages("act" if "Act" in link["doc"] else "rules"), link["page"]
    first = [plain(p) for p in re.split(r"\.\.\.", quote)]
    assert first[0][:80] in book[n - 1], f"{ref} does not stand on page {n}"
    near = book[n - 1] + book[n]  # the sentence may end on the next page
    assert all(p in near for p in first)


def test_the_five_points_of_the_audit_are_there():
    assert {"L4", "G6", "G7"} <= DUTY.keys()
    assert [x["ref"] for x in DUTY["G6"]["further"]] == ["s.32(5)", "s.29(2)"] and DUTY["P1"]["further"][0][
        "ref"
    ] == "s.11(2)"
    assert "on its behalf by a Data Processor" in DUTY["R4"]["quote"]


@pytest.mark.parametrize("oid", ["L4", "G6", "G7", "R4"])
def test_somebody_is_asked_about_each_of_them(oid):
    assert any(oid in (q.get("ob") or ()) for s in policy.STEPS for q in s["questions"])


def states():
    sections = storage.policy_get()
    return {d["id"]: d["state"] for d in proof.duties(sections, [], [], {})}


PROFILE = {"name": "Example Shop", "sectors": ["retail"], "people": ["customers"], "abroad": "no", "sdf": "no"}


def test_a_name_answers_and_silence_changes_no_check(shop):
    storage.policy_save("profile", PROFILE, "Asha")
    body = {"name": "Deliver orders", "purpose": "Deliver", "people": ["customers"], "basis": register.BASES[0]}
    more = {"nobody": True, "keep": activities.period("3 years"), "data": [activity_form.item("PHONE")]}
    aid = activities.save(activity_form.empty(**body, **more), "Asha")
    before = policy.checks(storage.policy_get())
    assert not any("forbids" in str(c["evidence"]) for c in before) and states()["L4"] == "open"
    data = fields(shop.c.get(f"/records/register/{aid}").text) | {"allowed_by": ["Head of legal"]}
    assert shop.c.post(f"/records/register/{aid}", data=data, follow_redirects=False).status_code == 303
    assert activities.one(aid)["allowed_by"] == "Head of legal" and states()["L4"] == "said"
    url = "/records/policies?topic=security"
    data = fields(shop.c.get(url).text, "tform") | {"board_letters": ["Head of legal"], "secret-pick": ["not"]}
    assert shop.c.post("/records/policies/security", data=data, follow_redirects=False).status_code == 303
    now = states()
    assert now["G6"] == "said" and now["G7"] == "open"
    assert any("must stay secret" in str(c["evidence"]) for c in policy.checks(storage.policy_get()))


def test_a_vendor_that_keeps_nothing_for_a_year_is_a_question(shop):
    v = vendors.named("CloudHost India") | {"role": "handles", "country": "India", "contract": "signed"}
    v["terms"] = {"safeguards": {"said": "yes"}, "year": {"said": "no"}}
    vid = vendors.save(v, "Asha")
    said = lambda: next(c for c in policy.checks(storage.policy_get()) if c["rule_id"] == "POL-014")  # noqa: E731
    assert "CloudHost India: does not keep data and logs for one year (Rule 8(3))" in str(said()["evidence"])
    assert said()["outcome"] == "Needs Review"
    v["terms"]["year"] = {"said": "yes"}
    vendors.save(v, "Asha", vid=vid)
    assert "one year" not in str(said()["evidence"])


def record(shop, kind, **more):
    r = shop.c.post("/cases", data={"type": kind, "title": "Letter 7", **more}, follow_redirects=False)
    return r if r.status_code != 303 else text(shop.c.get(r.headers["location"]).text)


def test_an_appeal_has_60_days_from_the_day_of_receipt(shop):
    got = local(0).fromtimestamp(0).replace(year=date.today().year - 1, month=12, day=20)
    page = record(shop, "board_letter", received_at=got.isoformat(timespec="minutes"))
    assert f"due {day((got + timedelta(days=60)).date())}" in page and "Set by law" in page
    assert "Show the Board that it is done" in page and "counts as a breach of the Act" in page


def test_the_day_in_the_letter_counts(shop):
    until = date.today() + timedelta(days=10)
    page = record(shop, "government_request", asked_by=until.isoformat())
    assert f"due {day(until)}, 23:59" in page and "The day that the letter names" in page
    assert "Rule 23(2) can forbid it" in page
    r = record(shop, "government_request", asked_by=(date.today() - timedelta(days=3)).isoformat())
    assert r.status_code == 400


def test_the_answer_to_a_person_says_what_may_be_left_out(shop):
    page = record(shop, "rights_access")
    assert "offences or cyber incidents (s.11(2))" in page and "forbade you to tell (Rule 23(2))" in page


def test_the_page_of_a_duty_shows_the_further_sentences(shop):
    page = text(shop.as_("asha").get("/prove/G6").text)
    assert "You have 60 days for an appeal" in page and "within a period of sixty days from the date of receipt" in page
