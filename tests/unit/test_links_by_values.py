"""Stage C2 of specs/16-every-column.md: a link between two tables that no key and no name shows, found because the values
of one column are the key of the other. The database compares and answers with counts; no value leaves it."""

import random
import string

import pytest
from every_column_helpers import build, column, person_name, phone, scan, states

R = random.Random(11)
CODES = ["".join(R.choice(string.ascii_uppercase + string.digits) for _ in range(9)) for _ in range(60)]
BIG = R.sample(range(10_000_000, 99_999_999), 60)  # long numbers with wide gaps: a match by chance is not possible


def pick(values):
    return lambda r, i: r.choice(values)


def nth(values):
    return lambda r, i: values[i % len(values)]


def word(r, i):
    return r.choice("red green blue amber white".split())


def small(top):
    return lambda r, i: r.randint(1, top)


@pytest.fixture(scope="module")
def shop():
    return scan(
        build(
            {
                "customers": {
                    "id": ("INTEGER PRIMARY KEY", lambda r, i: i + 1),
                    "full_name": ("TEXT", lambda r, i: person_name(r)),
                    "mobile": ("TEXT", lambda r, i: phone(r)),
                    "loyalty": ("TEXT UNIQUE", nth(CODES)),
                    "wallet": ("BIGINT UNIQUE", nth(BIG)),
                },
                # nothing in these names says what they are about
                "fld_t9": {"f1": ("TEXT", pick(CODES)), "f2": ("TEXT", word), "f3": ("INTEGER", small(9))},
                "zq_44": {"a": ("BIGINT", pick(BIG)), "b": ("TEXT", word)},
                # two steps: zq_77 -> fld_t10 -> customers
                "fld_t10": {"k": ("TEXT PRIMARY KEY", lambda r, i: f"RX-{i:05d}-Q"), "who": ("TEXT", nth(CODES))},
                "zq_77": {"p": ("TEXT", lambda r, i: f"RX-{r.randint(0, 59):05d}-Q"), "mark": ("TEXT", word)},
                # traps
                "attr_x": {"num": ("INTEGER", small(50)), "val": ("TEXT", word)},  # small numbers match any small key
                "zz_50": {
                    "cust_ref": ("INTEGER", small(50)),
                    "val": ("TEXT", word),
                },  # the names agree, the numbers prove nothing
                "products": {
                    "id": ("INTEGER PRIMARY KEY", lambda r, i: i + 1),
                    "last_buyer": ("TEXT", pick(CODES)),
                    "colour": ("TEXT", word),
                },
                "half": {"c": ("TEXT", lambda r, i: CODES[i % 60] if i % 2 else f"NO{i:07d}"), "d": ("TEXT", word)},
                "few": {"c": ("TEXT", pick(CODES[:3])), "d": ("TEXT", word)},
                "edits": {"edited_by": ("TEXT", pick(CODES)), "d": ("TEXT", word)},
            },
            rows=60,
        )
    )


def test_a_code_that_is_the_key_of_a_person_links_the_whole_table(shop):
    s = states(shop)
    assert s["fld_t9.f1"] == s["fld_t9.f2"] == s["fld_t9.f3"] == "About a person, type not known"
    c = column(shop, "fld_t9.f1")
    assert "customers" in c["reason"] and "values" in c["reason"] and c["link"] == "fld_t9 → customers"
    assert s["zq_44.b"] == "About a person, type not known", "long numbers with gaps are proof enough"


def test_a_link_over_two_tables(shop):
    assert states(shop)["zq_77.mark"] == "About a person, type not known"
    assert column(shop, "zq_77.p")["link"] == "zq_77 → fld_t10 → customers"


def test_small_numbers_never_link(shop):
    s = states(shop)
    assert s["attr_x.val"] == s["attr_x.num"] == "Not checked"
    assert s["zz_50.val"] == "Not checked", "a small number proves nothing, even when the names agree"
    q = next(q for q in shop["inventory"]["questions"] if q.get("table") == "zz_50")
    assert "customers" in q["hint"] and "cust_ref" in q["hint"], "but the question says what it may be"
    assert not next(q for q in shop["inventory"]["questions"] if q.get("table") == "attr_x").get("hint")


def test_a_table_about_things_is_not_pulled_in_only_its_column_is_named(shop):
    s = states(shop)
    assert s["products.last_buyer"] == "About a person, type not known" and s["products.colour"] == "Not checked"


@pytest.mark.parametrize("table", ["half", "few"])
def test_half_a_match_or_three_values_link_nothing(shop, table):
    assert states(shop)[f"{table}.d"] == "Not checked"


def test_who_edited_a_row_is_never_followed(shop):
    assert states(shop)["edits.d"] == "Not checked"


def test_a_link_by_values_never_fails_a_check_and_keeps_no_value(shop):
    failed = [
        s
        for s in shop["signals"]
        if s.get("confidence", "Confirmed") == "Confirmed"
        and s["evidence"].get("table") in ("fld_t9", "zq_44", "zq_77")
    ]
    assert not [s for s in failed if s["rule_id"] not in ("DB-INV-001", "DB-INV-002")]
    text = str(shop)
    assert not [c for c in CODES if c in text] and not [b for b in BIG if str(b) in text]
    st = shop["stats"]["value_links"]
    assert st["found"] >= 4 and st["compared"] >= st["found"] and st["left"] == 0


def test_the_totals_still_add_up(shop):
    t = shop["inventory"]["totals"]
    assert t["personal"] + t["not_personal"] + t["not_checked"] == t["columns"]


def test_dense_numbers_and_amounts_do_not_link():
    """Customer numbers 1 to 200,000 without gaps: every amount up to 200,000 is "found" there by chance."""
    r = scan(
        build(
            {
                "members": {
                    "id": ("INTEGER PRIMARY KEY", lambda r, i: i + 100_000),
                    "full_name": ("TEXT", lambda r, i: person_name(r)),
                    "mobile": ("TEXT", lambda r, i: phone(r)),
                },
                "zz_1": {"amt": ("INTEGER", lambda r, i: r.randint(100_000, 100_900)), "x": ("TEXT", word)},
            },
            rows=1000,
        )
    )
    assert states(r)["zz_1.x"] == "Not checked"


def test_quick_mode_and_the_limits(monkeypatch):
    from dpdp_guard.scanners import value_links

    url = build(
        {
            "customers": {
                "code": ("TEXT PRIMARY KEY", nth(CODES)),
                "full_name": ("TEXT", lambda r, i: person_name(r)),
                "mobile": ("TEXT", lambda r, i: phone(r)),
            },
            **{f"u_{k}": {"f": ("TEXT", pick(CODES)), "g": ("TEXT", word)} for k in range(6)},
        },
        rows=60,
    )
    assert scan(url, max_values=0)["stats"]["value_links"] == {"compared": 0, "found": 0, "left": 0}
    monkeypatch.setattr(value_links, "MOST", 2)
    st = scan(url)["stats"]["value_links"]
    assert st["compared"] == 2 and st["left"] > 0, "what was not compared is said"


# ---------------------------------------------------------------- the same on real servers
@pytest.mark.parametrize("name", ["PLACES_PG_URL", "PLACES_MYSQL_URL"])
def test_on_a_real_server(name):
    import os
    import uuid

    from sqlalchemy import create_engine, text

    url = os.environ.get(name)
    if not url:
        pytest.skip(f"{name} is not set")
    r, eng = random.Random(4), create_engine(url)
    ids = [str(uuid.UUID(int=r.getrandbits(128), version=4)) for _ in range(300)]
    kind = "UUID" if "postgresql" in url else "CHAR(36)"
    with eng.begin() as c:
        for t in ("people_v", "fld_v1", "fld_v2", "fld_v3"):
            c.execute(text(f"DROP TABLE IF EXISTS {t}"))
        c.execute(
            text(
                f"CREATE TABLE people_v(id {kind} PRIMARY KEY, full_name VARCHAR(80), mobile VARCHAR(20), n BIGINT UNIQUE)"
            )
        )
        c.execute(text(f"CREATE TABLE fld_v1(f1 {kind}, f2 VARCHAR(20))"))
        c.execute(text("CREATE TABLE fld_v2(f1 BIGINT, f2 VARCHAR(20))"))
        c.execute(text("CREATE TABLE fld_v3(f1 VARCHAR(20), f2 VARCHAR(20))"))
        big = r.sample(range(10**9, 10**10), 300)
        c.execute(
            text("INSERT INTO people_v VALUES(:i, :n, :m, :b)"),
            [{"i": x, "n": person_name(r), "m": phone(r), "b": b} for x, b in zip(ids, big, strict=True)],
        )
        c.execute(
            text("INSERT INTO fld_v1 VALUES(:i, :w)"), [{"i": r.choice(ids), "w": word(r, 0)} for _ in range(400)]
        )
        c.execute(
            text("INSERT INTO fld_v2 VALUES(:i, :w)"), [{"i": r.choice(big), "w": word(r, 0)} for _ in range(400)]
        )
        c.execute(
            text("INSERT INTO fld_v3 VALUES(:i, :w)"), [{"i": f"NOPE{k:05d}", "w": word(r, 0)} for k in range(400)]
        )
    try:
        out = scan(url)
        s = {k.rpartition("fld_")[2]: v for k, v in states(out).items() if "fld_v" in k}
        assert s["v1.f2"] == s["v2.f2"] == "About a person, type not known" and s["v3.f2"] == "Not checked"
        assert out["stats"]["value_links"]["left"] == 0 and not [i for i in ids if i in str(out)]
    finally:
        with eng.begin() as c:
            for t in ("people_v", "fld_v1", "fld_v2", "fld_v3"):
                c.execute(text(f"DROP TABLE {t}"))
