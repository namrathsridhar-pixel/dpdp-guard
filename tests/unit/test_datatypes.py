"""Part C: column names in Hindi and short forms, dates of birth and children, bank accounts, names in free text, and the
organisation's own types. Synthetic values only."""

import random
import sqlite3
from datetime import date

import pytest

from dpdp_guard import datatypes, engine, gazetteer, protection
from dpdp_guard.scanners.database import issued_identifier, scan_database

TODAY = date(2026, 12, 22)


def scan(tmp_path, table, columns: dict, **pol):
    db = tmp_path / f"{len(list(tmp_path.iterdir()))}.db"
    names = list(columns)
    with sqlite3.connect(db) as c:
        c.execute(
            f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {', '.join(f'{n} TEXT' for n in names)}, created_at TEXT)"
        )
        for i, row in enumerate(zip(*columns.values(), strict=True)):
            c.execute(f"INSERT INTO {table} VALUES (?{',?' * len(names)},'2026-01-01')", (i, *row))
    res = scan_database(f"sqlite:///{db}", policy=pol)
    rep = engine.evaluate({"database": res}, {"database": "db"})
    cols = {c["name"]: c for t in res["inventory"]["tables"] for c in t["columns"]}
    return {k: v["outcome"] for k, v in rep["checks"].items()}, cols, str(res) + str(rep)


@pytest.mark.parametrize(
    "column,category",
    [
        ("naam", "NAME"),
        ("pita_naam", "NAME"),
        ("pata", "ADDRESS"),
        ("janm_tithi", "DOB"),
        ("mobile_sankhya", "PHONE"),
        ("aadhar_no", "AADHAAR"),
        ("ling", "GENDER"),
        ("cust_mob", "PHONE"),
        ("custMobile", "PHONE"),
        ("addr", "ADDRESS"),
        ("address_line2", "ADDRESS"),
        ("dob_dt", "DOB"),
        ("ration_card_no", "GOV_ID"),
        ("job_card_no", "GOV_ID"),
        ("khata_sankhya", "BANK"),
        ("page_age", None),
        ("handling", None),
        ("catalog_name", None),
        ("file_name", None),
        ("mob_app_version", None),
        ("order_no", None),
    ],
)
def test_column_names_in_hindi_and_short_forms(column, category):
    assert datatypes.ColumnClassifier().classify(column) == category


def test_a_plain_name_is_a_person_only_in_a_table_about_people():
    c = datatypes.ColumnClassifier()
    assert c.classify("name", "customers") == "NAME" and c.classify("name", "products") is None
    assert issued_identifier("admission_no", "TEXT") and issued_identifier("panjikaran_sankhya", "TEXT")
    assert not issued_identifier("admission_no", "INTEGER")  # an integer key points at a row


@pytest.mark.parametrize(
    "column,value,age",
    [
        ("dob", "1990-05-06", 36),
        ("dob", "05/03/61", 65),
        ("janm_tithi", "12 Mar 2015", 11),
        ("dob", "1990-05-06 00:00:00", 36),
        ("age", "17", 17),
        ("umar", "71", 71),
        ("age", "450", None),
        ("dob", "2027-01-01", None),
        ("dob", "1850-01-01", None),
        ("dob", "unknown", None),
        ("dob_updated_at", "2026-01-01", None),
    ],
)
def test_age_from_a_date_of_birth(column, value, age):
    assert datatypes.age_shown(column, value, TODAY) == age


def test_a_column_with_children_is_child_data(tmp_path):
    out, cols, text = scan(tmp_path, "members", {"dob": ["1980-01-01"] * 15 + ["2016-02-03"] * 5})
    assert out["DB-CHD-001"] == "Needs Review" and cols["dob"]["minors"] == 5
    assert "5 of 20 sampled dates of birth or ages are under 18" in text and "2016-02-03" not in text
    assert cols["dob"]["protection"]["state"] == "review" and "under 18" in cols["dob"]["protection"]["reason"]
    _, cols, _ = scan(tmp_path, "members", {"dob": ["2016-02-03"] * 9, "guardian_consent_id": ["c1"] * 9})
    assert cols["dob"]["protection"]["state"] == "ok"  # a parental-consent record is linked


def test_bank_accounts_need_a_bank_around_them(tmp_path):
    r = random.Random(4)
    nums = [str(r.randint(10**11, 10**12)) for _ in range(12)]
    out, _, text = scan(tmp_path, "payouts", {"bank_account_no": nums})
    assert out["DB-SEC-001"] == "Failed" and not any(n in text for n in nums)
    out, _, _ = scan(tmp_path, "payouts", {"account_no": nums, "ifsc": ["SBIN0001234"] * 12})
    assert out["DB-SEC-001"] == "Failed"  # an IFSC column beside it makes it a bank account
    out, _, _ = scan(tmp_path, "meters", {"meter_account_no": nums})
    assert out["DB-SEC-001"] == "Passed"


def test_names_and_addresses_in_free_text_ask_a_person(tmp_path):
    notes = ["Spoke to Ravi Sharma, will call back", "Mrs Verma asked for a refund", "no answer", "closed"]
    out, cols, text = scan(tmp_path, "tickets", {"remarks": notes})
    assert out["DB-INV-003"] == "Needs Review" and cols["remarks"]["possible"] == {"NAME": 2}
    assert cols["remarks"]["protection"]["state"] == "review" and "Sharma" not in text and "Verma" not in text
    out, _, _ = scan(
        tmp_path, "tickets", {"remarks": ["Flat 4B, Rose Apartments, Kochi", "H No 12, MG Road, Pune 411001"]}
    )
    assert out["DB-INV-003"] == "Needs Review"
    out, _, _ = scan(
        tmp_path, "products", {"brand": ["Ravi Sharma", "Anil Gupta"], "label": ["Kumar Traders", "Gandhi Nagar"]}
    )
    assert out.get("DB-INV-003") != "Needs Review"


@pytest.mark.parametrize(
    "text,name,address",
    [
        ("RAVI KUMAR SHARMA", True, False),
        ("Dr. Iyer", True, False),
        ("Kumar Traders", False, False),
        ("Gandhi Nagar", False, False),
        ("Krishna Stores", False, False),
        ("Asha Patel Nagar", False, False),
        ("may more people come", False, False),
        ("Order 560001 shipped", False, False),
        ("MG Road metro opened in Pune", False, False),
        ("Bengaluru 560001", False, True),
    ],
)
def test_offline_name_and_place_list(text, name, address):
    assert (gazetteer.has_name(text), gazetteer.has_address(text)) == (name, address)


OWN = {"name": "Loan reference", "words": "loan_ref", "pattern": r"LN-\d{6}", "examples": "LN-123456\nLN-654321"}


def test_own_type_is_checked_before_it_is_saved():
    rec, problems = datatypes.check_own_type({**OWN, "sensitive": "on"})
    assert not problems and rec["key"] == "CUSTOM_LOAN_REFERENCE" and rec["sensitive"]
    assert "LN-123456" not in str(rec)  # examples check the pattern and are dropped
    bad = lambda **k: " ".join(datatypes.check_own_type({**OWN, **k})[1])
    assert "does not match example 2" in bad(examples="LN-123456\nsecret-value") and "secret-value" not in bad(
        examples="x\ny"
    )
    assert "too broad" in bad(pattern=".+") and "not valid" in bad(pattern="[")
    assert "slowly" in bad(pattern="(a+)+$") and "slowly" in bad(pattern="(ab|a)*c")
    assert "built-in" in bad(name="Email") and "at least one column name" in bad(words="", pattern="")
    assert "already have" in " ".join(datatypes.check_own_type(OWN, [rec])[1])


def test_own_type_is_found_by_name_and_pattern_and_never_fails(tmp_path):
    rec = datatypes.check_own_type({**OWN, "sensitive": "on"})[0]
    pol = {"custom_types": [rec], "protection": {rec["key"]: "B"}}
    refs = [f"LN-{100000 + i}" for i in range(20)]
    for column in ("loan_ref", "reference_text"):  # by its column name, or by the pattern alone
        out, cols, text = scan(tmp_path, "app_logs", {column: refs}, **pol)
        assert cols[column]["category"] == rec["key"] and cols[column]["protection"]["state"] == "review"
        assert out["DB-SEC-002"] == "Needs Review" and "Failed" not in out.values() and "LN-100001" not in text


def test_every_category_has_a_tier_and_unknown_types_are_listed_only():
    assert set(datatypes.categories()) == set(protection.types())
    assert protection.tier("CUSTOM_X", {}) == "C" and protection.tier("CUSTOM_X", {"CUSTOM_X": "B"}) == "B"
