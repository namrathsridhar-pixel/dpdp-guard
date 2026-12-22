"""Part G: database, code and website name the same data the same way. Synthetic values only."""

import json
import random

import pytest

from bench.corpus import phone
from dpdp_guard import datatypes, register
from dpdp_guard.scanners import repo

OWN = [
    {"key": "CUSTOM_LOAN", "name": "Loan reference", "sensitive": True, "words": ["loan_ref"], "pattern": r"LN-\d{6}"}
]
NAMES = datatypes.ColumnClassifier()


def scan(tmp_path, files, own=None):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    r = repo.scan_path(tmp_path, own_types=own)
    return r, {s["rule_id"]: s["evidence"] for s in r["signals"]}


@pytest.mark.parametrize(
    "name,kind",
    [
        *(("aadhaar_no", "AADHAAR"), ("pan_number", "PAN"), ("passport_no", "PASSPORT"), ("voter_id", "VOTER_ID")),
        *(
            ("driving_licence", "DRIVING_LICENSE"),
            ("ration_card_no", "GOV_ID"),
            ("bank_acct", "BANK"),
            ("card_no", "CARD"),
        ),
        *(
            ("upi_id", "UPI"),
            ("abha_number", "HEALTH"),
            ("cust_mob", "PHONE"),
            ("email_id", "EMAIL"),
            ("cust_name", "NAME"),
        ),
        *(("house_no", "ADDRESS"), ("janm_tithi", "DOB"), ("gender", "GENDER"), ("guardian_name", "CHILD")),
        *(
            ("geo_lat", "LOCATION"),
            ("device_id", "DEVICE_ID"),
            ("password", "CREDENTIAL"),
            ("fingerprint", "BIOMETRIC"),
        ),
    ],
)
def test_one_name_is_one_type_in_all_three_scanners(tmp_path, name, kind):
    assert NAMES.classify(name) == kind  # database column
    assert datatypes.field_type(name, "", "", NAMES) == kind  # website form field
    r, _ = scan(tmp_path, {"a.py": f"def save(row):\n    return row.{name}\n"})
    assert [f["category"] for f in r["inventory"]["pii_fields"]] == [kind]  # code


def test_a_variable_name_gives_a_value_its_meaning(tmp_path):
    r, by = scan(tmp_path, {"a.py": 'passport_no = "J8369854"\norder_code = "K8369854"\n'})
    assert by["CODE-SEC-001"]["line"] == 1 and by["CODE-SEC-001"]["categories"] == ["PASSPORT"]
    assert sum(s["rule_id"] == "CODE-SEC-001" for s in r["signals"]) == 1 and "8369854" not in str(r).replace(
        "XXXX9854", ""
    )


def test_newer_types_in_code_are_listed_and_never_fail(tmp_path):
    text = 'refund_vpa = "learner.one@okhdfcbank"\nserver = "10.20.30.40"\nmailbox = "asha.k@gmail.com"\n'
    r, by = scan(tmp_path, {"a.py": text})
    assert r["inventory"]["values"] == [{"category": "UPI", "label": "UPI ID", "count": 1, "where": ["a.py:1"]}]
    assert "CODE-SEC-001" not in by and "okhdfcbank" not in str(r) and "asha.k" not in str(r)


def test_log_statements_use_the_same_list(tmp_path):
    code = "import logging\nlogger = logging.getLogger()\ndef f(cust_mob, client_ip, member_name, addr):\n"
    r, by = scan(tmp_path, {"a.py": code + "    logger.info('saved %s', cust_mob)\n"})
    assert by["CODE-SEC-002"]["categories"] == ["PHONE"] and by["CODE-SEC-002"]["line"] == 4
    # an IP address belongs in an access log (Rule 6(1)(c)); a class member and a socket address are not people
    quiet = code + "    logger.info('%s %s %s', client_ip, member_name, addr)\n"
    assert "CODE-SEC-002" not in scan(tmp_path, {"a.py": quiet})[1]
    js = "function f(bankAcct) {\n  console.log('x', bankAcct);\n}\n"
    assert scan(tmp_path, {"a.py": "", "b.js": js})[1]["CODE-SEC-002"]["categories"] == ["BANK"]


def test_your_own_types_in_code_by_name_and_pattern(tmp_path):
    r, by = scan(tmp_path, {"a.py": 'def f(row):\n    return row.loan_ref\nDEFAULT = "LN-481516"\n'}, OWN)
    assert [(f["category"], f["label"], f["sensitive"]) for f in r["inventory"]["pii_fields"]] == [
        ("CUSTOM_LOAN", "Loan reference", True)
    ]
    assert r["inventory"]["values"][0]["where"] == ["a.py:3"] and "481516" not in str(r) and not by.get("CODE-SEC-001")


def test_extra_names_do_not_switch_checks_on(tmp_path):
    """client_ip alone does not make a repository one that handles personal data."""
    r, _ = scan(tmp_path, {"a.py": "def f(req):\n    return req.client_ip\n"})
    before = set(r["inapplicable"])
    r2, _ = scan(tmp_path, {"a.py": "def f(req):\n    return req.other\n"})
    assert before == set(r2["inapplicable"]) and r["inventory"]["pii_fields"][0]["category"] == "DEVICE_ID"


def test_worker_processes_give_the_same_result(tmp_path, monkeypatch):
    for i in range(6):
        (tmp_path / f"m{i}.py").write_text(
            f'loan_ref_{i} = row.loan_ref\nupi_id = "learner{i}@okicici"\nmob = "{phone(random.Random(i))}"\n'
        )
    one = repo.scan_path(tmp_path, own_types=OWN)
    monkeypatch.setattr(repo, "PARALLEL_MIN", 2)
    monkeypatch.setenv("DPDP_REPO_WORKERS", "2")
    two = repo.scan_path(tmp_path, own_types=OWN)
    assert "worker_notes" not in two["stats"]
    assert json.dumps([one["signals"], one["inventory"]]) == json.dumps([two["signals"], two["inventory"]])


@pytest.mark.parametrize(
    "name,auto,label,kind",
    [
        ("field_1", "section-a cc-number", "", "CARD"),
        ("f2", "bday", "", "DOB"),
        ("x", "", "Enter your Aadhaar number", "AADHAAR"),
        ("x", "", "Date of birth *", "DOB"),
        ("x", "", "Ration card number", "GOV_ID"),
        ("comments", "", "Anything else you want to tell us", None),
        ("q", "off", "Search courses", None),
        ("quantity", "", "How many", None),
    ],
)
def test_form_fields_by_autocomplete_name_then_label(name, auto, label, kind):
    assert datatypes.field_type(name, auto, label, NAMES) == kind


def test_the_register_compares_exact_types_from_a_form():
    form = {"url": "https://a.in/apply", "pii": ["government_id", "email"], "types": ["AADHAAR", "EMAIL", "GENDER"]}
    seen, _ = register.observed({"inventory": {"website": {"forms": [form]}}})
    assert set(seen) == {"AADHAAR", "EMAIL", "GENDER"}  # not "any government ID"
    old, _ = register.observed({"inventory": {"website": {"forms": [{**form, "types": None}]}}})
    assert set(old) == {"AADHAAR|PAN|PASSPORT|VOTER_ID|DRIVING_LICENSE", "EMAIL"}  # reports made before this
