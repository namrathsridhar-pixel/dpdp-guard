"""Accounts at GitHub and GitLab, against a stand-in on this computer (code_host.py): sign in, renew, lists, downloads."""

import importlib
import json
import socket
import threading
import time

import pytest
from code_host import CodeHost

from dpdp_guard import connections, storage
from dpdp_guard.connectors import repositories
from dpdp_guard.connectors.repositories import Stopped
from dpdp_guard.scanners import repo
from dpdp_guard.scanners.repo import ScanError

SHOP = {"app/users.py": "import logging\n\n\ndef save(user):\n    logging.info('saved %s', user.email)\n"}
BOTH = pytest.mark.parametrize("kind", ["github", "gitlab"])


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "app.db"))
    importlib.reload(storage)
    (tmp_path / "host").mkdir()
    h = CodeHost(tmp_path / "host", monkeypatch)
    monkeypatch.setenv("DPDP_CODE_ALLOWED_HOSTS", h.name)
    monkeypatch.setenv("DPDP_GITHUB_CLIENT_ID", f"public-id, {h.name}=own-id")
    monkeypatch.setenv("DPDP_GITLAB_CLIENT_ID", f"{h.name}=own-id")
    h.add("example-company/shop", SHOP, {"release": {"app/extra.py": "x = 1\n"}})
    connections._waiting.clear()
    connections._locks.clear()
    yield h
    h.close()
    monkeypatch.undo()
    importlib.reload(storage)


def token(h, kind="github", org="default"):
    return connections.connect(org, kind, h.name, h.secret, "token", "Asha")["id"]


def signed_in(h, kind="github"):
    h.answers = ["yes"]
    key = connections.begin("default", "u1", kind, h.name, "Asha")["key"]
    connections._waiting[key]["next"] = 0
    return connections.check("default", "u1", key)["id"]


def raw(tmp_path):
    return b"".join(p.read_bytes() for p in tmp_path.glob("app.db*"))


# ---------------------------------------------------------------- connect
@BOTH
def test_a_token_is_tried_and_kept_sealed(host, kind, tmp_path):
    secret = host.secret
    cid = token(host, kind)
    row = storage.connection(cid)
    assert (row["account"], row["server"], row["state"], row["way"]) == ("example-company", host.name, "ok", "token")
    assert "secret" not in row and "secret" not in storage.list_connections()[0]
    assert secret.encode() not in raw(tmp_path)
    assert all(a in (f"Bearer {secret}", "") for _m, _p, a in host.log) and secret not in str(
        [p for _m, p, _a in host.log]
    )


@BOTH
def test_a_refused_token_is_not_kept(host, kind):
    with pytest.raises(Stopped, match="refused this access token") as e:
        connections.connect("default", kind, host.name, "made-up-wrong", "token", "Asha")
    assert "made-up-wrong" not in str(e.value) and not storage.list_connections()


@BOTH
def test_a_token_that_can_change_code_is_said(host, kind):
    host.scopes = "repo" if kind == "github" else "api"
    assert connections.connect("default", kind, host.name, host.secret, "token", "A")["note"] == repositories.CAN_WRITE
    host.scopes = "read:user" if kind == "github" else "read_api,read_repository"
    assert connections.connect("default", kind, host.name, host.secret, "token", "A")["note"] == ""


@BOTH
def test_sign_in_waits_goes_slower_and_ends_well(host, kind, tmp_path):
    host.answers = ["authorization_pending", "slow_down", "yes"]
    got = connections.begin("default", "u1", kind, host.name, "Asha")
    page = "/login/device" if kind == "github" else "/oauth/device"
    assert (got["code"], got["page"], got["minutes"]) == ("WXYZ-1234", f"https://{host.name}{page}", 15)
    key, before = got["key"], len(host.log)
    assert connections.check("default", "u1", key) == {"state": "waiting", "every": 5} and len(host.log) == before
    w = connections._waiting[key]
    w["next"] = 0
    assert connections.check("default", "u1", key)["every"] == 5
    w["next"] = 0
    assert connections.check("default", "u1", key)["every"] == 10  # the server asked us to go slower
    assert w["next"] > time.time() + 8
    w["next"] = 0
    done = connections.check("default", "u1", key)
    assert done["state"] == "ok" and storage.connection(done["id"])["way"] == "sign-in"
    assert key not in connections._waiting
    for secret in (host.secret, host.refresh_secret, "made-up-device"):
        assert secret.encode() not in raw(tmp_path)


@pytest.mark.parametrize(
    "said, text",
    [
        ("access_denied", "You did not allow access. Nothing was saved."),
        ("expired_token", "The code is no longer valid. Get a new one."),
    ],
)
@BOTH
def test_sign_in_that_ends_without_access(host, kind, said, text):
    host.answers = [said]
    key = connections.begin("default", "u1", kind, host.name, "Asha")["key"]
    connections._waiting[key]["next"] = 0
    with pytest.raises(Stopped) as e:
        connections.check("default", "u1", key)
    assert str(e.value) == text and not storage.list_connections() and key not in connections._waiting


def test_a_code_belongs_to_the_person_who_asked(host):
    host.answers = ["yes"]
    key = connections.begin("default", "u1", "github", host.name, "Asha")["key"]
    for org, user in (("default", "u2"), ("other", "u1")):
        with pytest.raises(Stopped):
            connections.check(org, user, key)
    assert key in connections._waiting


def test_an_old_code_ends_without_asking(host):
    key = connections.begin("default", "u1", "github", host.name, "Asha")["key"]
    connections._waiting[key]["waiting"].ends_at = time.time() - 1
    before = len(host.log)
    with pytest.raises(Stopped, match="no longer valid"):
        connections.check("default", "u1", key)
    assert len(host.log) == before


def test_sign_in_only_where_our_app_is_registered(host, monkeypatch):
    github, gitlab = repositories.SERVICES["github"], repositories.SERVICES["gitlab"]
    assert connections.client_of(github, "github.com") == "public-id"
    assert connections.client_of(github, host.name) == "own-id"
    assert connections.client_of(github, "git.example.in") == "" == connections.client_of(gitlab, "gitlab.com")
    monkeypatch.delenv("DPDP_GITHUB_CLIENT_ID")
    with pytest.raises(Stopped, match="not set up here"):
        connections.begin("default", "u1", "github", host.name, "Asha")


# ---------------------------------------------------------------- servers
@pytest.mark.parametrize(
    "typed",
    [
        "127.0.0.1",
        "LOCALHOST",
        "localhost.",
        "git.example.in",
        "https://Git.Example.in/",
        "[::1]",
        "github.com.example.in",
    ],
)
def test_a_server_that_is_not_allowed_is_never_contacted(host, typed, monkeypatch):
    def no(*_a, **_k):
        raise AssertionError("contacted")

    monkeypatch.setattr(socket, "getaddrinfo", no)
    port = "" if typed.endswith("/") else f":{host.port}"
    for call in (
        lambda: connections.connect("default", "gitlab", typed + port, "made-up", "token", "A"),
        lambda: connections.begin("default", "u1", "gitlab", typed + port, "A"),
    ):
        if typed == "LOCALHOST":  # the same name in capitals is the allowed one
            assert connections.place("gitlab", typed + port)[1] == host.name
            continue
        with pytest.raises((connections.NotAllowed, Stopped)):
            call()
    assert not host.log


@pytest.mark.parametrize(
    "typed", ["a b", "git.example.in/path", "me@git.example.in", "http://git.example.in", "x:99999", "a..b", "-a"]
)
def test_only_the_name_of_a_server_is_taken(host, typed):
    with pytest.raises(Stopped, match="name of the server only"):
        connections.place("gitlab", typed)


def test_the_public_server_of_the_other_service_is_refused(host):
    with pytest.raises(Stopped, match="not a server of GitLab"):
        connections.place("gitlab", "github.com")


@BOTH
def test_a_redirect_gets_no_token(host, kind, tmp_path, monkeypatch):
    (tmp_path / "second").mkdir()
    second = CodeHost(tmp_path / "second", monkeypatch)
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "host" / "trust.pem"))
    try:
        host.fault = {"/api": (302, {"Location": f"https://{second.name}/api/v3/user"}, {})}
        with pytest.raises(Stopped) as e:
            token(host, kind)
        assert str(e.value) == repositories.SENT_ON and not second.log
    finally:
        second.close()


def test_a_wrong_certificate_sends_nothing(host, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE")
    with pytest.raises(Stopped) as e:
        token(host)
    assert str(e.value) == repositories.WRONG_CERTIFICATE and not host.log


# ---------------------------------------------------------------- lists
@BOTH
def test_every_page_of_the_list_is_read(host, kind):
    for n in range(230):
        host.repos[f"example-company/made-up-{n:03}"] = {"private": n % 2 == 0, "branch": "main", "branches": ["main"]}
    got = connections.repositories_of(token(host, kind), "default")
    assert len(got["repositories"]) == 231 and got["more"] is False
    assert got["repositories"][0].keys() == {"name", "private", "branch", "changed"}


def test_a_very_long_list_says_that_there_is_more(host, monkeypatch):
    monkeypatch.setattr(repositories, "PAGE", 5)
    monkeypatch.setattr(repositories.pages, "__defaults__", (None, "", 2))
    for n in range(30):
        host.repos[f"example-company/made-up-{n:03}"] = {"private": True, "branch": "main", "branches": ["main"]}
    got = connections.repositories_of(token(host), "default")
    assert len(got["repositories"]) == 10 and got["more"] is True


def test_signed_in_at_github_shows_what_the_app_was_given(host):
    cid = signed_in(host)
    assert [r["name"] for r in connections.repositories_of(cid, "default")["repositories"]] == ["example-company/shop"]
    assert not [p for _m, p, _a in host.log if "/user/repos" in p]
    host.installed = False
    assert connections.repositories_of(cid, "default")["repositories"] == []


@BOTH
def test_branches(host, kind):
    cid = token(host, kind)
    assert connections.branches_of(cid, "default", "example-company/shop")["branches"] == ["main", "release"]
    for name in ("example-company/none", "../x", ""):
        with pytest.raises(Stopped, match="does not exist any more"):
            connections.branches_of(cid, "default", name)


@pytest.mark.parametrize(
    "status, headers, words",
    [
        (429, {"Retry-After": "600"}, "asks us to wait until "),
        (
            403,
            {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time()) + 900)},
            "asks us to wait until ",
        ),
        (429, {}, "asks us to wait. Try again in a few minutes."),
        (403, {}, "must allow this app first"),
        (500, {}, "could not answer just now"),
    ],
)
def test_a_server_that_is_busy_or_says_no(host, status, headers, words):
    cid = token(host)
    host.fault = {"/api": (status, headers, {"message": "secret words of the server"})}
    with pytest.raises(Stopped) as e:
        connections.repositories_of(cid, "default")
    assert words in str(e.value) and "secret words" not in str(e.value)
    assert storage.connection(cid)["state"] == "ok"  # it is not the access that ended


# ---------------------------------------------------------------- renew
@BOTH
def test_two_scans_renew_the_access_once(host, kind):
    host.lives = 60  # ends within five minutes: it is renewed before use
    cid = signed_in(host, kind)
    host.lives = 28800
    out, faults = [], []

    def one():
        try:
            out.append(connections.use(cid, "default", lambda s, server, secret, way: secret))
        except Exception as e:
            faults.append(e)

    many = [threading.Thread(target=one) for _ in range(6)]
    [t.start() for t in many]
    [t.join() for t in many]
    assert not faults and host.renewals == 1 and set(out) == {host.secret}
    kept = storage.connection_secrets(cid)
    from dpdp_guard import vault

    assert vault.open_sealed(kept["refresh_secret"]) == host.refresh_secret


def test_a_renewal_that_is_refused_asks_to_connect_again(host):
    host.lives = 60
    cid = signed_in(host)
    host.refresh_secret = "made-up-other"
    with pytest.raises(Stopped) as e:
        connections.repositories_of(cid, "default")
    assert str(e.value) == "The access has ended. Connect again." and storage.connection(cid)["state"] == "reconnect"


def test_a_line_that_is_down_does_not_end_the_access(host):
    host.lives = 60
    cid = signed_in(host)
    host.fault = {"/login": (502, {}, {})}
    with pytest.raises(Stopped):
        connections.repositories_of(cid, "default")
    host.fault = {}
    assert storage.connection(cid)["state"] == "ok" and connections.repositories_of(cid, "default")["repositories"]


def test_the_same_account_again_brings_the_sources_back(host):
    cid = token(host)
    host.secret = "made-up-access-2"
    with pytest.raises(Stopped, match="Connect again"):
        connections.repositories_of(cid, "default")
    assert storage.connection(cid)["state"] == "reconnect"
    assert token(host) == cid and storage.connection(cid)["state"] == "ok"


def test_another_organisation_does_not_find_it(host):
    cid = token(host)
    assert storage.connection(cid, "other") is None and connections.shown("other") == []
    with pytest.raises(Stopped):
        connections.repositories_of(cid, "other")
    assert token(host, org="other") != cid


def test_disconnect_deletes_the_secrets_and_keeps_the_sources(host):
    cid = token(host)
    url = f"https://{host.name}/example-company/shop"
    storage.save_source(None, "repo", "Shop", url, {"connection": cid}, "Asha")
    said = connections.disconnect(cid, "default", "Asha")
    assert said["text"].startswith("The sources stay, but cannot be scanned again until you connect.")
    assert "To take away the right at GitHub too, open your GitHub settings." in said["text"]
    row = storage.connection_secrets(cid)
    assert (row["secret"], row["refresh_secret"], row["state"]) == ("", "", "off") and connections.shown(
        "default"
    ) == []
    assert storage.list_sources()[0]["name"] == "Shop"
    assert token(host) == cid  # and the sources work again


def test_the_log_of_changes_names_the_account_and_no_secret(host):
    cid = token(host)
    connections.disconnect(cid, "default", "Asha")
    with storage._lock:
        rows = [tuple(r) for r in storage.db().execute("SELECT * FROM audit").fetchall()]
    assert "connection.made" in str(rows) and "connection.removed" in str(rows) and host.secret not in str(rows)


# ---------------------------------------------------------------- download
@BOTH
def test_a_private_repository_is_scanned_on_the_chosen_branch(host, kind):
    cid, url = token(host, kind), f"https://{host.name}/example-company/shop"
    with connections.download(cid, "default", url, "release") as (secret, access):
        got = repo.scan_repo(url, secret, access=access)
    assert got["stats"]["branch"] == "release" and got["stats"]["files_scanned"] == 2
    with connections.download(cid, "default", url, "") as (secret, access):
        got = repo.scan_repo(url, secret, access=access)
    assert got["stats"]["branch"] == "main" and got["stats"]["files_scanned"] == 1


def test_a_branch_that_is_gone_is_never_replaced(host):
    cid, url = token(host), f"https://{host.name}/example-company/shop"
    with (
        pytest.raises(Stopped, match="This branch does not exist any more"),
        connections.download(cid, "default", url, "gone"),
    ):
        pass
    access = {"provider": "github", "server": host.name, "user": "x-access-token", "branch": "gone"}
    with pytest.raises(ScanError, match="This branch does not exist any more"):  # deleted between question and download
        repo.scan_repo(url, host.secret, access=access)


def test_a_tag_is_not_the_branch(host, tmp_path):
    from code_host import git

    git(host.root / "bare" / "example-company" / "shop.git", "tag", "v1", "main")
    access = {"provider": "github", "server": host.name, "user": "x-access-token", "branch": "v1"}
    with pytest.raises(ScanError, match="This branch does not exist any more"):
        repo.clone(f"https://{host.name}/example-company/shop", host.secret, str(tmp_path / "out"), access=access)


@pytest.mark.parametrize(
    "url",
    ["https://github.com/a/b", "https://localhost/a/b", "https://localhost:1/a/b", "https://127.0.0.1:{port}/a/b"],
)
def test_the_token_goes_to_its_own_server_only(host, tmp_path, url):
    access = {"provider": "gitlab", "server": host.name, "user": "oauth2", "branch": ""}
    with pytest.raises(ScanError, match="only to the server"):
        repo.clone(url.format(port=host.port), host.secret, str(tmp_path / "out"), access=access)
    assert not host.log


def test_git_does_not_follow_the_server_to_another_one(host, tmp_path, monkeypatch):
    (tmp_path / "second").mkdir()
    second = CodeHost(tmp_path / "second", monkeypatch)
    both = (tmp_path / "host" / "trust.pem").read_text() + (tmp_path / "second" / "trust.pem").read_text()
    (tmp_path / "both.pem").write_text(both)
    monkeypatch.setenv("GIT_SSL_CAINFO", str(tmp_path / "both.pem"))
    try:
        host.fault = {
            "/example-company": (302, {"Location": f"https://{second.name}/example-company/shop.git/info/refs"}, {})
        }
        access = {"provider": "github", "server": host.name, "user": "x-access-token", "branch": ""}
        with pytest.raises(ScanError):
            repo.clone(f"https://{host.name}/example-company/shop", host.secret, str(tmp_path / "out"), access=access)
        assert not second.log
    finally:
        second.close()


def test_the_token_is_not_in_the_list_of_programs(host, tmp_path, monkeypatch):
    seen, real = [], repo.subprocess.run
    monkeypatch.setattr(repo.subprocess, "run", lambda *a, **k: (seen.append(a), real(*a, **k))[1])
    access = {"provider": "github", "server": host.name, "user": "x-access-token", "branch": ""}
    repo.clone(f"https://{host.name}/example-company/shop", host.secret, str(tmp_path / "out"), access=access)
    assert seen and host.secret not in str(seen)
    assert host.secret not in (tmp_path / "out" / ".git" / "config").read_text()


def test_other_repositories_inside_are_said_and_not_downloaded(host):
    modules = '[submodule "lib"]\n\tpath = lib\n\turl = https://git.example.in/a/lib\n'
    host.add("example-company/with-parts", SHOP | {".gitmodules": modules})
    url = f"https://{host.name}/example-company/with-parts"
    with connections.download(token(host), "default", url, "") as (secret, access):
        got = repo.scan_repo(url, secret, access=access)
    assert "Not read: 1 other repository inside this one" in str(got["errors"])
    assert not [p for _m, p, _a in host.log if "/a/lib" in p]


def test_a_branch_named_after_a_person_is_not_shown(host):
    name = "fix-" + "asha.rao" + "@" + "example.in"
    host.add("example-company/other", SHOP, {name: {"a.py": "x = 1\n"}})
    url = f"https://{host.name}/example-company/other"
    with connections.download(token(host), "default", url, name) as (secret, access):
        got = repo.scan_repo(url, secret, access=access)
    assert (
        "branch" not in got["stats"]
        and got["stats"]["branch_hidden"] is True
        and "asha" not in json.dumps(got["stats"])
    )


@pytest.mark.parametrize("name", ["--upload-pack=x", "-b", "a b", "a..b", "a/", "/a", "a\nb", "x.lock", "a@{1}", ""])
def test_names_that_are_no_branch(name):
    assert not repositories.branch_ok(name)


@pytest.mark.parametrize("name", ["main", "feature/new-form", "release-1.2", "a_b", "नया", "fix#12"])
def test_names_that_are_a_branch(name):
    assert repositories.branch_ok(name)


def test_nothing_secret_in_the_words_of_an_object():
    a = repositories.Access("made-up-1", "made-up-2")
    w = repositories.SignIn("WXYZ-1234", "https://x", "made-up-3")
    assert "made-up" not in repr(a) + repr(w)


@pytest.mark.parametrize("modules", ['[submodule "a"]\n\tpath = a\n[submodule "b"]\n\tpath = b\n', ""])
def test_code_that_was_not_downloaded_never_passes(tmp_path, modules):
    """With other repositories inside: said, and the checks that read code do not pass. Without: as before."""
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "users.py").write_text(
        "import logging\n\n\ndef save(user):\n    logging.info('saved')\n    return user\n"
    )
    if modules:
        (tmp_path / ".gitmodules").write_text(modules)
    got = repo.scan_path(tmp_path)
    assert ("CODE-SEC-002" in got["executed"]) is (not modules) and ("CODE-SEC-001" in got["executed"]) is (not modules)
    said = [e for e in got["errors"] if "Not read: 2 other repositories inside this one" in e]
    assert bool(said) is bool(modules)
    if modules:
        assert "not read" in got["unproven"]["CODE-SEC-002"]
