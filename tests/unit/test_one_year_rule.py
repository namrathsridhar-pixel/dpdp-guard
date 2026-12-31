"""Rule 8(3): personal data and logs are kept for at least one year. The scanner never advises to delete earlier, and
never fails anybody because of this. Made-up data only."""

import csv
import importlib
import io
import sqlite3
from datetime import date, timedelta

import pytest
from starlette.testclient import TestClient

from dpdp_guard import declared, findings, places, policy, register, report

RULE = "DB-RET-002"
HINT = (
    "Shorter than one year. Rule 8(3) asks you to keep personal data and logs for at least one year for the purposes in the "
    "Seventh Schedule. Ask your lawyer before you delete earlier."
)
YOUNG = "These rows are older than your own limit of {} days, but younger than one year. Rule 8(3) may ask you to keep them."


def ago(months):
    return (date.today() - timedelta(days=round(months * 30.44))).isoformat()


def shop(path, months, more=()):
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE customers(id INTEGER PRIMARY KEY, email TEXT, created_at DATE)")
        ages = [months] * 12 + [0.2] * 8
        c.executemany(
            "INSERT INTO customers VALUES (?,?,?)", [(i, f"p{i}@example.org", ago(m)) for i, m in enumerate(ages)]
        )
        for table, m in more:
            c.execute(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, email TEXT, created_at DATE)")
            c.executemany(f"INSERT INTO {table} VALUES (?,?,?)", [(i, f"q{i}@example.org", ago(m)) for i in range(9)])
    return f"sqlite:///{path}"


def scan(path, months, days, more=()):
    limits = {"retention_days": days if isinstance(days, dict) else {"EMAIL": days}} if days else {}
    return report.run_scan(db_url=shop(path, months, more), db_policy=limits)


def check(rep):
    return rep["checks"][RULE]


def everything_said(rep):
    found = [f for f in rep["findings"] if f["rule_id"] == RULE]
    way = places.fixes({"lead": RULE, "types": [], "findings": found})
    return found, " ".join(s for w in way for s in w["steps"]) + " ".join(f["remediation"] for f in found)


# ---------------------------------------------------------------- the scan
def test_90_days_with_rows_of_8_months_asks_and_never_advises_to_delete(tmp_path):
    rep = scan(tmp_path / "a.db", 8, 90)
    found, told = everything_said(rep)
    assert check(rep)["outcome"] == "Needs Review" and YOUNG.format(90) in check(rep)["evidence"][0]
    assert "12 rows in customers" in check(rep)["evidence"][0] and found[0]["evidence"]["why"] == YOUNG.format(90)
    assert "Delete these rows" not in told and "Erase" not in told and "Do not delete them yet" in told


def test_90_days_with_rows_of_14_months_is_told_as_before(tmp_path):
    rep = scan(tmp_path / "a.db", 14, 90)
    _, told = everything_said(rep)
    assert check(rep)["outcome"] == "Needs Review" and "younger than one year" not in str(check(rep))
    assert "12 rows in customers are older than the declared retention of 90 days" in check(rep)["evidence"][0]
    assert "Delete these rows" in told


@pytest.mark.parametrize("months, days, says", [(14, 365, "older than the declared"), (8, 365, ""), (40, 1095, "older than the declared"), (14, 1095, "")])  # fmt: skip
def test_limits_of_a_year_and_more_stay_as_they_were(tmp_path, months, days, says):
    c = check(scan(tmp_path / "a.db", months, days))
    assert c["outcome"] == ("Needs Review" if says else "Passed") and says in c["evidence"][0]
    assert "one year" not in str(c)


def test_without_a_limit_nothing_is_said_about_age(tmp_path):
    rep = scan(tmp_path / "a.db", 14, 0)
    assert check(rep)["outcome"] in ("Not Tested", "Not Applicable") and not everything_said(rep)[0]


def test_one_table_with_old_rows_keeps_the_advice_of_before(tmp_path):
    """Each table keeps its own words. The check as a whole speaks about the rows that are older than one year."""
    rep = scan(tmp_path / "a.db", 8, 90, more=[("archive_people", 30)])
    found, _ = everything_said(rep)
    young = {f["evidence"]["table"]: bool(f["evidence"].get("under_a_year")) for f in found}
    assert young == {"customers": True, "archive_people": False} and not check(rep).get("under_a_year")
    assert found[0]["evidence"]["table"] == "archive_people"


@pytest.mark.parametrize("months, young", [(8, True), (14, False)])
def test_a_file_is_told_the_same(tmp_path, months, young):
    lines = [f"p{i}@example.org,{ago(months if i < 12 else 0.2)}" for i in range(20)]
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "orders.csv").write_text("\n".join(["email,created_at", *lines]) + "\n", encoding="utf-8")
    rep = report.run_scan(files=(str(tmp_path / "in"), "Office"), db_policy={"retention_days": {"EMAIL": 90}})
    found, told = everything_said(rep)
    assert check(rep)["outcome"] == "Needs Review" and (YOUNG.format(90) in str(check(rep)["evidence"])) is young
    assert ("Delete these rows" in told) is not young


# ---------------------------------------------------------------- what counts as shorter than one year
@pytest.mark.parametrize(
    "text, short",
    [("90 days", True), ("364 days", True), ("365 days", False), ("11 months", True), ("12 months", False), ("1 year", False),
     ("51 weeks", True), ("53 weeks", False), ("3 years after the last order", False), ("6 months after the order", True),
     ("", False), ("as long as needed", False), ("ninety", False), ("0 days", False), (None, False)],
)  # fmt: skip
def test_shorter_than_one_year(text, short):
    assert declared.under_a_year(text) is short


# ---------------------------------------------------------------- the pages, the export and the PDF
@pytest.fixture
def client(tmp_path, monkeypatch):
    from dpdp_guard import app as app_mod
    from dpdp_guard import storage

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    importlib.reload(storage)
    importlib.reload(app_mod)
    yield TestClient(app_mod.app, base_url="http://127.0.0.1", follow_redirects=False)
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def put(client, retention, category="EMAIL"):
    form = {"category": category, "purpose": "Orders", "basis": "Consent (s.6)", "retention": retention}
    return client.post("/register", data=form)


def test_the_register_says_it_beside_the_field_and_saves(client):
    assert put(client, "90 days").status_code == 303 and put(client, "3 years", "PHONE").status_code == 303
    page = client.get("/records/register").text
    labels = {k: v for k, v, _ in register.options([])}
    row = lambda key: page[page.index(f"<td><b>{labels[key]}</b>") :].split("</tr>")[0]
    assert HINT in row("EMAIL") and HINT not in row("PHONE")
    forms = page.split('name="retention"')[1:]
    shown = [("data-short hidden" not in f.split("</div></div>")[0]) for f in forms if "data-short" in f]
    assert len(shown) == len(forms) and shown.count(True) == 1  # the form of the e-mail entry only


def test_the_export_and_the_questionnaire_say_it_too(client):
    put(client, "90 days")
    put(client, "3 years", "PHONE")
    rows = list(csv.reader(io.StringIO(client.get("/register/export.csv").text.lstrip("\ufeff"))))
    assert [r[-1] for r in rows[1:]] in ([HINT, ""], ["", HINT])
    page = client.get("/records/policies?step=retention").text
    assert page.count(HINT) == 1


def test_the_report_the_pdf_and_the_files_never_advise_to_delete(client, tmp_path):
    from dpdp_guard import storage

    rep = scan(tmp_path / "s.db", 8, 90)
    storage.create_scan("a123456789", "", "", "shop", scan_type="org")
    storage.update_scan("a123456789", status="done", report=rep)
    base = "/scan/a123456789"
    pages = [client.get(base + x) for x in ("", f"/finding/{RULE}", "/findings.csv", "/print", "/report.html")]
    texts = [p.text for p in pages if p.status_code == 200] + [report.render_html(rep, printable=True)]
    assert len(texts) >= 4
    for t in texts:
        assert "Delete these rows" not in t and "Erase or anonymise rows" not in t
    assert sum("younger than one year" in t for t in texts) >= 3


def test_a_no_about_deletion_is_not_failed_because_of_the_year():
    kept = {"erase_when_done": "No", "keep_logs": "Yes", "erase_after_minimum": "Yes"}
    c = next(c for c in policy.checks({"retention": kept}) if c["rule_id"] == "POL-012")
    assert c["outcome"] == "Needs Review" and "Rule 8(3)" in str(c["evidence"])


def test_the_words_for_young_rows_are_in_the_list_of_words():
    w = findings.words()["rules"][RULE]["under_a_year"]
    assert "Delete these rows" not in str(w) and "Do not delete them yet" in w["fix"]
