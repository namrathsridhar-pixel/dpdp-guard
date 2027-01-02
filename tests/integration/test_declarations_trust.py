"""Stage B0 (specs/13-register-and-policies.md, section 3): nothing typed is lost, and a blank, a "Not sure", a placeholder or
a bare "Yes" is never shown as proof. One test or more for each numbered fault. Made-up declarations only."""

import io
from datetime import date

import pytest
from helpers import as_user, member, save_import

from dpdp_guard import datatypes, declared, policy, register


def check(rid, profile, today=None):
    return next(c for c in policy.checks(profile, today) if c["rule_id"] == rid)


def yes(section, **other):
    return {**{q["id"]: "Yes" for q in policy.questions(section) if q["kind"] == "yn"}, **other}


CONTACT = {
    "dpo_name": "Asha",
    "dpo_email": "asha@acme.example",
    "grievance_email": "g@acme.example",
    "published": "Yes",
    "in_responses": "Yes",
}
BREACH = {"owner": "Ops", "board_report_hours": 72, "board_without_delay": "Yes", "notify_principals": "Yes"}


# ---------------------------------------------------------------- policy profile
@pytest.mark.parametrize("blank", ["", "Not sure", None])
def test_1_a_blank_or_not_sure_stays_open(blank):
    for rid, section, data in (("POL-002", "contacts", CONTACT), ("POL-003", "breach", BREACH)):
        assert check(rid, {section: data})["stated"]
        for q in policy.questions(section):
            if q["kind"] == "yn" and not q.get("tag"):  # a tagged question rests on good practice or another law
                c = check(rid, {section: {**data, q["id"]: blank}})
                assert c["outcome"] == "Needs Review" and not c.get("stated") and q["short"] in str(c["evidence"])


@pytest.mark.parametrize(
    "days,refused", [("0", True), ("91", True), ("-3", True), ("soon", True), ("1", False), ("90", False), ("", False)]
)
def test_2_reply_time_is_1_to_90_days(days, refused):
    said = policy.problems("contacts", {"response_days": days})
    assert bool(said) is refused and (not refused or "Rule 14(3)" in said[0])
    assert check("POL-001", {"contacts": {"response_days": 0}})["outcome"] == "Needs Review"


def test_3_not_applicable_only_after_an_explicit_answer():
    empty = {c["rule_id"]: c["outcome"] for c in policy.checks({})}
    assert set(empty.values()) == {"Needs Review"} and {"POL-005", "POL-006", "POL-013", "POL-014"} <= set(empty)
    no = {"vendor_terms": {"uses_vendors": "No"}, "children": {"processes_children": "No", "disability": "No"}}
    assert [check(r, no)["outcome"] for r in ("POL-005", "POL-014", "POL-013", "POL-004")] == ["Not Applicable"] * 4
    half = {"children": {"processes_children": "No"}}
    assert check("POL-013", half)["outcome"] == "Needs Review"
    assert check("POL-005", {"vendor_terms": {"uses_vendors": "Yes"}})["evidence"] == ["Vendors: none listed"]


def test_4_a_vendor_without_a_country_is_not_in_india():
    row = {"name": ["Mailer"], "country": [""], "contract": ["Signed"]}
    vendors = policy.normalise("processors", row)
    assert vendors[0]["country"] == ""
    terms = yes("vendor_terms")
    c = check("POL-014", {"processors": vendors, "vendor_terms": terms})
    assert not c.get("stated") and "country not given for Mailer" in str(c["evidence"])
    for india in ("India", "IN", "india."):
        assert check("POL-014", {"processors": [{**vendors[0], "country": india}], "vendor_terms": terms})["stated"]
    abroad = [{**vendors[0], "country": "Ireland"}]
    assert not check("POL-014", {"processors": abroad, "vendor_terms": {"contract_safeguards": "Yes"}}).get("stated")
    assert policy.transfers({"processors": abroad}) == abroad and not policy.transfers({"processors": vendors})


@pytest.mark.parametrize("text", ["none yet", "asdf", "child ticks a box"])
def test_5_the_parent_is_checked_in_one_of_three_ways(text):
    old = {"children": {"processes_children": "Yes", "method": text}}
    c = check("POL-004", old)
    assert c["outcome"] != "Passed" and not c.get("stated") and "Rule 10(1)" in str(c["evidence"])
    assert policy.upgraded(old)["children"]["method_note"] == text  # nothing typed is lost
    for way in policy.PARENT_CHECK:
        assert check("POL-004", {"children": {"processes_children": "Yes", "method": way}})["stated"]
    form = {"processes_children": "Yes", "method": "token", "method_note": "DigiLocker at sign-up"}
    saved = policy.normalise("children", form)
    assert saved["method"] == "token" and saved["method_note"] == "DigiLocker at sign-up"


@pytest.mark.parametrize(
    "ends,outcome",
    [
        ("31/12/2020", "Failed"),
        ("31 Dec 2020", "Failed"),
        ("December 31, 2020", "Failed"),
        ("2020-12-31", "Failed"),
        ("end of next year", "Needs Review"),
        ("", "stated"),
        ("31/12/2099", "stated"),
    ],
)
def test_6_contract_end_dates_are_read(ends, outcome):
    c = check("POL-005", {"processors": [{"name": "V", "contract": "Signed", "expires": ends}]}, date(2026, 12, 22))
    assert ("stated" if c.get("stated") else c["outcome"]) == outcome


@pytest.mark.parametrize("text", ["n/a", "N.A.", "tbd", "none", "-", "x", "xxx", "?", " "])
def test_6_placeholders_are_no_answer(text):
    assert declared.is_nothing(text)
    assert check("POL-006", {"purposes": [{"purpose": "ads", "notice_version": text}]})["outcome"] == "Failed"
    assert not text.strip() or policy.problems("purposes", {"notice_version": [text]})


@pytest.mark.parametrize("text", ["v3", "v3 (Nov 2026)", "2", "A", "Ops", "Naina"])
def test_6_real_answers_are_not_placeholders(text):
    assert not declared.is_nothing(text)


@pytest.mark.parametrize("third,stated", [("No", True), ("Not sure", False), ("", False), ("Yes", False)])
def test_7_the_third_schedule_must_be_settled(third, stated):
    c = check("POL-012", {"retention": yes("retention", notice_48h=""), "organisation": {"third_schedule": third}})
    assert bool(c.get("stated")) is stated and c["outcome"] == "Needs Review"


def test_8_a_yes_is_stated_never_passed():
    for section in ("notice", "consent", "rights", "security"):
        rid = next(k for k, v in policy.ANSWER_CHECKS.items() if v == section)
        c = check(rid, {section: yes(section)})
        assert c["outcome"] == "Needs Review" and c["stated"] and c["evidence"][0] == "Stated, not proven"
        first = next(q["id"] for q in policy.questions(section) if q["kind"] == "yn")
        assert check(rid, {section: yes(section, **{first: "No"})})["outcome"] == "Failed"


def test_8_a_step_with_good_answers_is_done(env):
    prof = {"security": yes("security")}
    by_id = {c["rule_id"]: c for c in policy.checks(prof)}
    assert policy.step_state("security", prof, by_id) == "done"


# ---------------------------------------------------------------- data register
@pytest.fixture
def owner(env):
    _, _, storage = env
    member(storage, "asha", [])
    return as_user(env, member(storage, "cara", ["compliance_manager"])["id"]), storage


ENTRY = {
    "category": "EMAIL",
    "purpose": "Orders",
    "basis": "Consent (s.6)",
    "retention": "3 years",
    "shared_with": "AWS SES",
}


def test_9_and_18_an_entry_is_never_overwritten_silently_and_old_text_is_kept(owner):
    c, storage = owner
    c.post("/register", data=ENTRY)
    page = c.post("/register", data={**ENTRY, "purpose": "Newsletter", "shared_with": ""})
    assert "already declared" in page.text and "Nothing was changed" in page.text and "AWS SES" in page.text
    row = storage.register_rows()[0]
    assert row["purpose"] == "Orders" and not [h for h in storage.register_history() if h["was"]]
    c.post("/register", data={**ENTRY, "purpose": "Newsletter", "rid": row["id"]})
    h = storage.register_history()[0]
    assert h["was"]["purpose"] == "Orders" and h["became"]["purpose"] == "Newsletter" and h["by"] and h["at"]
    assert "Earlier versions" in c.get("/records/register/entries").text
    c.post(f"/register/{row['id']}/delete")
    assert storage.register_history()[0]["was"]["purpose"] == "Newsletter" and not storage.register_rows()


def test_10_an_empty_cell_or_missing_column_changes_nothing(owner):
    c, storage = owner
    c.post("/register", data=ENTRY)
    csv = b"Category,Purpose,Retention\nEmail,Orders and receipts,\nPhone,Delivery,1 year\nColour,x,\n"
    page = c.post("/register/import", files={"file": ("r.csv", csv, "text/csv")})
    assert "1 new, 1 changed, 0 unchanged, 1 not in the list, 0 not readable" in page.text  # "Colour": the page asks
    assert "Nothing is saved yet" in page.text and "“Colour” is not in the list. Add it as a data type?" in page.text
    assert storage.register_rows()[0]["purpose"] == "Orders"
    save_import(c, page)
    row = next(r for r in storage.register_rows() if r["category"] == "EMAIL")
    assert {k: row[k] for k in ("purpose", "basis", "retention", "shared_with")} == {
        **{"purpose": "Orders and receipts", "basis": "Consent (s.6)", "retention": "3 years", "shared_with": "AWS SES"}
    }


def test_10_a_second_row_for_a_type_is_another_use_and_the_same_purpose_is_reported_not_merged():
    rows, problems = register.parse_rows(
        [["Category", "Purpose"], ["Email", "Orders"], ["Email", "Ads"], ["Email", "orders"]]
    )
    assert [r["purpose"] for r in rows] == ["Orders", "Ads"] and len(problems) == 1 and "twice" in problems[0]


def test_11_a_long_file_is_refused_as_a_whole():
    head = ["Category", "Purpose"]
    rows, problems = register.parse_rows([head] + [["Email", "x"]] * (register.MAX_ROWS + 1))
    assert not rows and "Nothing was read" in problems[0]
    data = "\n".join(["Category,Purpose"] + ["Phone,x"] * 300 + ["Email,late"]).encode()
    assert {r["category"] for r in register.parse_rows(register.read_table("a.csv", data))[0]} == {"PHONE", "EMAIL"}
    from openpyxl import Workbook

    wb, buf = Workbook(), io.BytesIO()
    for _ in range(register.MAX_ROWS + 5):
        wb.active.append(["Email", "x"])
    wb.save(buf)
    assert "Nothing was read" in register.parse_rows(register.read_table("a.xlsx", buf.getvalue()))[1][0]


@pytest.mark.parametrize(
    "text,basis",
    [
        ("Legitimate interests", ""),
        ("Without consent", ""),
        ("Contract", ""),
        ("No consent needed", ""),
        ("Consent", "Consent (s.6)"),
        ("consent (s.6)", "Consent (s.6)"),
        ("Section 7", "Legitimate use (s.7)"),
        ("Employment", "Employment (s.7(i))"),
    ],
)
def test_12_only_a_basis_of_the_act_is_read(text, basis):
    rows, problems = register.parse_rows([["Category", "Legal basis"], ["Email", text]])
    assert rows[0].get("basis", "") == basis and bool(problems) is not bool(basis)


@pytest.mark.parametrize(
    "text,days",
    [
        ("3 years after the account closes", 1095),
        ("90 days", 90),
        ("18 months", 540),
        ("1 year or 8 years", None),
        ("30 days after 3 years", None),
        ("1.5 years", None),
        ("as long as needed", None),
        ("3 years, or as long as a law requires", None),
        ("tbd", None),
        ("0 days", None),
    ],
)
def test_13_a_period_is_one_number_and_one_unit(text, days):
    assert policy.retention_days(text) == days


def test_13_what_cannot_be_checked_is_not_complete():
    seen = {"meta": {}, "inventory": {}}
    ask = lambda **k: next(i for i in register.compare(seen, [{**ENTRY, **k}]) if i["rule_id"] == "REG-002")
    assert ask()["outcome"] == "Passed"
    for text in ("forever", "as long as needed", "1 year or 8 years"):
        c = ask(retention=text)
        assert c["outcome"] == "Needs Review" and text in str(c["evidence"])  # the words as they were typed
    assert (
        "Rule 8(3)" in str(ask(retention="30 days")["evidence"])
        and ask(retention="30 days")["outcome"] == "Needs Review"
    )
    assert ask(retention="tbd")["outcome"] == "Failed" and ask(purpose="x")["outcome"] == "Failed"


@pytest.mark.parametrize(
    "service,shared,known",
    [
        ("Heap", "Cheap Hosting Ltd", False),
        ("Meta Pixel", "metadata team", False),
        ("Segment", "customer segments team", False),
        ("Branch", "Branch offices", False),
        ("Hotjar", "we stopped using Hotjar", False),
        ("Google Analytics (react-ga)", "Google Analytics", True),
        ("Meta / Facebook SDK", "Facebook", True),
        ("Meta Pixel", "Meta, Google", True),
        ("Google Analytics", "GA4", True),
        ("Google Analytics", "Google India Private Limited", True),
        ("Heap", "Heap Inc., Razorpay", True),
        ("Hotjar", "Hotjar for the website", True),
        ("LinkedIn Insight", "LinkedIn", True),
        ("Mixpanel", "", False),
    ],
)
def test_14_services_match_by_whole_names(service, shared, known):
    assert register.is_declared(service, [{"shared_with": shared}]) is known
    assert register.is_declared(service, [], [shared]) is known


def test_15_one_id_does_not_declare_every_id():
    form = {
        "inventory": {"website": {"forms": [{"url": "https://a.example/kyc", "pii": ["government_id"]}]}},
        "meta": {},
    }
    ask = lambda *cats: next(
        i for i in register.compare(form, [{**ENTRY, "category": c} for c in cats]) if i["rule_id"] == "REG-001"
    )
    assert ask("PAN")["outcome"] == "Needs Review" and "which ones?" in str(ask("PAN")["evidence"])
    assert ask("EMAIL")["outcome"] == "Failed"
    assert ask(*datatypes.WEB_CATEGORY["government_id"])["outcome"] == "Passed"


def test_16_an_own_type_is_changed_in_place(owner):
    c, storage = owner
    c.post("/register/types", data={"name": "Loan reference", "words": "loan_ref"})
    t = storage.custom_types()[0]
    c.post("/register", data={**ENTRY, "category": t["key"]})
    c.post(
        "/register/types", data={"tid": t["id"], "name": "Loan number", "words": "loan_ref, loan_no", "sensitive": "on"}
    )
    now = storage.custom_types()
    assert len(now) == 1 and now[0]["id"] == t["id"] and now[0]["key"] == t["key"]
    assert now[0]["name"] == "Loan number" and now[0]["sensitive"] and "loan_no" in now[0]["words"]
    assert [r["category"] for r in storage.register_rows()] == [t["key"]]  # its entry is still there


def test_17_another_organisations_entry_cannot_be_taken(owner):
    c, storage = owner
    theirs = storage.register_save({**ENTRY, "purpose": "Theirs"}, "x", "other-org")
    kind = storage.custom_type_save(
        {"key": "CUSTOM_X", "name": "Theirs", "sensitive": False, "pattern": "", "words": ["x_ref"]}, "x", "other-org"
    )
    assert c.post("/register", data={**ENTRY, "rid": theirs}).status_code == 404
    assert c.post(f"/register/{theirs}/delete").status_code == 404
    assert c.post(f"/register/types/{kind}/delete").status_code == 404
    assert c.post("/register/types", data={"tid": kind, "name": "Mine", "words": "abc_ref"}).status_code == 404
    assert storage.register_rows("other-org")[0]["purpose"] == "Theirs" and not storage.register_rows()
    assert storage.custom_types("other-org")[0]["name"] == "Theirs"


def test_19_and_20_the_law_is_quoted_right(owner):
    page = owner[0].get("/records/register/entries").text
    assert "s.7(d)" in page and "exception in s.8(7)" in page and "The Act does not ask for a register" in page
    reasons = {k: v["reason"] for k, v in register.CHECKS.items()}
    assert "s.11(1)(b)" in reasons["REG-003"] and "must be told" not in reasons["REG-003"]
    assert all("record helps you" in r for r in reasons.values())


def test_a_refused_step_shows_what_was_typed(owner):
    c, storage = owner
    page = c.post("/records/policies/requests", data={"contact_name": "Asha Rao", "reply_days": "two weeks"})
    assert page.status_code == 400 and "Not saved yet" in page.text and "Asha Rao" in page.text
    assert "contacts" not in storage.policy_get()


def test_a_tampered_import_is_refused(owner):
    c, storage = owner
    for rows in (
        "nope",
        '[{"category":"NOPE","given":{}}]',
        '[{"category":"EMAIL","given":{"basis":"Legitimate interests"}}]',
    ):
        assert c.post("/register/import/save", data={"rows": rows}).status_code == 400
    assert not storage.register_rows()
