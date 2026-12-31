"""One list of issues (issues.py, SPEC 4 section 4): what one issue is, and how it lives over several scans. Real scans of
made-up code and a made-up database."""

import json
import random
import sqlite3

import pytest

from dpdp_guard import issues, policy, record, scenarios
from dpdp_guard.report import run_scan

LOG = "import logging\nlog = logging.getLogger(__name__)\n\n"
SAVE = "def save_person(person):\n    log.info('saved %s', person.phone_number)\n\n\n"
SEND = "def send_letter(person):\n    log.info('sent %s', person.aadhaar_number)\n\n\n"


def _entries(reports, **more):
    """[(entry of the record, locations)] of several scans of one system, one day apart."""
    out, where = [], {}
    for n, r in enumerate(reports):
        out.append(record.entry(r) | {"id": f"s{n}", "at": 1000.0 + 86400 * n} | (more.get(f"s{n}") or {}))
        where[f"s{n}"] = issues.locations(r)
    return out, where


def _lives(reports, **more):
    return issues.lives("source:x", *_entries(reports, **more))


@pytest.fixture
def code(tmp_path):
    """A function that scans a repository with these files."""
    n = iter(range(100))

    def scan(files: dict, mode="standard"):
        root = tmp_path / str(next(n)) / "repo"
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        return run_scan(repo_url=str(root), mode=mode, allow_local=True)

    return scan


def _logs(lived):
    return sorted((i for i in lived if i["lead"] == "CODE-SEC-002"), key=lambda i: i["first"])


# ---------------------------------------------------------------- code
def test_an_issue_in_code_stays_the_same_when_its_line_moves(code):
    a = code({"app.py": LOG + SAVE + SEND})
    b = code({"app.py": LOG + "\n\nLIMIT = 5\n\n\n" + SEND + SAVE})
    before, after = _logs(_lives([a])), _logs(_lives([a, b]))
    assert len(before) == 2 and {i["id"] for i in before} == {i["id"] for i in after}
    assert {i["life"] for i in after} == {"open"} and {i["first"] for i in after} == {1000.0}
    assert {i["where"] for i in before} != {i["where"] for i in after}  # the page shows where it is now


def test_only_the_repaired_line_is_fixed(code):
    a = code({"app.py": LOG + SAVE + SEND})
    b = code({"app.py": LOG + SAVE.replace("person.phone_number", "person.id") + SEND})
    life = {i["where"]: i["life"] for i in _logs(_lives([a, b]))}
    assert sorted(life.values()) == ["fixed", "open"]


def test_a_new_name_for_the_function_is_no_repair(code):
    a = code({"app.py": LOG + SAVE})
    b = code({"app.py": LOG + SAVE.replace("save_person", "store_person")})
    lived = _logs(_lives([a, b]))
    assert [i["life"] for i in lived] == ["open"] and lived[0]["first"] == 1000.0


def test_a_deleted_file_is_not_a_repair(code):
    a = code({"app.py": LOG + SAVE, "other.py": LOG})
    b = code({"other.py": LOG})
    assert [i["life"] for i in _logs(_lives([a, b]))] == ["gone"]


def test_a_quick_scan_or_one_that_was_cut_short_closes_nothing(code):
    a, clean = code({"app.py": LOG + SAVE}), {"app.py": LOG}
    assert [i["life"] for i in _logs(_lives([a, code(clean, mode="quick")]))] == ["unchecked"]
    cut = code(clean)
    assert [i["life"] for i in _logs(_lives([a, cut], s1={"state": "partial"}))] == ["unchecked"]
    assert [i["life"] for i in _logs(_lives([a, cut]))] == ["fixed"]


def test_a_file_that_was_not_read_closes_nothing(code):
    a, b = code({"app.py": LOG + SAVE}), code({"app.py": LOG})
    entries, where = _entries([a, b])
    where["s1"]["files"] = {"read": [], "unread": ["app.py"], "all": True}
    assert [i["life"] for i in _logs(issues.lives("t", entries, where))] == ["unchecked"]
    where["s1"]["files"] = {"read": [], "unread": [], "all": False}  # too many files to name
    assert [i["life"] for i in _logs(issues.lives("t", entries, where))] == ["unchecked"]


def test_a_scan_from_before_the_files_were_kept_closes_only_what_passed_everywhere(code):
    a, b = code({"app.py": LOG + SAVE + SEND}), code({"app.py": LOG + SAVE})
    entries, where = _entries([a, b])
    where["s1"].pop("files")
    assert sorted(i["life"] for i in _logs(issues.lives("t", entries, where))) == ["open", "unchecked"]


def test_an_issue_that_comes_back_is_the_same_issue(code):
    a, b = code({"app.py": LOG + SAVE}), code({"app.py": LOG})
    lived = _logs(_lives([a, b, a]))
    assert [(i["life"], i["times"]) for i in lived] == [("open", 1)] and lived[0]["id"] == _logs(_lives([a]))[0]["id"]


def test_one_line_that_breaks_two_checks_is_one_issue(code):
    line = (
        LOG
        + "import hashlib\n\n\ndef save(person):\n    log.info(person.phone_number, hashlib.md5(person.phone_number))\n"
    )
    lived = [i for i in _lives([code({"app.py": line})]) if "CODE-SEC-002" in i["rules"]]
    assert len(lived) == 1 and set(lived[0]["rules"]) == {"CODE-SEC-002", "CODE-SEC-004"}


def test_no_line_of_code_and_no_value_is_kept(code):
    number = scenarios.aadhaar_like(random.Random(5))
    secret = "Sun" + "flower" + "9134"
    a = code({"app.py": LOG + SAVE + f'PASSWORD = "{secret}"\nPERSON = "{number}"\n'})
    kept = json.dumps(issues.locations(a))
    assert len(issues.locations(a)["at"]) >= 3
    for hidden in (secret, number, number[-6:], "log.info", "saved %s"):
        assert hidden not in kept


def test_every_open_check_has_a_location(code):
    r = code({"app.py": LOG + SAVE, "models.py": "class Learner:\n    aadhaar_number = Column(String)\n"})
    still = {rid for rid, x in record.entry(r)["results"].items() if x["s"] in record.OPEN}
    assert still and still == {x for at in issues.locations(r)["at"] for x in at["r"]}


# ---------------------------------------------------------------- a database
@pytest.fixture
def database(tmp_path):
    """A function that scans a database with two tables. masked: the tables whose numbers are repaired."""

    def scan(*masked, drop="", mode="standard"):
        path, r = tmp_path / "shop.db", random.Random(3)
        path.unlink(missing_ok=True)
        c = sqlite3.connect(path)
        for table in {"buyers", "sellers"} - {drop}:
            c.execute(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, aadhaar_number TEXT, city TEXT)")
            full = [scenarios.aadhaar_like(r) for _ in range(60)]
            rows = [("XXXXXXXX" + x[-4:] if table in masked else x, "Pune") for x in full]
            c.executemany(f"INSERT INTO {table}(aadhaar_number, city) VALUES(?,?)", rows)
        c.commit()
        c.close()
        return run_scan(db_url=f"sqlite:///{path}", mode=mode)

    return scan


def _numbers(lived):
    return {i["place"]: i["life"] for i in lived if i["lead"] == "DB-SEC-001"}


def test_one_column_is_fixed_while_the_other_stays_open(database):
    a, b = database(), database("buyers")
    assert _numbers(_lives([a])) == {"buyers.aadhaar_number": "open", "sellers.aadhaar_number": "open"}
    assert _numbers(_lives([a, b])) == {"buyers.aadhaar_number": "fixed", "sellers.aadhaar_number": "open"}


def test_a_table_that_is_not_there_any_more_is_never_fixed(database):
    a, b = database(), database(drop="buyers")
    assert _numbers(_lives([a, b]))["buyers.aadhaar_number"] == "gone"
    entries, where = _entries([a, b])
    entries[1]["looked"]["all"] = False  # this account may not see every table
    assert _numbers(issues.lives("t", entries, where))["buyers.aadhaar_number"] == "unchecked"


def test_a_quick_scan_of_a_database_closes_nothing(database):
    assert _numbers(_lives([database(), database("buyers", "sellers", mode="quick")])) == {
        "buyers.aadhaar_number": "unchecked",
        "sellers.aadhaar_number": "unchecked",
    }


def test_a_failure_stays_a_failure_when_a_later_scan_can_only_ask(database):
    lived = _lives([database(), database("buyers", "sellers", mode="quick")])
    assert {
        (i["result"], i["title"].endswith("not masked or encrypted")) for i in lived if "aadhaar" in i["place"]
    } == {("fix", True)}


def test_the_life_of_a_column_agrees_with_the_life_of_the_check(database):
    """Both use the rules of record.py. When a check is fixed for the whole database, so is each of its columns."""
    entries, where = _entries([database(), database("buyers", "sellers")])
    whole = {g["rule_id"]: g["status"] for g in record.gaps(entries)}
    assert whole["DB-SEC-001"] == "fixed"
    assert set(_numbers(issues.lives("t", entries, where)).values()) == {"fixed"}


# ---------------------------------------------------------------- your own records
ROWS = scenarios.register_rows("positive")


def test_a_type_that_is_missing_in_the_records_counts_once_for_all_systems():
    seen = [(n, {"types": {"PAN": ["a.pan"], "CASTE": ["a.caste"]}, "services": {"Mixpanel": "Code"}}) for n in "ABC"]
    rows = [r for r in ROWS if r["category"] != "PAN"]
    out = issues.of_records(rows, scenarios.POLICY["positive"], (), seen)
    assert sorted((i["lead"], i["place"], tuple(i["seen_in"])) for i in out) == [
        ("REG-001", "CASTE", ("A", "B", "C")),
        ("REG-001", "PAN", ("A", "B", "C")),
        ("REG-003", "Mixpanel", ("A", "B", "C")),
    ]


def test_an_empty_register_and_an_empty_profile_are_steps_and_no_issues():
    seen = [("A", {"types": {"PAN": ["a.pan"]}, "services": {}})]
    assert issues.of_records([], {}, (), seen) == []


def test_each_answer_is_one_issue_and_a_topic_that_nobody_began_is_none():
    first = next(q["id"] for q in policy.questions("consent") if q["kind"] == "yn" and not q.get("extra"))
    profile = {"consent": {first: "No"}}
    out = issues.of_records([], profile)
    assert {i["lead"] for i in out} == {"POL-009"}
    assert [i["result"] for i in out].count("fix") == 1 and [i["result"] for i in out].count("review") >= 1
    assert len({i["id"] for i in out}) == len(out)


def test_another_number_in_an_answer_is_the_same_issue():
    ask = lambda days: [
        i["id"] for i in issues.of_records([], {"contacts": {"response_days": days}}) if i["lead"] == "POL-001"
    ]  # noqa: E731,E501
    assert ask(120) == ask(100) != []


# ---------------------------------------------------------------- the numbers
def test_the_numbers_always_name_both_kinds():
    make = lambda *kinds: [{"open": True, "result": k} for k in kinds]  # noqa: E731
    assert issues.count(make(*["fix"] * 9, *["review"] * 8))["words"] == "17 open issues: 9 to fix, 8 need review"
    assert issues.count(make("review"))["words"] == "1 open issue: 0 to fix, 1 needs review"
    assert issues.count([{"open": False, "result": "fix"}])["words"] == "No open issue"
