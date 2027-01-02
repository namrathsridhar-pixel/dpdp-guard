"""The code of the demo company: the learner app in three versions, and the Learner API that its pages call. Version 1 has
five planted problems, each in one place. Every result here comes from a real scan."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from dpdp_guard import demo, places
from dpdp_guard.report import run_scan
from dpdp_guard.scanners import repo

OPEN = ("Failed", "Needs Review")
PLACE = {  # the check, the file, and a word of the line
    "CODE-SEC-001": ("jobs/import_learners.py", "aadhaar_number"),
    "CODE-SEC-002": ("api/routes/learners.py", "message goes to"),
    "CODE-SEC-003": ("api/settings.py", "SMS_API_KEY"),
}


@pytest.fixture(scope="module")
def code(tmp_path_factory):
    base = tmp_path_factory.mktemp("company")
    paths = {f"app {v}": demo.write_repo(base / f"app{v}", v) for v in demo.VERSIONS}
    return paths | {"api": demo.write_api(base / "api")}


@pytest.fixture(scope="module")
def reports(code):
    kept, repo.run_gitleaks = repo.run_gitleaks, lambda *_a, **_k: None  # not every computer has it
    try:
        return {k: run_scan(repo_url=str(p), mode="standard", allow_local=True) for k, p in code.items()}
    finally:
        repo.run_gitleaks = kept


@pytest.fixture(scope="module")
def results(reports):
    return {name: report["checks"] for name, report in reports.items()}


def outcome(checks, rid):
    return checks[rid]["outcome"]


def said(checks, rid):
    return json.dumps(checks[rid]["evidence"])


def test_version_1_looks_like_a_small_product(code):
    for name in ("app 1", "app 2", "app 3"):
        files = [p.relative_to(code[name]).as_posix() for p in code[name].rglob("*") if p.is_file()]
        assert 25 <= len(files) <= 41, name
        assert {f.split("/")[0] for f in files} >= {"web", "api", "jobs", "tests", "README.md", ".env.example"}
        assert {f.rpartition(".")[2] for f in files} >= {"py", "jsx", "js", "css", "html", "md"}


def test_each_planted_problem_stands_at_one_place(code):
    for rid, (file, word) in PLACE.items():
        assert word in (code["app 1"] / file).read_text(encoding="utf-8"), rid
    key, number = re.compile(r"\b[a-z0-9]{32}\b"), re.compile(r"\b\d{4} \d{4} \d{4}\b")
    for what in (key, number):
        found = {
            (n, p.name)
            for n, d in code.items()
            for p in d.rglob("*")
            if p.is_file() and what.search(p.read_text("utf-8"))
        }
        assert len(found) == 1 and {n for n, _ in found} == {"app 1"}


@pytest.mark.parametrize("rid", ["CODE-SEC-001", "CODE-SEC-002"])
def test_a_scan_finds_the_problem_at_its_line(code, reports, results, rid):
    file, word = PLACE[rid]
    line = next(n for n, t in enumerate((code["app 1"] / file).read_text("utf-8").splitlines(), 1) if word in t)
    found = {p["key"] for b in places.builds(reports["app 1"]) for p in b["places"] if rid in p["rules"]}
    assert outcome(results["app 1"], rid) in OPEN and found == {f"{file}:{line}"}
    assert outcome(results["app 3"], rid) == "Passed"


def test_the_consent_and_the_deletion_are_missing_first_and_there_later(results):
    first, last = results["app 1"], results["app 3"]
    assert outcome(first, "CODE-CON-001") in OPEN and "No consent records" in said(first, "CODE-CON-001")
    assert "nothing was found that runs" in said(first, "CODE-RET-001")
    assert "delete_inactive_learners" in said(last, "CODE-RET-001") and "a schedule names it" in said(
        last, "CODE-RET-001"
    )


def test_nothing_else_is_wrong_in_version_1(results):
    """Everything that is open in version 1 and not planted is open in version 3 too: the scan found it and a person confirms.
    The ID number also counts as a delicate field without protection (CODE-SEC-005). That is the same line."""
    first, last = results["app 1"], results["app 3"]
    more = {r for r in first if outcome(first, r) in OPEN} - {r for r in last if outcome(last, r) in OPEN}
    assert more == {"CODE-SEC-001", "CODE-SEC-002", "CODE-SEC-005"}
    assert not [r for r in last if outcome(last, r) == "Failed"]


def test_version_2_is_halfway(results):
    halfway = results["app 2"]
    assert outcome(halfway, "CODE-SEC-001") == "Passed" and outcome(halfway, "CODE-SEC-002") in OPEN


def test_the_learner_api_holds_the_record_of_consent(results):
    checks = results["api"]
    assert "consents.py" in said(checks, "CODE-CON-001") and "ConsentRecord" in said(checks, "CODE-CON-001")
    assert "/api/consents/withdraw" in said(checks, "CODE-CON-002")
    assert not [r for r in checks if outcome(checks, r) == "Failed"]


def test_the_pages_call_addresses_that_the_learner_api_has(code):
    has = {
        a for p in code["api"].rglob("*.py") for a in re.findall(r'@router\.\w+\("(/api/[^"]+)"', p.read_text("utf-8"))
    }
    calls = lambda n: {  # noqa: E731
        a for p in (code[n] / "web").rglob("*.js*") for a in re.findall(r'fetch\("(/api/[^"]+)"', p.read_text("utf-8"))
    }
    assert "/api/sign-in" in calls("app 1") and "/api/consents" not in calls("app 1")
    assert {"/api/consents", "/api/consents/withdraw"} <= calls("app 3") == has


@pytest.mark.parametrize("name", ["app 1", "app 2", "app 3", "api"])
def test_the_code_really_works(code, name, tmp_path):
    """The product of the demo company is real code: its own tests pass."""
    env = os.environ | {"PYTHONPATH": ".", "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": ""}
    for key in ("DATABASE_URL", "COOKIE_KEY"):
        env.pop(key, None)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
    folder = shutil.copytree(code[name], tmp_path / "code")  # the app writes its log there
    done = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stdout[-1500:]


@pytest.mark.parametrize("name", ["app 1", "app 2", "app 3"])
def test_the_app_asks_for_the_same_things_as_the_website(code, name):
    """One story: the form of the website, the page of the app, its API, its table and its import name the same four things,
    in the same words."""
    site = (Path(demo.__file__).parent / "demo_site" / "after" / "register.html").read_text("utf-8")
    fields = dict(re.findall(r"<label>([^<]+) <input[^>]*name=\"(\w+)\"", site))
    assert fields == {
        "Full name": "full_name",
        "Employee code": "employee_code",
        "Official email": "email",
        "Mobile number": "mobile",
    }
    read = lambda f: (code[name] / f).read_text("utf-8")  # noqa: E731
    page = re.sub(r"\s+", " ", read("web/src/pages/Register.jsx"))
    assert dict(re.findall(r'<label> ([^<{]+) <input name="(\w+)"', page)) == fields
    assert re.search(r"We use your [^.]+\.", site)[0] in page
    for file in ("api/routes/learners.py", "api/models.py", "jobs/import_learners.py", "tests/test_learners.py"):
        assert all(f in read(file) for f in fields.values()), file
    assert all(f'"{f}"' in read("api/routes/my_data.py") for f in fields.values())  # and the learner sees them


def test_every_address_and_number_is_made_up(code):
    hosts = re.compile(r"https?://([\w.-]+)")
    for folder in code.values():
        for p in folder.rglob("*"):
            text = p.read_text("utf-8") if p.is_file() else ""
            assert all(
                h in ("localhost", "testserver") or h.endswith((".example", "example.org")) for h in hosts.findall(text)
            ), p
            assert all(
                a.endswith((".example", "@example.org")) for a in re.findall(r"[\w.]+@[\w-]+\.[\w.]+\b", text)
            ), p
