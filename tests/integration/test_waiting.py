"""A repair that waits for the privacy officer: the card on Home, the tab under Fix, and who may accept. Made-up people."""

import re

import pytest
from test_organisation import Org, reports  # noqa: F401  (a fixture)

from dpdp_guard import issues


@pytest.fixture
def org(env):
    return Org(env)


def fixed(org, reports, by="eng", name="Shop", url="https://github.com/example/shop"):  # noqa: F811
    """A system whose issue somebody marked as repaired, and a later scan did not find it any more. (system, issue)."""
    sid = org.system(name, url)
    org.scan(sid, reports["bad"], ago=2)
    i = next(i for i in issues.every() if i["source_id"] == sid and i["lead"] == "CODE-SEC-002")
    if by:
        assert org.as_(by).post(f"/issues/{i['id']}/repaired", follow_redirects=False).status_code == 303
    org.scan(sid, reports["good"])
    assert next(x for x in issues.every() if x["id"] == i["id"])["state"] == "checked"
    return sid, i["id"]


def card(org, who):
    html = org.as_(who).get("/home").text
    return html.split('id="waiting"')[1].split("</section>")[0] if 'id="waiting"' in html else ""


def tabs(org, who, show=""):
    """{tab: number} in the order of the page."""
    html = (
        org.as_(who).get("/issues", params={"show": show}).text.split('aria-label="Which issues"')[1].split("</nav>")[0]
    )
    return {a.strip(): int(n.replace(",", "")) for a, n in re.findall(r">([^<>]+)<small>([\d,]+)</small>", html)}


def row(org, who, no):
    html = org.as_(who).get("/issues?show=waiting").text
    return next((r for r in html.split("<tr>") if f"/issues/{no}" in r), "")


def test_home_says_what_waits_to_whoever_may_accept(org, reports):  # noqa: F811
    assert not card(org, "priya")  # nothing waits: no card
    nos = [fixed(org, reports, name=f"Shop {k}", url=f"https://github.com/example/shop{k}")[1] for k in range(4)]
    html = card(org, "priya")
    assert "Waiting for you" in html and re.search(r">\s*4\s*<", html) and "/issues?show=waiting" in html
    links = re.findall(r'href="/issues/(\w+)"', html)
    assert len(links) == 3 and set(links) < set(nos)
    for who in ("asha", "eng", "dev"):  # they may not accept
        assert not card(org, who), who


def test_the_card_leaves_out_what_this_person_repaired(org, reports):  # noqa: F811
    _, mine = fixed(org, reports, by="priya")
    assert not card(org, "priya") and mine in card(org, "vera")


def test_fix_has_a_tab_between_needs_review_and_closed(org, reports):  # noqa: F811
    _, no = fixed(org, reports)
    before, n = tabs(org, "priya"), issues.open_issues("default", org.user("priya"))
    names = list(before)
    assert before["Waiting for acceptance"] == 1
    assert names.index("Needs review") < names.index("Waiting for acceptance") == names.index("Closed") - 1
    assert f"/issues/{no}" not in org.as_("priya").get("/issues?show=closed").text
    assert before["All open"] == n["open"]
    r = org.as_("priya").post(f"/issues/{no}/accept", data={"back": "waiting"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/issues?show=waiting")
    after = tabs(org, "priya")
    assert after["Closed"] == before["Closed"] + 1 and "Waiting for acceptance" not in after
    assert issues.open_issues("default", org.user("priya")) == n  # the number of open issues never moved
    assert "Accepted" in org.as_("priya").get(r.headers["location"]).text


def test_the_row_has_the_button_or_says_why_not(org, reports):  # noqa: F811
    sid, no = fixed(org, reports, by="priya")
    button = f'action="/issues/{no}/accept"'
    assert button in row(org, "vera", no) and "Marked as repaired by Priya" in row(org, "vera", no)
    mine = row(org, "priya", no)
    assert no in mine and button not in mine and "You repaired it. Another person has to accept it." in mine
    assert org.as_("priya").post(f"/issues/{no}/accept").status_code == 409
    other = row(org, "eng", no)
    assert no in other and button not in other and "A privacy officer has to accept it." in other


def test_a_problem_that_went_away_without_a_word_says_so(org, reports):  # noqa: F811
    _, no = fixed(org, reports, by="", name="Till", url="https://github.com/example/till")
    _, said = fixed(org, reports)
    assert "Nobody marked it as repaired" in row(org, "priya", no)
    order = re.findall(r'href="/issues/(\w+)"', card(org, "priya"))
    assert order == [said, no]  # what a person repaired comes first


def test_a_team_member_sees_only_what_was_shared_with_them(org, reports):  # noqa: F811
    sid, shared = fixed(org, reports)
    _, other = fixed(org, reports, name="Till", url="https://github.com/example/till")
    assert "/issues/" not in org.as_("dev").get("/issues?show=waiting").text
    org.storage.grant_on_source(org.ids["dev"], "contributor", sid, {"name": "Asha"})
    assert tabs(org, "dev")["Waiting for acceptance"] == 1
    html = org.as_("dev").get("/issues?show=waiting").text
    assert shared in html and other not in html and "/accept" not in html
    assert org.as_("dev").post(f"/issues/{other}/accept").status_code == 404


def test_the_plan_of_work_never_holds_a_finished_repair(org, reports):  # noqa: F811
    fixed(org, reports)
    c = org.as_("priya")
    assert 'id="plan-csv"' not in c.get("/issues?show=waiting").text
    assert c.get("/issues/plan.csv?show=waiting").text == c.get("/issues/plan.csv").text
