"""Part 1b of feat/code-gaps: passwords in old versions (git history). The history of the checked-out branch is read
within a limit of commits and time; the result says how many commits were read and what was left out. A copy without
history is "could not confirm". File, commit and date are shown, never the value; a password found only in old
versions says so, and the fix is to change it, not to delete it. Made-up repositories, authors and passwords only."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo

PW = "Spring" + "2026xQ9Lm"  # made up; Gitleaks' generic rule reads it
SIGN = "Autumn" + "#" + "2026kP4r"  # made up; only this scan's own rule reads it (1a)
WHOLE = "complete" if shutil.which("gitleaks") else "partial"  # without Gitleaks only the own rule reads old versions
ENV = {
    "GIT_AUTHOR_NAME": "Test Author",
    "GIT_AUTHOR_EMAIL": "author@example.invalid",
    "GIT_COMMITTER_NAME": "Test Author",
    "GIT_COMMITTER_EMAIL": "author@example.invalid",
}


def git(root: Path, *args, date="2026-01-01T10:00:00+05:30"):
    env = {**os.environ, **ENV, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout


def commit(root: Path, files: dict, message: str, date: str):
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            p.unlink()
        else:
            p.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message, date=date)
    return git(root, "rev-parse", "HEAD").strip()


@pytest.fixture
def history(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    first = commit(
        root,
        {"app/settings.py": f'DB_PASSWORD = "{PW}"\n', "app/main.py": "x = 1\n"},
        "start",
        "2025-03-01T10:00:00+05:30",
    )
    second = commit(root, {"app/config.yml": f'password: "{SIGN}"\n'}, "config", "2025-04-02T10:00:00+05:30")
    commit(
        root,
        {
            "app/settings.py": 'import os\nDB_PASSWORD = os.environ["DB_PASSWORD"]\n',
            "app/config.yml": "password: ${DB_PASSWORD}\n",
        },
        "read the password from the environment",
        "2025-05-03T10:00:00+05:30",
    )
    return root, first, second


def scan(root, **kw):
    r = repo.scan_path(root, **kw)
    sigs = [s for s in r["signals"] if s["rule_id"] == "CODE-SEC-003"]
    check = engine.evaluate({"repo": r})["checks"]["CODE-SEC-003"]
    return r, sigs, check


def test_a_password_deleted_from_the_files_is_found_in_the_history(history):
    root, first, second = history
    r, sigs, check = scan(root)
    old = [s["evidence"] for s in sigs if s["evidence"].get("history")]
    by_file = {e["file"]: e for e in old}
    assert "app/config.yml" in by_file  # the password with # (this scan's own rule)
    e = by_file["app/config.yml"]
    assert e["commit"] == second[:8] and e["date"] == "2025-04-02"
    assert "only in old versions" in e["snippet"] and "Change it" in e["snippet"] and "delet" in e["reason"].lower()
    if shutil.which("gitleaks"):
        assert by_file["app/settings.py"]["commit"] == first[:8] and by_file["app/settings.py"]["date"] == "2025-03-01"
        assert check["outcome"] == "Failed"
    h = r["stats"]["history"]
    assert h["state"] == WHOLE and h["commits_read"] == 3 and h["commits_available"] == 3
    text = str(r)
    assert PW not in text and SIGN not in text and "2026xQ9" not in text and "2026kP4r" not in text


def test_a_password_still_in_the_files_is_not_counted_twice(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    commit(root, {"cfg.yml": f'password: "{SIGN}"\n'}, "one", "2025-01-01T10:00:00+05:30")
    commit(root, {"README.md": "Hello\n"}, "two", "2025-01-02T10:00:00+05:30")
    _, sigs, _ = scan(root)
    assert not [s for s in sigs if s["evidence"].get("history")]  # it is in the files: the current finding is enough
    assert [s for s in sigs if s["evidence"]["file"] == "cfg.yml" and not s["evidence"].get("history")]


def test_the_commit_limit_is_said(history):
    root, _, _ = history
    r, _, check = scan(root, history_commits=2)
    h = r["stats"]["history"]
    assert h["state"] == "partial" and h["commits_read"] == 2 and h["commits_available"] == 3
    assert "1 older commit" in h["left_out"]


def test_a_clone_without_history_is_could_not_confirm(history, tmp_path):
    root, _, _ = history
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{root}", str(shallow)], check=True, capture_output=True
    )
    r, sigs, check = scan(shallow)
    h = r["stats"]["history"]
    assert h["state"] == "none" and "could not confirm" in h["said"].lower()
    assert not [s for s in sigs if s["evidence"].get("history")]
    assert check["outcome"] == "Not Tested"
    if shutil.which("gitleaks"):  # else the first reason is that Gitleaks is missing
        assert "could not confirm" in check["evidence"][0].lower()


def test_a_shallow_clone_with_some_history_reads_what_it_has(history, tmp_path):
    root, _, _ = history
    part = tmp_path / "part"
    subprocess.run(["git", "clone", "-q", "--depth", "2", f"file://{root}", str(part)], check=True, capture_output=True)
    r, _, _ = scan(part)
    h = r["stats"]["history"]
    assert h["state"] == "partial" and h["commits_read"] == 2 and "not fetched" in h["left_out"]


def test_a_plain_folder_says_it_has_no_history_and_can_still_pass(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")
    r, _, check = scan(tmp_path)
    assert r["stats"]["history"]["state"] == "absent"
    if shutil.which("gitleaks"):
        assert check["outcome"] == "Passed" and "no version history" in check["evidence"][0]


def test_out_of_time_is_said(history):
    root, _, _ = history
    r, _, _ = scan(root, history_seconds=0)
    h = r["stats"]["history"]
    assert h["state"] in ("none", "partial") and "time" in (h["said"] + h.get("left_out", "")).lower()


def test_twenty_runs_give_the_same_answer(history):
    root, _, _ = history
    first = None
    for _ in range(20):
        r, sigs, check = scan(root)
        got = (check["outcome"], sorted((s["evidence"]["file"], s["evidence"].get("commit", "")) for s in sigs))
        assert first is None or got == first
        first = got


def test_a_shallow_clone_is_deepened_from_the_same_repository(history, tmp_path):
    root, _, _ = history
    c = tmp_path / "c"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{root}", str(c)], check=True, capture_output=True)
    assert repo.deepen(str(c), 3, {**os.environ}, 30)
    r, sigs, _ = scan(c)
    assert r["stats"]["history"]["commits_read"] == 3
    assert [s for s in sigs if s["evidence"].get("history")]
    assert not repo.deepen(str(c), 1, {**os.environ}, 30)  # one commit: nothing to fetch


def test_a_local_scan_reads_the_original_folders_history(history):
    root, _, _ = history
    r = repo.scan_repo(str(root), allow_local=True, max_files=10_000, time_budget_s=120)
    assert r["stats"]["history"]["state"] == WHOLE and r["stats"]["history"]["commits_read"] == 3


@pytest.mark.parametrize("files,commits", [(None, 500), (500, 50), (10_000, 200), (100_000, 1000)])
def test_how_much_history_each_mode_reads(files, commits):
    assert repo.history_for(files) == commits


def test_the_history_is_read_on_windows_too(history, monkeypatch):
    """Windows ends a line of a text file with two characters. Git then looked for the folder "objects\\r", found no old
    version, and every scan on Windows said that the history could not be read."""

    def as_on_windows(self, data, encoding=None, errors=None, newline=None):
        text = data if newline == "\n" else data.replace("\n", "\r\n")
        return self.write_bytes(text.encode(encoding or "utf-8"))

    root, _, _ = history
    monkeypatch.setattr(Path, "write_text", as_on_windows)
    with repo.own_view(root) as view:
        assert repo._git_text(view, "rev-list", "--count", "HEAD", timeout=10).strip() == "3"
