"""The quick check is a place of its own (SPEC 4, section 3.1, line by line)."""

import ast
import json
import os
import re
import time
from pathlib import Path

import pytest
import safety_net
from helpers import as_user, member

import dpdp_guard

PACKAGE = Path(dpdp_guard.__file__).parent
CSV = "name,phone,aadhaar_number\n" + "".join(f"Person {n},98450{n:05d},\n" for n in range(40))


@pytest.fixture(scope="module")
def code_report(tmp_path_factory):
    return json.loads(json.dumps(safety_net.scan("code, sample app", tmp_path_factory.mktemp("code")), default=str))


@pytest.fixture
def people(env):
    _, _, storage = env
    member(storage, "first", [])  # whoever signs in first is the Admin
    roles = {
        "asha": "admin",
        "priya": "compliance_manager",
        "eng": "engineering_manager",
        "dev": "contributor",
        "vik": "viewer",
    }
    ids = {name: member(storage, name, [role])["id"] for name, role in roles.items()}
    return lambda who: as_user(env, ids[who]), storage, ids


def _wait(storage, scan_id):
    for _ in range(300):
        if storage.get_scan(scan_id)["status"] != "running":
            return storage.get_scan(scan_id)
        time.sleep(0.05)
    raise AssertionError("the check did not end")


def _file(c, storage, name="people.csv", text=CSV):
    r = c.post("/quick/file", files={"files": (name, text)}, data={"mode": "standard"}, follow_redirects=False)
    assert r.status_code == 303, r.text[-500:]
    return _wait(storage, r.headers["location"].rsplit("/", 1)[1])


def _repo(storage, uid, report, scan_id="q1", url="https://github.com/example/shop"):
    storage.create_scan(scan_id, url, "", url, initiated_by=uid, initiator="Dev", scan_type="public")
    storage.update_scan(scan_id, status="done", report=report)


# ---------------------------------------------------------------- its own modules
def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            dots = "." * node.level
            out |= {dots + node.module} if node.module else {dots + a.name for a in node.names}
    return out


def test_the_modules_of_the_quick_check_import_no_register_policy_or_evidence():
    allowed = {
        *("..auth", "..engine", "..file_source", "..jobs", "..modes", "..result", "..storage"),
        *("..report", "..scanners.repo", "..scanners.website", "..web", ".check"),
    }
    for path in (PACKAGE / "quick").glob("*.py"):
        ours = {x for x in _imports(path) if x.startswith(".")}
        assert ours <= allowed, path.name
        words = path.read_text(encoding="utf-8")
        for name in ("policy_get", "register_rows", "list_evidence", "org_profile", "custom_types", "assurance"):
            assert name not in words, f"{path.name}: {name}"
    ours = {x for x in _imports(PACKAGE / "result.py") if x.startswith(".")}
    assert not {".register", ".policy", ".org_profile", ".assurance", ".issues", ".storage"} & ours


@pytest.mark.parametrize("downloads", [("json", "sarif"), pytest.param(("pdf",), marks=pytest.mark.slow)])  # a browser
def test_a_quick_check_reads_nothing_of_the_organisation(people, monkeypatch, downloads):
    client, storage, _ = people

    def never(*a, **k):
        raise AssertionError("a quick check read the records of the organisation")

    for name in ("policy_get", "register_rows", "list_evidence", "vendors", "custom_types"):
        if hasattr(storage, name):
            monkeypatch.setattr(storage, name, never)
    c = client("dev")
    row = _file(c, storage)
    assert row["status"] == "done", row["error"]
    html = c.get(f"/quick/{row['id']}").text
    assert "against the DPDP Act and Rules only" in html
    for no in set(re.findall(rf"/quick/{row['id']}/issue/(\w+)", html)):
        assert c.get(f"/quick/{row['id']}/issue/{no}").status_code == 200
    for name in downloads:
        assert c.get(f"/scan/{row['id']}/report.{name}").status_code == 200


# ---------------------------------------------------------------- what can be checked
def test_a_website_a_public_repository_or_a_file_and_no_database(people):
    client, _, _ = people
    c = client("dev")
    html = c.get("/quick").text
    tabs = re.search(r'<nav class="sg".*?</nav>', html, re.S)[0]
    assert re.findall(r">([^<>\s][^<>]*)</a>", tabs) == ["Website", "Public code repository", "File"]
    assert "privacy notice, the cookies and the forms" in html  # so there is no tab of its own for notices
    assert "belongs to <a" in html and "A database, private code" in html
    assert c.post("/quick", data={"kind": "database", "url": "x"}).status_code == 400
    for wrong, kind in (("not a site", "website"), ("", "website"), ("https://example.com/x", "repo"), ("", "repo")):
        r = c.post("/quick", data={"kind": kind, "url": wrong})
        assert r.status_code == 400 and 'role="alert"' in r.text


def test_an_address_with_a_password_is_refused_and_not_shown_again(people):
    client, storage, _ = people
    r = client("dev").post("/quick", data={"kind": "website", "url": "https://me:made-up-word@example.com/"})
    assert r.status_code == 400 and "made-up-word" not in r.text and storage.list_scans() == []


def test_who_may_start_one(people):
    client, _, _ = people
    for who, status in {"asha": 200, "priya": 200, "eng": 200, "dev": 200, "vik": 403}.items():
        assert client(who).get("/quick").status_code == status
    assert 'href="/quick"' not in client("vik").get("/").text


# ---------------------------------------------------------------- only for the person, and only for 30 days
def test_nobody_else_sees_it_also_not_an_admin(people):
    client, storage, _ = people
    row = _file(client("dev"), storage)
    q = f"/quick/{row['id']}"
    no = re.search(rf"{q}/issue/(\w+)", client("dev").get(q).text)[1]
    for who in ("asha", "priya", "eng", "vik"):
        c = client(who)
        assert c.get(q).status_code == c.get(f"{q}/issue/{no}").status_code == 404
        for path in (f"/scan/{row['id']}", f"/scan/{row['id']}/report.json", f"/scan/{row['id']}/report.pdf"):
            assert c.get(path, follow_redirects=False).status_code in (403, 404), (who, path)
        assert row["id"] not in c.get("/quick").text


def test_it_is_deleted_after_30_days_with_all_that_hangs_on_it(people):
    from dpdp_guard.quick import check

    client, storage, _ = people
    c = client("dev")
    row = _file(c, storage)
    q, day = f"/quick/{row['id']}", 86400
    storage._exec("INSERT INTO scan_places VALUES(?,?,?)", (row["id"], 1.0, "{}"))
    assert abs(row["keep_until"] - time.time() - 30 * day) < 60
    assert check.clean(time.time() + 29.9 * day) == 0 and c.get(q).status_code == 200
    storage._exec("UPDATE scans SET keep_until=? WHERE id=?", (time.time() - 1, row["id"]))
    assert c.get(q).status_code == 404  # also before the clean-up came
    assert check.clean() == 1
    assert storage.get_scan(row["id"]) is None and storage._all("SELECT * FROM scan_places") == []


def test_the_page_says_until_when_and_what_happens_with_the_data(people):
    from dpdp_guard import dates

    client, storage, _ = people
    c = client("dev")
    row = _file(c, storage)
    assert f"This result is deleted on {dates.day(row['keep_until'])}" in c.get(f"/quick/{row['id']}").text
    html = c.get("/quick?kind=file").text
    assert "What do you do with my data?" in html and "never written to a disk" in html
    assert dates.day(row["keep_until"]) in html  # the list of own checks


def test_a_file_is_gone_when_the_check_ends(people, monkeypatch):
    from dpdp_guard import file_source

    client, storage, _ = people
    kept, receive = [], file_source.receive

    async def spy(request):
        form, upload = await receive(request)
        kept.extend(f for _, f in upload.files)
        return form, upload

    monkeypatch.setattr(file_source, "receive", spy)
    row = _file(client("dev"), storage)
    assert row["status"] == "done" and kept and all(f.closed for f in kept)
    assert "9845000001" not in json.dumps(row, default=str)


# ---------------------------------------------------------------- the frame and the only way across
def test_its_pages_have_the_bar_and_no_side_menu(people):
    client, storage, _ = people
    c = client("dev")
    row = _file(c, storage)
    for path in ("/quick", f"/quick/{row['id']}"):
        html = c.get(path).text
        assert "One time. Not part of your organisation." in html and '<aside class="side"' not in html


def test_the_start_page_names_two_places(people):
    client, _, _ = people
    assert client("asha").get("/").status_code == 200
    html = client("dev").get("/").text
    assert "What do you want to do?" in html and "Nothing you do in one changes the other" in html
    assert len(re.findall(r'<a class="door', html)) == 2 and '<aside class="side"' not in html


def test_add_to_my_organisation_is_the_only_way_across(people, code_report):
    client, storage, ids = people
    _repo(storage, ids["asha"], code_report)
    c = client("asha")
    html = c.get("/quick/q1").text
    links = set(re.findall(r'href="(/[^"#]*)"', re.search(r"<main.*?</main>", html, re.S)[0]))
    ours = {x for x in links if not x.startswith(("/quick", "/scan/q1/report.pdf", "/legal/"))}
    assert ours == {"/systems/new?quick=q1"} and "Add to my organisation" in html
    assert 'value="https://github.com/example/shop"' in c.get("/systems/new?quick=q1").text
    assert storage.list_sources() == []  # nothing is added by opening the form
    # another person's check fills nothing in, and somebody who may not add a system gets no button
    assert "example/shop" not in client("eng").get("/systems/new?quick=q1").text
    _repo(storage, ids["dev"], code_report, "q2")
    html = client("dev").get("/quick/q2").text
    assert "/systems/new" not in html and "An Admin can add it." in html


def test_a_file_cannot_be_added(people):
    client, storage, _ = people
    c = client("asha")
    assert "Add to my organisation" not in c.get(f"/quick/{_file(c, storage)['id']}").text


def test_a_saved_address_is_said_with_a_link_and_nothing_else_happens(people, code_report):
    client, storage, ids = people
    sid = storage.save_source(None, "repo", "Shop code", "https://github.com/example/shop", {}, "Asha")
    _repo(storage, ids["asha"], code_report)
    html = client("asha").get("/quick/q1").text
    assert "also one of your systems: <b>Shop code</b>" in html and f'href="/systems/{sid}"' in html
    assert "Add to my organisation" not in html
    assert storage.scans_for_source(sid, 5) == []
    # who may not see the system does not learn that it is there
    _repo(storage, ids["dev"], code_report, "q2")
    assert "Shop code" not in client("dev").get("/quick/q2").text


def test_quick_checks_never_count_for_the_organisation(people, code_report):
    from dpdp_guard import issues

    client, storage, ids = people
    before = issues.open_issues()
    _repo(storage, ids["asha"], code_report)
    assert issues.open_issues() == before
    c = client("asha")
    for path in ("/home", "/history", "/alerts.json", "/readiness"):
        assert "example/shop" not in c.get(path).text, path


# ---------------------------------------------------------------- the result
def test_the_numbers_and_the_list_are_the_same_issues(people, code_report):
    from dpdp_guard import result

    client, storage, ids = people
    _repo(storage, ids["dev"], code_report)
    c, n = client("dev"), result.numbers(code_report)
    html = c.get("/quick/q1").text
    shown = [int(x) for x in re.findall(r'<b class="[frpn]">(\d+)</b>', html)]
    assert shown == [n["fix"], n["review"], n["passed"], n["unchecked"]]
    links = re.findall(r"/quick/q1/issue/(\w+)", html)
    assert len(links) == len(set(links)) == n["fix"] + n["review"] == len(result.found(code_report))
    for no, row in zip(links, result.rows(code_report), strict=True):
        page = c.get(f"/quick/q1/issue/{no}").text
        assert row["title"] in __import__("html").unescape(page)
        for part in ("What we saw", "What should be there", "Why"):
            assert f"<h2>{part}</h2>" in page
        assert "data register" not in page and "Fixed code" not in page
    assert c.get("/quick/q1/issue/nothing").status_code == 404


def test_old_addresses_of_a_quick_check_lead_to_its_page(people, code_report):
    client, storage, ids = people
    _repo(storage, ids["dev"], code_report)
    c = client("dev")
    for path in ("/scan/q1", "/scan/q1/finding/CODE-SEC-003", "/scan/q1/place/app/main.py:10"):
        r = c.get(path, follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (303, "/quick/q1"), path


def test_the_same_form_twice_is_one_check(people):
    client, storage, _ = people
    c = client("dev")
    send = lambda: c.post(
        "/quick/file", files={"files": ("a.csv", CSV)}, data={"idem": "one"}, follow_redirects=False
    ).headers["location"]
    assert send() == send()
    assert len(storage.list_scans()) == 1


def test_a_check_that_could_not_open_its_target_shows_no_numbers(people, code_report):
    client, storage, ids = people
    failed = {**code_report, "findings": [], "meta": {**code_report["meta"], "run_state": "failed"}}
    _repo(storage, ids["dev"], failed)
    html = client("dev").get("/quick/q1").text
    assert "nothing was checked" in html.lower() and 'class="card nums"' not in html


# ---------------------------------------------------------------- the link to a line of code
@pytest.mark.parametrize("hidden", [False, True])
def test_a_find_in_an_old_version_opens_that_version_or_says_why_not(people, tmp_path, hidden):
    import subprocess

    from dpdp_guard.report import run_scan

    who = {f"GIT_{x}_{y}": z for x in ("AUTHOR", "COMMITTER") for y, z in (("NAME", "T"), ("EMAIL", "t@example.com"))}
    git = lambda *a: subprocess.run(
        ["git", "-C", str(tmp_path), *a], check=True, capture_output=True, env={**os.environ, **who}
    )  # noqa: E731
    git("init", "-q", "-b", "main")
    for text in ('DB_PASSWORD = "Tr0ub4dor-Horse-77"\n', "x = 1\n"):
        (tmp_path / "settings.py").write_text(text, encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", "x")
    r = json.loads(json.dumps(run_scan(repo_url=str(tmp_path), allow_local=True), default=list))
    r["meta"] |= {"repo_url": "https://github.com/example/shop", "repo_commit": "a" * 40}
    (find,) = [f for f in r["findings"] if f["rule_id"] == "CODE-SEC-003" and f["evidence"].get("history")]
    old = find["evidence"]["commit_full"]
    if hidden:  # a result from before this version knows only the short name
        find["evidence"].pop("commit_full")
    client, storage, ids = people
    _repo(storage, ids["dev"], r, "old1")
    c = client("dev")
    links = set(re.findall(r"/quick/old1/issue/(\w+)", c.get("/quick/old1").text))
    page = next(t for no in links if "settings.py" in (t := c.get(f"/quick/old1/issue/{no}").text))
    assert (f"/blob/{old}/settings.py" in page) is not hidden and "/blob/" + "a" * 40 not in page
    assert ("Only in an old version of this file" in page) is hidden
