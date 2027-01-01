"""Step 1, the page of the organisation profile."""

import re

import pytest
from helpers import as_user, member


@pytest.fixture
def people(env):
    _, _, storage = env
    member(storage, "first", [])  # whoever signs in first is the Admin
    roles = {"priya": "compliance_manager", "asha": "admin", "dev": "contributor"}
    ids = {name: member(storage, name, [role])["id"] for name, role in roles.items()}
    return lambda who: as_user(env, ids[who]), storage


FULL = {
    "name": "Made-up Academy",
    "sectors": ["education"],
    "people": ["customers", "employees"],
    **dict.fromkeys(("abroad", "sdf", "body", "benefits", "is_manager", "manager", "exempt"), "no"),
}


def _seen(html):
    return re.search(r'name="seen" value="(\w*)"', html).group(1)


def _number(html):
    return int(re.search(r'class="pf-n"><b>(\d+)</b> of 59', html).group(1))


def test_the_profile_is_saved_with_who_and_shown_again(people):
    client, storage = people
    c = client("priya")
    html = c.get("/profile").text
    assert "Special cases: 0 of 3 answered" in html and _number(html) == 0
    r = c.post("/profile", data={**FULL, "seen": _seen(html)}, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/profile?saved=1")
    html = c.get("/profile").text
    assert "Last saved by Priya, " in html
    assert (
        _number(html) == 59 - 6 - 3 - 1 - 1 - 2 - 1 - 2
    )  # SDF, children, guardian, benefits, Third Schedule, Consent Manager, transfers
    assert storage.org_name() == "Made-up Academy"


def test_the_number_changes_before_saving_and_nothing_is_kept(people):
    client, storage = people
    c = client("priya")
    none = _number(c.post("/profile/duties", data=FULL).text)
    kids = _number(c.post("/profile/duties", data={**FULL, "people": ["customers", "children"]}).text)
    assert kids == none + 3 and "profile" not in storage.policy_get()


def test_a_change_of_somebody_else_is_not_overwritten(people):
    client, storage = people
    c = client("priya")
    c.post("/profile", data={**FULL, "seen": ""})
    r = c.post("/profile", data={**FULL, "name": "Second", "seen": ""})
    assert r.status_code == 409 and "Load" in r.text
    assert storage.policy_get()["profile"]["name"] == "Made-up Academy"


def test_who_may_not_change_it_can_read_it(people):
    client, _ = people
    c = client("asha")
    html = c.get("/profile").text
    assert "Save profile" not in html and "Only the privacy officer can change" in html
    assert c.post("/profile", data=FULL).status_code == 403


def test_an_answer_in_red_says_how_to_repair_it_and_keeps_the_rest(people):
    client, storage = people
    r = client("priya").post("/profile", data={**FULL, "sdf": "yes", "sdf_on": "2199-01-01"})
    assert r.status_code == 400 and "Choose a date that is not in the future" in r.text and "Made-up Academy" in r.text
    assert "profile" not in storage.policy_get()


def test_both_old_answers_are_shown_with_who_and_when(people):
    client, storage = people
    storage.set_answer("sdf", "yes", "", "Priya")
    storage.policy_save("sdf", {"status": "No"}, "Asha")
    html = client("priya").get("/profile").text
    box = html.split('data-two="sdf"')[1].split("</div>")[0]
    assert "<b>Yes</b>, Priya, " in box and "<b>No</b>, Asha, " in box
    assert not re.search(r'name="sdf" value="\w+" checked', html)


def test_the_other_pages_show_the_fact_and_do_not_ask_it_again(people):
    client, _ = people
    c = client("priya")
    c.post("/profile", data=FULL)
    html = c.get("/records/policies").text
    assert "Children and guardians</b> Does not apply, as your" in html and 'id="t-children"' in html
    assert 'name="status"' not in c.get("/records/policies?topic=sdf").text
    assert c.get("/records/policies?step=organisation", follow_redirects=False).headers["location"] == "/profile"


def test_older_answers_count_until_the_profile_is_saved(people):
    client, storage = people
    c = client("priya")
    storage.policy_save("children", {"processes_children": "Yes", "disability": "No"}, "Priya")
    c.post("/records/policies/children", data={"parent_check": "held"})  # the topic does not ask for the two facts
    assert storage.policy_get()["children"]["processes_children"] == "Yes"
    assert "children" in storage.policy_get()["profile"]["people"]


def test_the_old_address_of_the_first_step_stores_nothing(people):
    """A fact has one way in. A second one would keep an answer that nobody sees any more."""
    client, storage = people
    c = client("priya")
    r = c.post("/policy/organisation", data={"principals": "other", "principals_other": "Members of a club"})
    assert r.status_code == 404
    assert not [k for k in storage.policy_get() if k not in ("_meta", "profile")]


def test_a_text_is_shown_as_text(people):
    client, _ = people
    c = client("priya")
    bad = "<script>alert(1)</script>"
    c.post("/profile", data={**FULL, "name": bad})
    html = c.get("/profile").text
    assert bad not in html and "&lt;script&gt;alert(1)" in html
