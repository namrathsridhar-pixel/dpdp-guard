"""Step 3: the list of systems, the page of one system with its three tabs, the form to connect one, and one number on every
page and in every download (SPEC 4, sections 3.3, 4 and 5)."""

import csv
import io
import json
import re
import time

import pytest
import safety_net
from helpers import as_user, member

from dpdp_guard import issues, printed, report, result, rulepack, scenarios

TABS = ("", "data", "checks")
KIND = {"database with issues": "database", "code, sample app": "repo", "files": "files"}


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    """The made-up organisation: a database, code and a folder, scanned once."""
    root = tmp_path_factory.mktemp("systems")
    out = {}
    for n, name in enumerate(KIND):
        (root / str(n)).mkdir()
        out[name] = json.dumps(safety_net.scan(name, root / str(n)), default=list)
    return out


class Org:
    def __init__(self, env):
        self.env, self.storage, self.n = env, env[2], 0
        member(self.storage, "first", [])
        roles = {"asha": "admin", "priya": "compliance_manager", "eng": "engineering_manager", "vic": "viewer"}
        self.ids = {name: member(self.storage, name, [role])["id"] for name, role in roles.items()}

    def as_(self, who="eng"):
        return as_user(self.env, self.ids[who])

    def system(self, kind="database", name="Learner records"):
        target = {"repo": "https://github.com/example/" + name.lower().replace(" ", "-")}.get(kind, "")
        sid = self.storage.save_source(None, kind, name, target, {}, "Asha")
        return sid if isinstance(sid, str) else sid["id"]

    def scan(self, sid, text, ago=0.0, **more):
        self.n += 1
        src, rep, i = self.storage.get_source(sid), json.loads(text), f"scan{self.n}"
        rep["meta"]["source_id"] = sid
        rep["meta"] |= more.pop("meta", {})
        label = "" if src["kind"] == "repo" else rep["meta"].get("db_label") or src["name"]
        self.storage.create_scan(i, src["target"], "", src["name"], source_id=sid, scan_type="org", db_label=label, initiator="Eng")  # fmt: skip
        self.storage.update_scan(
            i, **({"status": "done", "report": rep, "created_at": time.time() - ago * 86400} | more)
        )
        return i


@pytest.fixture
def org(env):
    return Org(env)


@pytest.fixture
def full(org, reports):
    org.systems = {}
    for name, kind in KIND.items():
        sid = org.system(kind, name.title())
        org.systems[sid] = org.scan(sid, reports[name])
    return org


def _text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


def _rows(answer) -> list[dict]:
    assert answer.status_code == 200
    return list(csv.DictReader(io.StringIO(answer.text.removeprefix("\ufeff"))))


# ---------------------------------------------------------------- one number everywhere
def test_every_page_and_download_has_the_same_numbers(full):
    c, user = full.as_("eng"), full.storage.get_user(full.ids["eng"])
    every, listed = issues.every("default", user), _text(c.get("/systems").text)
    history = {r["Scan"]: r for r in _rows(c.get("/history.csv"))}
    assert any(issues.count([i for i in every if i["source_id"] == s])["open"] for s in full.systems)
    for sid, scan in full.systems.items():
        n = issues.count([i for i in every if i["source_id"] == sid])
        said = f"{n['fix']} to fix {n['review']} need"
        for tab in TABS:
            page = c.get(f"/systems/{sid}?tab={tab}").text
            assert said in _text(page) and f'<span class="count">{n["open"]}</span>' in page
        assert len(set(re.findall(r'href="(/issues/\w+)"', c.get(f"/systems/{sid}").text))) == n["open"]
        assert f"{n['open']} {n['fix']} to fix, {n['review']} to review" in listed
        rep = full.storage.get_scan(scan)["report"]
        paper = printed.html(rep)
        assert said in _text(paper) and paper.count('class="pi"') == n["open"]
        assert n["words"] in report.pr_summary(rep) and issues.in_report(rep)["words"] == n["words"]
        plan = [r["Status"] for r in _rows(c.get(f"/scan/{scan}/plan.csv"))]
        assert (plan.count("Fix"), plan.count("Check")) == (n["fix"], n["review"])
        assert (history[scan]["To fix"], history[scan]["To check"]) == (str(n["fix"]), str(n["review"]))
        assert f"Open issues ({n['open']})" in c.get("/issues?system=" + sid).text or str(n["open"]) in _text(
            c.get("/issues?system=" + sid).text
        )
    total = issues.count(every)
    assert f"<h1>{total['open']} open issues</h1>" in c.get("/issues").text
    assert f'<div class="big">{total["open"]}</div>' in c.get("/home").text


def test_a_decision_changes_every_number_at_once(full):
    sid, scan = next(iter(full.systems.items()))
    c, user = full.as_("priya"), full.storage.get_user(full.ids["priya"])
    one = next(i for i in issues.every("default", user) if i["source_id"] == sid and i["open"])
    before = issues.count([i for i in issues.every("default", user) if i["source_id"] == sid])
    r = c.post(f"/issues/{one['id']}/not-issue", data={"reason": "Test data"}, follow_redirects=False)
    assert r.status_code in (303, 400)
    if r.status_code == 400:
        reason = re.search(r'name="reason"[^>]*>.*?<option>([^<]+)</option>', c.get(f"/issues/{one['id']}").text, re.S)
        c.post(f"/issues/{one['id']}/not-issue", data={"reason": reason[1]})
    now = issues.count([i for i in issues.every("default", user) if i["source_id"] == sid])
    assert now["open"] == before["open"] - 1
    assert f'<span class="count">{now["open"]}</span>' in c.get(f"/systems/{sid}").text


def test_an_owner_and_a_date_stand_on_the_page_and_in_the_plan(full):
    c, user = full.as_("priya"), full.storage.get_user(full.ids["priya"])
    for sid, scan in full.systems.items():
        for one in [i for i in issues.every("default", user) if i["source_id"] == sid and i["open"]][:3]:
            data = {"owner": full.ids["eng"], "due": "2031-01-15"}
            assert c.post(f"/issues/{one['id']}/assign", data=data, follow_redirects=False).status_code == 303
            for path in (f"/systems/{sid}", "/issues"):
                assert "15 January 2031" in c.get(path).text, path
            plan = [r for r in _rows(c.get(f"/scan/{scan}/plan.csv")) if r["Fix by"] == "2031-01-15"]
            assert [r["Owner"] for r in plan] == ["Eng"], one["place"]
            assert c.post(f"/issues/{one['id']}/assign", data={"owner": "", "due": ""}).status_code == 200


# ---------------------------------------------------------------- the page of one system
def test_no_headline_stands_twice_and_there_are_three_tabs(full):
    c = full.as_("eng")
    paths = ["/systems", "/systems/new", "/home", "/issues", "/prove"]
    paths += [f"/systems/{sid}?tab={tab}" for sid in full.systems for tab in TABS]
    for path in paths:
        page = c.get(path).text
        body = page[page.index("<main") :].split('id="more"')[0]
        heads = [_text(h).strip() for h in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", body, re.S)]
        assert len(re.findall(r"<h1[ >]", body)) == 1, path
        shown = [h for h in heads if h]
        assert len(shown) == len(set(shown)), (path, [h for h in shown if shown.count(h) > 1])
        if path.startswith("/systems/") and "tab" in path:
            tabs = re.findall(r'<a class="tab"[^>]*>([^<]+)', body)
            assert tabs == ["Issues", "Data found", "Checks"] and body.count('aria-current="page"') == 1


def test_the_page_speaks_plainly_and_writes_india_time(full):
    c = full.as_("eng")
    for sid in full.systems:
        for tab in TABS:
            said = _text(c.get(f"/systems/{sid}?tab={tab}").text)
            assert re.search(r"Scanned \d{1,2} [A-Z][a-z]+ 20\d\d, \d\d:\d\d", said)
            for word in (" UTC", "rievance", "plain text", "readable", "ompliance score", "in scope", "DPDP readiness"):
                assert word not in said, (tab, word)


def test_the_questionnaire_is_not_among_the_results_of_a_scan(full):
    full.storage.policy_save("contacts", scenarios.POLICY["negative"]["contacts"], "Priya")
    c = full.as_("eng")
    for sid in full.systems:
        rep = full.storage.get_scan(full.systems[sid])["report"]
        assert not any(x["l"].startswith(("POL-", "REG-")) for x in result.found(rep))
        assert "Your DPDP questionnaire" not in _text(c.get(f"/systems/{sid}").text)


def test_a_system_without_a_scan_says_what_it_will_be_compared_with(org):
    page = org.as_().get("/systems/" + org.system()).text
    said = _text(page)
    assert "Not scanned yet" in said and "The scan is compared with" in said
    assert "Your data register Not compared: it is empty" in said and "Passed" not in said
    assert 'class="tab"' not in page
    assert "Not compared: it is empty" in _text(org.as_().get("/systems/new").text)


def test_what_was_not_compared_is_said_beside_the_result(full):
    sid = next(iter(full.systems))
    assert "Your data register Not compared: it is empty" in _text(full.as_().get(f"/systems/{sid}?tab=checks").text)


def test_a_scan_that_runs_or_broke(org, reports):
    sid = org.system()
    org.scan(sid, reports["database with issues"], ago=2)
    org.storage.create_scan("live", "", "", "x", source_id=sid, scan_type="org", db_label="x")
    page = org.as_().get(f"/systems/{sid}").text
    assert "A scan is running" in page and "/scan/live" in page and f'action="/sources/{sid}/run"' not in page
    org.storage.update_scan("live", status="error", error="The server did not answer.")
    said = _text(org.as_().get(f"/systems/{sid}").text)
    assert (
        "did not finish. The server did not answer. What to do . Below is the last one that did" in said
        and "Scan again" in said
    )


def test_a_result_that_is_partly_or_failed_never_looks_good(org, reports):
    sid = org.system("repo", "Shop")
    org.scan(sid, reports["code, sample app"], ago=1, meta={"run_state": "partial"})
    assert "Not everything could be read." in _text(org.as_().get(f"/systems/{sid}").text)
    org.scan(sid, reports["code, sample app"], meta={"run_state": "failed"})
    said = _text(org.as_().get(f"/systems/{sid}").text)
    assert "checks passed" not in said and "no open issue" not in said


def test_an_old_scan_is_marked_and_an_earlier_one_opens(org, reports):
    sid = org.system("repo", "Shop")
    first = org.scan(sid, reports["code, sample app"], ago=200)
    assert "older than 90 days" in org.as_().get(f"/systems/{sid}").text
    org.scan(sid, reports["code, sample app"])
    c = org.as_()
    page = c.get(f"/systems/{sid}?scan={first}").text
    assert "This is an earlier scan." in page and "older than 90 days" not in page
    assert f'href="/systems/{sid}?scan={first}&amp;tab=data"' in page or f"scan={first}&tab=data" in page
    assert c.get(f"/systems/{sid}?scan=nope").status_code == 404
    assert "All scans (2)" in c.get(f"/systems/{sid}").text


# ---------------------------------------------------------------- older addresses
def test_older_addresses_of_a_result_lead_to_the_page_of_the_system(full):
    c = full.as_("eng")
    go = lambda path: c.get(path, follow_redirects=False).headers["location"]
    duty = rulepack.load()["obligations"][0]["id"]
    sid, scan = next(iter(full.systems.items()))
    assert go(f"/scan/{scan}") == f"/systems/{sid}" and go(f"/scan/{scan}?tab=evidence") == f"/systems/{sid}?tab=data"
    one = next(i for i in issues.every("default") if i["source_id"] == sid and i["open"] and i["place"])
    assert go(f"/scan/{scan}/place/{one['place']}") == f"/issues/{one['id']}"
    assert go(f"/scan/{scan}/finding/NOT-A-CHECK") == f"/systems/{sid}?tab=checks"
    assert go(f"/scan/{scan}/obligation/{duty}") == f"/prove/{duty}"
    assert c.get(f"/scan/{scan}/obligation/none", follow_redirects=False).status_code == 404
    full.scan(sid, json.dumps(full.storage.get_scan(scan)["report"]))
    assert go(f"/scan/{scan}") == f"/systems/{sid}?scan={scan}"


def test_an_older_scan_without_a_system_keeps_its_page(org, reports):
    rep = json.loads(reports["code, sample app"])
    org.storage.create_scan("lone", "https://github.com/example/old", "", "old", scan_type="org")
    org.storage.update_scan("lone", status="done", report=rep)
    r = org.as_().get("/scan/lone")
    assert r.status_code == 200 and str(r.url).endswith("/systems/scan/lone")
    assert "example/old" in r.text and "Settings" not in _text(r.text[r.text.index("<main") :])
    for tab in TABS:
        assert org.as_().get(f"/systems/scan/lone?tab={tab}").status_code == 200


# ---------------------------------------------------------------- who sees what
def test_somebody_with_a_shared_result_sees_it_and_changes_nothing(full):
    sid, scan = next(iter(full.systems.items()))
    vic = full.as_("vic")
    assert vic.get(f"/scan/{scan}").status_code in (403, 404) and vic.get(f"/systems/{sid}").status_code == 403
    full.storage.set_shared(scan, True)
    r = vic.get(f"/scan/{scan}")
    body = r.text[r.text.index("<main") :]
    assert r.status_code == 200 and str(r.url).endswith(f"/systems/scan/{scan}")
    assert "<form" not in body and "Scan again" not in body
    assert "Settings" not in _text(body)


def test_only_who_may_save_a_system_sees_the_form(org):
    assert org.as_("vic").get("/systems/new", follow_redirects=False).headers["location"] == "/systems"
    page = org.as_("vic").get("/systems").text
    assert "No system is shared with you yet" in page and "/systems/new" not in page
    assert org.as_("eng").get("/systems/new").status_code == 200


# ---------------------------------------------------------------- connect a system
def test_the_form_always_saves_and_shows_few_fields(org):
    page = org.as_("asha").get("/systems/new").text
    form = page[page.index('id="scanform"') : page.index('id="more"')]
    assert '<input type="hidden" name="scan_type" value="org">' in form and 'type="file"' not in form
    assert "placeholder=" not in form.replace('placeholder="Search', "")
    site = form[form.index('data-for="website"') : form.index('data-for="repo"')]
    assert site.count("<input") == 1  # and the name below: two fields for a website
    for kind in ("repo", "database", "files"):
        chosen = re.search(r'name="mode" value="(\w+)" checked', org.as_("asha").get(f"/systems/new?kind={kind}").text)
        assert chosen and chosen[1] == kind


def test_an_empty_list_offers_the_four_ways_to_start(org):
    page = org.as_("eng").get("/systems").text
    assert re.findall(r"/systems/new\?kind=(\w+)", page) == ["website", "repo", "database", "files"]


# ---------------------------------------------------------------- decisions, on every page and in every download
def test_a_decision_can_be_taken_back_and_every_download_follows_it(full):
    from dpdp_guard import points, routes_systems

    sid, scan = next((s, x) for s, x in full.systems.items() if full.storage.get_source(s)["kind"] == "repo")
    c, user = full.as_("priya"), full.storage.get_user(full.ids["priya"])
    mine = lambda: [i for i in issues.every("default", user) if i["source_id"] == sid]
    before, first = issues.count(mine()), next(i for i in mine() if i["open"] and not i["place"].startswith("CODE-"))
    whole = next(i for i in mine() if i["open"] and i["id"] != first["id"])
    plan = lambda: len(_rows(c.get(f"/scan/{scan}/plan.csv")))
    paper = lambda: printed.html(full.storage.get_scan(scan)["report"], mine=[i for i in mine() if i["open"]]).count(
        'class="pi"'
    )
    assert plan() == paper() == before["open"] and callable(routes_systems.open_in)
    later = time.strftime("%Y-%m-%d", time.localtime(time.time() + 40 * 86400))
    for one, what, data in (
        (first, "not-issue", {"reason": points.DISMISS_REASONS[0]}),
        (whole, "risk", {"reason": "Goes away in March", "until": later}),
    ):
        assert c.post(f"/issues/{one['id']}/{what}", data=data, follow_redirects=False).status_code == 303
        assert issues.count(mine())["open"] == plan() == paper() == before["open"] - 1
        page = c.get(f"/issues/{one['id']}").text
        assert "Take the decision back" in page
        assert "Take the decision back" not in full.as_("vic").get(f"/issues/{one['id']}").text
        assert c.post(f"/issues/{one['id']}/back", follow_redirects=False).status_code == 303
        assert issues.count(mine()) == before and plan() == paper() == before["open"]
        said = _text(c.get(f"/issues/{one['id']}").text)
        assert "Decision taken back , by Priya" in said and ("not an issue: " in said or "Risk accepted: " in said)
        assert c.post(f"/issues/{one['id']}/back", follow_redirects=False).status_code in (403, 409)


def test_a_reader_finds_the_results_that_are_shared(full):
    sid, scan = next(iter(full.systems.items()))
    vic = full.as_("vic")
    assert f"/systems/scan/{scan}" not in vic.get("/systems").text
    full.storage.set_shared(scan, True)
    page = vic.get("/systems").text
    assert "Results shared with you" in page and f'href="/systems/scan/{scan}"' in page
    assert "Results shared with you" not in full.as_("eng").get("/systems").text  # sees the system itself


def test_an_owner_from_the_older_version_stays_until_somebody_chooses_another(full):
    sid, scan = next(iter(full.systems.items()))
    user = full.storage.get_user(full.ids["priya"])
    mine = lambda: next(i for i in issues.every("default", user) if i["source_id"] == sid and i["open"] and i["group"])
    one = mine()
    full.storage.work_save("source:" + sid, one["group"], "Data team", "2031-02-01", "Asha")
    assert (mine()["owner"], mine()["due"]) == ("Data team", "2031-02-01")
    c = full.as_("priya")
    assert "Data team" in c.get(f"/scan/{scan}/plan.csv").text and "Data team" in c.get(f"/issues/{one['id']}").text
    assert (
        c.post(f"/issues/{one['id']}/assign", data={"owner": full.ids["eng"]}, follow_redirects=False).status_code
        == 303
    )
    assert mine()["owner"] == "Eng"
    c.post(f"/issues/{one['id']}/assign", data={"owner": ""})
    assert mine()["owner"] == ""  # nobody, because somebody said so


def test_the_words_of_a_check_are_words_of_a_person():
    from dpdp_guard import result

    assert result.plainly("No form on 4 inspected page(s) asks for age.") == "No form on 4 pages asks for age."
    assert result.plainly("No link on 1 inspected page(s), 21 page(s) read") == "No link on 1 page, 21 pages read"


def test_the_printed_table_names_the_file_of_a_column(tmp_path):
    from dpdp_guard import printed, report

    (tmp_path / "a.csv").write_text("Name,City\n" + "Asha Rao,Pune\n" * 30, encoding="utf-8")
    page = printed.html(report.run_scan(files=(str(tmp_path), "Folder: made up")))
    assert "a.csv: Name" in page and "File and column" in page and "Your answer" not in page


def test_the_pdf_names_the_owner_of_an_issue_and_the_path_says_what_comes_next(full):
    from dpdp_guard import printed

    user, c = full.storage.get_user(full.ids["priya"]), full.as_("priya")
    one = next(i for i in issues.every("default", user) if i["open"] and i["source_id"])
    assert "Next: assign" in c.get(f"/issues/{one['id']}").text
    c.post(f"/issues/{one['id']}/assign", data={"owner": full.ids["eng"], "due": "2031-01-15"})
    html = c.get(f"/issues/{one['id']}").text
    assert "Next: repair" in html and "Next: assign" not in html
    mine = [i for i in issues.every("default", user) if i["source_id"] == one["source_id"] and i["open"]]
    page = printed.html(full.storage.get_scan(full.systems[one["source_id"]])["report"], mine=mine)
    assert page.count("Owner: <b>Eng</b>, fix by 15 January 2031") == 1
