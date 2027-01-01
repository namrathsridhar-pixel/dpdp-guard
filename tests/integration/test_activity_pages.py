"""The pages of the data register: older entries are looked at, confirmed, split and joined, and an activity is added,
changed and deleted. Every name and every company here is made up."""

import html
import re

import pytest
from helpers import as_user, member

from dpdp_guard import activities, activity_form, register, storage

CONSENT, WORK = register.BASES[0], register.BASES[3]
OLDER = "/records/register/older"


class Shop:
    def __init__(self, env):
        self.env = env
        member(storage, "first", [])
        roles = {"priya": "compliance_manager", "asha": "admin", "eng": "engineering_manager"}
        self.ids = {name: member(storage, name, [role])["id"] for name, role in roles.items()}
        self.c = as_user(env, self.ids["priya"])

    def as_(self, who):
        return as_user(self.env, self.ids[who])

    def entry(self, category, purpose="", basis="", retention="", shared=""):
        rec = {"category": category, "purpose": purpose, "basis": basis, "retention": retention, "shared_with": shared}
        return storage.register_save(rec, "Asha")

    def form(self, url):
        """The fields of the form as a browser would send them without a change."""
        return named(fields(self.c.get(url).text))


def named(data: dict) -> dict:
    """An older entry has no name for an activity, and the page asks for one: here a person writes its purpose again."""
    return data | {"name": data["name"] if data["name"] != [""] else data["purpose"]}


def fields(page: str, name: str = "aform") -> dict:
    """What a form sends without a change: lists for the names that stand there more than once."""
    form = re.search(rf'<form class="card" method="post"[^>]*id="{name}">(.*?)</form>', page, re.S)[1]
    form = re.sub(r"<template.*?</template>", "", form, flags=re.S)
    out: dict[str, list] = {}
    for tag in re.findall(r"<input[^>]*>|<select.*?</select>|<textarea.*?</textarea>", form, re.S):
        key = re.search(r' name="([^"]*)"', tag)
        if not key or 'type="file"' in tag or re.search(r'type="(checkbox|radio)"', tag) and " checked" not in tag:
            continue
        if tag.startswith("<select"):
            options = re.findall(r'<option value="([^"]*)"( selected)?', tag)
            value = next((v for v, on in options if on), options[0][0])
        elif tag.startswith("<textarea"):
            value = re.search(r">(.*?)</textarea>", tag, re.S)[1]
        else:
            value = (re.search(r' value="([^"]*)"', tag) or ["", ""])[1]
        out.setdefault(key[1], []).append(html.unescape(value))
    return out


def text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


@pytest.fixture
def shop(env):
    return Shop(env)


@pytest.fixture
def old(shop):
    shop.entry("NAME", "Delivery", CONSENT, "3 years after the last order", "Parcel Co, CloudHost India")
    shop.entry("PHONE", "Delivery", CONSENT, "3 years after the last order", "Parcel Co")
    shop.entry("BANK", "Salaries", WORK, "1 year or 8 years")
    shop.entry("EMAIL", "Advertising", CONSENT, "8 years")
    return shop


def proposals(shop):
    return {p["purpose"]: f"{OLDER}/look?ids={','.join(p['ids'])}" for p in activities.proposals(activities.waiting())}


# ---------------------------------------------------------------- older entries
def test_the_register_says_that_there_is_something_to_confirm(old):
    assert "Your older entries make 3 activities." in text(old.c.get("/records/register").text)
    page = text(old.c.get(OLDER).text)
    assert "3 activities to confirm" in page and "Delivery" in page and "Phone number" in page
    assert "Now part of" not in page


def test_saving_a_proposal_as_it_is_changes_nothing_but_the_shape(old):
    before = storage.register_rows()
    url = proposals(old)["Delivery"]
    page = old.c.get(url).text
    assert "Your older entries" in page and "3 years after the last order" in page and "Parcel Co" in page
    r = old.c.post(url, data=named(fields(page)), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(OLDER + "?saved=")
    (a,) = activities.every()
    assert a["name"] == "Delivery" and [d["category"] for d in a["data"]] == ["NAME", "PHONE"]
    assert [(x["category"], x["purpose"], x["basis"], x["retention"], x["shared_with"]) for x in storage.register_rows()] == [
        (x["category"], x["purpose"], x["basis"], x["retention"], x["shared_with"]) for x in before
    ]  # fmt: skip
    page = text(old.c.get(r.headers["location"]).text)
    assert "2 activities to confirm" in page and "Saved: Delivery" in page and "2 older entries, only to read" in page


def test_a_type_that_is_taken_out_stays_with_its_older_entry(old):
    url = proposals(old)["Delivery"]
    data = old.form(url)
    data["data"].remove("PHONE")
    assert old.c.post(url, data=data).status_code == 200
    (a,) = activities.every()
    assert [d["category"] for d in a["data"]] == ["NAME"]
    assert {(r["category"], r["purpose"]) for r in activities.waiting()} >= {("PHONE", "Delivery")}


def test_two_proposals_are_put_together(old):
    both = [p["ids"] for p in activities.proposals(activities.waiting()) if p["purpose"] in ("Delivery", "Advertising")]
    url = f"{OLDER}/look?" + "&".join(f"ids={','.join(i)}" for i in both)
    data = old.form(url)
    assert set(data["data"]) == {"NAME", "PHONE", "EMAIL"} and data["own_cat"] == ["EMAIL"] and data["own_n"] == ["8"]
    data["name"] = ["Sell online"]
    assert old.c.post(url, data=data).status_code == 200
    (a,) = activities.every()
    assert a["name"] == "Sell online" and len(a["data"]) == 3
    kept = {r["category"]: r["retention"] for r in storage.register_rows() if r.get("activity")}
    assert kept == {"NAME": "3 years after the last order", "PHONE": "3 years after the last order", "EMAIL": "8 years"}


def test_an_unclear_period_is_shown_in_the_old_words_and_never_guessed(old):
    page = old.c.get(proposals(old)["Salaries"]).text
    assert "Your older entry says: “1 year or 8 years”" in text(page) and fields(page)["keep_n"] == [""]
    old.c.post(proposals(old)["Salaries"], data=named(fields(page)))
    (a,) = activities.every()
    assert a["keep"]["words"] == "1 year or 8 years" and activities.ASKED["keep"] in activities.missing(a)
    data = old.form(f"/records/register/{a['id']}") | {
        "keep_n": "8",
        "keep_unit": "year",
        "keep_start": "the person leaves",
    }
    old.c.post(f"/records/register/{a['id']}", data=data)
    assert activities.said(activities.every()[0]["keep"]) == "8 years after the person leaves"


def test_old_names_become_vendors_only_when_a_person_says_so(old):
    url = proposals(old)["Delivery"]
    data = old.form(url)
    assert data["old_name"] == ["Parcel Co", "CloudHost India"] and data["old_is"] == [
        "",
        "",
    ]  # nothing is chosen for them
    data["old_is"] = ["new", "none"]
    old.c.post(url, data=data)
    from dpdp_guard import vendors

    (v,) = vendors.every()
    (a,) = activities.every()
    assert v["name"] == "Parcel Co" and not v["country"] and not v["contract"] and not v["ends_on"]
    assert a["vendors"] == [{"id": v["id"], "gets": []}]
    assert {r["category"]: r["shared_with"] for r in storage.register_rows() if r.get("activity")} == {"NAME": "Parcel Co", "PHONE": "Parcel Co"}  # fmt: skip


def test_a_vendor_of_the_questionnaire_is_recognised_and_keeps_which_data_it_gets(old):
    storage.policy_save(
        "processors",
        [{"name": "CloudHost India", "service": "Hosting", "country": "India", "contract": "Signed"}],
        "Asha",
    )
    url = proposals(old)["Delivery"]
    data = old.form(url)
    vid = data["old_is"][1]
    assert data["old_is"][0] == "" and vid
    old.c.post(url, data=data)
    (a,) = activities.every()
    assert a["vendors"] == [{"id": vid, "gets": ["NAME"]}]  # only the entry of the name had it
    rows = {r["category"]: r["shared_with"] for r in storage.register_rows() if r.get("activity")}
    assert rows == {"NAME": "CloudHost India, Parcel Co", "PHONE": "Parcel Co"}


def test_somebody_was_faster(old):
    url = proposals(old)["Delivery"]
    data = old.form(url)
    assert old.c.post(url, data=data).status_code == 200
    assert old.c.post(url, data=data).status_code == 409 and old.c.get(url).status_code == 409
    assert len(activities.every()) == 1


def test_an_older_entry_can_be_deleted_for_good_and_a_confirmation_taken_back(old):
    url = proposals(old)["Delivery"]
    old.c.post(url, data=old.form(url))
    (a,) = activities.every()
    one = next(r for r in storage.register_rows(old=True) if r["category"] == "PHONE")
    assert (
        old.c.post(f"/register/{one['id']}/delete", data={"to": "older"}, follow_redirects=False).headers["location"]
        == OLDER
    )
    assert len(activities.every()[0]["data"]) == 2  # the activity stays as it is
    old.c.post(f"/records/register/{a['id']}/delete", data={"back": "1"})
    assert activities.every() == [] and {r["category"] for r in activities.waiting()} == {"NAME", "BANK", "EMAIL"}


# ---------------------------------------------------------------- one activity
def good(**more):
    return {
        "name": "Enrol learners",
        "purpose": "To create the account and issue the certificate",
        "people": ["customers"],
        "data": ["NAME", "EMAIL", "BANK"],
        "basis": "consent",
        "keep_n": "3",
        "keep_unit": "year",
        "keep_start": "the last sign-in",
        "nobody": "1",
    } | more


def test_an_activity_is_added_read_and_changed(shop):
    r = shop.c.post(
        "/records/register/new", data=good(own_cat=["BANK"], own_n=["7"], own_unit=["year"], own_start=["the payment"])
    )
    assert r.status_code == 200 and "Saved." in r.text
    (a,) = activities.every()
    assert activities.missing(a) == [] and "Complete" in text(r.text)
    rows = {x["category"]: (x["basis"], x["retention"]) for x in storage.register_rows()}
    assert (
        rows["NAME"] == (CONSENT, "3 years after the last sign-in") and rows["BANK"][1] == "7 years after the payment"
    )
    data = shop.form(f"/records/register/{a['id']}")
    assert {k: data[k] for k in ("name", "basis", "keep_n", "keep_start", "nobody")} == {"name": ["Enrol learners"], "basis": ["consent"], "keep_n": ["3"], "keep_start": ["the last sign-in"], "nobody": ["1"]}  # fmt: skip
    assert shop.c.post(f"/records/register/{a['id']}", data=data).status_code == 200
    assert activities.every()[0]["mark"] == a["mark"]  # nothing was different
    shop.c.post(f"/records/register/{a['id']}", data=data | {"basis": "employment"})
    (b,) = activities.every()
    assert (b["basis"], b["clause"]) == (WORK, "7(i)")
    assert "Changed by Priya Why it is allowed" in text(shop.c.get(f"/records/register/{a['id']}").text)
    assert (
        shop.c.post(f"/records/register/{a['id']}", data=data).status_code == 409
    )  # the page is older than that change
    shop.c.post(f"/records/register/{a['id']}/delete")
    assert activities.every() == [] and storage.register_rows() == []


@pytest.mark.parametrize(
    "more, said",
    [
        ({"name": ""}, "Write what you do"),
        ({"keep_n": "three"}, "Write a whole number"),
        ({"keep_n": "0"}, "Write a whole number"),
        ({"keep_n": "", "keep_start": "the order"}, "Write the number"),
        ({"name": "x" * 121}, "At most 120 characters"),
        ({"vendor": "1", "new_vendor": "Parcel Co"}, "Choose the vendors, or Nobody"),
        ({"own_cat": ["BANK"], "own_n": ["soon"], "own_unit": ["year"], "own_start": [""]}, "Bank account: Write a whole number"),
    ],
)  # fmt: skip
def test_a_fault_says_what_to_correct_and_saves_nothing(shop, more, said):
    r = shop.c.post("/records/register/new", data=good(**more))
    assert r.status_code == 400 and said in text(r.text) and "Not saved yet" in r.text
    assert activities.every() == []
    if "name" not in more:
        now = fields(r.text)  # what was typed is still there, also what we could not read
        sent = {**good(**more), "own_cat": "", "vendor": ""}
        assert (
            now["name"] == ["Enrol learners"]
            and now["keep_n"] == [sent["keep_n"]]
            and now["new_vendor"] == [sent.get("new_vendor", "")]
        )


def test_a_real_number_is_refused_and_never_shown_again(shop):
    import random

    from dpdp_guard import scenarios

    number = scenarios.aadhaar_like(random.Random(4))
    for field in ("name", "purpose", "keep_start", "new_vendor", "agree_at", "longer"):
        r = shop.c.post("/records/register/new", data=good(nobody="") | {field: f"For {number}"})
        assert r.status_code == 400 and number not in r.text and "looks like a real Aadhaar number" in r.text, field
    assert activities.every() == [] and number not in str([dict(x) for x in storage._all("SELECT * FROM audit")])


def test_a_typical_activity_leaves_the_legal_reason_and_the_period_open(shop):
    for sector in activity_form.words()["typical"]:
        found = activity_form.typical([sector])
        assert 5 <= len(found) <= 8
        for a in found:
            page = shop.c.get(f"/records/register/new?typical={a['key']}").text
            data = fields(page)
            assert data["name"] == [a["name"]] and data["data"] and data["people"]
            assert (
                data["basis"] == [""] and data["keep_n"] == [""] and data["keep_start"] == [""] and "nobody" not in data
            )
    assert activities.every() == [] and storage.register_rows() == []  # looking at one keeps nothing


def test_a_period_shorter_than_one_year_gets_the_hint_of_rule_8(shop):
    for n, unit, hint in (("90", "day", True), ("12", "month", False), ("1", "year", False)):
        r = shop.c.post("/records/register/new", data=good(name=f"Activity {n}", keep_n=n, keep_unit=unit))
        assert ("Shorter than one year. Rule 8(3)" in r.text) is hint and "Saved." in r.text, n
    own = {"own_cat": ["BANK"], "own_n": ["30"], "own_unit": ["day"], "own_start": ["the payment"]}
    assert "Shorter than one year" in shop.c.post("/records/register/new", data=good(name="Own", **own)).text


def test_every_reason_of_the_law_can_be_chosen_and_comes_back(shop):
    for key, b in activity_form.words()["basis"].items():
        shop.c.post("/records/register/new", data=good(name=f"Activity {key}", basis=key))
        a = next(x for x in activities.every() if x["name"] == f"Activity {key}")
        assert activity_form.basis_key(a) == key and a["basis"] == b["old"] and a["clause"] == b["clause"]
        assert shop.form(f"/records/register/{a['id']}")["basis"] == [key]


def test_an_older_reason_without_its_clause_stays_until_somebody_chooses(shop):
    shop.entry("NAME", "News", register.BASES[1], "1 year")
    url = proposals(shop)["News"]
    data = shop.form(url)
    assert data["basis"] == ["old:" + register.BASES[1]] and "which clause is not said yet" in shop.c.get(url).text
    shop.c.post(url, data=data)
    assert storage.register_rows()[0]["basis"] == register.BASES[1]


def test_who_may_read_and_who_may_change(old):
    url = proposals(old)["Delivery"]
    reader = old.as_("asha")
    assert reader.get(url).status_code == 200 and "Save as an activity" not in reader.get(url).text
    assert reader.post(url, data=old.form(url)).status_code == 403
    assert reader.post("/records/register/new", data=good()).status_code == 403
    assert old.c.get("/records/register/nothere12").status_code == 404
