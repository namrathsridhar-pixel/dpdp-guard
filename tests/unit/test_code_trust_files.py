"""Stage A1, row 9 (specs/14-trustworthy-checks.md): identifiers and secrets are searched in every file of the
organisation's own, and a file that was skipped blocks a pass.

Made-up values only, built at run time (specs/probes/code2.py.txt #fp_*, #vendor_dir, #docs_dir, #sec3_*). Gitleaks
is replaced by a stand-in that reads the same folder, so these tests do not depend on it being installed."""

import json
import random
from pathlib import Path

import pytest
from code_trust_helpers import dumped, outcome, raw, scan

from dpdp_guard.scanners import repo
from dpdp_guard.validators import verhoeff_ok

RNG = random.Random(7)
KEY_ID = "AKIA" + "Q3EGTRZ7YH4KMNP2"  # a made-up key, built from parts so no scanner flags this file
KEY = f'aws_secret = "wJalrXUtnFEMIzK7MDENGabPxRfiCYq8ZkLmTnVb"\naws_id = "{KEY_ID}"\n'
APP = "email = 1; aadhaar_number = 2\n"


def aad(first="7"):
    while True:
        s = first + "".join(RNG.choice("0123456789") for _ in range(11))
        if verhoeff_ok(s) and len(set(s)) > 4:
            return s


@pytest.fixture
def gitleaks(monkeypatch):
    """A stand-in for Gitleaks: reports each file that holds the made-up key, as Gitleaks would (redacted)."""

    def fake(root, timeout_s=300):
        return [
            {"File": str(p), "StartLine": 1, "RuleID": "aws-access-token"}
            for p in Path(root).rglob("*")
            if p.is_file() and KEY_ID in p.read_text(errors="ignore")
        ]

    monkeypatch.setattr(repo, "run_gitleaks", fake)


@pytest.mark.parametrize(
    "files",
    [
        {"data/customers.csv": "id,aadhaar\n" + "\n".join(f"{i},{aad()}" for i in range(50))},
        {"notes.txt": f"aadhaar {aad()}\n"},
        {"a.html": f"<p>aadhaar {aad()}</p>\n"},
        {"b.ipynb": json.dumps({"cells": [{"source": [f"aadhaar = '{aad()}'"]}]})},
        {"c.sh": f"export AADHAAR={aad()}\n"},
        {"d.vue": f"<script>const aadhaar = '{aad()}'</script>\n"},
        {"seed.json": '{"rows":[' + ",".join(f'"{aad()}"' for _ in range(80)) + "]}"},
        {"dump.sql": f"-- aadhaar {aad()}\n" + ("-- filler line of an ordinary dump\n" * 32000)},
        {"seed.py": f'X="AADHAAR#{aad()}"\nY="uid-{aad()}"\n'},
        {"seed.py": 'आधार="' + aad().translate(str.maketrans("0123456789", "०१२३४५६७८९")) + '"\n'},
        {"app/vendor/models.py": f'aadhaar = "{aad()}"\n'},
        {"app/docs/models.py": f'x = "{aad()}"\n'},
    ],
)
def test_identifiers_in_any_file_of_its_own_are_never_passed(files):
    r = scan(files, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") != "Passed", r["checks"]["CODE-SEC-001"]


def test_the_number_itself_never_reaches_the_result():
    value = aad()
    r = scan({"data/customers.csv": f"id,aadhaar\n1,{value}\n"}, base={"main_mod.py": APP})
    assert value not in dumped(r)  # a masked hint (last digits) is allowed, the number never


def test_three_personal_looking_contacts_in_one_file_need_review_with_a_count():
    r = scan(
        {"seed.py": 'P=[("asha.verma81@gmail.com","asha.verma@okaxis","1988-04-02","Asha Verma")]\n'},
        base={"main_mod.py": APP},
    )
    assert outcome(r, "CODE-SEC-001") == "Needs Review", r["checks"]["CODE-SEC-001"]
    assert "asha" not in dumped(r).lower()
    assert any("3" in f["evidence"]["snippet"] for f in r["findings"] if f["rule_id"] == "CODE-SEC-001")


@pytest.mark.parametrize(
    "files",
    [
        {"cfg.py": 'SUPPORT = "support@shop.in"\nNOREPLY = "noreply@shop.in"\nINFO = "info@shop.in"\n'},
        {"cfg.py": 'A = "asha@example.com"\nB = "ravi@test.example"\nC = "meena@example.org"\n'},
        {
            "package.json": '{"author":"Asha Verma <asha.verma81@gmail.com>","contributors":["r.k@gmail.com","m.n@gmail.com"]}'
        },
        {
            "util.py": '__author__ = "Asha Verma <asha.verma81@gmail.com>"\n# Copyright 2024 Ravi <ravi.k@gmail.com>, Meena <m.n@gmail.com>\n'
        },
        {"tests/test_users.py": 'U = ["a.b@gmail.com", "c.d@gmail.com", "e.f@gmail.com"]\n'},
    ],
)
def test_role_example_metadata_and_test_addresses_do_not_count(files):
    r = scan(files, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-001") == "Passed", r["checks"]["CODE-SEC-001"]


def test_a_file_too_big_to_read_blocks_a_pass_and_is_named(monkeypatch):
    monkeypatch.setattr(repo, "MAX_DATA_FILE", 1000)
    res = raw({"exports/people.csv": "id,name\n" + "1,x\n" * 600}, base={"main_mod.py": APP})
    assert "CODE-SEC-001" in res["unproven"] and "CODE-SEC-001" not in res["executed"]
    assert "people.csv" in res["unproven"]["CODE-SEC-001"]


def test_a_spreadsheet_the_scan_cannot_read_blocks_a_pass():
    res = raw({"exports/people.xlsx": b"PK\x03\x04 binary"}, base={"main_mod.py": APP})
    assert "CODE-SEC-001" in res["unproven"] and ".xlsx" in res["unproven"]["CODE-SEC-001"]


def test_third_party_folders_and_bundles_do_not_block_a_pass():
    r = scan(
        {
            "node_modules/lib/index.js": "module.exports = 1\n",
            "vendor/autoload.php": "<?php\n",
            "composer.json": '{"name":"acme/shop","type":"project"}',
            "static/app.min.js": "var a=1;\n",
        },
        base={"main_mod.py": APP},
    )
    assert outcome(r, "CODE-SEC-001") == "Passed", r["checks"]["CODE-SEC-001"]


def test_a_key_in_examples_needs_review(gitleaks):
    r = scan({"examples/deploy.py": KEY}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Needs Review", r["checks"]["CODE-SEC-003"]


def test_a_key_in_docs_needs_review(gitleaks):
    r = scan({"docs/setup.py": KEY}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Needs Review", r["checks"]["CODE-SEC-003"]


def test_a_key_in_a_vendor_folder_of_its_own_is_found(gitleaks):
    r = scan({"app/vendor/cfg.py": KEY}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Failed", r["checks"]["CODE-SEC-003"]


def test_a_key_in_the_app_still_fails(gitleaks):
    r = scan({"app/cfg.py": KEY}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Failed"


@pytest.mark.parametrize(
    "name,text",
    [
        ("settings.py", 'DB_PASSWORD = "summer2024"\n'),
        ("settings.py", 'DATABASE_URL = "postgres://admin:Welcome1@db.internal/prod"\n'),
        ("config.yml", "db:\n  password: Hunter2024x\n"),
        ("application.properties", "spring.datasource.password=TigerScott9\n"),
    ],
)
def test_a_password_written_in_settings_needs_review_and_is_never_kept(gitleaks, name, text):
    r = scan({name: text}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Needs Review", r["checks"]["CODE-SEC-003"]
    for secret in ("summer2024", "Welcome1", "Hunter2024x", "TigerScott9"):
        assert secret not in dumped(r)


@pytest.mark.parametrize(
    "text",
    [
        'DB_PASSWORD = os.environ["DB_PASSWORD"]\n',
        'DB_PASSWORD = ""\n',
        'PASSWORD = "changeme"\n',
        'DATABASE_URL = "postgres://admin:${DB_PASSWORD}@db/prod"\n',
        'password = "<your password>"\n',
        "password_field_label = 1\n",
    ],
)
def test_empty_placeholder_and_environment_passwords_are_not_flagged(gitleaks, text):
    r = scan({"settings.py": text}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Passed", r["checks"]["CODE-SEC-003"]


def test_without_gitleaks_the_secret_check_cannot_pass(monkeypatch):
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, timeout_s=300: None)
    res = raw({"app/cfg.py": "x = 1\n"}, base={"main_mod.py": APP})
    assert "CODE-SEC-003" not in res["executed"] and "CODE-SEC-003" in res["unproven"]
    r = scan({"settings.py": 'DB_PASSWORD = "summer2024"\n'}, base={"main_mod.py": APP})
    assert outcome(r, "CODE-SEC-003") == "Needs Review"
