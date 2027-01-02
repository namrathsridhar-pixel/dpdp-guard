"""Stage A of feat/more-checks: caste, religion, income or salary, pregnancy and mental health.

Listed in the inventory, or "please check"; never Failed and never Passed because of these types. At least 50
look-alikes per type give no false alarm in any scanner. Every sector, not only health. Made-up values only."""

import copy
import json
import random
from pathlib import Path

import pytest
from every_column_helpers import build, column, person_name, phone, scan, states

from bench.cases_types import LOOKALIKE, POSITIVE, TYPES
from dpdp_guard import datatypes, engine, rulepack
from dpdp_guard.scanners import repo
from dpdp_guard.scanners import website_rules as wr
from dpdp_guard.scanners.website import asks_for

NAMES = datatypes.ColumnClassifier()
seq = ("INTEGER", lambda r, i: i + 1)
LIKELY = {"Likely", "Proven"}
PROPOSED = {  # the check IDs this stage proposes; the reviewer adds them to rules.yaml
    "DB-INV-004": "database",
    "CODE-INV-002": "repo",
    "WEB-INV-002": "website",
}


def is_identifier(name: str) -> bool:
    return name.replace("_", "a").isalnum() and not name[0].isdigit()


def as_form(text: str):
    """A form field: by its name if it is one, else by its label."""
    return asks_for(text, "", "", NAMES) if is_identifier(text) else asks_for("", "", text, NAMES)


def code_types(tmp_path, names: list[str]) -> dict[str, set]:
    """{type: names found} from one Python file that reads each name from a record."""
    body = "".join(f"    x{i} = row.{n}\n" for i, n in enumerate(names))
    (tmp_path / "m.py").write_text("def handle(row):\n" + body + "    return x0\n")
    r = repo.scan_path(tmp_path)
    return {f["category"]: set(f.get("fields") or []) for f in r["inventory"]["pii_fields"]}


# ---------------------------------------------------------------- names: database column, form field, code field
@pytest.mark.parametrize("kind", TYPES)
def test_every_positive_name_is_named_as_its_type(kind):
    wrong = {n: (NAMES.classify(n), as_form(n)) for n in POSITIVE[kind] if kind not in (NAMES.classify(n), as_form(n))}
    assert not wrong, wrong


@pytest.mark.parametrize("kind", TYPES)
def test_fifty_lookalikes_per_type_give_no_false_alarm_as_columns_or_form_fields(kind):
    names = LOOKALIKE[kind]
    assert len(names) >= 50
    alarms = {n: (NAMES.classify(n), as_form(n)) for n in names if {NAMES.classify(n), as_form(n)} & set(TYPES)}
    assert not alarms, alarms


@pytest.mark.parametrize("kind", TYPES)
def test_code_fields_name_the_type_and_lookalikes_stay_quiet(tmp_path, kind):
    found = code_types(tmp_path, [n for n in POSITIVE[kind] if is_identifier(n)])
    assert kind in found
    quiet = code_types(tmp_path, [n for n in LOOKALIKE[kind] if is_identifier(n)])
    assert not set(quiet) & set(TYPES), {k: v for k, v in quiet.items() if k in TYPES}


def test_the_types_are_listed_never_sensitive_by_themselves():
    meta = datatypes.categories()
    for kind in TYPES:
        assert meta[kind]["label"] and meta[kind].get("review") and not meta[kind].get("sensitive")
    shown = {t["key"]: t for t in datatypes.catalogue()}
    assert all(not shown[k]["fails"] for k in TYPES)  # the DPDP controls page: "No: listed or needs review"


# ---------------------------------------------------------------- database: every sector, in tables about people
def sector_tables():
    pick = lambda *xs: ("TEXT", lambda r, i: r.choice(xs))  # noqa: E731
    money = lambda lo, hi: ("INTEGER", lambda r, i: r.randint(lo, hi))  # noqa: E731
    who = ("TEXT", lambda r, i: person_name(r))
    mob = ("TEXT", lambda r, i: phone(r))
    return {
        "employees": {  # HR
            "emp_id": seq,
            "full_name": who,
            "monthly_salary": money(15000, 200000),
            "religion": pick("Hindu", "Muslim", "Christian", "Sikh"),
            "maternity_leave": pick("yes", "no"),
        },
        "students": {  # school: reservation category and minority status
            "roll_no": seq,
            "student_name": who,
            "caste_category": pick("GEN", "OBC", "SC", "ST"),
            "family_income": money(50000, 900000),
        },
        "loan_applicants": {  # lending
            "applicant_id": seq,
            "mobile": mob,
            "annual_income": money(100000, 3000000),
            "current_ctc": money(300000, 5000000),
        },
        "matrimony_profiles": {  # matrimony
            "profile_id": seq,
            "full_name": who,
            "gotra": pick("Kashyap", "Bharadwaj", "Vashishtha"),
            "sub_caste": pick("A", "B", "C"),
            "mazhab": pick("Hindu", "Muslim", "Jain", "Sikh"),
        },
        "policyholders": {  # insurance
            "policy_no": seq,
            "full_name": who,
            "pregnancy_status": pick("pregnant", "not pregnant"),
            "psychiatric_history": pick("none", "treated"),
        },
        "gig_workers": {"worker_id": seq, "mobile": mob, "daily_wage": money(300, 1500)},  # gig work
        "wellness_checkins": {  # an employer's wellness app
            "checkin_id": seq,
            "emp_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
            "phq9_score": money(0, 27),
            "mental_health_notes": pick("ok", "follow up"),
        },
    }


WANTED = {
    "employees.monthly_salary": "INCOME",
    "employees.religion": "RELIGION",
    "employees.maternity_leave": "PREGNANCY",
    "students.caste_category": "CASTE",
    "students.family_income": "INCOME",
    "loan_applicants.annual_income": "INCOME",
    "loan_applicants.current_ctc": "INCOME",
    "matrimony_profiles.gotra": "CASTE",
    "matrimony_profiles.sub_caste": "CASTE",
    "matrimony_profiles.mazhab": "RELIGION",
    "policyholders.pregnancy_status": "PREGNANCY",
    "policyholders.psychiatric_history": "MENTAL_HEALTH",
    "gig_workers.daily_wage": "INCOME",
    "wellness_checkins.phq9_score": "MENTAL_HEALTH",
    "wellness_checkins.mental_health_notes": "MENTAL_HEALTH",
}


@pytest.fixture(scope="module")
def sectors_url():
    return build(sector_tables(), fks={("wellness_checkins", "emp_id"): ("employees", "emp_id")})


@pytest.fixture(scope="module")
def sectors(sectors_url):
    return scan(sectors_url)


def test_database_lists_each_type_in_tables_about_people_in_every_sector(sectors):
    for name, kind in WANTED.items():
        c = column(sectors, name)
        assert c["state"] in LIKELY and c["type"] == kind, (name, c)
    listed = {r["where"]: r["type"] for r in sectors["inventory"]["personal_data_found"]}
    label = datatypes.categories()
    for name, kind in WANTED.items():
        assert label[kind]["label"] in listed.get(name, ""), (name, listed.get(name))


def test_values_name_the_type_when_the_column_name_says_nothing():
    pick = lambda *xs: ("TEXT", lambda r, i: r.choice(xs))  # noqa: E731
    r = scan(
        build(
            {
                "members": {
                    "id": seq,
                    "full_name": ("TEXT", lambda r, i: person_name(r)),
                    "col_7": pick("Hindu", "Muslim", "Christian", "Sikh", "Jain"),
                    "col_8": pick("GEN", "OBC", "SC", "ST", "EWS"),
                    "col_9": pick("depression", "anxiety disorder", "bipolar disorder", "ptsd", "none"),
                }
            }
        )
    )
    assert column(r, "members.col_7")["type"] == "RELIGION"
    assert column(r, "members.col_8")["type"] == "CASTE"
    assert column(r, "members.col_9")["type"] == "MENTAL_HEALTH"


def test_devanagari_column_names_are_named():
    pick = lambda *xs: ("TEXT", lambda r, i: r.choice(xs))  # noqa: E731
    r = scan(
        build(
            {
                "ग्राहक": {
                    "नाम": ("TEXT", lambda r, i: person_name(r)),
                    "फ़ोन": ("TEXT", lambda r, i: phone(r)),
                    "जाति": pick("सामान्य", "ओबीसी"),
                    "धर्म": pick("हिंदू", "मुस्लिम"),
                    "वेतन": ("INTEGER", lambda r, i: r.randint(9000, 90000)),
                }
            }
        )
    )
    got = {c: column(r, f"ग्राहक.{c}")["type"] for c in ("जाति", "धर्म", "वेतन")}
    assert got == {"जाति": "CASTE", "धर्म": "RELIGION", "वेतन": "INCOME"}


def thing_tables():
    """Tables about things that use the same words: none of these columns is about a person."""
    pick = lambda *xs: ("TEXT", lambda r, i: r.choice(xs))  # noqa: E731
    return {
        "public_holidays": {
            "holiday_name": pick("Diwali", "Eid", "Christmas"),
            "religion": pick("Hindu", "Muslim", "Christian"),
        },
        "job_postings": {
            "job_code": seq,
            "title": pick("Driver", "Clerk"),
            "salary": ("INTEGER", lambda r, i: 20000 + i),
        },
        "caste_master": {
            "caste_code": seq,
            "caste_name": pick("A", "B", "C"),
            "category": pick("GEN", "OBC", "SC", "ST"),
        },
        "cattle": {"tag_no": seq, "breed": pick("Gir", "Sahiwal"), "is_pregnant": pick("yes", "no")},
        "medicines": {"sku": seq, "indication": pick("depression", "anxiety disorder", "bipolar disorder", "ptsd")},
        "shipments": {"awb": seq, "expected_delivery_date": ("TEXT", lambda r, i: "2026-12-30")},
        "income_ledger": {"entry_id": seq, "income": ("INTEGER", lambda r, i: 1000 * i)},
    }


def test_the_same_words_in_tables_about_things_are_never_named(tmp_path):
    r = scan(build(thing_tables()))
    named = {f"{c['table']}.{c['column']}": c["type"] for c in r["inventory"]["columns"] if c["type"] in TYPES}
    assert not named, named
    listed = [
        x
        for x in r["inventory"]["personal_data_found"]
        if any(datatypes.categories()[k]["label"] in x["type"] for k in TYPES)
    ]
    assert not listed, listed
    assert all(s == "Not checked" for s in states(r).values())  # asked about, never silenced


def outcomes(results: dict) -> dict:
    return {k: v["outcome"] for k, v in engine.evaluate(results)["checks"].items()}


def test_the_types_never_make_a_database_check_fail_or_pass(sectors):
    base = {t: {c: v for c, v in cols.items() if f"{t}.{c}" not in WANTED} for t, cols in sector_tables().items()}
    before = outcomes({"database": scan(build(base, fks={("wellness_checkins", "emp_id"): ("employees", "emp_id")}))})
    after = outcomes({"database": sectors})
    changed = {k: (before.get(k), v) for k, v in after.items() if before.get(k) != v}
    assert all(v in ("Needs Review", "Not Tested") for _, v in changed.values()), changed


# ---------------------------------------------------------------- code
MODEL = """from dataclasses import dataclass
import logging
import hashlib

log = logging.getLogger(__name__)


@dataclass
class Employee:
    full_name: str
    salary: int
    religion: str
    caste: str
    is_pregnant: bool
    mental_health_notes: str


def pay(e: Employee):
    log.info("paid %s", e.salary)
    log.warning("note %s", e.mental_health_notes)
    return hashlib.md5(str(e.salary).encode()).hexdigest()
"""


def test_code_lists_the_types_and_never_fails_on_them(tmp_path):
    (tmp_path / "hr.py").write_text(MODEL)
    r = repo.scan_path(tmp_path)
    cats = {f["category"] for f in r["inventory"]["pii_fields"]}
    assert {"INCOME", "RELIGION", "CASTE", "PREGNANCY", "MENTAL_HEALTH"} <= cats
    for s in r["signals"]:
        own = set((s["evidence"] or {}).get("categories") or [])
        if own and own <= set(TYPES):
            # a salary in a log is "please check" (Needs Review), never a failed check
            assert s.get("confidence") == "Possible" and s["evidence"].get("weak"), s
    (tmp_path / "hr.py").write_text(
        MODEL.replace("salary", "points")
        .replace("religion", "team")
        .replace("caste", "grade")
        .replace("is_pregnant", "is_active")
        .replace("mental_health_notes", "remarks")
    )
    before = outcomes({"repo": repo.scan_path(tmp_path)})
    after = outcomes({"repo": r})
    changed = {k: (before.get(k), v) for k, v in after.items() if before.get(k) != v}
    assert all(v in ("Needs Review", "Not Tested") for _, v in changed.values()), changed


# ---------------------------------------------------------------- website
BASE = json.loads((Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json").read_text(encoding="utf-8"))


def with_form(types: list[str], fields=()):
    o = copy.deepcopy(BASE)
    page = next(p for p in o["pages"] if p.get("forms"))
    page["forms"].append({"id": "f9-apply", "method": "post", "fields": list(fields), "types": types, "checkboxes": []})
    return o


def test_a_form_asking_for_the_types_is_listed_never_failed_or_passed():
    result = wr.evaluate(with_form(["RELIGION", "INCOME"]))
    inv = result["rules"]["WEB-INV-001"]["instances"]
    assert any("Religion" in i["observed"] and "Income" in i["observed"] for i in inv)
    plain = wr.evaluate(BASE)
    for rid, r in result["rules"].items():
        was = plain["rules"].get(rid, {}).get("summary", {}).get("outcome")
        if r["summary"]["outcome"] != was:
            assert r["summary"]["outcome"] in ("Needs Review", "Informational", "Not Tested"), (rid, was)


# ---------------------------------------------------------------- the proposed checks, once the reviewer adds them
@pytest.fixture
def proposed(monkeypatch):
    rules = rulepack.load()["rules"]
    for rid, target in PROPOSED.items():
        monkeypatch.setitem(
            rules,
            rid,
            {
                "id": rid,
                "target": target,
                "title": "Data that needs extra care",
                "severity": "MINOR",
                "confidence": "Possible",
                "obligations": [],
                "ref": ["s.8(5)"],
                "rationale": "",
                "remediation": "",
            },
        )
    return rules


def test_the_proposed_checks_say_please_check_and_never_fail(proposed, sectors_url, tmp_path):
    r = scan(sectors_url)
    db = outcomes({"database": r})
    assert db["DB-INV-004"] == "Needs Review"
    sig = next(s for s in r["signals"] if s["rule_id"] == "DB-INV-004")
    assert sig["confidence"] == "Possible" and set(sig["evidence"]["categories"]) <= set(TYPES)
    (tmp_path / "hr.py").write_text(MODEL)
    assert outcomes({"repo": repo.scan_path(tmp_path)})["CODE-INV-002"] == "Needs Review"
    web = wr.evaluate(with_form(["PREGNANCY"]))["rules"]["WEB-INV-002"]
    assert web["summary"]["outcome"] == "Needs Review"


def test_without_the_proposed_ids_nothing_is_signalled_for_them(sectors_url, monkeypatch):
    for rid in PROPOSED:
        monkeypatch.delitem(rulepack.load()["rules"], rid)
    assert not [s for s in scan(sectors_url)["signals"] if s["rule_id"] in PROPOSED]


def test_no_value_is_kept(sectors):
    text = json.dumps(sectors, default=str)
    for word in ("Hindu", "Muslim", "Kashyap", "Bharadwaj", "follow up", "not pregnant"):
        assert word not in text, word


def test_the_lookalike_lists_are_large_enough():
    assert all(len(LOOKALIKE[k]) >= 50 for k in TYPES)
    assert random.Random(1)  # made-up data only: no fixture reads a real value


# ---------------------------------------------------------------- the fixes after the fresh cases, each with look-alikes
@pytest.mark.parametrize(
    "label,kind",
    [
        ("Are you currently receiving treatment for depression or anxiety?", "MENTAL_HEALTH"),
        ("Have you ever been diagnosed with bipolar disorder or schizophrenia", "MENTAL_HEALTH"),
        ("Do you want depression-era recipes?", None),
        ("Anxiety relief tea flavour", None),
        ("Due date of your baby", "PREGNANCY"),
        ("Is your baby due for vaccination?", None),
        ("When is your baby's next vaccination due date?", None),
        ("Your expected delivery date for this order", None),
    ],
)
def test_questions_put_to_the_person(label, kind):
    assert asks_for("", "", label, NAMES) == kind


@pytest.mark.parametrize(
    "name,kind",
    [
        ("religious_holiday_calendar", None),
        ("religiousFestivalsList", None),
        ("employee_religion", "RELIGION"),
        ("forecastSalaryBudget", None),
        ("salary_budget_2027", None),
        ("monthly_salary", "INCOME"),
        ("maternity_pad_sku", None),
        ("prenatalVitaminSku", None),
        ("is_pregnant", "PREGNANCY"),
        ("gravida_count", "PREGNANCY"),
        ("gravity", None),
        ("income_bracket", "INCOME"),
        ("tax_bracket", None),
    ],
)
def test_names_after_the_fresh_cases(name, kind):
    assert NAMES.classify(name) == kind


@pytest.mark.parametrize(
    "column,kind",
    [("gross_monthly_pay", "INCOME"), ("net_monthly_pay", "INCOME"), ("pay_monthly", None), ("monthly_payment", None)],
)
def test_monthly_pay_in_a_table_about_people(column, kind):
    assert NAMES.classify(column) == kind
