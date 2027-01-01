"""What the owner found when trying the register, the vendors and the notices on 2 January 2027. One part for each point.
Every company, every person and every text here is made up."""

import io
import json
import re
import time
from datetime import date

import pytest
from test_activity_pages import CONSENT, Shop, fields, good, text
from test_vendor_notice_pages import NOTICES, TEXT, VENDORS, notice, upload, vendor

from dpdp_guard import (
    activities,
    activity_file,
    activity_form,
    issues,
    notices,
    register,
    rulepack,
    steps,
    storage,
    vendors,
)

TODAY = date(2027, 1, 2)


@pytest.fixture
def shop(env):
    return Shop(env)


def system(name, types=(), services=(), kind="repo"):
    """A system whose last scan saw these types of data and these services."""
    sid = storage.save_source(
        None, kind, name, "https://github.com/example/" + name.lower().replace(" ", "-"), {}, "Asha"
    )
    sid = sid if isinstance(sid, str) else sid["id"]
    seen_again(sid, types, services)
    return sid


def seen_again(sid, types=(), services=()):
    src, scan = storage.get_source(sid), f"{sid}{time.time_ns()}"
    storage.create_scan(scan, src["target"], "", src["name"], source_id=sid, scan_type="org", initiator="Asha")
    storage.update_scan(scan, status="done", report={"meta": {"source_id": sid}}, created_at=time.time())
    body = {
        "v": issues.VERSION,
        "at": [],
        "n": 0,
        "types": {k: ["Code · app.py"] for k in types},
        "services": dict.fromkeys(services, "Code · package.json"),
    }
    storage.scan_places_save(scan, body)


def add(shop, **more):
    r = shop.c.post("/records/register/new", data=good(**more))
    assert r.status_code == 200, text(r.text)
    return next(a for a in activities.every() if a["name"] == more.get("name", "Enrol learners"))


# ---------------------------------------------------------------- 1. a vendor is complete only with a valid contract
WHOLE = {
    "name": "Parcel Co",
    "does": "Delivers",
    "role": "handles",
    "country": "India",
    "contact": "",
    "gets": ["NAME"],
    "words": {},
}
WHOLE |= {
    "contract": "signed",
    "signed_on": "2025-04-01",
    "ends_on": "2029-03-31",
    "terms": {"safeguards": {"said": "yes", "page": ""}},
}


@pytest.mark.parametrize(
    "more, said",
    [
        ({"contract": "none", "signed_on": "", "ends_on": ""}, "No contract"),
        ({"contract": "talks", "signed_on": "", "ends_on": ""}, "Contract not signed yet"),
        ({"ends_on": "2025-12-31"}, "Contract has ended"),
        ({"ends_on": "2027-02-20"}, "Contract ends in 49 days"),
        ({"ends_on": "2027-01-03"}, "Contract ends in 1 day"),
        ({"ends_on": "2027-01-02"}, "Contract ends today"),
        ({"terms": {}}, "Contract not read yet"),
        ({"terms": {"breach": {"said": "yes", "page": ""}}}, "Contract not read yet"),
        ({"terms": {"safeguards": {"said": "no", "page": ""}}}, "Contract does not ask for safeguards"),
        ({"ends_on": "", "words": {"ends_on": "in spring"}}, "When the contract ends is not clear"),
        ({"signed_on": ""}, "Signing date missing"),
        ({"contract": ""}, "Contract is missing"),
    ],
)
def test_1_a_vendor_without_a_valid_contract_is_never_complete(more, said):
    assert said in vendors.missing(WHOLE | more, TODAY)


def test_1_green_only_while_a_signed_contract_is_running():
    assert vendors.missing(WHOLE, TODAY) == [] and vendors.missing(WHOLE | {"ends_on": ""}, TODAY) == []
    own = WHOLE | {"role": "own", "contract": "none", "signed_on": "", "ends_on": "", "terms": {}}
    assert vendors.missing(own, TODAY) == []  # it decides on its own: section 8(2) is not about it


def test_1_taken_over_does_not_hide_that_there_is_no_contract(shop):
    storage.policy_save(
        "processors",
        [{"name": "HelpDesk", "service": "Tickets", "country": "India", "contract": "No contract"}],
        "Asha",
    )
    page = text(shop.c.get(VENDORS).text)
    assert "No contract and 3 more" in page and "Taken over" not in page  # one state in the list, the worst one
    page = text(shop.c.get(f"{VENDORS}/{vendors.every()[0]['id']}").text)
    assert "No contract" in page and "not looked at yet" in page


def test_1_the_list_shows_the_most_important_state_and_the_page_shows_all(shop):
    bad = {"ends_on": "2027-02-20", "signed_on": "", "terms": {"safeguards": {"said": "no", "page": ""}}, "gets": []}
    assert vendors.missing(WHOLE | bad, TODAY) == [
        "Contract does not ask for safeguards",
        "Contract ends in 49 days",
        "Signing date missing",
        "Which data they get is missing",
    ]
    shop.c.post(VENDORS + "/new", data=vendor(name="Mail Co", contract="talks", country="", gets=[], role=""))
    page = text(shop.c.get(VENDORS).text)
    assert "Contract not signed yet and 3 more" in page and "Country is missing" not in page
    page = text(shop.c.get(f"{VENDORS}/{vendors.every()[0]['id']}").text)
    for m in ("Contract not signed yet", "Which data they get is missing", "Country is missing", "not said"):
        assert m in page.split("Still open")[1]


# ---------------------------------------------------------------- 2. whose data
def test_2_every_group_can_be_chosen_those_of_the_profile_first(shop):
    storage.policy_save("profile", {"people": ["employees"]}, "Priya")
    page = shop.c.get("/records/register/new").text
    offered = re.findall(r'name="people" value="(\w+)"', page)
    assert offered[0] == "employees" and {"children", "guardian", "customers", "others"} <= set(offered)
    assert page.index('value="employees"') < page.index("data-more") < page.index('value="children"')


def test_2_a_group_that_the_profile_does_not_name_is_said(shop):
    storage.policy_save("profile", {"people": ["customers"]}, "Priya")
    a = add(shop, people=["customers", "children"])
    page = shop.c.get(f"/records/register/{a['id']}").text
    assert "Your profile does not name: Children under 18" in text(page) and 'href="/profile"' in page
    b = add(shop, name="Other", people=["customers"])
    assert "Your profile does not name" not in text(shop.c.get(f"/records/register/{b['id']}").text)


def test_2_childrens_data_in_a_system_is_asked_about(shop):
    sid = system("Learner app", ["CHILD", "NAME"])
    a = add(shop, data=["NAME", "CHILD"], systems=[sid])
    url = f"/records/register/{a['id']}"
    page = text(shop.c.get(url).text)
    assert "Data about children or guardians was found in Learner app. Is this activity about them?" in page
    assert "Complete" not in page.split("History")[0]
    storage.policy_save("profile", {"people": ["customers"]}, "Priya")
    raw = shop.c.get(url).text
    assert (
        raw.index('value="children"') < raw.index("data-more") < raw.index('value="employees"')
    )  # not behind "Show all"
    shop.c.post(url, data=fields(shop.c.get(url).text) | {"apart-people": "1"})
    page = text(shop.c.get(url).text)
    assert (
        "Is this activity about them?" not in page
        and "Complete" in page
        and "Children: not part of this activity, said by Priya" in page
    )
    b = add(shop, name="Teach children", data=["NAME", "CHILD"], people=["children"], systems=[sid])
    assert "Is this activity about them?" not in text(shop.c.get(f"/records/register/{b['id']}").text)


# ---------------------------------------------------------------- 3. nothing may contradict a scan
def test_3_data_that_a_scan_found_in_its_system_keeps_an_activity_open(shop):
    sid = system("Course app", ["NAME", "EMAIL"])
    a = add(shop, data=["NAME"], systems=[sid])
    url, words = f"/records/register/{a['id']}", "Email was found in Course app and is not in this activity"
    assert words in text(shop.c.get(url).text) and "Complete" not in text(shop.c.get(url).text).split("History")[0]
    assert "Does not match a scan" in text(shop.c.get("/records/register").text)
    data = fields(shop.c.get(url).text)
    shop.c.post(url, data=data | {"data": ["NAME", "EMAIL"]})
    page = text(shop.c.get(url).text)
    assert words not in page and "Complete" in page


def test_3_another_activity_of_the_same_system_can_hold_it(shop):
    sid = system("Course app", ["NAME", "EMAIL"])
    a = add(shop, data=["NAME"], systems=[sid])
    add(shop, name="Send news", data=["EMAIL"], systems=[sid])
    assert "was found in Course app" not in text(shop.c.get(f"/records/register/{a['id']}").text)


def test_3_a_person_can_say_that_it_is_no_part_of_this_activity(shop):
    sid = system("Course app", ["NAME", "EMAIL"])
    a = add(shop, data=["NAME"], systems=[sid])
    url = f"/records/register/{a['id']}"
    shop.c.post(url, data=fields(shop.c.get(url).text) | {"apart": ["EMAIL"]})
    page = text(shop.c.get(url).text)
    assert "and is not in this activity" not in page and "Email: not part of this activity, said by Priya" in page
    assert {r["category"] for r in storage.register_rows()} == {"NAME"}  # it is not recorded anywhere by that
    seen_again(sid, ["NAME", "EMAIL", "PHONE"])
    assert "Phone number was found in Course app" in text(shop.c.get(url).text)


def test_3_nobody_gets_it_and_a_service_in_the_system(shop):
    sid = system("Course app", ["NAME"], ["Mixpanel"])
    a = add(shop, data=["NAME"], systems=[sid])
    assert "Mixpanel was seen in Course app, and this activity says that nobody else gets the data" in text(
        shop.c.get(f"/records/register/{a['id']}").text
    )


def test_3_the_step_on_home_is_open_too(shop):
    sid = system("Course app", ["NAME", "EMAIL"])
    done = lambda: next(
        p["done"] for p in steps.records("default", storage.policy_get())["parts"] if p["key"] == "register"
    )  # noqa: E731
    a = add(shop, data=["NAME"], systems=[sid])
    assert not done()
    url = f"/records/register/{a['id']}"
    shop.c.post(url, data=fields(shop.c.get(url).text) | {"data": ["NAME", "EMAIL"]})
    assert done()


# ---------------------------------------------------------------- 4. the date of the law
def test_4_the_question_about_earlier_consent_names_the_day_of_the_rule_pack(shop, monkeypatch):
    assert "Did people agree before 13 May 2027?" in text(shop.c.get(NOTICES + "/new").text)
    pack = json.loads(json.dumps(rulepack.load(), default=str))
    next(o for o in pack["obligations"] if o["id"] == "N8")["effective"] = "2028-02-01"
    monkeypatch.setattr(rulepack, "load", lambda: pack)
    assert "Did people agree before 1 February 2028?" in text(shop.c.get(NOTICES + "/new").text)


# ---------------------------------------------------------------- 5. why, and what to write
def read_in(shop, body=TEXT, **more):
    shop.c.post(NOTICES + "/new", data=notice(**more), files={"file": ("n.txt", body.encode(), "text/plain")})
    return notices.every()[-1]


def test_5_each_open_part_says_why_and_what_to_write(shop):
    n = read_in(shop, "Privacy notice. " + "We respect your privacy and keep this page short for you. " * 4)
    page = text(shop.c.get(f"{NOTICES}/{n['id']}").text)
    open_ = [p for p in notices.shown(n) if p["state"] in ("missing", "review")]
    assert len(open_) >= 6
    for p in open_:
        assert p["why"] and p["write"] and p["why"] in page and p["write"] in page, p["id"]
    assert "Correct it" not in page and "It is in the text" in page and "It is missing" in page
    assert "You may nominate another person to exercise your rights" in page


def test_5_it_is_in_the_text_needs_the_sentence_or_the_page(shop):
    n = read_in(shop)
    url = f"{NOTICES}/{n['id']}"
    data = fields(shop.c.get(url).text, "nform")
    r = shop.c.post(url, data=data | {"p-WEB-DPR-004": "found"})
    assert r.status_code == 400 and "Write the sentence, or the page where it stands" in text(r.text)
    shop.c.post(url, data=data | {"p-WEB-DPR-004": "found", "w-WEB-DPR-004": "page 3, write to asha@vidya.example"})
    page = text(shop.c.get(url).text)
    assert "page 3, write to [e-mail address]" in page and "Said by Priya" in page
    assert "asha@vidya.example" not in str([dict(r) for r in storage._all("SELECT answers FROM notices")])
    shop.c.post(url, data=fields(shop.c.get(url).text, "nform") | {"p-WEB-NOT-005": "missing"})
    assert next(p for p in notices.shown(notices.every()[0]) if p["id"] == "WEB-NOT-005")["state"] == "missing"


# ---------------------------------------------------------------- 6. who answers questions
@pytest.mark.parametrize(
    "line, state",
    [
        ("Our grievance officer answers within 30 days: grievance@vidya.example.", "review"),
        ("Our Grievance Officer handles complaints and replies within 30 days: grievance@vidya.example.", "review"),
        ("For questions about your personal data, write to our grievance officer at grievance@vidya.example.", "found"),
        ("Our data protection officer is at dpo@vidya.example.", "found"),
        ("Our privacy officer answers your queries: privacy@vidya.example.", "found"),
    ],
)
def test_6_the_contact_must_be_for_questions_about_the_data(line, state):
    body = TEXT.replace("Our grievance officer answers within 30 days: grievance@vidya.example.", line)
    got = notices.points("n", body)["WEB-DPO-001"]
    assert got["state"] == state
    assert state == "found" or "complaints" in got["why"] and "questions" in got["why"]


def test_6_a_second_sentence_about_questions_is_enough():
    got = notices.points("n", TEXT + "Do you have questions about your data? Write to help@vidya.example.\n")[
        "WEB-DPO-001"
    ]
    assert got["state"] == "found" and "questions" in got["said"]


def test_6_a_notice_that_was_read_earlier_is_looked_at_with_the_same_rule(shop):
    """What an earlier version read is kept with its sentence, so nobody has to read the notice again."""
    n = read_in(shop)
    n["found"]["points"]["WEB-DPO-001"] = {
        "state": "found",
        "said": "Our grievance officer answers within 30 days: [e-mail address].",
        "why": "",
    }
    part = next(p for p in notices.shown(n) if p["id"] == "WEB-DPO-001")
    assert part["state"] == "review" and "questions" in part["why"] and part["write"]
    n["found"]["points"]["WEB-DPO-001"] = {
        "state": "found",
        "said": "Questions about your data: write to [e-mail address].",
        "why": "",
    }
    assert next(p for p in notices.shown(n) if p["id"] == "WEB-DPO-001")["state"] == "found"


def test_6_the_check_of_the_scanner_is_as_before():
    from dpdp_guard.scanners.documents import notice_result

    r = notice_result([("n", TEXT)])["website"]["rules"]["WEB-DPO-001"]["instances"][0]
    assert r["reason"] == "in_a_file"  # a scan still takes the grievance officer as the contact


# ---------------------------------------------------------------- 8. an address without https://
def test_8_https_is_added_to_an_address(shop):
    shop.c.post(NOTICES + "/new", data=notice(link="vidya.example/privacy"))
    assert notices.every()[0]["link"] == "https://vidya.example/privacy"
    for wrong in ("privacy", "see our website", "ftp://vidya.example/n", "javascript:alert(1)", "me@vidya.example"):
        r = shop.c.post(NOTICES + "/new", data=notice(link=wrong))
        assert r.status_code == 400 and "Write a link" in text(r.text), wrong


# ---------------------------------------------------------------- 9. labels on a phone
def test_9_every_value_in_a_list_has_its_label_for_a_phone(shop):
    shop.c.post(VENDORS + "/new", data=vendor(contract="none"))
    shop.c.post(NOTICES + "/new", data=notice())
    add(shop)
    for url, labels in (
        (VENDORS, ("Does", "Gets", "Country", "Contract")),
        (NOTICES, ("Version", "Valid from", "Text", "Says")),
        ("/records/register", ("Data", "Whose", "Allowed because", "Kept", "Who else")),
    ):
        row = re.search(r"<tbody>(.*?)</tbody>", shop.c.get(url).text, re.S)[1]
        assert [x.strip(": ") for x in re.findall(r'<span class="k">([^<]*)</span>', row)] == [*labels], url


# ---------------------------------------------------------------- 10. not a vendor of ours
def test_10_a_service_is_shown_by_its_plain_name_and_once(shop):
    system("Portal", [], ["Google Analytics (react-ga)", "Segment"])
    system("Website", [], ["Google Analytics"])
    page = text(shop.c.get(VENDORS).text)
    assert page.count("Google Analytics") == 1 and "react-ga" not in page and "Portal and Website" in page
    assert fields(shop.c.get(VENDORS + "/new?name=Google Analytics").text, "vform")["name"] == ["Google Analytics"]


def test_10_not_a_vendor_of_ours_has_a_reason_a_name_and_a_date(shop):
    sid = system("Portal", [], ["Mixpanel", "Segment"])
    assert shop.c.post(VENDORS + "/not-ours", data={"name": "Mixpanel"}).status_code == 400
    shop.c.post(VENDORS + "/not-ours", data={"name": "Mixpanel", "reason": "Only in test code"})
    page = shop.c.get(VENDORS).text
    top, aside = page.split('id="not-ours"')
    assert (
        "Mixpanel" not in top
        and "Segment" in top
        and "Only in test code" in aside
        and re.search(r"Priya, \d{1,2} \w+ 20\d\d", text(aside))
    )
    seen_again(sid, [], ["Mixpanel"])
    assert "Mixpanel" not in shop.c.get(VENDORS).text.split('id="not-ours"')[0]  # the same system: still answered
    system("Website", [], ["Mixpanel"])
    page = text(shop.c.get(VENDORS).text)
    assert "Mixpanel in the code of Portal and Website" in page and "You said on" in page  # another system: asked again
    shop.c.post(VENDORS + "/not-ours", data={"name": "Mixpanel", "reason": "It gets no personal data"})
    shop.c.post(VENDORS + "/not-ours", data={"name": "Mixpanel", "undo": "1"})
    assert "Mixpanel" in shop.c.get(VENDORS).text and 'id="not-ours"' not in shop.c.get(VENDORS).text
    assert (
        shop.as_("asha")
        .post(VENDORS + "/not-ours", data={"name": "Segment", "reason": "Only in test code"})
        .status_code
        == 403
    )


# ---------------------------------------------------------------- 11. old and new in the history
def test_11_the_history_shows_the_old_and_the_new_value(shop):
    shop.c.post(VENDORS + "/new", data=vendor(signed_on="2024-04-01", ends_on="2026-03-31"))
    (v,) = vendors.every()
    url = f"{VENDORS}/{v['id']}"
    shop.c.post(
        url,
        data=fields(shop.c.get(url).text, "vform")
        | {"ends_on": "2027-02-19", "gets": ["NAME"], "t-breach": "yes", "p-breach": "clause 7"},
    )
    page = text(shop.c.get(url).text)
    assert "Ends on: 31 March 2026 → 19 February 2027" in page and "Data they get: Name, Address → Name" in page
    assert "What the contract says: nothing → Tells us of a breach: yes, clause 7" in page
    a = add(shop)
    url = f"/records/register/{a['id']}"
    shop.c.post(
        url,
        data=fields(shop.c.get(url).text) | {"keep_n": "5", "basis": "employment", "nobody": "", "vendors": [v["id"]]},
    )
    page = text(shop.c.get(url).text)
    assert "How long: 3 years after the last sign-in → 5 years after the last sign-in" in page
    assert (
        "Why it is allowed: They agreed → Employment, 7(i)" in page and "Who else gets it: Nobody → Parcel Co" in page
    )
    n = read_in(shop)
    url = f"{NOTICES}/{n['id']}"
    shop.c.post(url, data=fields(shop.c.get(url).text, "nform") | {"version": "3.2"})
    assert "Version: 3.1 → 3.2" in text(shop.c.get(url).text)


# ---------------------------------------------------------------- 12. no name is made up
def test_12_the_name_of_a_proposal_is_empty_and_asked_for(shop):
    shop.entry("NAME", "Delivery of what people ordered", CONSENT, "1 year")
    (p,) = activities.proposals(activities.waiting())
    assert p["name"] == "" and p["purpose"] == "Delivery of what people ordered"
    url = f"/records/register/older/look?ids={p['ids'][0]}"
    page = shop.c.get(url).text
    assert fields(page)["name"] == [""] and "Give it a short name, for example: Enrol learners" in text(page)
    assert shop.c.post(url, data=fields(page)).status_code == 400
    listed = shop.c.get("/records/register/older").text
    assert (
        "Delivery of what people ordered" in listed
        and "btn-primary" not in listed.split("<main")[1].split("Put the ticked")[0]
    )


# ---------------------------------------------------------------- 13, 14. fewer badges, buttons that say what they do
def test_13_no_badge_on_typical_activities(shop):
    main = shop.c.get("/records/register/typical").text.split("<main")[1]
    assert "Suggested" not in main and "Suggestions." in main


def test_14_import_or_export_and_demo_only_where_it_is_on(shop, monkeypatch):
    page = shop.c.get("/records/register").text
    assert "Import or export" in page and ">More<" not in page
    assert "Load demo data" not in page and "Remove demo data" not in page
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    assert "Load demo data" in shop.c.get("/records/register").text
    monkeypatch.delenv("DPDP_DEMO_SITE")
    from dpdp_guard import demo

    demo.load_demo_data("register", "Priya")
    assert "Remove demo data" in shop.c.get("/records/register").text


# ---------------------------------------------------------------- 15. a long period on consent
ASK = "Does a law ask you to keep it longer?"


@pytest.mark.parametrize(
    "more, asked",
    [
        ({"keep_n": "8", "keep_start": "the payment"}, True),
        ({"keep_n": "3"}, False),
        ({"keep_n": "8", "basis": "employment"}, False),
        ({"keep_n": "8", "longer": "Companies Act 2013, section 128(5)"}, False),
        ({"own_cat": ["BANK"], "own_n": ["8"], "own_unit": ["year"], "own_start": ["the payment"]}, True),
    ],
)
def test_15_a_long_period_on_consent_is_only_a_question(shop, more, asked):
    a = add(shop, **more)
    page = shop.c.get(f"/records/register/{a['id']}").text
    assert ('id="long"' in page) is asked and activities.missing(a) == [] and "Complete" in text(page)
    assert not asked or ASK in text(page.split('id="long"')[1][:400])


# ---------------------------------------------------------------- 16. the sheet "Choices"
def test_16_the_file_to_fill_in_has_choices_and_lists(shop):
    from openpyxl import load_workbook

    shop.c.post(VENDORS + "/new", data=vendor(name="=1+1 Ltd"))
    wb = load_workbook(io.BytesIO(shop.c.get("/records/register/template.xlsx").content))
    assert wb.sheetnames == ["Data register", "Choices"]
    heads = [c.value for c in wb["Choices"][1]]
    column = lambda head: [
        r[heads.index(head)].value for r in wb["Choices"].iter_rows(min_row=2) if r[heads.index(head)].value
    ]  # noqa: E731
    assert "They agreed" in column("Why is it allowed?") and "Employment, 7(i)" in column("Why is it allowed?")
    assert set(column("Which data?")) == {v for _, v, _ in register.options()} and "Children under 18" in column(
        "Whose data?"
    )
    assert "Nobody" in column("Who else gets it?") and "=1+1 Ltd" in column("Who else gets it?")
    assert next(c for r in wb["Choices"].iter_rows(min_row=2) for c in r if c.value == "=1+1 Ltd").data_type == "s"
    lists = {
        str(v.sqref).rstrip("0123456789").split("2:")[0]: v.formula1
        for v in wb["Data register"].data_validations.dataValidation
    }
    names = [h for h, _ in activity_file.HEADS.values()]
    one = {"Why is it allowed?", "What else is it used for?", "Exemption for children's data", "Who looks after it?"}
    from openpyxl.utils import get_column_letter

    assert {names[i] for i in range(len(names)) if get_column_letter(i + 1) in lists} >= one
    assert all(f.startswith("Choices!$") for f in lists.values())


def test_16_every_word_of_the_choices_is_understood(shop):
    """A person copies the words of the sheet into the cells: each of them must be read."""
    from openpyxl import load_workbook

    shop.c.post(VENDORS + "/new", data=vendor())
    shop.c.post(NOTICES + "/new", data=notice())
    wb = load_workbook(io.BytesIO(shop.c.get("/records/register/template.xlsx").content))
    ws, choices = wb["Data register"], wb["Choices"]
    heads, names = [c.value for c in choices[1]], [c.value for c in ws[1]]
    ws.delete_rows(2, ws.max_row)
    n = 0
    for head in heads:
        for (word,) in choices.iter_rows(
            min_row=2, min_col=heads.index(head) + 1, max_col=heads.index(head) + 1, values_only=True
        ):
            if word:
                n += 1
                row = {"What do you do?": f"Row {n}", head: word}
                ws.append([row.get(x) for x in names])
    out = io.BytesIO()
    wb.save(out)
    page = upload(shop, out.getvalue()).text
    assert n > 50 and f"{n} new, 0 changed" in text(page) and "could not take over" not in page


# ---------------------------------------------------------------- 17. names of roles
def test_17_no_page_of_the_records_names_an_old_role(shop):
    from pathlib import Path

    here = Path(activities.__file__).parent
    own = ["activities", "activity_file", "activity_form", "vendors", "notices", "records", "routes_records"]
    files = [here / f"{n}.py" for n in own] + [here / "records.yaml"]
    files += [
        here / "templates" / f"{n}.html"
        for n in (
            "activities",
            "activity",
            "older",
            "typical",
            "vendors",
            "vendor",
            "notices",
            "notice",
            "import",
            "_records_css",
            "_records_nav",
            "_types",
        )
    ]
    for f in files:
        assert not re.search(r"Compliance [Mm]anager|\b[Ee]ngineer", f.read_text(encoding="utf-8")), f.name


def test_11_every_question_of_an_activity_has_a_name_in_the_history():
    assert set(activity_form.NAMES) == set(activity_file.HEADS)


# ---------------------------------------------------------------- 7. a link never leads inside
REFUSED = "This address is inside a network"


@pytest.mark.parametrize(
    "link",
    [
        "http://127.0.0.1",
        "http://10.0.0.5",
        "http://localhost/n",
        "http://169.254.169.254/latest",
        "http://192.168.1.4/privacy",
    ],
)
def test_7_an_address_inside_a_network_is_refused(link):
    got = notices.read_link(link)
    assert got["state"] == "failed" and got["why"].startswith(REFUSED)
    assert notices.read_link("http://[::1]/")["state"] == "failed"


@pytest.mark.parametrize("to", ["http://127.0.0.1:{port}/inside", "http://10.0.0.5/", "http://169.254.169.254/latest"])
def test_7_a_public_page_that_leads_inside_is_refused(to, monkeypatch):
    """A page on this computer stands for the public one: only its name counts as public here."""
    import http.server
    import threading

    from dpdp_guard.scanners import website

    asked = []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            asked.append(self.path)
            self.send_response(302 if self.path == "/privacy" else 200)
            if self.path == "/privacy":
                self.send_header("Location", to.format(port=self.server.server_port))
            self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        was = website._is_public
        monkeypatch.setattr(website, "_is_public", lambda h: h == "public.localtest.example" or was(h))
        import socket

        real = socket.getaddrinfo
        monkeypatch.setattr(
            socket,
            "getaddrinfo",
            lambda h, *a, **k: real("127.0.0.1" if h == "public.localtest.example" else h, *a, **k),
        )
        for name in ("http_proxy", "HTTP_PROXY"):
            monkeypatch.delenv(name, raising=False)
        got = notices.read_link(f"http://public.localtest.example:{server.server_port}/privacy")
    finally:
        server.shutdown()
        server.server_close()
    assert got["state"] == "failed" and got["why"].startswith("This page leads to an address inside a network"), got
    assert asked == ["/privacy"]  # the address inside was never asked
