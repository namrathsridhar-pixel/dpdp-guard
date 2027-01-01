"""Vendors, notices and the Excel file of the register. Every company, every person and every text here is made up."""

import html
import io
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from helpers import as_user, member
from test_activity_pages import CONSENT, WORK, Shop, fields, good, text

from dpdp_guard import (
    activities,
    activity_file,
    activity_form,
    demo,
    demo_data,
    notices,
    policy,
    register,
    steps,
    storage,
    vendors,
)

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from document_helpers import pdf, word  # noqa: E402

VENDORS, NOTICES = "/records/vendors", "/records/notices"
OLD = [
    {"name": "CloudHost India", "service": "Hosting", "country": "India", "contract": "Signed", "expires": "31/03/2029", "categories": "All learner data", "t_breach": "Yes", "t_erase": "No"},
    {"name": "HelpDesk", "service": "", "country": "", "contract": "No contract", "expires": "", "categories": "", "role": "own"},
    {"name": "SMS Co", "service": "Codes", "country": "India", "contract": "Signed", "expires": "in spring", "categories": ""},
]  # fmt: skip
TEXT = """Vidya Online Academy: privacy notice
We collect your name, email address and phone number to create your account and to send you course updates.
You may withdraw your consent at any time by writing to privacy@vidya.example.
You have the right to access, correct and erase your personal data; write to privacy@vidya.example.
You may complain to the Data Protection Board of India.
Our grievance officer answers within 30 days: grievance@vidya.example.
"""


@pytest.fixture
def shop(env):
    return Shop(env)


@pytest.fixture
def three(shop):
    storage.policy_save("processors", OLD, "Asha")
    return shop


def vendor(**more):
    given = {"name": "Parcel Co", "does": "Delivers parcels", "gets": ["NAME", "ADDRESS"], "country": "India"}
    return {
        **given,
        "contract": "signed",
        "signed_on": "2026-04-01",
        "ends_on": "2029-03-31",
        "role": "handles",
        **more,
    }


# ---------------------------------------------------------------- vendors
def test_vendors_of_the_questionnaire_are_in_the_list_as_they_are(three):
    page = text(three.c.get(VENDORS).text)
    assert page.count(" more ") == 3 and "ends 31 March 2029" in page and "“All learner data”" in page
    cloud, desk, sms = vendors.every()
    for v in (cloud, desk, sms):
        assert "Taken over, not looked at yet" in text(three.c.get(f"{VENDORS}/{v['id']}").text)
    assert cloud["ends_on"] == "2029-03-31" and not cloud["signed_on"] and not cloud["gets"] and not cloud["role"]
    assert cloud["terms"] == {"breach": {"said": "yes", "page": ""}, "erase": {"said": "no", "page": ""}}
    assert desk["role"] == "own" and not desk["country"]
    assert not sms["ends_on"] and sms["words"]["ends_on"] == "in spring"  # no date is made of it
    assert storage._all("SELECT * FROM vendors") == []  # looking at the list keeps nothing


def results():
    return [
        (i["rule_id"], i["outcome"], sorted(i["evidence"]))
        for i in policy.checks(policy.upgraded(storage.policy_get()))
    ]


def test_opening_and_saving_a_vendor_changes_no_result(three):
    before = results()
    for v in vendors.every():
        url = f"{VENDORS}/{v['id']}"
        r = three.c.post(url, data=fields(three.c.get(url).text, "vform"))
        assert r.status_code == 200 and "Taken over" not in text(r.text)
        assert results() == before
    assert all(v["looked_at"] for v in vendors.every()) and len(vendors.every()) == 3
    page = text(three.c.get(VENDORS).text)
    assert "Taken over" not in page and "in spring" in text(three.c.get(f"{VENDORS}/{vendors.every()[2]['id']}").text)


def test_a_vendor_is_added_changed_and_deleted(shop):
    assert "An empty list is no answer" in text(shop.c.get(VENDORS).text)
    r = shop.c.post(
        VENDORS + "/new",
        data=vendor(
            **{
                "t-breach": "yes",
                "p-breach": "clause 7.2",
                "t-year": "no",
                "t-safeguards": "yes",
                "contact": "the data desk",
            }
        ),
    )
    (v,) = vendors.every()
    assert r.status_code == 200 and vendors.missing(v) == [] and "Complete" in text(r.text)
    assert v["terms"] == {
        "safeguards": {"said": "yes", "page": ""},
        "breach": {"said": "yes", "page": "clause 7.2"},
        "year": {"said": "no", "page": ""},
    }
    assert storage.policy_get()["vendor_terms"]["uses_vendors"] == "Yes"
    assert storage.policy_get()["processors"][0]["contract"] == "Signed"
    data = fields(r.text, "vform")
    shop.c.post(f"{VENDORS}/{v['id']}", data=data | {"contract": "none"})
    assert vendors.every()[0]["ends_on"] == "" and shop.c.post(f"{VENDORS}/{v['id']}", data=data).status_code == 409
    a = activities.save(activity_form.empty(name="Deliver", vendors=[{"id": v["id"], "gets": []}]), "Priya")
    assert "Deliver" in shop.c.get(f"{VENDORS}/{v['id']}").text
    shop.c.post(f"{VENDORS}/{v['id']}/delete")
    assert vendors.every() == [] and activities.one(a)["vendors"] == []
    assert activities.ASKED["others"] in activities.missing(activities.one(a))  # never "Nobody" by itself


@pytest.mark.parametrize(
    "more, said",
    [
        ({"name": ""}, "Write the name of the vendor"),
        ({"signed_on": (date.today() + timedelta(days=2)).isoformat()}, "Choose a date that is not in the future"),
        ({"ends_on": "2025-01-01"}, "The contract ends before it was signed"),
        ({"ends_on": "soon"}, "Choose a date"),
        ({"does": "x" * 161}, "At most 160 characters"),
    ],
)
def test_a_fault_in_a_vendor_says_what_to_correct(shop, more, said):
    r = shop.c.post(VENDORS + "/new", data=vendor(**more))
    assert r.status_code == 400 and said in text(r.text) and vendors.every() == []


def test_the_same_vendor_is_not_added_twice(three):
    r = three.c.post(VENDORS + "/new", data=vendor(name="cloudhost  INDIA"))
    assert r.status_code == 400 and "in your list already" in r.text and len(vendors.every()) == 3


def test_no_vendors_is_an_answer_and_an_empty_list_is_not(shop):
    check = lambda: next(i for i in policy.checks(policy.upgraded(storage.policy_get())) if i["rule_id"] == "POL-005")  # noqa: E731
    assert check()["outcome"] == "Needs Review"
    shop.c.post(VENDORS + "/none")
    page = text(shop.c.get(VENDORS).text)
    assert check()["outcome"] == "Not Applicable"
    assert "You have no vendors" in page and "Said by Priya on" in page, page[-500:]
    shop.c.post(VENDORS + "/none", data={"undo": "1"})
    assert check()["outcome"] == "Needs Review"
    shop.c.post(VENDORS + "/new", data=vendor())
    assert shop.c.post(VENDORS + "/none").status_code == 409


def test_a_service_that_a_scan_saw_stands_on_top(shop, monkeypatch):
    seen = [
        {
            "id": "s1",
            "name": "Shop website",
            "kind": "website",
            "types": {},
            "services": {"Razorpay": "Website · checkout.example", "Hotjar": "Website · x"},
        }
    ]
    import dpdp_guard.routes_records as routes

    monkeypatch.setattr(routes, "seen_by_scans", lambda u: seen)
    page = text(shop.c.get(VENDORS).text)
    assert "Seen by your scans, and not in your list" in page and "Razorpay on Shop website" in page
    new = shop.c.get(VENDORS + "/new?name=Razorpay").text
    data = fields(new, "vform")
    assert (
        data["name"] == ["Razorpay"]
        and data["country"] == [""]
        and "contract" not in data
        and "Only the name is known" in new
    )
    assert fields(shop.c.get(VENDORS + "/new?name=Something").text, "vform")["name"] == [""]  # not seen by any scan
    shop.c.post(VENDORS + "/new", data=data)
    page = text(shop.c.get(VENDORS).text)
    assert "Razorpay on Shop website" not in page and "Hotjar on Shop website" in page


def test_a_contract_that_ends_within_60_days_is_due_soon(shop):
    for name, days in (("In time", 200), ("Soon", 59), ("Over", -3)):
        shop.c.post(VENDORS + "/new", data=vendor(name=name, ends_on=(date.today() + timedelta(days=days)).isoformat()))
    due = steps.due_soon("default", storage.get_user(shop.ids["priya"]), policy.upgraded(storage.policy_get()))
    assert [(d["what"], d["late"]) for d in due if "Contract" in d["what"]] == [
        ("Contract with Over ends", True),
        ("Contract with Soon ends", False),
    ]


def test_the_old_step_shows_the_list_and_writes_no_second_one(three):
    (cloud, *_) = vendors.every()
    three.c.post(f"{VENDORS}/{cloud['id']}", data=fields(three.c.get(f"{VENDORS}/{cloud['id']}").text, "vform"))
    page = three.c.get("/records/policies?step=processors").text
    assert "3 vendors in your list" in text(page) and 'name="country"' not in page
    marks = {m: re.search(rf'name="seen_{m}" value="([^"]*)"', page)[1] for m in ("processors", "vendor_terms")}
    three.c.post("/policy/processors", data={f"seen_{k}": v for k, v in marks.items()} | {"uses_vendors": "Yes"})
    assert [v["name"] for v in vendors.every()] == ["CloudHost India", "HelpDesk", "SMS Co"]


# ---------------------------------------------------------------- notices
def notice(**more):
    return {"name": "Website privacy notice", "version": "3.1", "valid_from": "2026-10-01", "link": "", **more}


@pytest.mark.parametrize("kind", ["txt", "pdf", "docx"])
def test_a_notice_in_a_file_is_read_and_each_point_is_shown(shop, kind):
    body = {"txt": TEXT.encode(), "pdf": pdf(TEXT), "docx": word(*TEXT.splitlines())}[kind]
    media = {
        "txt": "text/plain",
        "pdf": "application/pdf",
        "docx": next(k for k, v in notices.TYPES.items() if v == "word"),
    }[kind]
    r = shop.c.post(NOTICES + "/new", data=notice(), files={"file": (f"notice.{kind}", body, media)})
    (n,) = notices.every()
    assert r.status_code == 200 and n["found"]["state"] == "done", n["found"]
    seen = {p["id"]: p["state"] for p in notices.shown(n)}
    assert seen["WEB-NOT-002"] == seen["WEB-NOT-003"] == seen["WEB-NOT-004"] == "found"
    assert seen["WEB-NOT-005"] == seen["WEB-DPO-001"] == "review" and seen["WEB-DPR-004"] == "missing"
    page = text(r.text)
    assert (
        "You may withdraw your consent at any time by writing to [e-mail address]." in page
        and "privacy@vidya.example" not in page
    )
    got = shop.c.get(f"{NOTICES}/{n['id']}/file")
    assert got.content == body and got.headers["content-disposition"] == f'attachment; filename="notice.{kind}"'
    assert got.headers["x-content-type-options"] == "nosniff"


def test_a_person_corrects_one_point_and_the_rest_stays_as_it_was_read(shop):
    shop.c.post(NOTICES + "/new", data=notice(), files={"file": ("n.txt", TEXT.encode(), "text/plain")})
    (n,) = notices.every()
    url = f"{NOTICES}/{n['id']}"
    data = fields(shop.c.get(url).text, "nform")
    shop.c.post(url, data=data | {"p-WEB-DPR-004": "found", "w-WEB-DPR-004": "page 2"})
    point = next(p for p in notices.shown(notices.one(n["id"])) if p["id"] == "WEB-DPR-004")
    assert point["state"] == "found" and point["read"]["state"] == "missing" and point["mine"]["by"] == "Priya"
    assert "Said by Priya" in text(shop.c.get(url).text) and "The app read: not found" in text(shop.c.get(url).text)
    shop.c.post(url, data=fields(shop.c.get(url).text, "nform") | {"p-WEB-DPR-004": "read"})
    assert notices.one(n["id"])["answers"] == {}
    # a new text is read anew, and an answer about the old one does not hold for it
    shop.c.post(url, data=fields(shop.c.get(url).text, "nform") | {"p-WEB-NOT-005": "found", "w-WEB-NOT-005": "page 2"})
    shop.c.post(
        url,
        data=fields(shop.c.get(url).text, "nform"),
        files={"file": ("n2.txt", TEXT.encode() + b"One line more.", "text/plain")},
    )
    assert notices.one(n["id"])["answers"] == {} and notices.one(n["id"])["file_name"] == "n2.txt"


@pytest.mark.parametrize(
    "name, body, said",
    [
        ("big.pdf", b"%PDF-1.7 " + b"0" * 10_000_001, "up to 10 MB"),
        ("picture.png", b"\x89PNG\r\n\x1a\n", "Choose a PDF, a Word file (.docx) or a text file"),
        ("program.exe", b"MZ\x90\x00\xff\xfe", "Choose a PDF, a Word file (.docx) or a text file"),
        ("empty.txt", b"  \n", "This file is empty"),
    ],
    ids=["too-big", "picture", "program", "empty"],  # without names the content itself gets into the name of the test
)
def test_other_files_are_refused(shop, name, body, said):
    r = shop.c.post(NOTICES + "/new", data=notice(), files={"file": (name, body, "application/octet-stream")})
    assert r.status_code == 400 and said in text(r.text) and notices.every() == []


def test_a_file_that_cannot_be_read_is_kept_and_says_so(shop):
    shop.c.post(NOTICES + "/new", data=notice(), files={"file": ("broken.pdf", b"%PDF-1.7 made up", "application/pdf")})
    (n,) = notices.every()
    assert n["found"]["state"] == "failed" and "The text could not be read" in text(
        shop.c.get(f"{NOTICES}/{n['id']}").text
    )
    assert all(p["state"] == "" for p in notices.shown(n))  # never "Not found" when nothing was read


def test_a_link_is_opened_only_when_a_person_asks(shop, monkeypatch):
    opened = []
    monkeypatch.setattr(
        notices,
        "read_link",
        lambda url: (
            opened.append(url)
            or {
                "state": "done",
                "at": 1.0,
                "from": "link",
                "points": notices.points(url, TEXT),
                "missed": [],
                "languages": ["English", "Hindi"],
            }
        ),
    )
    shop.c.post(NOTICES + "/new", data=notice(link="https://vidya.example/privacy"))
    (n,) = notices.every()
    shop.c.get(f"{NOTICES}/{n['id']}")
    assert opened == [] and notices.missing(n) == []
    import dpdp_guard.web.deps as deps

    monkeypatch.setattr(deps, "pool", lambda: type("P", (), {"submit": staticmethod(lambda f: f())}))
    shop.c.post(f"{NOTICES}/{n['id']}/read")
    page = text(shop.c.get(f"{NOTICES}/{n['id']}").text)
    assert opened == ["https://vidya.example/privacy"] and "Languages seen English, Hindi" in page and "Found" in page


@pytest.mark.parametrize("link", ["http://127.0.0.1/privacy", "https://10.0.0.5/n", "http://169.254.169.254/latest"])
def test_an_address_inside_a_network_is_never_opened(link):
    got = notices.read_link(link)
    assert got["state"] == "failed" and "points" not in got


@pytest.mark.parametrize(
    "more, said",
    [
        ({"name": ""}, "Write a name"),
        ({"link": "our website"}, "Write a link that starts with"),
        ({"link": "https://vidya.example/?token=abc"}, "This link holds a password or a key"),
        ({"earlier": "sent", "earlier_on": "2999-01-01"}, "Choose a date that is not in the future"),
    ],
)
def test_a_fault_in_a_notice_says_what_to_correct(shop, more, said):
    r = shop.c.post(NOTICES + "/new", data=notice(**more))
    assert r.status_code == 400 and said in text(r.text) and notices.every() == []


def test_a_notice_is_chosen_in_an_activity(shop):
    shop.c.post(NOTICES + "/new", data=notice())
    (n,) = notices.every()
    shop.c.post("/records/register/new", data=good(notice=n["id"]))
    (a,) = activities.every()
    assert a["notice"] == n["id"] and "Enrol learners" in shop.c.get(f"{NOTICES}/{n['id']}").text
    shop.c.post(f"{NOTICES}/{n['id']}/delete")
    assert notices.every() == [] and shop.c.get(f"/records/register/{a['id']}").status_code == 200


# ---------------------------------------------------------------- Excel
def sheet(rows) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def upload(shop, data: bytes, name="register.xlsx"):
    return shop.c.post("/records/register/import", files={"file": (name, data)})


def press_save(shop, page: str):
    form = re.search(r'action="/records/register/import/save">(.*?)</form>', page, re.S)[1]
    data = {k: html.unescape(v) for k, v in re.findall(r'name="(\w+)" value="([^"]*)"', form)}
    return shop.c.post("/records/register/import/save", data=data)


@pytest.fixture
def full(shop):
    shop.c.post(VENDORS + "/new", data=vendor())
    (v,) = vendors.every()
    shop.c.post(NOTICES + "/new", data=notice())
    (n,) = notices.every()
    more = {"own_cat": ["BANK"], "own_n": ["7"], "own_unit": ["year"], "own_start": ["the payment"]}
    shop.c.post(
        "/records/register/new",
        data=good(
            nobody="",
            vendors=[v["id"]],
            notice=n["id"],
            decides="pass",
            longer="Companies Act, section 128",
            agree_at="Sign-up page",
            **more,
        ),
    )
    shop.c.post(
        "/records/register/new",
        data=good(name="Pay staff", purpose="To pay salaries", people=["employees"], basis="employment"),
    )
    return shop


def test_the_file_comes_back_as_it_went_out(full):
    before = [a["mark"] for a in activities.every()]
    got = full.c.get("/records/register/export.xlsx")
    table = register.read_table("r.xlsx", got.content)
    assert table[0] == [h for h, _ in activity_file.HEADS.values()] and len(table) == 3
    page = upload(full, got.content).text
    assert "0 new, 0 changed" in text(page) and "could not take over" not in page and "import/save" not in page
    for a in activities.every():
        full.c.post(f"/records/register/{a['id']}/delete")
    press_save(full, upload(full, got.content).text)
    assert [a["mark"] for a in activities.every()] == before


def test_an_import_shows_the_change_first_and_saves_only_that(full):
    table = register.read_table("r.xlsx", full.c.get("/records/register/export.xlsx").content)
    table[1][5] = "5 years after the last sign-in"
    table.append(["Send news", "To tell people about courses", "Customers or users", "Name; Email", "They agreed"])
    before = [a["mark"] for a in activities.every()]
    page = upload(full, sheet(table)).text
    assert (
        "1 new, 1 changed" in text(page)
        and "3 years after the last sign-in" in page
        and "5 years after the last sign-in" in page
    )
    assert [a["mark"] for a in activities.every()] == before  # nothing is saved yet
    r = press_save(full, page)
    assert "2 activities saved from the file" in text(r.text)
    now = {a["name"]: a for a in activities.every()}
    assert activities.said(now["Enrol learners"]["keep"]) == "5 years after the last sign-in"
    assert now["Enrol learners"]["vendors"] and now["Enrol learners"]["decides"] == "pass"
    assert activities.missing(now["Send news"]) == [activities.ASKED["keep"], activities.ASKED["others"]]


def test_an_old_page_of_an_import_does_not_write_over_a_change(full):
    table = register.read_table("r.xlsx", full.c.get("/records/register/export.xlsx").content)
    table[1][1] = "Another reason"
    page = upload(full, sheet(table)).text
    a = activities.every()[0]
    activities.save({**a, "purpose": "Changed by Ravi"}, "Ravi", aid=a["id"])
    r = press_save(full, page)
    assert (
        r.status_code == 409
        and "Look at the comparison again" in r.text
        and activities.every()[0]["purpose"] == "Changed by Ravi"
    )


def test_what_the_file_does_not_say_clearly_is_listed_and_never_guessed(shop):
    head = [h for h, _ in activity_file.HEADS.values()]
    row = [
        "Loans",
        "To lend",
        "Tenants",
        "Name; Shoe size; 9876",
        "Legitimate interests",
        "as long as needed",
        "",
        "Unknown Co",
        "No such system",
        "No such notice",
    ]
    page = upload(shop, sheet([head, row])).text
    said = text(page)
    for words in (
        "'Tenants' is not in the list",
        "'Shoe size' is not a known type",
        "'Legitimate interests' is not a reason",
        "'as long as needed' is not one number",
        "Not in your vendors: Unknown Co",
        "not a system of yours",
        "'No such notice' is not in the list",
    ):
        assert words in said, words
    press_save(shop, page)
    (a,) = activities.every()
    assert (
        [d["category"] for d in a["data"]] == ["NAME"] and not a["basis"] and a["keep"]["words"] == "as long as needed"
    )
    assert a["data"][0]["shared_words"] == "Unknown Co" and vendors.every() == []


@pytest.mark.parametrize("csv", [False, True])
def test_a_file_of_an_older_version_still_works(shop, csv):
    rows = [
        ["Category", "Purpose", "Legal basis", "Retention", "Shared with"],
        ["Full name", "Delivery", "Consent", "3 years after the last order", "Parcel Co"],
        ["Phone", "Delivery", "Consent", "3 years after the last order", ""],
        ["Bank account", "Salaries", "Employment", "7 years", ""],
    ]
    data = "\n".join(",".join(r) for r in rows).encode() if csv else sheet(rows)
    page = upload(shop, data, "old.csv" if csv else "old.xlsx").text
    assert "2 new, 0 changed" in text(page) and "A file of an older version" in page
    press_save(shop, page)
    now = {a["purpose"]: a for a in activities.every()}
    assert {a["name"] for a in now.values()} == {""}  # nobody has named them yet
    assert (
        set(now) == {"Delivery", "Salaries"}
        and now["Delivery"]["basis"] == CONSENT
        and now["Salaries"]["basis"] == WORK
    )
    assert {r["category"]: r["retention"] for r in storage.register_rows()} == {
        "NAME": "3 years after the last order",
        "PHONE": "3 years after the last order",
        "BANK": "7 years",
    }
    again = upload(shop, data, "old.csv" if csv else "old.xlsx").text
    assert "0 new, 0 changed" in text(again)


def test_an_older_export_of_entries_that_wait_is_not_taken_twice(shop):
    shop.entry("NAME", "Delivery", CONSENT, "1 year")
    data = shop.c.get("/register/export.csv").content
    page = text(upload(shop, data, "r.csv").text)
    assert "among your older entries already" in page and "0 new, 0 changed" in page


def test_a_value_of_a_person_in_a_file_is_never_shown_or_kept(shop):
    import random

    from dpdp_guard import scenarios

    number = scenarios.aadhaar_like(random.Random(6))
    head = [h for h, _ in activity_file.HEADS.values()]
    page = upload(shop, sheet([head, ["Loans", f"For {number}", "", number]])).text
    assert number not in page and number.replace(" ", "") not in page
    press_save(shop, page)
    assert number not in str([dict(r) for r in storage._all("SELECT * FROM activities")])


def test_a_damaged_or_wrong_file_says_what_to_do(shop):
    for name, data in (("a.xlsx", b"PK\x03\x04 made up"), ("b.xlsx", b"no table")):
        r = upload(shop, data, name)
        assert r.status_code == 400 and "could not be read" in r.text
    assert "The file is empty" in upload(shop, b"", "c.csv").text
    assert "No &#39;Category&#39; column" in upload(shop, b"a,b\n1,2\n", "d.csv").text
    assert shop.c.post("/records/register/import").status_code == 400


def test_a_text_that_starts_like_a_formula_stays_a_text(shop):
    shop.c.post("/records/register/new", data=good(name="=1+1", purpose="@now"))
    table = register.read_table("r.xlsx", shop.c.get("/records/register/export.xlsx").content)
    assert table[1][:2] == ["=1+1", "@now"]


def test_the_file_to_fill_in_has_no_legal_reason_and_no_period(shop):
    storage.policy_save("profile", {"sectors": ["education"]}, "Priya")
    table = register.read_table("r.xlsx", shop.c.get("/records/register/template.xlsx").content)
    assert {r[0] for r in table[1:]} >= {"Enrol learners", "Issue certificates"} and not any(
        r[4] or r[5] for r in table[1:]
    )


# ---------------------------------------------------------------- the demo
def test_remove_demo_data_takes_the_vendors_and_activities_of_the_demo(shop):
    mine = shop.c.post(VENDORS + "/new", data=vendor(name="My own vendor"))
    assert mine.status_code == 200
    for part in ("register", "policy"):
        demo.load_demo_data(part, "Priya", replace=True)
    for p in activities.proposals(activities.waiting()):
        activities.confirm(p["ids"], activities._only_old(p), "Priya")
    for v in vendors.every():
        vendors.save(v, "Priya", vid=v["id"])
    assert len(vendors.every()) == 7 and len(activities.every()) == 11
    demo_data.remove("Priya")
    assert [v["name"] for v in vendors.every()] == ["My own vendor"] and activities.every() == []
    assert storage.register_rows() == [] and storage._all("SELECT * FROM activity_data") == []


def test_another_demo_takes_the_place_of_the_one_before(shop):
    from dpdp_guard import scenarios

    with storage.together() as conn:
        demo_data.fill(conn, scenarios.register_rows("negative"), scenarios.POLICY["negative"], "Priya", "default")
    for p in activities.proposals(activities.waiting()):
        activities.confirm(p["ids"], activities._only_old(p), "Priya")
    with storage.together() as conn:
        demo_data.fill(conn, scenarios.register_rows("positive"), scenarios.POLICY["positive"], "Priya", "default")
    assert activities.every() == [] and len(storage.register_rows()) == len(scenarios.register_rows("positive"))


def test_who_may_read_and_who_may_change(three):
    reader, engineer = three.as_("asha"), three.as_("eng")
    vid = vendors.every()[0]["id"]
    assert reader.get(VENDORS).status_code == 200 and "Save vendor" not in reader.get(f"{VENDORS}/{vid}").text
    assert reader.post(f"{VENDORS}/{vid}", data=vendor()).status_code == 403
    assert (
        reader.post(NOTICES + "/new", data=notice()).status_code == 403
        and engineer.get(NOTICES + "/new").status_code == 200
    )
    plain = as_user(three.env, member(storage, "dev", ["contributor"])["id"])
    assert plain.get(VENDORS).status_code == 403 and plain.get(NOTICES).status_code == 403


def test_the_usual_types_of_data_stand_first(shop):
    near, far = activity_form.split({k: v for k, v, _ in register.options()}, ["AADHAAR"])
    assert (
        near[:4] == ["AADHAAR", "NAME", "EMAIL", "PHONE"] and "CASTE" in far
    )  # what was chosen or seen, then the usual ones
    assert sorted([*near, *far]) == sorted(k for k, _, _ in register.options())
    assert activity_form.in_order(["DOB", "AADHAAR", "NAME"]) == ["NAME", "DOB", "AADHAAR"]


def test_a_sentence_that_must_not_be_there_is_said_the_other_way_round(shop):
    bad = TEXT + "By using this site you consent to the use of your personal data.\n"
    for body in (TEXT, bad):
        shop.c.post(
            NOTICES + "/new",
            data=notice(name=f"Notice {len(body)}"),
            files={"file": ("n.txt", body.encode(), "text/plain")},
        )
    good_one, bad_one = (next(n for n in notices.every() if n["name"].endswith(str(len(b)))) for b in (TEXT, bad))
    assert "A sentence that takes a visit as consent Not in the text" in text(
        shop.c.get(f"{NOTICES}/{good_one['id']}").text
    )
    assert "A sentence that takes a visit as consent Not in the text" not in text(
        shop.c.get(f"{NOTICES}/{bad_one['id']}").text
    )


def test_older_entries_that_wait_never_count_twice_through_excel(shop):
    """Seen on a picture on 1 January 2027: the file held the proposals, and reading it back made new activities of them."""
    shop.entry("NAME", "Delivery", CONSENT, "1 year")
    shop.c.post("/records/register/new", data=good())
    table = register.read_table("r.xlsx", shop.c.get("/records/register/export.xlsx").content)
    assert [r[0] for r in table[1:]] == ["Enrol learners"]
    page = text(
        upload(
            shop, sheet([*table, ["Deliver orders", "delivery", "Customers or users", "Name", "They agreed", "1 year"]])
        ).text
    )
    assert "'Deliver orders' is among your older entries" in page and "0 new, 0 changed" in page
    assert len(storage.register_rows()) == 4  # the older entry, and the three types of the activity
