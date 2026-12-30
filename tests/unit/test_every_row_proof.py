"""A real repair in a large table is "fixed" when every row was searched for exactly what was found there, and nothing was
left (specs/17). The same steps run on real servers in tests/integration/test_every_row_proof_live.py. Made-up data only."""

import base64
import json
import time

import pytest
from repair_helpers import DAY, RULE, Shop
from sqlalchemy import create_engine, text

from dpdp_guard import record
from dpdp_guard.scanners import database, repaired

FIXED = ("fixed", True, "fixed")


@pytest.fixture
def shop(tmp_path):
    return Shop(f"sqlite:///{tmp_path / 'shop.db'}")


def not_fixed(answers):
    status, better, again = answers
    return status in ("open", "unchecked") and not better and again != "fixed"


# ---------------------------------------------------------------- the size of the table changes nothing
@pytest.mark.parametrize("mode", ["standard", "deep"])
@pytest.mark.parametrize("left", [0, 1, 20])
@pytest.mark.parametrize("n", [60, 120, 3000, 60_000])
def test_a_repair_is_fixed_and_one_bad_row_is_not(shop, n, left, mode):
    shop.fill(n)
    shop.scan(mode)
    shop.mask(but=left)
    e = shop.scan(mode)
    if left:
        assert not_fixed(shop.answers()), shop.answers()
        return
    assert shop.answers() == FIXED
    assert e["results"][RULE]["s"] == ("pass" if n < (1000 if mode == "deep" else 100) else "untested")
    (p,) = shop.gap()["proof"]
    assert p == {"table": "dealers", "column": "aadhaar_number", "type": "AADHAAR", "rows": n, "found": 0}
    assert record.changes(shop.history)["s2"]["fixed"].count(RULE) == 1


def test_the_proof_holds_no_value(shop):
    shop.fill(3000)
    shop.scan()
    shop.mask(but=1)
    said = json.dumps({k: v for k, v in shop.scan().items() if k != "rep"})
    with shop.eng.connect() as c:
        values = {v for r in c.exec_driver_sql("SELECT aadhaar_number, full_name FROM dealers") for v in r}
    assert len(values) == 3 and not any(v in said for v in values)


# ---------------------------------------------------------------- one bad value, written in another way
A = "234123412346"  # made up, with a right check digit
FORMS = {
    "plain": A,
    "spaces": "2341 2341 2346",
    "dots": "2341.2341.2346",
    "slashes": "2341/2341/2346",
    "wide": "2341 - 2341 - 2346",
    "word before": f"UID{A}",
    "in a text": f"his number is {A}, please call",
    "after a dash": f"KYC-{A}",
    "Hindi digits": "".join(chr(0x966 + int(c)) for c in A),
    "full width": "".join(chr(0xFF10 + int(c)) for c in A),
    "Base64": base64.b64encode(A.encode()).decode(),
    "Base64 twice": base64.b64encode(base64.b64encode(A.encode())).decode(),
    "hexadecimal": A.encode().hex(),
    "percent": "%".join(["", *(f"{ord(c):02x}" for c in A)]),
    "JSON": json.dumps({"name": "Asha", "aadhaar": A}),
    "JSON, escaped digits": json.dumps({"aadhaar": "".join(chr(0x966 + int(c)) for c in A)}),
}


def test_the_made_up_number_is_one():
    from dpdp_guard.validators import verhoeff_ok

    assert verhoeff_ok(A)


@pytest.mark.parametrize("form", FORMS)
def test_one_value_in_another_form_is_never_fixed(shop, form):
    shop.fill(3000)
    shop.scan()
    shop.mask()
    shop.one(FORMS[form])
    shop.scan()
    assert not_fixed(shop.answers()), form


def test_every_form_is_found_by_the_search_itself(shop):
    """Not by the luck of the sample."""
    for form, value in FORMS.items():
        assert repaired.matches("AADHAAR", value), form
        assert repaired.is_left("AADHAAR", value, "aadhaar_number", ["aadhaar", "number"]), form


# ---------------------------------------------------------------- ways to repair that must count as one
def tokens(kind):
    import hashlib
    import random
    import uuid

    r = random.Random(7)
    return {
        "masked": lambda i: f"XXXX XXXX {i % 10000:04}",
        "stars": lambda i: f"********{i % 10000:04}",
        "erased": lambda i: None,
        "empty": lambda i: "",
        "word": lambda i: "REMOVED",
        "token": lambda i: "tok_" + r.randbytes(12).hex(),
        "UUID": lambda i: str(uuid.UUID(bytes=r.randbytes(16))),
        "hashed with a key": lambda i: hashlib.sha256(r.randbytes(16)).hexdigest(),
        "encrypted": lambda i: base64.b64encode(r.randbytes(44)).decode(),
        "encrypted, short": lambda i: base64.b64encode(r.randbytes(16)).decode(),
        "last four": lambda i: f"{i % 10000:04}",
    }[kind]


REPAIRS = ["masked", "stars", "erased", "empty", "word", "token", "UUID", "hashed with a key", "encrypted"]


@pytest.mark.parametrize("kind", [*REPAIRS, "encrypted, short", "last four"])
def test_every_usual_repair_is_fixed(shop, kind):
    shop.fill(20_000)
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.fill(20_000, tokens(kind))
    shop.scan()
    assert shop.answers()[0] == "fixed", shop.gap()


# ---------------------------------------------------------------- without a proof nothing closes
def test_no_time_is_no_proof(shop, monkeypatch):
    shop.fill(3000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(repaired, "SECONDS", 0)
    e = shop.scan()
    assert "proof" not in e["looked"] and not_fixed(shop.answers())
    assert "could not" in shop.says


def test_a_search_that_the_database_stops_is_no_proof(shop, monkeypatch):
    shop.fill(60_000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(repaired, "SECONDS", 0.001)
    shop.scan()
    assert not_fixed(shop.answers())


@pytest.mark.parametrize("name", ["mssql", "oracle", "another one"])
def test_a_database_without_a_proof(name):
    assert not repaired.can(name)


def test_a_table_over_the_size_of_the_mode(shop, monkeypatch):
    shop.fill(3000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(database, "SEARCH_ROWS", 2000)
    shop.scan()
    assert not_fixed(shop.answers())


def test_an_empty_table_is_not_a_repair(shop):
    shop.fill(3000)
    shop.scan()
    shop.do("DELETE FROM dealers")
    shop.scan()
    assert not_fixed(shop.answers())


def test_a_table_with_row_rules_is_not_proven(shop, monkeypatch):
    from dpdp_guard.scanners import access

    shop.fill(3000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(access, "row_rules", lambda conn, backend: {(None, "dealers")})
    e = shop.scan()
    assert e["looked"]["part"] == ["dealers"] and "dealers" not in (e["looked"].get("proof") or {})
    assert not_fixed(shop.answers())


def test_a_type_that_was_not_searched_is_not_proven(shop):
    """The gap was about birth dates and cards: a search for Aadhaar numbers says nothing about them."""
    shop.fill(3000)
    shop.scan()
    shop.mask()
    e = shop.scan()
    for types in (["DOB"], ["AADHAAR", "DOB"], []):
        shop.history[0]["results"][RULE]["t"] = [{"aadhaar_number": types}]
        assert shop.gap()["status"] == "unchecked", types
    shop.history[0]["results"][RULE].pop("t")  # an entry of an older version does not say which type it was
    assert shop.gap()["status"] == "unchecked"
    assert "aadhaar_number" in str(e["looked"]["proof"])


def test_an_older_entry_gets_the_type_from_its_kept_report(shop, monkeypatch):
    from dpdp_guard import storage

    shop.fill(3000)
    shop.scan()
    shop.mask()
    shop.scan()
    first = shop.history[0]
    first["results"][RULE].pop("t")
    monkeypatch.setattr(storage, "get_scan", lambda sid: {"report": first["rep"]} if sid == "s1" else None)
    record.with_types(shop.history)
    assert shop.gap()["status"] == "fixed"


def test_two_places_and_only_one_is_repaired(shop):
    shop.fill(3000, table="agents")
    shop.fill(3000)
    shop.scan()
    shop.mask()
    shop.scan()
    assert shop.gap()["status"] == "open"
    shop.mask(table="agents")
    shop.scan()
    g = shop.gap()
    assert g["status"] == "fixed" and {p["table"] for p in g["proof"]} == {"dealers", "agents"}


def test_a_repaired_column_with_a_new_bad_value_came_back(shop):
    shop.fill(3000)
    shop.scan()
    shop.mask()
    shop.scan()
    shop.one(A)
    shop.scan()
    assert [g["status"] for g in shop.gaps()] == ["open", "fixed"] and shop.gaps()[0]["times"] == 1


# ---------------------------------------------------------------- the values moved
@pytest.mark.parametrize("n", [60, 3000])
@pytest.mark.parametrize("to", ["note", "agents.aadhaar_number"])
def test_values_that_moved_are_a_new_gap(shop, n, to):
    shop.fill(n)
    if to != "note":
        shop.fill(n, lambda i: "XXXXXXXX1234", table="agents")
    shop.scan()
    if to == "note":
        shop.do("UPDATE dealers SET note = aadhaar_number")
    else:
        shop.do("UPDATE agents SET aadhaar_number = (SELECT d.aadhaar_number FROM dealers d WHERE d.id = agents.id)")
    shop.mask()
    shop.scan()
    old, new = shop.gaps()
    place = "dealers.note" if to == "note" else to
    assert (old["status"], old["moved"]) == ("fixed", [place])
    assert (new["status"], new["times"], new["first"]["id"], new["where"]) == ("open", 0, "s2", [place])
    assert new["from"] == ["dealers.aadhaar_number"]
    assert place in record.moved_words(old) and "new gap" in record.moved_words(old)
    then = record.changes(shop.history)["s2"]
    assert RULE in then["new"] and RULE in then["fixed"] and RULE not in then["back"]
    if to == "note":
        assert shop.answers()[2] == "fixed" and "note" in shop.says and "new" in shop.says


def test_another_type_somewhere_else_did_not_move(shop):
    shop.fill(3000)
    shop.fill(3000, lambda i: "XXXXXXXX1234", table="agents")
    shop.scan()
    shop.mask()
    shop.do("ALTER TABLE agents ADD COLUMN pan VARCHAR(20)")
    letters = "ABCDEFGHJK"
    shop.do(
        "UPDATE agents SET pan = "
        + "'"
        + letters[:3]
        + "P'"
        + " || substr('KLMNRSTVWX', 1 + id % 10, 1) || (1000 + id) || 'K'"
    )
    shop.scan()
    old, new = shop.gaps()
    assert (old["status"], new["status"]) == ("fixed", "open") and not old.get("moved") and not new.get("from")


# ---------------------------------------------------------------- the other checks, in a table of 3,000 rows
def phone(i):
    return f"98{i * 7919 % 10**8:08}"


D = "2026-11-02"
CASES = {
    # rule: (columns, bad row, good row, settings, status after a real repair, status with one bad row left)
    "DB-SEC-002": ("aadhaar_number TEXT", lambda i: ("value",), lambda i: ("XXXXXXXX1234",), {}, "unchecked", None),
    "DB-SEC-003": (
        "message TEXT",
        lambda i: (f"login of phone {phone(i)}",),
        lambda i: ("login",),
        {},
        "fixed",
        "not",
    ),
    "DB-SEC-004": (
        "phone TEXT",
        lambda i: (phone(i),),
        lambda i: ("XXXXXX1234",),
        {"non_production": True},
        "fixed",
        "not",
    ),
    "DB-UID-001": ("aadhaar_vid TEXT", lambda i: (f"9{i * 7919:015}",), lambda i: ("XXXX1234",), {}, "unchecked", None),
    "DB-CHD-001": (
        "dob TEXT, parent_consent TEXT",
        lambda i: ("2015-01-01", None),
        lambda i: ("2015-01-01", "yes"),
        {},
        "fixed",
        "not",
    ),
    "DB-INV-003": (
        "phone TEXT, remarks TEXT",
        lambda i: (phone(i), "patient has diabetes and lives in Pune with Asha Rao"),
        lambda i: (phone(i), ""),
        {},
        "unchecked",
        None,
    ),
    "DB-SEC-005": (
        "body TEXT",
        lambda i: (f"Dear {{{{name}}}}, your OTP is {{{{otp}}}}, Aadhaar {{{{aadhaar_number}}}} {i}",),
        lambda i: (f"Dear customer, order {i} is ready",),
        {},
        "unchecked",
        None,
    ),
}
TABLE = {"DB-SEC-003": "app_logs", "DB-CHD-001": "students", "DB-SEC-005": "message_templates"}


def many(shop, rule, good, one_bad=False, n=3000):
    cols, bad, fine, *_ = CASES[rule]
    t = TABLE.get(rule, "customers")
    names = ["id", *(c.split()[0] for c in cols.split(", ")), "created_at"]
    shop.do(f"DROP TABLE IF EXISTS {t}", f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, {cols}, created_at TEXT)")
    row = lambda i: fine(i) if good and not (one_bad and i == n // 2) else bad(i)
    shop.rows(t, ", ".join(names), [(i, *row(i), D) for i in range(n)])


@pytest.mark.parametrize("rule", CASES)
def test_which_other_checks_prove_a_repair_in_a_large_table(shop, rule):
    *_, policy, status, with_one = CASES[rule]
    many(shop, rule, good=False)
    assert shop.scan(policy=policy)["results"][rule]["s"] in record.OPEN
    many(shop, rule, good=True)
    shop.scan(policy=policy)
    g = shop.gaps(rule)[-1]
    assert g["status"] == status
    assert (rule in record.CANNOT_PROVE) == (status == "unchecked")
    assert bool(record.what_to_do(g)) == (status == "unchecked")  # the page says what a person should do
    if with_one:
        shop.history.pop()
        many(shop, rule, good=True, one_bad=True)
        shop.scan(policy=policy)
        assert shop.gaps(rule)[-1]["status"] in ("open", "unchecked")


def test_a_log_is_proven_for_the_types_that_were_found(shop):
    many(shop, "DB-SEC-003", good=False)
    shop.scan()
    many(shop, "DB-SEC-003", good=True)
    shop.scan()
    (p,) = shop.gaps("DB-SEC-003")[-1]["proof"]
    assert (p["column"], p["type"], p["rows"], p["found"]) == ("message", "PHONE", 3000, 0)


def test_a_gap_without_proof_says_what_to_do(shop, monkeypatch):
    shop.fill(3000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(repaired, "SECONDS", 0)
    shop.scan()
    said = record.what_to_do(shop.gap())
    assert "every row" in said and "scan again" in said.lower()
    assert shop.gap()["last"]["at"] == DAY


@pytest.mark.parametrize("words", ["x ", "12 ", "1.", "QUJD"])
def test_a_very_long_text_proves_nothing_and_costs_no_time(words):
    """Such a text took 10 to 25 seconds to judge, and the time limit could not stop it."""
    eng = create_engine("sqlite://")
    with eng.connect() as c:
        c.execute(text("CREATE TABLE t(v TEXT)"))
        c.execute(text("INSERT INTO t VALUES (:v)"), [{"v": "XXXX"}, {"v": words * 20_000 + " 234123412346"}])
        c.commit()
        start = time.monotonic()
        got = repaired.search(c, "sqlite", "t", {"v": ("v", ("AADHAAR",))}, 60, lambda _c: [])
        assert got == {"rows": 2, "none": {}, "left": {"v": ["AADHAAR"]}}
        assert time.monotonic() - start < 5


def test_the_time_limit_also_holds_while_cells_are_judged(monkeypatch):
    monkeypatch.setattr(repaired, "is_left", lambda *_: time.sleep(0.05))
    eng = create_engine("sqlite://")
    with eng.connect() as c:
        c.execute(text("CREATE TABLE t(v TEXT)"))
        c.execute(text("INSERT INTO t VALUES (:v)"), [{"v": f"9{n:011}"} for n in range(500)])
        c.commit()
        start = time.monotonic()
        assert repaired.search(c, "sqlite", "t", {"v": ("v", ("AADHAAR",))}, 0.5, lambda _c: []) is None
        assert time.monotonic() - start < 5


@pytest.mark.parametrize("code", ["ascii", "utf-16-le"])
def test_bytes_are_no_proof(shop, code):
    """A number in bytes does not look like one. SQLite takes bytes in every column."""
    shop.fill(3000)
    shop.scan()
    shop.mask()
    with shop.eng.begin() as c:
        c.execute(text("UPDATE dealers SET aadhaar_number = :v WHERE id = 1700"), {"v": "234123412346".encode(code)})
    shop.scan()
    assert not_fixed(shop.answers()), shop.answers()


@pytest.mark.parametrize("kind", ["BYTEA", "LONGBLOB", "blob", "VARBINARY(64)", "TEXT", "VARCHAR(40)"])
def test_a_binary_column_is_not_searched(kind):
    assert repaired.searchable(kind, "postgresql") == (kind in ("TEXT", "VARCHAR(40)"))


def test_every_type_has_an_example_that_its_pattern_finds():
    assert set(repaired.EXAMPLES) == set(repaired.shapes())
    for cat, examples in repaired.EXAMPLES.items():
        assert examples and all(repaired.matches(cat, x) for x in examples), cat


# ---------------------------------------------------------------- a number that can be made whole again
CUT = {  # the last digit only checks the others: anyone can work it out again
    "last digit cut off": A[:11],
    "with spaces": "2341 2341 234",
    "with dashes": "2341-2341-234",
    "Hindi digits": "".join(chr(0x966 + int(c)) for c in A[:11]),
}


@pytest.mark.parametrize("form", list(CUT))
def test_an_aadhaar_number_without_its_last_digit_is_still_there(form):
    assert repaired.matches("AADHAAR", CUT[form])
    assert repaired.is_left("AADHAAR", CUT[form], "aadhaar_number", ["aadhaar", "number"])


@pytest.mark.parametrize("value", ["0 98765 43210", "2341 2341", "REMOVED", "****2341234", "call 23412341234 now"])
def test_other_short_numbers_are_not_taken_for_it(value):
    """A phone number with a 0 in front, a shorter rest, or eleven digits inside a sentence."""
    assert not (
        repaired.matches("AADHAAR", value)
        and repaired.is_left("AADHAAR", value, "aadhaar_number", ["aadhaar", "number"])
    )


@pytest.mark.parametrize("value, left", [("411111111111111", True), ("37828224631000", True), ("411111111111", False)])
def test_a_card_number_without_its_last_digit_is_still_there(value, left):
    found = repaired.matches("CARD", value) and repaired.is_left("CARD", value, "card_number", ["card", "number"])
    assert found is left


@pytest.mark.parametrize("n", [60, 3000])
def test_cutting_off_the_last_digit_is_no_repair(shop, n):
    shop.fill(n)
    shop.scan()
    shop.do("UPDATE dealers SET aadhaar_number = SUBSTR(REPLACE(aadhaar_number, ' ', ''), 1, 11)")
    shop.scan()
    assert not_fixed(shop.answers()), shop.answers()
