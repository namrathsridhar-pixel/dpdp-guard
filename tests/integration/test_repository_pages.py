"""Connect an account at GitHub or GitLab, choose repositories and scan them (specs/19). Everything against a stand-in on
this computer (tests/unit/code_host.py), with made-up names, code and tokens."""

import importlib
import json
import logging
import re
import subprocess
import time

import pytest
from code_host import CodeHost
from helpers import as_user, every_issue, member, whole

SHOP = {"app/users.py": "import logging\n\n\ndef save(user):\n    logging.info('saved %s', user.email)\n"}
NAME = "example-company/shop"


@pytest.fixture
def host(tmp_path, monkeypatch):
    (tmp_path / "host").mkdir()
    h = CodeHost(tmp_path / "host", monkeypatch)
    monkeypatch.setenv("DPDP_CODE_ALLOWED_HOSTS", h.name)
    monkeypatch.setenv("DPDP_GITHUB_CLIENT_ID", f"{h.name}=own-id")
    monkeypatch.setenv("DPDP_GITHUB_APP_SLUG", f"{h.name}=made-up-app")
    monkeypatch.delenv("DPDP_GITLAB_CLIENT_ID", raising=False)
    h.add(NAME, SHOP, {"release": {"app/extra.py": "x = 1\n"}})
    h.add("example-company/site", {"index.py": "print('made up')\n"}, private=False)
    yield h
    h.close()


@pytest.fixture
def web(tmp_path, monkeypatch, host):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "app.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app, base_url="http://127.0.0.1")
    c.app_mod, c.storage, c.file = app_mod, storage, tmp_path / "app.db"
    yield c
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def token(web, host, kind="github", **more):
    data = {"provider": kind, "server": host.name, "token": host.secret} | more
    return web.post("/connections/token", data=data)


def start(web, cid, *names, **more):
    chosen = [{"name": n, "branch": b} for n, b in (x if isinstance(x, tuple) else (x, "") for x in names)]
    data = {"repositories": json.dumps(chosen), "scan_mode": "quick"} | more
    return web.post(f"/connections/{cid}/scan", data=data, follow_redirects=False)


def done(web, sid):
    for _ in range(300):
        row = web.storage.get_scan(sid)
        if row["status"] != "running":
            return row
        time.sleep(0.1)
    raise AssertionError("too slow")


def finished(web, answer):
    assert answer.status_code == 303, answer.text
    return done(web, answer.headers["location"].rsplit("/", 1)[1])


# ---------------------------------------------------------------- the page
def test_the_page_offers_two_services_and_a_link(web, host):
    html = web.get("/systems/new").text
    box = re.sub(r"<[^>]+>", " ", html[html.index("data-accounts") : html.index("data-scan")])
    assert re.findall(r'data-service="([^"]+)"', html[: html.index("<script")]) == ["github", "gitlab"]
    for text in (
        "The code is read and never run.",
        "Or connect an account",
        "On your own server?",
        "Or use an access token",
        "It needs only the right to read code.",
        "You see every repository this account can read.",
        "Choose repositories",
        "Disconnect",
    ):
        assert text in html
    assert not re.search(
        r"\b(connector|credential|OAuth|scope|instance|tenant)s?\b|coming soon|bitbucket|azure", box, re.I
    )


def test_sign_in_is_offered_only_where_it_works(web, host, monkeypatch):
    from dpdp_guard import connections

    offered = {s["key"]: s["sign_in"] for s in connections.services()}
    assert offered == {"github": [host.name], "gitlab": []}
    monkeypatch.setenv("DPDP_GITLAB_CLIENT_ID", "public")
    assert connections.services()[1]["sign_in"] == ["gitlab.com"]


def test_no_field_of_the_account_goes_along_with_the_form(web, host):
    html = web.get("/systems/new").text
    box = html[html.index("data-accounts") : html.index("data-scan disabled")]
    assert not [n for n in re.findall(r'\bname="([^"]*)"', box) if n]


# ---------------------------------------------------------------- connect, choose, scan
@pytest.mark.parametrize("kind", ["github", "gitlab"])
def test_from_the_token_to_the_result(web, host, kind):
    got = token(web, host, kind).json()
    assert got["state"] == "ok" and got["account"] == "example-company" and "secret" not in got
    html = web.get("/systems/new").text
    assert "example-company" in html and "Choose repositories" in html
    rows = web.get(f"/connections/{got['id']}/repositories").json()["repositories"]
    assert [(r["name"], r["private"]) for r in rows] == [(NAME, True), ("example-company/site", False)]
    assert web.get(f"/connections/{got['id']}/branches", params={"repository": NAME}).json()["branches"] == [
        "main",
        "release",
    ]
    row = finished(web, start(web, got["id"], (NAME, "release")))
    assert row["status"] == "done", row["error"]
    meta = row["report"]["meta"]
    assert meta["repo_branch"] == "release" and re.fullmatch(r"[0-9a-f]{40}", meta["repo_commit"])
    page = whole(web, row["id"])
    middle = "/blob/" if kind == "github" else "/-/blob/"
    links = every_issue(web, row["id"])
    assert "release" in page and f"https://{host.name}/{NAME}{middle}{meta['repo_commit']}/app/users.py#L" in links
    source = web.storage.list_sources()[0]["id"]
    assert f"{host.name}/{NAME}" in web.get(f"/systems/{source}").text  # a company's own server is named
    assert [s["name"] for s in web.storage.list_sources()] == [
        f"{NAME} (release)"
    ]  # private code is never a quick check


def test_several_repositories_become_sources_that_can_be_scanned_again(web, host):
    cid = token(web, host).json()["id"]
    r = start(web, cid, (NAME, "release"), "example-company/site", scan_type="org")
    assert (r.status_code, r.headers["location"]) == (303, "/systems")
    sources = {s["name"]: s for s in web.storage.list_sources()}
    assert set(sources) == {f"{NAME} (release)", "example-company/site"}
    s = sources[f"{NAME} (release)"]
    assert s["settings"]["connection"] == cid and s["settings"]["branch"] == "release" and not s["has_secret"]
    first = done(web, web.storage.scans_for_source(s["id"], 1)[0]["id"])
    assert first["status"] == "done" and first["report"]["meta"]["repo_branch"] == "release"
    again = finished(web, web.post(f"/sources/{s['id']}/run", follow_redirects=False))
    assert again["status"] == "done"
    start(web, cid, (NAME, "release"), scan_type="org")
    assert len(web.storage.list_sources()) == 2  # the same choice is the same source
    page = web.get(f"/systems/{s['id']}").text
    assert "Branch release" in page and "Read through the account" in page and 'name="secret"' not in page


def test_a_check_that_was_switched_off_is_not_run(web, host):
    from dpdp_guard import scope

    part = web.get("/systems/new").text.split('class="asks" data-scope="repo"')[1].split('class="asks"')[0]
    keys = [re.search(r'value="([^"]+)"', x)[1] for x in re.findall(r'<input[^>]*name="check"[^>]*>', part)]
    assert keys
    cid = token(web, host).json()["id"]
    row = finished(web, start(web, cid, NAME, scoped="1", check=keys[:1]))
    assert row["left_out"] == ",".join(scope.left_out("repo", keys[:1])) != ""
    assert row["report"]["meta"]["left_out"]
    assert start(web, cid, NAME, scoped="1").status_code == 400  # nothing at all is switched on


def test_a_scan_that_was_not_saved_runs_again(web, host):
    cid = token(web, host).json()["id"]
    first = finished(web, start(web, cid, (NAME, "release")))
    second = finished(web, web.post(f"/scan/{first['id']}/rescan", follow_redirects=False))
    assert second["status"] == "done" and second["report"]["meta"]["repo_branch"] == "release"
    assert second["parent_id"] == first["id"]


def test_another_branch_is_not_compared(web, host):
    from dpdp_guard import record

    cid = token(web, host).json()["id"]
    a = finished(web, start(web, cid, (NAME, "release")))
    b = finished(web, start(web, cid, NAME))
    rows = {s["id"]: record.target(s) for s in web.storage.list_scans(10)}
    assert rows[a["id"]] != rows[b["id"]]
    assert not (b["report"].get("comparison") or {}).get("previous")


# ---------------------------------------------------------------- nothing starts on something else
def test_not_started_when_the_branch_the_repository_or_the_access_is_gone(web, host):
    cid = token(web, host).json()["id"]
    start(web, cid, (NAME, "release"), scan_type="org")
    s = web.storage.list_sources()[0]
    done(web, web.storage.scans_for_source(s["id"], 1)[0]["id"])

    def run():
        return finished(web, web.post(f"/sources/{s['id']}/run", follow_redirects=False))

    host.repos[NAME]["branches"] = ["main"]
    assert run()["error"] == "Not started: This branch does not exist any more. Choose another one."
    held = host.repos.pop(NAME)
    assert run()["error"].startswith("Not started: This repository does not exist any more")
    host.repos[NAME] = held | {"branches": ["main", "release"]}
    was, host.secret = host.secret, "made-up-other"
    assert run()["error"] == "Not started: The access has ended. Connect again."
    assert "Connect again" in web.get(f"/systems/{s['id']}").text and "Connect again" in web.get("/systems/new").text
    host.secret = was
    token(web, host)
    assert run()["status"] == "done"


def test_disconnect_says_what_stays(web, host):
    cid = token(web, host).json()["id"]
    start(web, cid, NAME, scan_type="org")
    s = web.storage.list_sources()[0]
    done(web, web.storage.scans_for_source(s["id"], 1)[0]["id"])
    said = web.post(f"/connections/{cid}/disconnect").json()
    assert said["text"] == (
        "The sources stay, but cannot be scanned again until you connect. "
        "To take away the right at GitHub too, open your GitHub settings."
    )
    assert said["page"] == f"https://{host.name}/settings/installations"
    assert web.get(f"/connections/{cid}/repositories").status_code == 404
    run = finished(web, web.post(f"/sources/{s['id']}/run", follow_redirects=False))
    assert run["error"] == "Not started: The access has ended. Connect again."


# ---------------------------------------------------------------- sign in on the page
def test_sign_in_with_a_code(web, host):
    from dpdp_guard import connections

    host.answers = ["authorization_pending", "yes"]
    got = web.post("/connections/sign-in", data={"provider": "github", "server": host.name}).json()
    assert got["code"] == "WXYZ-1234" and got["page"] == f"https://{host.name}/login/device" and got["minutes"] == 15
    assert "made-up-device" not in json.dumps(got)
    for state in ("waiting", "ok"):
        connections._waiting[got["key"]]["next"] = 0
        now = web.post("/connections/sign-in/check", data={"key": got["key"]}).json()
        assert now["state"] == state
    listed = web.get(f"/connections/{now['id']}/repositories").json()
    assert listed["install"] == f"https://{host.name}/apps/made-up-app/installations/new"


def test_the_words_when_the_person_says_no(web, host):
    from dpdp_guard import connections

    host.answers = ["access_denied"]
    key = web.post("/connections/sign-in", data={"provider": "github", "server": host.name}).json()["key"]
    connections._waiting[key]["next"] = 0
    r = web.post("/connections/sign-in/check", data={"key": key})
    assert (r.status_code, r.json()["detail"]) == (400, "You did not allow access. Nothing was saved.")


# ---------------------------------------------------------------- servers
def test_a_server_has_to_be_allowed_first(web, host, monkeypatch):
    monkeypatch.delenv("DPDP_CODE_ALLOWED_HOSTS")
    r = token(web, host)
    assert r.status_code == 400 and r.json()["host"] == host.name and r.json()["may_allow"] and not host.log
    assert (
        web.post("/settings/code-servers", data={"host": f"https://{host.name}/"}, follow_redirects=False).status_code
        == 303
    )
    assert token(web, host).json()["state"] == "ok"
    assert host.name in web.get("/systems/servers").text
    assert host.name not in web.app_mod.allowed_db_hosts()  # the two lists are separate
    web.post("/settings/code-servers/remove", data={"host": host.name})
    before = len(host.log)
    cid = web.storage.list_connections()[0]["id"]
    assert web.get(f"/connections/{cid}/repositories").status_code == 400 and len(host.log) == before


def test_a_wrong_name_for_a_server_is_refused(web, host):
    r = web.post("/settings/code-servers", data={"host": "git.example.in/path"})
    assert "Enter the name of the server only" in r.text and not web.storage.list_code_hosts()


# ---------------------------------------------------------------- a branch with a person in its name
def test_a_branch_named_after_a_person_is_not_saved(web, host):
    odd = "fix-" + "asha.rao" + "@" + "example.in"
    host.add("example-company/other", SHOP, {odd: {"a.py": "x = 1\n"}})
    cid = token(web, host).json()["id"]
    r = start(web, cid, ("example-company/other", odd), scan_type="org")
    assert r.status_code == 400 and "We do not save such a name" in r.text and odd not in r.text
    assert start(web, cid, ("example-company/other", odd)).status_code == 400 and not web.storage.list_scans()
    assert odd.encode() not in b"".join(p.read_bytes() for p in web.file.parent.glob("app.db*"))


# ---------------------------------------------------------------- roles and other organisations
def test_who_may_do_what(env, host):
    _client, _app, storage = env
    admin, engineer = (
        as_user(env, member(storage, n, [r])["id"]) for n, r in (("ann", "admin"), ("eve", "engineering_manager"))
    )
    others = [as_user(env, member(storage, r, [r])["id"]) for r in ("compliance_manager", "contributor", "viewer")]
    cid = token(admin, host).json()["id"]
    for who in (engineer, *others):
        assert token(who, host).status_code == 403
        assert who.post("/connections/sign-in", data={"provider": "github", "server": host.name}).status_code == 403
        assert who.post("/connections/sign-in/check", data={"key": "x"}).status_code == 403
        assert who.post(f"/connections/{cid}/disconnect").status_code == 403
    assert engineer.get(f"/connections/{cid}/repositories").status_code == 200
    page = engineer.get("/systems/new").text
    assert "Choose repositories" in page and "data-connect-token" not in page.split("<script")[0]
    for who in others:
        assert who.get(f"/connections/{cid}/repositories").status_code == 403
        assert who.get(f"/connections/{cid}/branches").status_code == 403
        assert start(who, cid, NAME).status_code == 403
        assert "data-accounts" not in who.get("/systems/new").text.split("<script")[0]


def test_a_connection_of_another_organisation_is_not_found(web, host):
    cid = token(web, host).json()["id"]
    with web.storage.together() as conn:
        conn.execute("UPDATE connections SET org_id='other' WHERE id=?", (cid,))
    assert web.get(f"/connections/{cid}/repositories").status_code == 404
    assert web.get(f"/connections/{cid}/branches").status_code == 404
    assert start(web, cid, NAME).status_code == 404
    assert web.post(f"/connections/{cid}/disconnect").status_code == 404
    assert "example-company" not in web.get("/systems/new").text


# ---------------------------------------------------------------- the token is nowhere
def test_the_token_is_nowhere(web, host, caplog, monkeypatch):
    from dpdp_guard import connections
    from dpdp_guard.scanners import repo

    caplog.set_level(logging.DEBUG)
    seen, real = [], subprocess.run
    monkeypatch.setattr(repo.subprocess, "run", lambda *a, **k: (seen.append(str(a)), real(*a, **k))[1])
    host.answers = ["yes"]
    key = web.post("/connections/sign-in", data={"provider": "github", "server": host.name}).json()["key"]
    connections._waiting[key]["next"] = 0
    cid = web.post("/connections/sign-in/check", data={"key": key}).json()["id"]
    start(web, cid, NAME, scan_type="org")
    src = web.storage.list_sources()[0]["id"]
    row = done(web, web.storage.scans_for_source(src, 1)[0]["id"])
    assert row["status"] == "done"
    at = f"/scan/{row['id']}"
    paths = ["/", "/sources", f"/sources/{src}", "/history", "/audit", "/settings/databases", at, at + "/status"]
    paths += [at + x for x in ("/report.json", "/report.sarif", "/findings.csv", "/pack.zip")]
    got = [web.get(p) for p in paths]
    assert all(r.status_code == 200 for r in got), [(p, r.status_code) for p, r in zip(paths, got, strict=True)]
    import io
    import zipfile

    packed = b"".join(
        zipfile.ZipFile(io.BytesIO(got[-1].content)).read(n)
        for n in zipfile.ZipFile(io.BytesIO(got[-1].content)).namelist()
    )
    everything = b"".join(r.content for r in got) + packed + caplog.text.encode() + str(seen).encode()
    everything += json.dumps(web.app_mod.ACTIVITY, default=str).encode()
    everything += b"".join(p.read_bytes() for p in web.file.parent.glob("app.db*"))
    import base64

    for secret in (host.secret, host.refresh_secret, "made-up-device"):
        for form in (secret, base64.b64encode(f"x-access-token:{secret}".encode()).decode()):
            assert form.encode() not in everything
    assert any("clone" in x for x in seen)


# ---------------------------------------------------------------- as before
def test_old_sources_and_links_work_as_before(web, host, monkeypatch):
    ran = []
    monkeypatch.setattr(
        web.app_mod, "run_scan", lambda *a, **k: ran.append((a, k)) or (_ for _ in ()).throw(RuntimeError("stop"))
    )
    old = web.storage.save_source(
        None, "repo", "Old", "https://github.com/acme/demo", {}, "Asha", web.app_mod.vault.seal("made-up-old")
    )
    done(web, web.post(f"/sources/{old}/run", follow_redirects=False).headers["location"].rsplit("/", 1)[1])
    r = web.post("/scan", data={"mode": "repo", "repo_url": "https://github.com/acme/other"}, follow_redirects=False)
    done(web, r.headers["location"].rsplit("/", 1)[1])
    assert "made-up-old" in str(ran[0]) and "repo_access" not in str(ran) and len(ran) == 2


@pytest.mark.parametrize(
    "link, ok",
    [
        ("https://github.com/acme/demo", True),
        ("https://github.com/acme/demo.git", True),
        ("https://gitlab.com/acme/demo", True),
        ("https://gitlab.com/acme/team/part/demo/", True),
        ("https://gitlab.com/acme", False),
        ("https://github.com/acme/demo/tree/main", False),
        ("https://bitbucket.org/acme/demo", False),
        ("https://github.com.example.in/acme/demo", False),
        ("https://made:up@github.com/acme/demo", False),
        ("http://github.com/acme/demo", False),
        ("https://git.example.in/acme/demo", False),
    ],
)
def test_which_links_are_taken(web, link, ok):
    assert (web.app_mod.repo_url_error(link) is None) is ok


def test_a_connected_source_keeps_its_address(web, host):
    cid = token(web, host).json()["id"]
    start(web, cid, NAME, scan_type="org")
    s = web.storage.list_sources()[0]
    done(web, web.storage.scans_for_source(s["id"], 1)[0]["id"])
    web.post(f"/sources/{s['id']}/edit", data={"name": "Our shop"})
    now = web.storage.get_source(s["id"])
    assert (now["name"], now["target"], now["settings"]["connection"]) == ("Our shop", s["target"], cid)
    r = web.post(
        f"/sources/{s['id']}/edit", data={"name": "x", "url": "https://github.com/acme/other"}, follow_redirects=False
    )
    assert "error=" in r.headers["location"] and web.storage.get_source(s["id"])["target"] == s["target"]


def test_a_list_that_is_no_list_starts_nothing(web, host):
    cid = token(web, host).json()["id"]
    for bad in (
        "",
        "[]",
        "{",
        '["x"]',
        '[{"name":"../../x"}]',
        '[{"name":"a/b","branch":"--upload-pack=x"}]',
        '[{"name":"a"}]',
    ):
        r = web.post(f"/connections/{cid}/scan", data={"repositories": bad})
        assert r.status_code == 400, bad
    many = json.dumps([{"name": f"a/b{n}"} for n in range(21)])
    assert "at most 20" in web.post(f"/connections/{cid}/scan", data={"repositories": many}).text
    assert not web.storage.list_scans(5)


def test_an_old_database_opens_without_loss(tmp_path, web):
    """The two new tables are added beside what is there."""
    import sqlite3

    web.storage.save_source(None, "repo", "Old", "https://github.com/acme/demo", {}, "Asha")
    with sqlite3.connect(web.file) as c:
        c.execute("DROP TABLE connections")
        c.execute("DROP TABLE code_hosts")
        c.execute("PRAGMA user_version=0")  # as every database was before the numbered steps
    importlib.reload(web.storage)
    assert web.storage.list_connections() == [] == web.storage.list_code_hosts()
    assert web.storage.list_sources()[0]["name"] == "Old"
