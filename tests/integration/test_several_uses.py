"""One type of data with several uses: "Phone number" for invoices (8 years) and for advertising (90 days). Each use is one
entry of the register. A scan cannot know which use a row belongs to, and no result gets better because a use was added.
Made-up data only."""

import csv
import html
import io
import json
import re
import sqlite3
from datetime import date, timedelta

import pytest

from dpdp_guard import demo, demo_data, findings, places, policy, register, report

RULE = "DB-RET-002"
LONGEST = "Checked against the longest of your 2 limits: 8 years, for invoices."
CANNOT = "A scan cannot know which use a row belongs to."
TWICE = "You already recorded this purpose for Phone number. Write another purpose, or change that entry."
WHICH = "Is this a change, or another use?"


def use(purpose, retention, category="PHONE", **more):
    return {"category": category, "purpose": purpose, "basis": "Consent (s.6)", "retention": retention, **more}


INVOICES, ADS = use("Invoices", "8 years", shared_with="Tally"), use("Advertising", "90 days", shared_with="WebEngage")


@pytest.fixture
def client(tmp_path, monkeypatch):
    import importlib

    from starlette.testclient import TestClient

    from dpdp_guard import app as app_mod
    from dpdp_guard import storage

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    importlib.reload(storage)
    importlib.reload(app_mod)
    yield TestClient(app_mod.app, base_url="http://127.0.0.1", follow_redirects=False), storage
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def shown(page):
    """The page without its scripts, whose texts are always there."""
    return re.sub(r"<script.*?</script>", "", page.text, flags=re.S)


def both(c):
    assert c.post("/register", data=INVOICES).status_code == 303
    assert c.post("/register", data={**ADS, "use": "another"}).status_code == 303


def purposes(storage, category="PHONE"):
    return sorted(r["purpose"] for r in storage.register_rows() if r["category"] == category)


# ---------------------------------------------------------------- the page
def test_a_second_entry_is_asked_about_and_then_saved_as_another_use(client):
    c, storage = client
    c.post("/register", data=INVOICES)
    page = c.post("/register", data=ADS)
    assert page.status_code == 200 and WHICH in shown(page) and purposes(storage) == ["Invoices"]
    form = page.text.split('id="another-use"')[1].split("</form>")[0]
    sent = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', form)}
    assert c.post("/register", data=sent).status_code == 303 and purposes(storage) == ["Advertising", "Invoices"]
    page = c.get("/records/register/entries").text
    assert "2 uses" in page and CANNOT in page and page.count("<td><b>Phone number</b>") == 2


def test_the_same_purpose_twice_is_refused(client):
    c, storage = client
    both(c)
    for purpose in ("Invoices", " invoices ", "INVOICES"):
        page = c.post("/register", data={**INVOICES, "purpose": purpose, "use": "another"})
        assert TWICE in html.unescape(page.text) and purposes(storage) == ["Advertising", "Invoices"]
    ads = next(r for r in storage.register_rows() if r["purpose"] == "Advertising")
    page = c.post("/register", data={**ADS, "purpose": "invoices", "rid": ads["id"]})
    assert TWICE in html.unescape(page.text) and purposes(storage) == ["Advertising", "Invoices"]
    assert c.post("/register", data={**ADS, "retention": "1 year", "rid": ads["id"]}).status_code == 303


def test_another_use_needs_its_own_purpose(client):
    c, storage = client
    c.post("/register", data=INVOICES)
    page = c.post("/register", data={**ADS, "purpose": " ", "use": "another"})
    assert "Write the purpose of this other use." in page.text and purposes(storage) == ["Invoices"]


def test_with_two_uses_the_page_asks_which_one_is_changed(client):
    c, storage = client
    both(c)
    page = shown(c.post("/register", data=use("Delivery", "1 year")))
    ids = re.findall(r'name="change" value="(\w+)"', page)
    assert WHICH in page and sorted(ids) == sorted(r["id"] for r in storage.register_rows())
    page = c.post("/register", data={**use("Delivery", "1 year"), "change": ids[0]}).text
    assert f'name="rid" value="{ids[0]}"' in page and 'value="Delivery"' in page


def test_removing_one_use_keeps_the_other(client):
    c, storage = client
    both(c)
    ads = next(r for r in storage.register_rows() if r["purpose"] == "Advertising")
    c.post(f"/register/{ads['id']}/delete")
    assert purposes(storage) == ["Invoices"]
    text = c.get("/records/register/entries").text
    assert "Advertising" in text.split('id="history"')[1] and CANNOT not in text


def test_one_use_is_shown_as_before(client):
    c, _ = client
    c.post("/register", data=INVOICES)
    page = c.get("/records/register/entries").text
    assert "2 uses" not in page and CANNOT not in page and "1 of 1" in page


# ---------------------------------------------------------------- import and export
def read(c, *rows):
    text = "Category,Purpose,Legal basis,Retention\n" + "\n".join(rows) + "\n"
    return c.post("/register/import", files={"file": ("r.csv", text.encode(), "text/csv")})


def save(c, page, **answers):
    form = page.text.split('action="/register/import/save"')[1].split("</form>")[0]
    hidden = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', form)}
    return c.post("/register/import/save", data={**hidden, **answers})


def test_a_file_with_two_uses_of_one_type_is_read(client):
    c, storage = client
    page = read(
        c, "Phone,Invoices,Consent (s.6),8 years", "Phone,Advertising,Consent (s.6),90 days", "Phone,invoices,,1 year"
    )
    assert "2 new, 0 changed" in page.text and "is in the file twice. Only the first row was read" in html.unescape(
        page.text
    )
    assert save(c, page).status_code == 303 and purposes(storage) == ["Advertising", "Invoices"]
    again = read(c, "Phone,Invoices,Consent (s.6),8 years", "Phone,Advertising,Consent (s.6),1 year")
    assert "0 new, 1 changed, 1 unchanged" in again.text and WHICH not in shown(again)
    save(c, again)
    kept = {r["purpose"]: r["retention"] for r in storage.register_rows()}
    assert kept == {"Invoices": "8 years", "Advertising": "1 year"}


def test_one_entry_and_one_row_with_another_purpose_is_a_question(client):
    c, storage = client
    c.post("/register", data=INVOICES)
    page = read(c, "Phone,Advertising,Consent (s.6),90 days")
    assert WHICH in shown(page) and purposes(storage) == ["Invoices"]
    radios = re.findall(r'<input type="radio" name="use_0" value="(\w+)"([^>]*)>', page.text)
    entry = storage.register_rows()[0]["id"]
    assert [v for v, _ in radios] == [entry, "another", "leave"]
    assert all("required" in more and "checked" not in more for _, more in radios)  # nothing is chosen for the person
    save(c, page, use_0="leave")
    assert purposes(storage) == ["Invoices"]
    save(c, page, use_0="another")
    assert purposes(storage) == ["Advertising", "Invoices"] and storage.register_rows()[0]["retention"] == "90 days"


def test_the_answer_a_change_changes_only_that_entry(client):
    c, storage = client
    both(c)
    page = read(c, "Phone,Delivery,Consent (s.6),2 years")
    ads = next(r for r in storage.register_rows() if r["purpose"] == "Advertising")
    save(c, page, use_0=ads["id"])
    rows = {r["purpose"]: r for r in storage.register_rows()}
    assert sorted(rows) == ["Delivery", "Invoices"] and rows["Delivery"]["id"] == ads["id"]
    assert rows["Delivery"]["shared_with"] == "WebEngage"  # the file did not name it


def test_a_row_without_a_purpose_never_picks_a_use_by_itself(client):
    c, storage = client
    both(c)
    page = read(c, "Phone,,,5 years")
    assert (
        WHICH not in shown(page)
        and "Which entry does this row change?" in page.text
        and 'value="another"' not in page.text
    )
    save(c, page, use_0="another")
    assert sorted(r["retention"] for r in storage.register_rows()) == ["8 years", "90 days"]


def test_a_use_added_meanwhile_is_not_written_over(client):
    c, storage = client
    c.post("/register", data=INVOICES)
    page = read(c, "Phone,Advertising,Consent (s.6),1 year")
    c.post("/register", data={**ADS, "use": "another"})
    assert save(c, page, use_0="another").status_code == 409
    assert {r["purpose"]: r["retention"] for r in storage.register_rows()}["Advertising"] == "90 days"


def test_the_export_holds_every_use_and_comes_back_unchanged(client):
    c, _ = client
    both(c)
    text = c.get("/register/export.csv").content.decode("utf-8-sig")
    assert [r[1] for r in csv.reader(io.StringIO(text))][1:] == ["Advertising", "Invoices"]
    page = c.post("/register/import", files={"file": ("r.csv", text.encode(), "text/csv")})
    assert "0 new, 0 changed, 2 unchanged" in page.text


# ---------------------------------------------------------------- what a scan compares
def found(*types):
    fields = [{"category": t, "files": ["app.py"]} for t in types]
    return {"meta": {"scan_type": "org"}, "inventory": {"repo": {"pii_fields": fields, "sdks": []}}}


def outcome(rows, rid, *types):
    return next(c for c in register.compare(found(*types), rows) if c["rule_id"] == rid)


def test_a_type_without_an_entry_is_still_found_but_not_declared():
    assert outcome([INVOICES, ADS], "REG-001", "PHONE")["state"] == "done"
    c = outcome([INVOICES, ADS], "REG-001", "PHONE", "EMAIL")
    assert c["state"] == "fix" and "Email" in c["evidence"][0] and len(c["evidence"]) == 1


def test_every_use_must_be_complete():
    full = [{**use("Invoices", "8 years"), "id": "a"}, {**use("Advertising", "2 years"), "id": "b"}]
    assert outcome(full, "REG-002", "PHONE")["state"] == "done"
    c = outcome([full[0], {**full[1], "retention": ""}], "REG-002", "PHONE")
    assert c["state"] == "fix" and "Phone number (Advertising): missing retention" in c["evidence"][0]


def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


def scan(tmp_path, rows, *ages, name="s.db"):
    path = tmp_path / name
    if not path.exists():
        with sqlite3.connect(path) as c:
            c.execute("CREATE TABLE customers(id INTEGER PRIMARY KEY, phone TEXT, created_at DATE)")
            data = [(i, f"98{i:08d}", ago(ages[i % len(ages)])) for i in range(20)]
            c.executemany("INSERT INTO customers VALUES (?,?,?)", data)
    limits = {"retention_days": policy.declared_retention(rows), "retention_uses": policy.uses_with_limits(rows)}
    rep = report.run_scan(db_url=f"sqlite:///{path}", db_policy=limits)
    return rep, rep["checks"][RULE]


def advice(rep):
    f = [f for f in rep["findings"] if f["rule_id"] == RULE]
    return " ".join(s for w in places.fixes({"lead": RULE, "types": [], "findings": f}) for s in w["steps"])


def test_rows_older_than_the_longest_limit_name_it(tmp_path):
    rep, check = scan(tmp_path, [INVOICES, ADS], 3400, 10)
    assert check["outcome"] == "Needs Review" and LONGEST in str(check["evidence"]) and CANNOT in str(check["evidence"])
    assert "10 rows in customers" in check["evidence"][0] and "Delete these rows" in advice(rep)


def test_a_second_use_with_a_longer_limit_makes_no_result_better(tmp_path):
    _, before = scan(tmp_path, [ADS], 800, 10)
    rep, after = scan(tmp_path, [ADS, INVOICES], 800, 10)
    assert before["outcome"] == after["outcome"] == "Needs Review"
    said = str(after["evidence"])
    assert LONGEST in said and CANNOT in said and "90 days, for advertising" in said
    assert "Delete these rows" not in advice(rep) and "which use" in advice(rep)


def test_young_rows_over_the_shorter_limit_are_told_about_the_year(tmp_path):
    rep, check = scan(tmp_path, [ADS, INVOICES], 200, 10)
    assert check["outcome"] == "Needs Review" and "Rule 8(3) may ask you to keep them" in str(check["evidence"])
    assert "Do not delete them yet" in advice(rep)


def test_rows_inside_every_limit_pass_and_name_the_longest(tmp_path):
    _, check = scan(tmp_path, [ADS, INVOICES], 20, 10)
    assert check["outcome"] == "Passed" and LONGEST in str(check["evidence"])


def test_a_use_without_a_limit_that_can_be_checked_never_passes(tmp_path):
    """ "Until withdrawn" alone is not checked. The second use with 8 years must not turn that into a pass."""
    open_end = use("Advertising", "until withdrawn")
    _, before = scan(tmp_path, [open_end], 20, 10)
    _, after = scan(tmp_path, [open_end, INVOICES], 20, 10)
    assert before["outcome"] == after["outcome"] == "Not Tested" and "until withdrawn" not in str(after["evidence"])


def test_the_words_exist():
    assert "which use" in findings.words()["rules"][RULE]["several_uses"]["fix"]


def test_the_questionnaire_and_the_scan_get_both_uses(client):
    c, storage = client
    both(c)
    p = policy.database_policy({"settings": {}})
    assert p["retention_days"] == {"PHONE": 2920} and [u["said"] for u in p["retention_uses"]["PHONE"]] == [
        "8 years",
        "90 days",
    ]
    text = html.unescape(c.get("/records/policies?step=retention").text)
    assert "Phone number (Invoices): 8 years" in text and "Phone number (Advertising): 90 days" in text
    assert p["declared"] == ["PHONE"]


# ---------------------------------------------------------------- own types, demo data, history
def test_an_own_type_with_two_uses_is_removed_or_kept_as_a_whole(client):
    c, storage = client
    new = {"new_type": "1", "type_name": "Loan reference", "type_search": "no", **use("Repayments", "5 years", "")}
    assert c.post("/register", data=new).status_code == 303
    key = storage.custom_types()[0]["key"]
    assert c.post("/register", data={**use("Reminders", "1 year", key), "use": "another"}).status_code == 303
    page = c.get("/records/register/entries").text
    dialog = page[page.index('id="p-del-') :].split("</dialog>")[0]
    assert (
        "Repayments" in dialog and "Reminders" in dialog and "Its 2 entries in the register are removed too." in dialog
    )
    seen, tid = re.search(r'name="seen" value="(\w+)"', dialog)[1], storage.custom_types()[0]["id"]
    assert c.post(f"/register/types/{tid}/delete", data={"keep": "1", "seen": seen}).status_code == 303
    assert purposes(storage, "TEXT:Loan reference") == ["Reminders", "Repayments"]
    assert c.get("/records/register/entries").text.count("<td><b>Loan reference</b>") == 2


@pytest.mark.parametrize("way", ["register", "scenario"])
def test_the_demo_gives_every_use_back(client, way):
    from dpdp_guard import scenarios

    c, storage = client
    c.post("/register", data=use("Invoices", "8 years", "EMAIL"))
    c.post("/register", data={**use("Advertising", "90 days", "EMAIL"), "use": "another"})
    was = sorted(storage.register_rows(), key=lambda r: r["id"])
    if way == "register":
        demo.load_demo_data("register", "local", replace=True)
    else:
        with storage.together() as conn:
            demo_data.fill(conn, scenarios.register_rows(next(iter(scenarios.SCENARIOS))), {}, "local", "default")
    assert sorted(storage.register_rows(), key=lambda r: r["id"]) != was
    demo_data.remove("local", "default", "register")
    assert sorted(storage.register_rows(), key=lambda r: r["id"]) == was


def test_the_history_says_which_use_was_changed(client):
    c, storage = client
    both(c)
    ads = next(r for r in storage.register_rows() if r["purpose"] == "Advertising")
    c.post("/register", data={**ADS, "retention": "2 years", "rid": ads["id"]})
    past = c.get("/records/register/entries").text.split('id="history"')[1].split("</details>")[0]
    assert "<b>Phone number (Advertising)</b>" in past and json.dumps("90 days")[1:-1] in past
