"""Repository v2 (brief §7): honest "N of M files", PR mode on changed files only, and the PR summary."""

import shutil
import subprocess
from pathlib import Path

import pytest

from dpdp_guard.report import pr_summary, run_scan
from dpdp_guard.scanners import repo as repo_mod

ROOT = Path(__file__).resolve().parents[2]


def git(path, *args):
    subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.org",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.org",
            "PATH": "/usr/bin:/bin:/usr/local/bin",
        },
    )


@pytest.fixture()
def checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(repo_mod, "run_gitleaks", lambda root, **_: [])
    r = tmp_path / "app"
    (r / "app").mkdir(parents=True)
    (r / "app" / "old.py").write_text(
        "import logging\nlog = logging.getLogger('x')\n\ndef f(user):\n    log.info('hello')\n"
    )
    (r / "app" / "consent.py").write_text("class ConsentRecord:\n    purpose = 'offers'\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    (r / "app" / "new.py").write_text('TEST_AADHAAR = "4987 5632 1010"\n')
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "change")
    return r


def test_full_scan_reports_n_of_m_files(checkout):
    r = run_scan(repo_url=str(checkout), allow_local=True)
    st = r["stats"]["repo"]
    assert st["files_scanned"] == st["files_in_scope"] == 3


def test_pr_mode_reads_changed_files_only_and_judges_new_code(checkout):
    r = run_scan(repo_url=str(checkout), allow_local=True, changed_since="main~1")
    st = r["stats"]["repo"]
    assert st["pr_mode"] and st["changed_files"] == 1 and st["files_scanned"] == 1
    assert r["checks"]["CODE-SEC-001"]["outcome"] == "Failed"  # the new hard-coded Aadhaar
    assert r["checks"]["CODE-CON-001"]["outcome"] == "Not Tested"  # absence cannot be judged on a diff
    md = pr_summary(r)
    assert "Release gate: **Fail**" in md and "`app/new.py:1`" in md and "4987" not in md
    assert "1 changed file(s) since `main~1`" in md


def _files(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("file", "manifest") and isinstance(v, str):
                yield v
            yield from _files(v)
    elif isinstance(o, list):
        for v in o:
            yield from _files(v)


def test_locations_use_forward_slashes_relative_to_the_repo(checkout, monkeypatch):
    """Found on the owner's Windows laptop: locations were 'app\\new.py', so GitHub file:line links opened
    'app%5Cnew.py' (no such file), and Gitleaks paths (forward slashes, 8.3 short temp names) kept the
    absolute folder, user name included."""
    leak = str(checkout / "app" / "new.py").replace("\\", "/")
    monkeypatch.setattr(
        repo_mod, "run_gitleaks", lambda root, **_: [{"File": leak, "StartLine": 1, "RuleID": "generic-api-key"}]
    )
    (checkout / "app" / "package.json").write_text('{"dependencies": {"react-ga": "3.3.1"}}')
    r = run_scan(repo_url=str(checkout), allow_local=True)
    files = set(_files({"findings": r["findings"], "inventory": r["inventory"]}))
    assert {"app/new.py", "app/package.json"} <= files
    assert not any("\\" in f or ":" in f or f.startswith("/") for f in files), files


def test_rel_never_returns_an_absolute_path(tmp_path):
    root = tmp_path / "repo"
    (root / "a").mkdir(parents=True)
    (root / "a" / "b.py").write_text("")
    assert repo_mod._rel(root, str(root / "a" / "b.py")) == "a/b.py"
    assert repo_mod._rel(root, str(root / "a" / "b.py").replace("\\", "/")) == "a/b.py"
    assert repo_mod._rel(root, "a\\b.py") == "a/b.py"
    assert repo_mod._rel(root, str(tmp_path / "elsewhere.py")) == "elsewhere.py"


def test_refused_token_falls_back_to_a_public_clone(checkout, monkeypatch):
    """Reproduced on the owner's laptop: with an expired or out-of-scope token, GitHub answers 401 even for a
    public repository (razorpay/razorpay-python, frappe/hrms), shown as "Repository not found"."""
    calls = []

    def fake_clone(url, token, dest, **_):
        calls.append(bool(token))
        if token:
            raise repo_mod.ScanError("access")
        shutil.copytree(checkout, dest)

    monkeypatch.setattr(repo_mod, "clone", fake_clone)
    monkeypatch.setattr(repo_mod.subprocess, "check_output", lambda *a, **k: "")
    r = repo_mod.scan_repo("https://github.com/acme/public", token="expired")
    assert calls == [True, False] and r["stats"]["files_scanned"] == 3
    assert any("refused the access token" in e for e in r["errors"])

    def private_clone(url, token, dest, **_):
        raise repo_mod.ScanError("access")

    monkeypatch.setattr(repo_mod, "clone", private_clone)
    with pytest.raises(repo_mod.ScanError, match="refused the access token"):
        repo_mod.scan_repo("https://github.com/acme/private", token="expired")
    with pytest.raises(repo_mod.ScanError, match="Repository not found"):  # no token: unchanged
        repo_mod.scan_repo("https://github.com/acme/private")


def test_pr_mode_rejects_odd_refs_and_remote_urls(checkout):
    with pytest.raises(ValueError):
        repo_mod.changed_files(str(checkout), "main; rm -rf /")
    with pytest.raises(ValueError):
        repo_mod.scan_repo("https://github.com/acme/app", changed_since="main")


def test_fix_examples_cover_every_code_rule_that_can_be_reported():
    from dpdp_guard import rulepack
    from dpdp_guard.report import fix_examples

    fx = fix_examples()
    for rid, r in rulepack.load()["rules"].items():
        if r["target"] == "repo" and r["severity"] != "INFO":
            assert fx.get(rid), rid
    blob = str(fx)
    assert "4987 5632 1010" not in blob.replace('# Before: TEST_AADHAAR = "4987 5632 1010"', "")
