"""A program that we start learns no password of the app (SPEC 4, C4 and H5)."""

import ast
from pathlib import Path

import pytest

import dpdp_guard
from dpdp_guard import childenv
from dpdp_guard.scanners import repo, website

SECRETS = {
    "DPDP_SECRET_KEY": "s1",
    "DPDP_PASSWORD": "s2",
    "DPDP_OIDC_CLIENT_SECRET": "s3",
    "DPDP_DEMO_PG_PASSWORD": "s4",
    "GITHUB_TOKEN": "s5",
    "AWS_SECRET_ACCESS_KEY": "s6",
    "DATABASE_URL": "s7",
    "HTTPS_PROXY": "http://user:s8@proxy.example",
}


@pytest.fixture(autouse=True)
def secrets(monkeypatch):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")


def leaked(env):
    return sorted(k for k, v in SECRETS.items() if any(v in x for x in env.values()))


def test_the_short_list():
    assert leaked(childenv.plain()) == [] and childenv.plain()["PATH"] == "/usr/bin:/bin"
    assert leaked(childenv.python()) == [] and childenv.python()["PYTHONPATH"]
    assert leaked(childenv.plain(network=True)) == ["HTTPS_PROXY"]  # Git needs the way to the internet
    assert childenv.plain({"A": "b"})["A"] == "b"


def test_git_keeps_its_own_settings_only_when_it_fetches(monkeypatch):
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "https")
    assert (
        childenv.plain(network=True)["GIT_ALLOW_PROTOCOL"] == "https" and "GIT_ALLOW_PROTOCOL" not in childenv.plain()
    )


def test_every_program_is_started_with_it():
    """Also the next one that somebody adds: a call without env= inherits everything."""
    wrong = []
    for f in Path(dpdp_guard.__file__).parent.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
                continue
            if ast.unparse(n.func) not in (
                "subprocess.run",
                "subprocess.Popen",
                "subprocess.check_output",
                "subprocess.call",
            ):
                continue
            env = next((ast.unparse(k.value) for k in n.keywords if k.arg == "env"), "nothing")
            if not env.startswith("childenv.") and env != "env":
                wrong.append(f"{f.name}:{n.lineno} {env}")
    assert wrong == []


def test_git_gets_none_when_it_fetches_a_repository(monkeypatch, tmp_path):
    seen = []

    def run(cmd, **kw):
        seen.append(kw["env"])
        raise FileNotFoundError

    monkeypatch.setattr(repo.subprocess, "run", run)
    with pytest.raises(repo.ScanError):
        repo.clone("https://github.com/example/x", None, str(tmp_path / "x"))
    assert seen and leaked(seen[0]) == ["HTTPS_PROXY"]


class Browser:
    def __init__(self, fails=()):
        self.asked, self.fails, self.chromium = [], list(fails), self

    def launch(self, **kw):
        self.asked.append(kw)
        if self.fails and self.fails.pop(0):
            raise RuntimeError("no")
        return self

    def new_page(self):
        return self

    def close(self):
        pass


def start(monkeypatch, uid, fails=(), **env):
    monkeypatch.setattr(website, "_SANDBOX", {"works": True})
    monkeypatch.setattr(website.os, "geteuid", lambda: uid, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    b = Browser(fails)
    assert website._launch(b) is b
    return b


def test_the_browser_gets_none_and_keeps_its_sandbox(monkeypatch):
    (kw,) = start(monkeypatch, 1000).asked
    assert leaked(kw["env"]) == [] and kw["chromium_sandbox"] is True and "--no-sandbox" not in kw["args"]


def test_without_a_sandbox_only_where_it_cannot_be(monkeypatch, caplog):
    assert [k["chromium_sandbox"] for k in start(monkeypatch, 0).asked] == [False]  # root
    assert [k["chromium_sandbox"] for k in start(monkeypatch, 1000, DPDP_BROWSER_SANDBOX="0").asked] == [False]
    monkeypatch.setenv("DPDP_BROWSER_SANDBOX", "1")
    b = start(monkeypatch, 1000, fails=[True])
    assert [k["chromium_sandbox"] for k in b.asked] == [True, False] and "without its own sandbox" in caplog.text
    website._launch(b)  # it is not tried again at every scan
    assert [k["chromium_sandbox"] for k in b.asked] == [True, False, False]
