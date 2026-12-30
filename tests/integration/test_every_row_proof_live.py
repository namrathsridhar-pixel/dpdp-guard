"""The proof of a repair with real servers (specs/17). Each part runs only when the address of a server is given, with an
account that may create databases and users:

    LOST_ACCESS_PG_URL     postgresql://postgres:...@127.0.0.1:5432/postgres
    LOST_ACCESS_MYSQL_URL  mysql://root:...@127.0.0.1:3306/

Run on PostgreSQL 16 and MariaDB 10.11. Made-up data only."""

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from repair_helpers import Shop
from test_every_row_proof import FIXED, FORMS, REPAIRS, not_fixed, tokens

NAME, USER, WORD = f"every_row_{os.getpid()}", f"every_row_reader_{os.getpid()}", "made-up-8"
LIMIT = {"postgresql": "LOST_ACCESS_PG_URL", "mysql": "LOST_ACCESS_MYSQL_URL"}


@pytest.fixture(params=list(LIMIT))
def shop(request):
    url = os.environ.get(LIMIT[request.param])
    if not url:
        pytest.skip("no server given")
    top = create_engine(
        url.replace("postgresql://", "postgresql+pg8000://").replace("mysql://", "mysql+pymysql://"),
        isolation_level="AUTOCOMMIT",
    )
    pg = request.param == "postgresql"
    user = USER if pg else f"'{USER}'@'%'"

    def run(*sql):
        with top.connect() as c:
            for s in sql:
                c.execute(text(s))

    drop = [f"DROP DATABASE IF EXISTS {NAME}", f"DROP {'ROLE' if pg else 'USER'} IF EXISTS {user}"]
    run(*drop, f"CREATE DATABASE {NAME}")
    run(f"CREATE ROLE {USER} LOGIN PASSWORD '{WORD}'" if pg else f"CREATE USER {user} IDENTIFIED BY '{WORD}'")
    at = url.split("@")[1].rsplit("/", 1)[0]
    s = Shop(
        f"{request.param}://{USER}:{WORD}@{at}/{NAME}",
        url.rsplit("/", 1)[0] + f"/{NAME}",
        "public." if pg else f"{NAME}.",
    )
    s.pg = pg
    if pg:
        s.do(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {USER}")
    else:
        run(f"GRANT SELECT ON {NAME}.* TO {user}")
    yield s
    s.eng.dispose()
    run(*drop)
    top.dispose()


@pytest.mark.parametrize("left", [0, 1, 20])
@pytest.mark.parametrize("n, mode", [(60, "standard"), (120, "standard"), (3000, "deep"), (60_000, "standard")])
def test_a_repair_is_fixed_and_one_bad_row_is_not(shop, n, mode, left):
    shop.fill(n)
    shop.scan(mode)
    shop.mask(but=left)
    shop.scan(mode)
    if left:
        assert not_fixed(shop.answers()), shop.answers()
        return
    assert shop.answers() == FIXED, shop.says
    (p,) = shop.gap()["proof"]
    assert (p["column"], p["type"], p["rows"], p["found"]) == ("aadhaar_number", "AADHAAR", n, 0)


def test_one_value_in_another_form_is_never_fixed(shop):
    """All forms, one after the other, in the same table."""
    shop.fill(3000)
    shop.scan()
    shop.mask()
    for form, value in FORMS.items():
        shop.one(value)
        shop.scan()
        assert not_fixed(shop.answers()), form
        seen = shop.history[-1]["looked"]["proof"][f"{shop.schema}dealers"]["none"]
        assert not [1 for types, columns in seen if "AADHAAR" in types and "aadhaar_number" in columns], form
        shop.history.pop()


def test_every_usual_repair_is_fixed(shop):
    shop.fill(20_000)
    shop.scan()
    for kind in [*REPAIRS, "encrypted, short", "last four"]:
        shop.do("DROP TABLE dealers")
        shop.fill(20_000, tokens(kind))
        shop.scan()
        assert shop.gaps()[-1]["status"] == "fixed", (kind, shop.gap())
        shop.history.pop()


def test_values_that_moved_are_a_new_gap(shop):
    shop.fill(3000)
    shop.scan()
    shop.do("UPDATE dealers SET note = aadhaar_number")
    shop.mask()
    shop.scan()
    old, new = shop.gaps()
    assert (old["status"], old["moved"], new["status"]) == ("fixed", [f"{shop.schema}dealers.note"], "open")


def test_a_lost_right_and_row_rules_are_no_proof(shop):
    if not shop.pg:
        pytest.skip("MariaDB has no row rules, and hides a table without the right (test_lost_access_live.py)")
    shop.fill(3000)
    shop.scan()
    shop.mask(but=1)
    shop.do("ALTER TABLE dealers ENABLE ROW LEVEL SECURITY")
    shop.do(f"CREATE POLICY ours ON dealers FOR SELECT TO {USER} USING (aadhaar_number LIKE 'XXXX%')")
    e = shop.scan()
    assert e["looked"]["part"] == ["public.dealers"] and "proof" not in e["looked"]
    assert not_fixed(shop.answers())
    shop.do("ALTER TABLE dealers DISABLE ROW LEVEL SECURITY", f"REVOKE SELECT ON dealers FROM {USER}")
    e = shop.scan()
    assert "proof" not in e["looked"] and not_fixed(shop.answers())


def test_a_search_that_the_server_stops_is_no_proof(shop, monkeypatch):
    from dpdp_guard.scanners import repaired

    shop.fill(60_000)
    shop.scan()
    shop.mask()
    monkeypatch.setattr(repaired, "SECONDS", 0.002)
    e = shop.scan()
    assert "proof" not in e["looked"] and shop.gap()["status"] == "unchecked"


def test_the_limit_for_one_statement_is_put_back(shop):
    from dpdp_guard.scanners import repaired

    shop.fill(120)
    name = "statement_timeout" if shop.pg else "max_statement_time"
    ask = f"SHOW {name}" if shop.pg else f"SELECT @@SESSION.{name}"
    with shop.eng.connect() as c:
        before = c.execute(text(ask)).scalar()
        got = repaired.search(c, shop.eng.dialect.name, "dealers", {"note": ("note", ("PAN",))}, 5, lambda c: [])
        c.rollback()
        assert got["none"] == {"note": ["PAN"]} and c.execute(text(ask)).scalar() == before


def test_a_server_that_misses_a_known_example_gives_no_proof(shop, monkeypatch):
    """A version that reads the patterns in another way must not say "nothing is left"."""
    from dpdp_guard.scanners import repaired

    shop.fill(3000)
    shop.scan()
    shop.mask()
    good = repaired.shapes()
    monkeypatch.setattr(repaired, "shapes", lambda: dict.fromkeys(good, "never in any cell"))
    e = shop.scan()
    assert "proof" not in e["looked"] and shop.gap()["status"] == "unchecked"
