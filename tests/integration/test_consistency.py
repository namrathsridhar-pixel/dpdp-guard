"""One assessment everywhere: the screen, PDF source, JSON, SARIF and CLI agree (owner check 5, spec §13)."""

import copy
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from helpers import whole
from test_points import OBS, scan  # noqa: F401

from dpdp_guard import issues, points, printed, report


def test_screen_exports_and_cli_agree(tmp_path, monkeypatch, scan):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(
        app_mod.auth, "local_user", lambda name="local": app_mod.auth.persona_user("engineering_manager")
    )
    o = copy.deepcopy(OBS)
    o["pages"][-1]["forms"][0]["action_scheme"] = "http"  # one confirmed Critical failure
    o["journeys"]["reject"]["confirmed"] = False  # one review item
    r = scan(o)
    storage.create_scan("w", "", r["meta"]["site_url"], "acme")
    storage.update_scan("w", status="done", report=r)
    c = TestClient(app_mod.app)
    live = points.compute(app_mod._reviewed(storage.get_scan("w")))
    exported = c.get("/scan/w/report.json").json()
    sarif = c.get("/scan/w/report.sarif").json()["runs"][0]["properties"]
    html = whole(c, "w")
    printable = printed.html(app_mod._reviewed(storage.get_scan("w")))
    said = issues.in_report(app_mod._reviewed(storage.get_scan("w")))
    snap = exported["assessment_snapshot"]
    assert snap["coverage"] == live["coverage"]
    assert "score" not in snap and "rating" not in snap  # v3: exports carry no score
    assert snap["gate"] == live["gate"] == exported["readiness"]["gate"] == sarif["readiness"]["gate"]
    # v3: no score in exports; the areas met, the checks with a clear result and the gate agree everywhere.
    assert "score" not in exported and "score" not in sarif
    assert exported["areas"]["met"] == live["criteria"]["met"] and exported["areas"]["release_gate"] == "Fail"
    assert live["gate"]["status"] == "Fail"
    for page in (html, printable):
        assert f'<b class="f">{said["fix"]}</b>to fix' in page and f'<b class="r">{said["review"]}</b>' in page
        assert "Fail" not in re.sub(
            r"<(style|script).*?</\1>", "", page, flags=re.S
        )  # the words of the issue are enough
    # The CLI on the same observations prints the same figures.
    path = tmp_path / "r.json"
    path.write_text(json.dumps(r))
    code = f"""
import json, sys
from dpdp_guard import points
r = json.load(open({str(path)!r}))
p = points.compute(r)
print(p['score'], p['coverage'], p['gate']['status'], p['rating'])
"""
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")},
    )  # with the whole environment: on Windows Python cannot load its network modules without SYSTEMROOT
    assert out.returncode == 0, out.stderr
    base = points.compute(r)
    assert out.stdout.split() == [
        str(base["score"]),
        str(base["coverage"]),
        base["gate"]["status"],
        *base["rating"].split(),
    ]
    assert report.exit_code(r, None) == 1  # the CLI exit code follows the same gate
