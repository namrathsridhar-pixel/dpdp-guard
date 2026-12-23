"""Stage A of feat/more-checks: 30 fresh cases, written after the build with names not used while building.

Each expectation is what a careful person would say, not what the code does. Databases, code and form labels; jobs,
lending, matrimony, telecom, film, pharmacy, temples, clinics and schools. Made-up values only."""

import pytest
from every_column_helpers import build, column, person_name, phone, scan

from dpdp_guard import datatypes
from dpdp_guard.scanners import repo
from dpdp_guard.scanners.website import asks_for

TYPES = {"CASTE", "RELIGION", "INCOME", "PREGNANCY", "MENTAL_HEALTH"}
NAMES = datatypes.ColumnClassifier()
seq = ("INTEGER", lambda r, i: i + 1)
who = ("TEXT", lambda r, i: person_name(r))
mob = ("TEXT", lambda r, i: phone(r))


def pick(*xs):
    return ("TEXT", lambda r, i: r.choice(xs))


def num(lo, hi):
    return ("INTEGER", lambda r, i: r.randint(lo, hi))


# database: (tables, column, expected type or None for "not one of the five")
DB = {
    "telecom-religion": (
        {"subscribers": {"id": seq, "full_name": who, "subscriber_religion": pick("Hindu", "Sikh")}},
        "subscribers.subscriber_religion",
        {"RELIGION"},
    ),
    "temple-donor-faith": (
        {"donors": {"id": seq, "donor_name": who, "mobile": mob, "faith": pick("Hindu", "Jain")}},
        "donors.faith",
        {"RELIGION"},
    ),
    "scholarship-category": (
        {"applicants": {"id": seq, "full_name": who, "category_code": pick("GEN", "OBC", "SC", "ST", "EWS")}},
        "applicants.category_code",
        {"CASTE"},
    ),
    "clinic-gravida": (
        {"anc_patients": {"id": seq, "patient_name": who, "mobile": mob, "gravida": num(1, 5)}},
        "anc_patients.gravida",
        {"PREGNANCY"},
    ),
    "hr-gross-monthly-pay": (
        {
            "staff": {
                "id": seq,
                "emp_name": who,
                "email": ("TEXT", lambda r, i: f"s{i}@mail.example.in"),
                "gross_monthly_pay": num(20000, 90000),
            }
        },
        "staff.gross_monthly_pay",
        {"INCOME"},
    ),
    "lender-net-income": (
        {"borrowers": {"id": seq, "full_name": who, "net_monthly_income": num(20000, 90000)}},
        "borrowers.net_monthly_income",
        {"INCOME"},
    ),
    "counselling-diagnosis": (
        {"clients": {"id": seq, "client_name": who, "diagnosis_code": pick("F32.1", "F41.1", "F43.1")}},
        "clients.diagnosis_code",
        {"HEALTH", "MENTAL_HEALTH"},
    ),
    "pay-grades-table": (
        {"salary_grades": {"grade": pick("A", "B"), "min_pay": num(10, 20), "max_pay": num(30, 40)}},
        "salary_grades.min_pay",
        None,
    ),
    "festival-calendar": (
        {
            "religious_festivals": {
                "festival": pick("Holi", "Eid"),
                "religion": pick("Hindu", "Muslim", "Christian"),
                "month": num(1, 12),
            }
        },
        "religious_festivals.religion",
        None,
    ),
    "drug-catalogue": (
        {
            "drug_catalogue": {
                "brand": pick("X", "Y"),
                "indication": pick("schizophrenia", "bipolar disorder", "depression", "ptsd"),
            }
        },
        "drug_catalogue.indication",
        None,
    ),
    "vehicle-cycles": (
        {"vehicle_service": {"vehicle_no": seq, "cycle_count": num(1, 9), "last_service_date": pick("2026-01-01")}},
        "vehicle_service.cycle_count",
        None,
    ),
}

# code: (identifier, expected type or None)
CODE = {
    "employee-ctc-annual": ("employeeCtcAnnual", "INCOME"),
    "film-crew-size": ("castCrewSize", None),
    "religious-holiday-calendar": ("religiousHolidayCalendar", None),
    "pharmacy-prenatal-vitamin": ("prenatalVitaminSku", None),
    "mental-health-leave": ("mentalHealthLeaveDays", "MENTAL_HEALTH"),
    "income-bracket": ("incomeBracket", "INCOME"),
    "salary-budget-forecast": ("forecastSalaryBudget", None),
    "pregnancy-test-kit": ("pregnancyTestKitSku", None),
}

# form labels: (label, expected type or None)
FORM = {
    "household-income": ("Monthly household income (₹)", "INCOME"),
    "category-list": ("Category: General / OBC / SC / ST", "CASTE"),
    "treatment-question": ("Are you currently receiving treatment for depression or anxiety?", "MENTAL_HEALTH"),
    "delivery-slot": ("Weekly delivery slot", None),
    "faith-community": ("Your faith community (optional)", "RELIGION"),
    "salary-expectations": ("Salary expectations", "INCOME"),
    "caste-certificate": ("Caste certificate upload", "CASTE"),
    "podcast-host": ("Podcast host name", None),
    "course-trimester": ("Trimester (for course fees)", None),
    "religion-of-the-child": ("Religion of the child", "RELIGION"),
    "maternity-due": ("Due date of your baby", "PREGNANCY"),
}


def test_thirty_fresh_cases():
    assert len(DB) + len(CODE) + len(FORM) == 30


@pytest.mark.parametrize("case", sorted(DB))
def test_fresh_database_case(case):
    tables, name, want = DB[case]
    c = column(scan(build(tables)), name)
    got = c["type"] if c["state"] in ("Likely", "Proven") else None
    if want is None:
        assert got not in TYPES, (name, c)
    else:
        assert got in want, (name, c)


@pytest.mark.parametrize("case", sorted(CODE))
def test_fresh_code_case(case, tmp_path):
    ident, want = CODE[case]
    (tmp_path / "m.js").write_text(f"export function f(row) {{\n  return row.{ident};\n}}\n")
    found = {f["category"] for f in repo.scan_path(tmp_path)["inventory"]["pii_fields"]} & TYPES
    assert found == ({want} if want else set()), (ident, found)


@pytest.mark.parametrize("case", sorted(FORM))
def test_fresh_form_case(case):
    label, want = FORM[case]
    got = asks_for("", "", label, NAMES)
    if want is None:
        assert got not in TYPES, (label, got)
    else:
        assert got == want, (label, got)
