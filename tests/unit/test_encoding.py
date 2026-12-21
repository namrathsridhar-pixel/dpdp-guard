"""Reports and Gitleaks results are UTF-8 whatever the platform's default encoding (Windows uses cp1252)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dpdp_guard import cli
from dpdp_guard.scanners import repo

ROOT = Path(__file__).resolve().parents[2]


def test_cli_writes_utf8_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["dpdp-guard", "scan", "--repo", str(ROOT / "demo/sample-app"), "--out", str(tmp_path), "--no-pdf"],
    )
    with pytest.raises(SystemExit):  # the release gate exit code is not what this test checks
        cli.main()
    assert "\u2192" in (tmp_path / "report.html").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))


def test_gitleaks_report_read_as_utf8(tmp_path, monkeypatch):
    # U+0910 encodes to a byte that cp1252 cannot decode
    leaks = [{"File": "\u0910/config.py", "RuleID": "generic-api-key"}]

    def fake_run(cmd, **kwargs):
        Path(cmd[cmd.index("-r") + 1]).write_bytes(json.dumps(leaks, ensure_ascii=False).encode("utf-8"))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(repo.shutil, "which", lambda name: name)
    monkeypatch.setattr(repo.subprocess, "run", fake_run)
    assert repo.run_gitleaks(tmp_path) == leaks
