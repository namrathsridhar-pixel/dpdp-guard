"""A large database is read more thinly, never only in part: every table is looked at before any table is read deeply."""

import random
import sqlite3

import pytest

from dpdp_guard import modes, scenarios
from dpdp_guard.scanners import database


@pytest.fixture(scope="module")
def wide(tmp_path_factory):
    """60 tables with 12 columns each. The last column of every table holds Aadhaar numbers."""
    rng, path = random.Random(3), tmp_path_factory.mktemp("wide") / "wide.db"
    with sqlite3.connect(path) as c:
        for t in range(60):
            names = ["id INTEGER PRIMARY KEY", *(f"field_{k} TEXT" for k in range(10)), "last_field TEXT"]
            c.execute(f"CREATE TABLE part_{t} ({', '.join(names)})")
            rows = [
                (i, *(f"v{rng.randint(1, 99)}" for _ in range(10)), scenarios.aadhaar_like(rng)) for i in range(300)
            ]
            c.executemany(f"INSERT INTO part_{t} VALUES ({','.join('?' * 12)})", rows)
    return f"sqlite:///{path}"


def test_standard_finds_the_problem_in_every_table(wide):
    r = database.scan_database(wide, max_values=100, max_cells=modes.MODES["standard"]["db_cells"])
    hit = {s["evidence"]["table"] for s in r["signals"] if s["rule_id"] == "DB-SEC-001"}
    assert len(hit) == 60 and r["stats"]["tables_unsampled"] == 0
    assert r["stats"]["values_sampled"] <= modes.MODES["standard"]["db_cells"], "the limit still holds"


def test_a_thin_reading_says_so_and_never_passes_a_check(wide):
    r = database.scan_database(wide, max_values=100, max_cells=modes.MODES["standard"]["db_cells"])
    assert r["stats"]["rows_for_each_column"] < 100 and r["stats"]["cells_capped"]
    assert not r["executed"], "fewer rows than the mode promises are no ground for a pass"


def test_a_small_database_is_read_as_before(tmp_path):
    db = tmp_path / "a.db"
    scenarios.write_database(db, "positive")
    r = database.scan_database(f"sqlite:///{db}", max_values=100, max_cells=modes.MODES["standard"]["db_cells"])
    assert r["stats"]["rows_for_each_column"] == 100 and not r["stats"]["cells_capped"] and r["executed"]
