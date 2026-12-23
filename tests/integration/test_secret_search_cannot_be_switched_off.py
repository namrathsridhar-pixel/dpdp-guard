"""A repository could switch off the search for committed passwords with one small file, and the check said Passed."""

import random
import shutil
import string

import pytest

from dpdp_guard.report import run_scan

pytestmark = pytest.mark.skipif(not shutil.which("gitleaks"), reason="Gitleaks is not installed")
R = random.Random(7)
TOKEN = "ghp_" + "".join(R.choice(string.ascii_letters + string.digits) for _ in range(36))  # made up


def scan(tmp_path, files):
    root = tmp_path / "svc"
    for name, text in ({"README.md": "x\n", "app.py": f'x = 1\nT = "{TOKEN}"\n'} | files).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    r = run_scan(repo_url=str(root), allow_local=True)
    assert TOKEN not in str(r)
    return r["checks"]["CODE-SEC-003"]["outcome"], [f for f in r["findings"] if f["rule_id"] == "CODE-SEC-003"]


def test_a_committed_token_is_a_fix(tmp_path):
    assert scan(tmp_path, {})[0] == "Failed"


@pytest.mark.parametrize(
    "files",
    [
        {".gitleaks.toml": 'title = "none"\n[allowlist]\npaths = [".*"]\n'},
        {".gitleaks.toml": 'title = "own"\n[[rules]]\nid = "x"\nregex = "zzzzzz"\n'},
        {"app.py": f'x = 1\nT = "{TOKEN}"  # gitleaks:allow\n'},
    ],
    ids=["everything allowed", "own rules only", "comment in the line"],
)
def test_the_repository_cannot_hide_it(tmp_path, files):
    outcome, found = scan(tmp_path, files)
    assert outcome == "Needs Review" and len(found) == 1 and "leave" in found[0]["evidence"]["snippet"]


def test_own_rules_that_still_find_it_change_nothing(tmp_path):
    own = {".gitleaks.toml": "[extend]\nuseDefault = true\n[allowlist]\npaths = ['''docs/.*''']\n"}
    assert scan(tmp_path, own)[0] == "Failed"
