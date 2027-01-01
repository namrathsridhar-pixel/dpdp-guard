"""v3 two-minute scans: a big checkout is read by worker processes, and the findings are exactly those of a
one-by-one read. Local synthetic files only."""

import json
import os

import pytest

from dpdp_guard import childenv
from dpdp_guard.scanners import repo as repo_mod

PY = """import logging
import hashlib
log = logging.getLogger(__name__)


def register_{i}(user):
    email = user.email
    phone_number = user.phone
    log.info("registered %s", email)
    digest = hashlib.md5(user.password.encode()).hexdigest()
    return {{"email": email, "phone": phone_number, "digest": digest}}
"""
JS = """const express = require("express");
const router = express.Router();
router.post("/api/users/{i}", (req, res) => {{
  console.log("new user", req.body.email);
  res.json({{ ok: true }});
}});
module.exports = router;
"""
TEST = """def test_{i}():
    aadhaar = "2345 6789 0123"
    assert aadhaar
"""


def _tree(root, n=120):
    for i in range(n):
        (root / "app" / f"m{i % 7}").mkdir(parents=True, exist_ok=True)
        (root / "app" / f"m{i % 7}" / f"users_{i}.py").write_text(PY.format(i=i), encoding="utf-8")
        (root / "web" / f"routes_{i}.js").parent.mkdir(parents=True, exist_ok=True)
        (root / "web" / f"routes_{i}.js").write_text(JS.format(i=i), encoding="utf-8")
        (root / "tests" / f"test_{i}.py").parent.mkdir(parents=True, exist_ok=True)
        (root / "tests" / f"test_{i}.py").write_text(TEST.format(i=i), encoding="utf-8")
    (root / "config.json").write_text('{"retention_days": 30, "audit_log": true}', encoding="utf-8")


def _plain(result):
    return json.dumps(result, sort_keys=True, default=lambda o: sorted(o) if isinstance(o, set) else str(o))


@pytest.mark.slow
def test_worker_processes_give_the_same_findings_as_a_serial_read(tmp_path, monkeypatch):
    _tree(tmp_path)
    monkeypatch.setattr(repo_mod, "run_gitleaks", lambda root, **_: [])
    monkeypatch.setenv("DPDP_REPO_WORKERS", "1")
    serial = repo_mod.scan_path(tmp_path)
    assert repo_mod._workers(361) == 1
    monkeypatch.setenv("DPDP_REPO_WORKERS", "2")
    monkeypatch.setattr(repo_mod, "PARALLEL_MIN", 10)
    assert repo_mod._workers(361) == 2
    parallel = repo_mod.scan_path(tmp_path)
    assert serial["stats"]["files_scanned"] == 361
    assert _plain(parallel) == _plain(serial)


def test_small_checkouts_stay_in_one_process(monkeypatch):
    monkeypatch.delenv("DPDP_REPO_WORKERS", raising=False)
    assert repo_mod._workers(repo_mod.PARALLEL_MIN - 1) == 1


def test_gitleaks_that_runs_out_of_time_leaves_secrets_not_checked(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text("print('hello')\n", encoding="utf-8")

    def slow(root, **_):
        raise TimeoutError

    monkeypatch.setattr(repo_mod, "run_gitleaks", slow)
    r = repo_mod.scan_path(tmp_path, time_budget_s=40)
    assert "CODE-SEC-003" in r["skipped"]
    assert any("time limit" in e and "not checked" in e for e in r["errors"])


def test_clone_is_shallow_and_leaves_big_files_on_the_server(monkeypatch, tmp_path):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"], seen["timeout"] = cmd, kw["timeout"]
        return type("P", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr(repo_mod.subprocess, "run", run)
    repo_mod.clone("https://github.com/acme/demo", None, str(tmp_path / "repo"), timeout_s=26)
    assert "--depth" in seen["cmd"] and "--filter=blob:limit=1m" in seen["cmd"]
    assert seen["timeout"] <= 26


def test_skipped_folders_and_generated_files(tmp_path):
    for d in ("node_modules", "dist", "build", ".venv", "vendor"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.py").write_text("email = 1\n", encoding="utf-8")
    # Stage A1 (decision 4): a vendor folder is third-party code only when a package manager made it
    (tmp_path / "vendor" / "autoload.php").write_text("<?php\n", encoding="utf-8")
    (tmp_path / "bundle.min.js").write_text("var email=1;\n", encoding="utf-8")
    # Stage A1: source code is now read up to 2 MB (parsed) and 20 MB (searched), so a 1.2 MB file is read
    (tmp_path / "big.py").write_text("x = 1\n" * 200_000, encoding="utf-8")
    (tmp_path / "keep.py").write_text("email = 1\n", encoding="utf-8")
    assert sorted(p.name for p in repo_mod.iter_files(tmp_path)) == ["big.py", "keep.py"]


def test_an_own_vendor_folder_is_read(tmp_path):
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "models.py").write_text("email = 1\n", encoding="utf-8")
    assert [p.name for p in repo_mod.iter_files(tmp_path)] == ["models.py"]


@pytest.mark.slow
def test_workers_never_rerun_the_calling_script(tmp_path):
    """On Windows, multiprocessing re-runs an unguarded calling script in every worker. Our workers must not."""
    import subprocess
    import sys

    _tree(tmp_path / "code", n=40)
    script = tmp_path / "unguarded.py"
    script.write_text(
        "import sys\n"
        "print('START', flush=True)\n"
        "from pathlib import Path\n"
        "from dpdp_guard.scanners import repo\n"
        "repo.PARALLEL_MIN = 10\n"
        "repo.run_gitleaks = lambda root, **_: []\n"
        f"r = repo.scan_path(Path({str(tmp_path / 'code')!r}))\n"
        "print('FILES', r['stats']['files_scanned'])\n",
        encoding="utf-8",
    )
    env = {**__import__("os").environ, "DPDP_REPO_WORKERS": "2"}
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env, timeout=300).stdout
    assert out.count("START") == 1
    assert "FILES 121" in out


def _without_worker_note(result):
    result = json.loads(_plain(result))
    result["stats"].pop("worker_notes", None)
    return result


@pytest.mark.parametrize("which", ["every", "one"])
def test_a_broken_worker_never_fails_the_scan(tmp_path, monkeypatch, which):
    """A worker that exits at once (wrong installed copy, missing module) or cannot start: its files are read in the
    scan's own process, the findings equal a serial read, and stats carry one note with no file names."""
    import subprocess

    _tree(tmp_path, n=20)
    monkeypatch.setattr(repo_mod, "run_gitleaks", lambda root, **_: [])
    monkeypatch.setenv("DPDP_REPO_WORKERS", "1")
    serial = repo_mod.scan_path(tmp_path)
    monkeypatch.setenv("DPDP_REPO_WORKERS", "2")
    monkeypatch.setattr(repo_mod, "PARALLEL_MIN", 10)
    real_popen, calls = subprocess.Popen, []

    def popen(cmd, **kw):
        calls.append(kw.get("env", {}).get("PYTHONPATH", ""))
        if which == "one" and len(calls) == 2:
            raise OSError("cannot start")  # the second worker never starts; the first one works
        if which == "every":
            cmd = [cmd[0], "-c", "import sys; sys.exit(3)"]  # exits before reading a single file
        return real_popen(cmd, **kw)

    monkeypatch.setattr(repo_mod.subprocess, "Popen", popen)
    result = repo_mod.scan_path(tmp_path)
    assert len(calls) == 2
    assert result["stats"]["worker_notes"] == [
        "A file-reading worker could not run; its files were read in the scan's own process."
    ]
    assert "users_" not in json.dumps(result["stats"]["worker_notes"])  # no file names in the note
    assert _without_worker_note(result) == json.loads(_plain(serial))


def test_workers_import_the_running_copy_of_the_package(monkeypatch):
    from pathlib import Path

    import dpdp_guard

    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    path = childenv.python()["PYTHONPATH"].split(os.pathsep)
    assert path[0] == str(Path(dpdp_guard.__file__).resolve().parents[1]) and path[1:] == ["elsewhere"]
