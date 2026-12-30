"""Local failure paths for the scanner and report, with no GitHub requests."""

import json
from unittest.mock import Mock

import pytest

from dpdp_guard import report
from dpdp_guard.scanners import repo, website


@pytest.mark.parametrize("mode", ["standard", "deep"])
@pytest.mark.parametrize(
    "stderr,expected",
    [
        ("fatal: repository not found", "access denied"),
        ("SSL certificate problem", "TLS"),
        ("error: invalid path", "filename"),
        ("Could not resolve host", "network"),
        ("early EOF", "interrupted"),
    ],
)
def test_clone_reason_is_actionable_and_redacted(monkeypatch, mode, stderr, expected):
    run = Mock(return_value=Mock(returncode=1, stderr=stderr + " secret-canary"))
    monkeypatch.setattr(repo.subprocess, "run", run)
    result = report.run_scan(repo_url="https://github.com/acme/demo", mode=mode)
    assert result["meta"]["run_state"] == "failed"
    assert expected in result["meta"]["target_status"]["repo"]["reason"]
    assert "secret-canary" not in json.dumps(result)
    assert run.call_count == (2 if stderr == "early EOF" else 1)


def test_transient_clone_recovers_once(monkeypatch, tmp_path):
    run = Mock(side_effect=[Mock(returncode=1, stderr="HTTP/2 stream reset"), Mock(returncode=0)])
    monkeypatch.setattr(repo.subprocess, "run", run)
    repo.clone("https://github.com/acme/demo", None, str(tmp_path / "repo"))
    first, second = run.call_args_list
    assert "http.version=HTTP/1.1" in second.args[0]
    assert second.kwargs["timeout"] <= first.kwargs["timeout"] <= 180


def test_size_limit_report(tmp_path, monkeypatch):
    monkeypatch.setattr(repo, "MAX_REPO_MB", 0)
    (tmp_path / "demo.py").write_text("pass")
    result = report.run_scan(repo_url=str(tmp_path), allow_local=True, mode="deep")
    assert "DPDP_MAX_REPO_MB" in result["meta"]["target_status"]["repo"]["reason"]


def test_page_changed_mid_inspection(monkeypatch):
    from playwright.sync_api import Error

    col = website.Collector("https://example.org")
    monkeypatch.setattr(col, "_open", lambda page, url, rec, kind, text: (col._blank(url, kind, text), None))
    monkeypatch.setattr(col, "_settle", lambda tabs: None)
    monkeypatch.setattr(col, "_read", Mock(side_effect=Error("secret-canary")))
    bad = col._visit(None, "https://example.org/info", {}, "link")
    ok = {"ok": True}
    assert website.run_state({"start": ok, "pages": [ok, bad]})[0] == "Completed"  # one ordinary page
    notice = {**bad, "link_text": "Privacy policy"}
    state, reason = website.run_state({"start": ok, "pages": [ok, notice]})
    assert state == "Partial" and "could not be inspected" in reason
    assert "secret-canary" not in str(bad)


def test_browser_unavailable(monkeypatch):
    monkeypatch.setattr(report, "scan_website", Mock(side_effect=website.BrowserUnavailable()))
    result = report.run_scan(site_url="https://example.org", mode="deep")
    assert result["meta"]["run_state"] == "failed"
    assert "playwright install chromium" in result["meta"]["target_status"]["website"]["reason"]


@pytest.mark.parametrize("mode", ["standard", "deep"])
def test_real_git_clone_with_local_transport(monkeypatch, tmp_path, mode):
    import subprocess

    src = tmp_path / "fixture"
    src.mkdir()
    (src / "app.py").write_text("print('hello')")
    for args in (
        ["init", "-q"],
        ["add", "app.py"],
        ["-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "commit", "-qm", "fixture"],
    ):
        subprocess.run(["git", "-C", str(src), *args], check=True)
    url = "https://github.com/acme/demo"
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{src.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", url)
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    result = report.run_scan(repo_url=url, mode=mode)
    assert result["meta"]["scan_mode"] == mode
    assert result["meta"]["target_status"]["repo"] == {"state": "complete", "files_scanned": 1}


def test_a_download_never_gets_more_time_than_it_was_given(monkeypatch, tmp_path):
    """(clock + 180) - clock can be 180.00000000000023. The slow clock of Windows made this visible."""
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(repo.subprocess, "run", run)
    monkeypatch.setattr(repo.time, "monotonic", lambda: 3964.744)
    repo.clone("https://github.com/acme/demo", None, str(tmp_path / "repo"))
    assert run.call_args_list[0].kwargs["timeout"] == 180
