"""My organisation: the five steps, one "Next", "Due soon", the one list of issues, the path of an issue and the duties
(SPEC 4, sections 3.2, 3.3 and 4)."""

import json
import re
import time
from datetime import date, timedelta

import pytest
from helpers import as_user, member

from dpdp_guard import issues, org_profile, policy, proof, scenarios, steps
from dpdp_guard.report import run_scan

LOG = "import logging\nlog = logging.getLogger(__name__)\n\n\n"
BAD = LOG + "def save(person):\n    log.info('saved %s', person.phone_number)\n"
GOOD = LOG + "def save(person):\n    log.info('saved %s', person.id)\n"
DAY = 86400


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    out = {}
    for name, text in {"bad": BAD, "good": GOOD}.items():
        root = tmp_path_factory.mktemp(name) / "repo"
        root.mkdir()
        (root / "app.py").write_text(text, encoding="utf-8")
        out[name] = json.dumps(run_scan(repo_url=str(root), allow_local=True), default=list)
    return out


class Org:
    def __init__(self, env):
        self.env, self.storage = env, env[2]
        member(self.storage, "first", [])  # whoever signs in first is the Admin
        roles = {
            "asha": "admin",
            "priya": "compliance_manager",
            "vera": "compliance_manager",
            "eng": "engineering_manager",
            "dev": "contributor",
        }
        self.ids = {name: member(self.storage, name, [role])["id"] for name, role in roles.items()}
        self.n = 0

    def as_(self, who):
        return as_user(self.env, self.ids[who])

    def user(self, who):
        return self.storage.get_user(self.ids[who])

    def system(self, name="Shop", url="https://github.com/example/shop"):
        sid = self.storage.save_source(None, "repo", name, url, {}, "Asha")
        return sid if isinstance(sid, str) else sid["id"]

    def scan(self, sid, report, ago=0.0):
        self.n += 1
        src = self.storage.get_source(sid)
        i = f"s{self.n}"
        self.storage.create_scan(i, src["target"], "", src["name"], source_id=sid, scan_type="org")
        self.storage.update_scan(i, status="done", report=json.loads(report), created_at=time.time() - ago * DAY)
        return i

    def answer(self, profile):
        for section, value in profile.items():
            if section != "_meta":
                self.storage.policy_save(section, value, "Priya")

    def next(self, who="priya"):
        return re.sub(r"<[^>]+>", " ", re.search(r'id="next">(.*?)</a>', self.as_(who).get("/home").text, re.S)[1])


@pytest.fixture
def org(env):
    return Org(env)


FULL = {"profile": scenarios.POLICY["positive"]["profile"]}


# ---------------------------------------------------------------- Home
def test_home_has_five_steps_and_exactly_one_next(org):
    page = org.as_("priya").get("/home").text
    names = re.findall(r'class="st5[^"]*" href="([^"]+)".*?<b>(\w+(?: \w+)?)</b>', page)
    assert names == [("/profile", "Set up"), ("/records/register", "Record"), ("/systems", "Scan"), ("/issues", "Fix"), ("/prove", "Prove")]  # fmt: skip
    assert page.count('id="next"') == 1 and page.count("Next:") == 1


def test_next_follows_the_order_of_the_steps(org, reports):
    assert "question" in org.next()  # the profile comes first
    org.answer(FULL)
    assert "Connect your first system" in org.next()
    sid = org.system()
    assert "Scan Shop" in org.next()
    org.scan(sid, reports["bad"])
    case = org.storage.add_case({"type": "grievance", "title": "Ticket 12", "data": {}, "opened_at": time.time() - 9 * DAY, "due_at": time.time() - 3 * DAY}, "Priya")  # fmt: skip
    assert "Answer: Ticket 12" in org.next()  # a late request goes before every issue
    org.storage.update_case(case if isinstance(case, str) else case["id"], status="closed")
    said = org.next()
    first = next(i for i in issues.every("default", org.user("priya")) if i["open"])
    assert first["title"] in said and "Nobody owns this issue yet" in said and "app.py" in said
    for i in issues.every("default", org.user("priya")):
        if i["open"]:
            issues.assign(i, org.user("priya"), org.ids["dev"])
    assert "Complete:" in org.next()  # every issue has an owner, so the records come next


def test_i_do_not_know_allows_the_first_scan_and_keeps_step_one_open(org):
    org.answer({"profile": {**FULL["profile"], "sdf": "unsure"}})
    assert "Connect your first system" in org.next()
    c = org.as_("priya")
    assert 'class="st5 d" href="/profile"' not in c.get("/home").text
    kept = policy.upgraded(org.storage.policy_get())
    states = {d["id"]: d["state"] for d in proof.duties(kept, [], [], {})}
    assert all(states[k] == "open" for k in states if k.startswith("S") and k[1:].isdigit())


def test_a_step_is_done_only_when_nothing_is_left(org, reports):
    org.answer(FULL)
    u, sources = org.user("priya"), lambda: org.storage.list_sources()
    done = lambda: [s["name"] for s in steps.of(u, sources())["steps"] if s["done"]]  # noqa: E731
    assert done() == ["Set up"]
    old = org.system("Old", "https://github.com/example/old")
    org.scan(old, reports["good"], ago=91)
    assert done() == ["Set up"]  # a scan older than 90 days no longer counts
    org.scan(old, reports["good"])
    assert "Scan" in done()
    org.system("New", "https://github.com/example/new")
    assert "Scan" not in done()  # one system was never scanned


def test_due_soon_names_the_day_and_why(org):
    today = date.today()
    org.answer(FULL | {"security": {"access_reviewed": (today - timedelta(days=350)).isoformat(),
                                    "restore_tested": (today - timedelta(days=30)).isoformat()}})  # fmt: skip
    due = steps.due_soon("default", org.user("priya"), policy.upgraded(org.storage.policy_get()))
    assert [d["what"] for d in due] == ["Check who has access"] and not due[0]["late"]
    assert due[0]["day"] == (today + timedelta(days=15)).isoformat()
    assert "Check who has access" in org.as_("priya").get("/home").text


def test_the_menu_holds_home_the_five_steps_and_the_daily_work_only(org):
    menu = lambda who: re.findall(  # noqa: E731
        r'<a[^>]*href="([^"]+)"', re.search(r'<nav class="side-nav".*?</nav>', org.as_(who).get("/home").text, re.S)[0]
    )
    five = ["/home", "/profile", "/records/register", "/systems", "/issues", "/prove"]
    assert menu("asha") == [*five, "/requests", "/admin/users", "/systems/servers", "/audit", "/quick"]
    assert menu("priya") == [*five, "/requests", "/audit", "/quick"]
    assert menu("dev") == ["/home", "/systems", "/issues", "/quick"]  # a team member sees the own work


def test_a_team_member_sees_the_issues_given_to_them(org, reports):
    sid = org.system()
    org.scan(sid, reports["bad"])
    assert "Nobody has given you an issue" in org.as_("dev").get("/home").text
    org.storage.grant_on_source(org.ids["dev"], "contributor", sid, {"name": "Asha"})
    i = next(i for i in issues.every("default", org.user("priya")) if i["open"] and i["source_id"])
    issues.assign(i, org.user("priya"), org.ids["dev"])
    page = org.as_("dev").get("/home").text
    assert f"/issues/{i['id']}" in page and "Shop" in page and "Data register" not in page


# ---------------------------------------------------------------- older addresses
OLD = {
    "/setup": "/profile",
    "/policy?step=organisation": "/profile",
    "/policy": "/records/policies",
    "/policy?step=breach&saved=1": "/records/policies?step=breach&saved=1",
    "/register": "/records/register",
    "/register?edit=x": "/records/register?edit=x",
    "/sources": "/systems",
    "/sources/abc": "/systems/abc",
    "/sources/abc?error=No": "/systems/abc?error=No",
    "/settings/databases": "/systems/servers",
    "/settings/databases?error=code": "/systems/servers?error=code",
    "/history": "/issues",
    "/history?source=abc": "/systems/abc",
    "/history?view=gaps&source=abc": "/issues?system=abc",
    "/history?view=gaps&status=fixed": "/issues?show=closed",
    "/readiness": "/prove",
    "/controls": "/prove",
    "/cases": "/requests",
    "/cases/abc": "/requests/abc",
}


@pytest.mark.parametrize("old, new", OLD.items())
def test_every_older_address_leads_to_the_new_page(org, old, new):
    r = org.as_("priya").get(old, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, new)


def test_no_page_links_to_an_older_address(org, reports):
    org.answer(scenarios.POLICY["negative"])
    sid = org.system()
    org.scan(sid, reports["bad"])
    old = re.compile(
        r'href="/(?:setup|policy|register|sources|settings|history|readiness|controls|cases)(?!/\w+\.csv|\.csv)[?#/"]'
    )
    for path in ("/", "/home", "/profile", "/records/register", "/records/policies", "/records/policies?step=breach",
                 "/systems", "/systems/new", f"/systems/{sid}", "/systems/servers", "/issues", "/prove", "/requests", "/audit"):  # fmt: skip
        r = org.as_("asha").get(path)
        assert r.status_code == 200 and not old.findall(r.text), (path, old.findall(r.text))


# ---------------------------------------------------------------- the list and the path of an issue
def test_the_list_and_every_number_agree(org, reports):
    org.answer(scenarios.POLICY["negative"])
    org.scan(org.system(), reports["bad"])
    c, n = org.as_("asha"), issues.open_issues("default", org.user("asha"))
    assert n["fix"] and n["review"]
    page = c.get("/issues").text
    assert f"<h1>{n['open']} open issues</h1>" in page and f"{n['fix']} to fix, {n['review']} need" in page
    assert len(set(re.findall(r'href="(/issues/\w+)"', page))) == min(n["open"], 100)
    assert f'<div class="big">{n["open"]}</div>' in c.get("/home").text
    assert f"{n['open']} open issues. Continue" in c.get("/").text
    fixes = re.findall(r'href="(/issues/\w+)"', c.get("/issues?show=fix").text)
    assert len(fixes) == n["fix"]


def test_an_issue_from_found_to_accepted(org, reports):
    sid = org.system()
    org.scan(sid, reports["bad"], ago=2)
    org.storage.grant_on_source(org.ids["dev"], "contributor", sid, {"name": "Asha"})
    i = next(i for i in issues.every("default", None) if i["lead"] == "CODE-SEC-002")
    at, page = f"/issues/{i['id']}", lambda who: org.as_(who).get(f"/issues/{i['id']}").text
    assert "Nobody" in page("priya") or "Choose a person" in page("priya")
    r = org.as_("priya").post(f"{at}/assign", data={"owner": org.ids["dev"], "due": "2027-01-31"}, follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and "31 January 2027" in page("dev") and "Mark as repaired" in page("dev")
    assert org.as_("dev").post(f"{at}/repaired", follow_redirects=False).status_code == 303
    assert org.as_("priya").post(f"{at}/accept").status_code == 409  # no scan looked again
    org.scan(sid, reports["good"])
    assert "A scan did not find it any more" in page("dev") and "Accept the repair" not in page("dev")
    assert org.as_("dev").post(f"{at}/accept").status_code == 403
    assert org.as_("priya").post(f"{at}/accept", follow_redirects=False).status_code == 303
    now = next(x for x in issues.every("default", None) if x["id"] == i["id"])
    assert now["state"] == "accepted" and not now["open"] and "by Priya" in page("priya")


def test_the_person_who_repaired_may_not_accept(org, reports):
    sid = org.system()
    org.scan(sid, reports["bad"], ago=2)
    i = next(i for i in issues.every("default", None) if i["lead"] == "CODE-SEC-002")
    at = f"/issues/{i['id']}"
    org.as_("priya").post(f"{at}/repaired")
    org.scan(sid, reports["good"])
    assert "Another person has to accept it" in org.as_("priya").get(at).text
    assert org.as_("priya").post(f"{at}/accept").status_code == 409
    assert org.as_("vera").post(f"{at}/accept", follow_redirects=False).status_code == 303


def test_a_repair_that_a_scan_still_sees_stays_open(org, reports):
    sid = org.system()
    org.scan(sid, reports["bad"], ago=2)
    i = next(i for i in issues.every("default", None) if i["lead"] == "CODE-SEC-002")
    org.as_("priya").post(f"/issues/{i['id']}/repaired")
    org.scan(sid, reports["bad"], ago=-0.001)
    page = org.as_("priya").get(f"/issues/{i['id']}").text
    assert "still found it" in page and next(x for x in issues.every() if x["id"] == i["id"])["open"]


def test_a_risk_needs_a_reason_and_an_end_and_comes_back_after_it(org, reports):
    org.scan(org.system(), reports["bad"])
    i = next(i for i in issues.every("default", None) if i["lead"] == "CODE-SEC-002")
    c, at = org.as_("priya"), f"/issues/{i['id']}/risk"
    later = (date.today() + timedelta(days=60)).isoformat()
    assert c.post(at, data={"reason": "", "until": later}).status_code == 409
    assert c.post(at, data={"reason": "Old system", "until": date.today().isoformat()}).status_code == 400
    assert org.as_("eng").post(at, data={"reason": "Old system", "until": later}).status_code == 403
    assert c.post(at, data={"reason": "Old system ends", "until": later}, follow_redirects=False).status_code == 303
    now = next(x for x in issues.every() if x["id"] == i["id"])
    assert now["state"] == "risk" and not now["open"]
    assert issues._path(now, now["note"], "2099-01-01")["open"]


def test_not_an_issue_needs_a_reason_and_stands_beside_the_scan(org, reports):
    sid = org.system()
    s = org.scan(sid, reports["bad"])
    i = next(i for i in issues.every("default", None) if i["lead"] == "CODE-SEC-002")
    c, before = org.as_("eng"), org.storage.get_scan(s)["report"]
    assert c.post(f"/issues/{i['id']}/not-issue", data={"reason": "because"}).status_code == 400
    from dpdp_guard import points

    r = c.post(f"/issues/{i['id']}/not-issue", data={"reason": points.DISMISS_REASONS[0]}, follow_redirects=False)
    assert r.status_code == 303
    now = next(x for x in issues.every() if x["id"] == i["id"])
    assert now["state"] == "not_issue" and not now["open"] and org.storage.get_scan(s)["report"] == before


def test_the_page_of_an_issue_shows_no_value_and_no_code_to_paste(org, reports):
    org.answer(scenarios.POLICY["negative"])
    org.scan(org.system(), reports["bad"])
    c = org.as_("asha")
    for i in issues.every("default", org.user("asha")):
        r = c.get(f"/issues/{i['id']}")
        assert r.status_code == 200, i
        assert len(re.findall(r"<h1", r.text)) == 1 and "Copy the new line" not in r.text


# ---------------------------------------------------------------- step 5
def test_a_duty_with_an_open_issue_is_open_whatever_a_document_says(org):
    sections = policy.upgraded(scenarios.POLICY["positive"])
    doc = {"obligation_id": "N1", "kind": "document", "status": "accepted", "expires_at": None}
    state = lambda e, broken: {d["id"]: d["state"] for d in proof.duties(sections, e, [], broken)}["N1"]  # noqa: E731
    from dpdp_guard import rulepack

    rule = next(r for r, x in rulepack.load()["rules"].items() if "N1" in (x.get("obligations") or []))
    assert state([], {}) == "said" and state([doc], {}) == "proof" and state([doc], {rule: 1}) == "open"
    assert state([{**doc, "status": "submitted"}], {}) == "said"  # nobody has read it


def test_an_answer_without_proof_says_so(org):
    org.answer(scenarios.POLICY["positive"])
    page = org.as_("priya").get("/prove").text
    assert "Self-declared, no proof yet" in page and "These are signs, no certificate" in page
    assert "compliant" not in page.lower().replace("certification of compliance", "")


def test_every_duty_has_a_page_with_the_law_and_what_we_know(org):
    org.answer(scenarios.POLICY["positive"])
    c = org.as_("priya")
    ids = set(re.findall(r'href="/prove/([^"]+)"', c.get("/prove").text))
    from dpdp_guard import rulepack

    assert ids == {o["id"] for o in rulepack.load()["obligations"]}
    for oid in sorted(ids):
        assert c.get(f"/prove/{oid}").status_code == 200, oid
    assert c.get("/prove/nope").status_code == 404
    assert org_profile.of(policy.upgraded(org.storage.policy_get()))
