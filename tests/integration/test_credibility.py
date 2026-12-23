"""Credibility fixes from real-world scans (owner rules, 20 Dec 2026).

razorpay-python showed 38 "Confirmed" identifiers, all in tests/ and tests/mocks/, and 9 Gitleaks keys in Markdown
docs; an SDK was failed for having no consent or deletion routes; a scan with 13% coverage showed one big number.
"""

import json
import re
from pathlib import Path

import pytest

from dpdp_guard import points
from dpdp_guard.report import render_html, run_scan
from dpdp_guard.scanners import repo as repo_mod

AADHAAR = "4987 5632 1010"  # passes Verhoeff: a valid format, invented value


@pytest.mark.parametrize(
    "path, sample",
    [
        ("tests/test_client.py", True),
        ("tests/mocks/payment.json", True),
        ("app/__mocks__/api.js", True),
        ("src/fixtures/users.yml", True),
        ("examples/checkout.py", True),
        ("docs/guide.txt", True),
        ("README.md", True),
        ("documents/order.md", True),
        ("pkg/client_test.go", True),
        ("web/login.spec.ts", True),
        ("conftest.py", True),
        ("test_utils.py", True),
        ("razorpay/client.py", False),
        ("app/models.py", False),
        ("contest/views.py", False),
        ("latest.py", False),
        ("(codebase)", False),
        ("(API routes)", False),
        ("", False),
    ],
)
def test_test_and_sample_paths(path, sample):
    assert repo_mod.is_sample(path) is sample


def _write(root: Path, files: dict):
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def test_repo_kind_library_service_and_unknown(tmp_path):
    lib = _write(tmp_path / "lib", {"setup.py": "setup(name='acme')\n"})
    k = repo_mod.repo_kind(lib, None, "acme-python")
    assert k["kind"] == "library" and "setup.py" in k["reason"] and "acme-python" in k["reason"]
    assert repo_mod.repo_kind(tmp_path / "lib", "app/api.py:3", "acme-python")["kind"] == "service"
    bare = _write(tmp_path / "bare", {"main.py": "print(1)\n"})
    assert repo_mod.repo_kind(bare, None, "bare")["kind"] == "unknown"
    assert repo_mod.repo_kind(bare, None, "bare-sdk")["kind"] == "library"  # the name alone says client or SDK
    private = _write(tmp_path / "web", {"package.json": json.dumps({"name": "shop", "private": True, "main": "x.js"})})
    assert repo_mod.repo_kind(private, None, "shop")["kind"] == "unknown"  # a private app is not a published package


@pytest.fixture(autouse=True)
def no_gitleaks(monkeypatch):
    monkeypatch.setattr(repo_mod, "run_gitleaks", lambda root, **_: [])


def test_identifiers_in_tests_and_mocks_are_never_failed_or_scored(tmp_path):
    root = _write(
        tmp_path / "shop",
        {
            "app/routes.py": "from flask import Blueprint\nbp = Blueprint('x', __name__)\n@bp.route('/users')\ndef users(email):\n    return email\n",
            "tests/test_users.py": f'AADHAAR = "{AADHAAR}"\n',
            "tests/mocks/user.json": '{"phone": "+91 98450 67812", "pan": "ABCPE1234F"}\n',
        },
    )
    r = run_scan(repo_url=str(root), allow_local=True)
    assert r["checks"]["CODE-SEC-001"]["outcome"] == "Passed"
    assert not [f for f in r["findings"] if repo_mod.is_sample(f["evidence"].get("file"))]
    samples = r["sample_findings"]
    assert samples and {f["evidence"]["file"] for f in samples} >= {"tests/test_users.py"}
    assert all(f["outcome"] == "Needs Review" and f["confidence"] == "Possible" and f["review_reason"] for f in samples)
    assert "listed separately, not scored" in r["checks"]["CODE-SEC-001"]["evidence"][0]
    assert r["stats"]["repo"]["repo_kind"]["kind"] == "service"
    # the score ignores them: the same repository without the test files scores the same
    clean = _write(tmp_path / "clean", {"app/routes.py": (root / "app/routes.py").read_text()})
    assert points.compute(r)["score"] == points.compute(run_scan(repo_url=str(clean), allow_local=True))["score"]


def test_a_long_test_file_name_stays_test_data_when_its_path_is_redacted(tmp_path):
    """A path segment of 32+ characters is reported as "[redacted]"; the test-file decision uses the real path."""
    name = "tests/test_customer_registration_flow_version_two.py"
    root = _write(tmp_path / "svc", {"app/main.py": "x = 1\n", name: f'AADHAAR = "{AADHAAR}"\n'})
    r = run_scan(repo_url=str(root), allow_local=True)
    assert not [f for f in r["findings"] if f["rule_id"] == "CODE-SEC-001"]
    assert [f["rule_id"] for f in r["sample_findings"]] == ["CODE-SEC-001"]
    assert r["checks"]["CODE-SEC-001"]["outcome"] == "Passed"


def test_gitleaks_matches_in_docs_are_labelled_example_keys(tmp_path, monkeypatch):
    root = _write(
        tmp_path / "svc",
        {"app/main.py": "x = 1\n", "docs/setup.md": "key: rzp_test_abc\n", "app/settings.py": "KEY = 'x'\n"},
    )

    def leaks(scanned, **_):  # Gitleaks reports absolute paths under the folder it scanned (a working copy)
        return [
            {"File": str(Path(scanned) / "docs" / "setup.md"), "StartLine": 1, "RuleID": "generic-api-key"},
            {"File": str(Path(scanned) / "app" / "settings.py"), "StartLine": 1, "RuleID": "generic-api-key"},
        ]

    monkeypatch.setattr(repo_mod, "run_gitleaks", leaks)
    r = run_scan(repo_url=str(root), allow_local=True)
    real = [f for f in r["findings"] if f["rule_id"] == "CODE-SEC-003"]
    # Stage A1 (decision 6c): a key in docs/ now counts, as Needs review only (never Confirmed), labelled an example key
    by_file = {f["evidence"]["file"]: f for f in real}
    assert set(by_file) == {"app/settings.py", "docs/setup.md"}
    assert "example key" in by_file["docs/setup.md"]["evidence"]["snippet"]
    assert by_file["docs/setup.md"]["confidence"] == "Possible"
    assert "secret redacted" in by_file["app/settings.py"]["evidence"]["snippet"]
    assert not [f for f in r["sample_findings"] if f["rule_id"] == "CODE-SEC-003"]


def test_library_endpoint_and_consent_checks_do_not_apply_with_the_reason(tmp_path):
    root = _write(
        tmp_path / "acme-python",
        {
            "setup.py": "from setuptools import setup\nsetup(name='acme')\n",
            "acme/customer.py": "class Customer:\n    def create(self, email, phone, date_of_birth):\n        return self.post('/customers', email=email)\n",
        },
    )
    r = run_scan(repo_url=str(root), allow_local=True)
    kind = r["stats"]["repo"]["repo_kind"]
    assert kind["kind"] == "library"
    na = {rid: c for rid, c in r["checks"].items() if rid.startswith(repo_mod.LIBRARY_NA)}
    assert na and all(c["outcome"] == "Not Applicable" for c in na.values()), {k: v["outcome"] for k, v in na.items()}
    assert all("Does not apply to a library or SDK" in c["evidence"][0] for c in na.values())
    assert r["checks"]["CODE-SEC-001"]["outcome"] != "Not Applicable"  # security checks still run on a library
    html = render_html(r)
    assert "Does not apply here" in html and "Does not apply to a library or SDK" in html and "Library or SDK" in html


def test_service_repository_still_gets_endpoint_checks(tmp_path):
    root = _write(
        tmp_path / "hrms",
        {
            "setup.py": "setup(name='hrms')\n",  # a Frappe app has a setup.py too: its whitelisted APIs make it a service
            "hrms/api.py": "import frappe\n@frappe.whitelist()\ndef get_employee(email, phone):\n    return frappe.get_doc('Employee', email)\n",
        },
    )
    r = run_scan(repo_url=str(root), allow_local=True)
    assert r["stats"]["repo"]["repo_kind"]["kind"] == "service"
    assert "hrms/api.py" in r["stats"]["repo"]["repo_kind"]["reason"]
    assert not any(
        c["outcome"] == "Not Applicable" and "library" in " ".join(c["evidence"]) for c in r["checks"].values()
    )


def test_low_evidence_headline_is_a_range_not_one_number():
    def item(rid, state):
        outcome = {"done": "Passed", "fix": "Failed", "review": "Needs Review"}[state]
        return points.control(rid, "code", outcome, "MAJOR", evidence=["x"])

    few = points.assess_controls([item("A", "done")] + [item(f"R{i}", "review") for i in range(4)])
    x = points.explain(few)
    assert x["range_only"] and re.fullmatch(r"\d+–\d+", x["headline"]), x
    half = points.assess_controls([item("A", "done"), item("B", "done")] + [item(f"R{i}", "review") for i in range(2)])
    assert not points.explain(half)["range_only"]  # exactly half decided: the provisional number is shown


def test_a_saved_source_compares_with_its_own_run_in_the_same_mode(tmp_path, monkeypatch):
    """Found on the laptop: a Standard run of the saved PostgreSQL source was compared with an In-depth New scan of
    the same address, so the report said "Not comparable" while the source's own previous run was comparable."""
    import importlib
    import time

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    from dpdp_guard import storage

    importlib.reload(storage)
    url = "postgresql://127.0.0.1:55432/academy"
    for sid, mode, src in (("own", "standard", "S1"), ("adhoc", "deep", ""), ("other", "standard", "S2")):
        storage.create_scan(sid, "", "", "db", db_label=url, scan_mode=mode, source_id=src)
        storage.update_scan(sid, status="done")
        time.sleep(0.01)
    now = time.time() + 1
    assert storage.previous_scan("", "", now, url, mode="standard", source_id="S1")["id"] == "own"
    assert storage.previous_scan("", "", now, url, mode="deep")["id"] == "adhoc"
    assert storage.previous_scan("", "", now, url)["id"] == "other"  # unchanged without the new filters


def test_every_rule_has_a_one_line_review_reason():
    from dpdp_guard import rulepack

    copy = json.loads((Path(repo_mod.__file__).parents[1] / "ui_copy.json").read_text(encoding="utf-8"))["rules"]
    for rid in rulepack.load()["rules"]:
        reason = copy.get(rid, {}).get("review_reason", "")
        assert reason and "\n" not in reason and len(reason) <= 200, rid


def test_rendered_report_gives_a_reason_for_every_needs_review_check():
    root = Path(__file__).resolve().parents[2] / "demo" / "sample-app"
    r = run_scan(repo_url=str(root), allow_local=True)
    html = render_html(r)
    reviews = [rid for rid, c in r["checks"].items() if c["outcome"] == "Needs Review"]
    assert reviews
    for rid in reviews:
        card = html.split(f'id="f-{rid}"', 1)[1].split("</details>", 1)[0]
        assert "Why it needs review:" in card, rid
