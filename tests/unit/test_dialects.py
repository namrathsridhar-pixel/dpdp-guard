"""What each database is asked. PostgreSQL, MySQL, MariaDB and SQLite get exactly the statements they got before other
databases were added: tests/fixtures/database/statements.json was recorded with the code of that time."""

import json
import random
import re
from pathlib import Path

import pytest

from dpdp_guard.scanners import db_children, db_consent, every_row, sampling, value_links

RECORDED = Path(__file__).resolve().parents[1] / "fixtures/database/statements.json"
OLD = ("postgresql", "mysql", "mariadb", "sqlite")
q = lambda n: f'"{n}"'  # noqa: E731
fq = lambda q, key: ".".join(q(x) for x in key if x)  # noqa: E731


class Rows(list):
    fetchall = lambda self: self  # noqa: E731
    fetchone = first = lambda self: self[0] if self else None  # noqa: E731
    scalar = lambda self: self[0][0] if self else None  # noqa: E731


class Raw:
    create_function = set_progress_handler = lambda *a, **k: None


class Conn:
    """Keeps what it is asked, and answers with a few rows."""

    class connection:  # noqa: N801
        driver_connection = Raw()

    def __init__(self):
        self.asked = []

    def execute(self, sql, params=None):
        shown = re.sub(r"\s+", " ", str(sql))
        self.asked.append([shown, sorted(k for k in params or {})])
        return Rows([(1, 900_000)]) if "MIN(" in shown else Rows([(5,)] * 3)

    def rollback(self):
        self.asked.append(["ROLLBACK", []])


def statements(backend: str) -> dict:
    out = {}

    def keep(name, ask):
        c = Conn()
        random.seed(3)
        ask(c)
        out[name] = c.asked

    for size in (0, 90, 5_000, 250_000, 5_000_000):
        keep(f"sample {size}", lambda c, n=size: sampling.fetch(c, backend, '"t"', ['"a"', '"b"'], n, 100, '"id"'))
    keep("sample without a key", lambda c: sampling.fetch(c, backend, '"t"', ['"a"'], 5_000_000, 100, None))
    keep("count", lambda c: sampling.exact_count(c, backend, '"t"', '"a"', "PAN", 5))
    keep("files", lambda c: sampling.file_types(c, backend, '"t"', '"a"'))
    keep("search", lambda c: sampling.search(c, backend, '"t"', ['"a"', '"b"'], "[0-9]{4}", 300, 5, ("x", "y")))

    def links(c):
        run = lambda sql: (9, 9, 9, 9) if c.execute(sql) and "DISTINCT" in sql else (9, 90)  # noqa: E731
        value_links.compare(run, q, fq, ("s", "child"), "ref", ("s", "people"), "id", True)

    keep("links", links)
    cols = {
        ("s", "people"): [("id", "INTEGER"), ("date_of_birth", "DATE"), ("guardian_consent", "VARCHAR(5)")],
        ("s", "consents"): [("person_id", "INTEGER"), ("purpose", "VARCHAR(20)"), ("withdrawn_at", "TIMESTAMP")],
        ("s", "mails"): [("person_id", "INTEGER"), ("purpose", "VARCHAR(20)"), ("sent_at", "TIMESTAMP")],
    }
    young = db_children.count_sql(("s", "people"), cols, {"date_of_birth": "DOB"}, backend, q, fq)
    out["children"] = [[re.sub(r"\s+", " ", young[0]), sorted(young[1])]]
    link = {
        **{"consent": ("s", "consents"), "processing": ("s", "mails"), "subject": "person_id", "time": "sent_at"},
        **{"processing_subject": "person_id", "withdrawn_at": "withdrawn_at", "purpose": ("purpose", "purpose")},
    }
    types = {k: dict(v) for k, v in cols.items()}
    out["consent"] = [[s, sorted(p)] for s, p in db_consent.unmatched(link, types, backend, q, fq) or []]
    return out


@pytest.mark.parametrize("backend", OLD)
def test_the_databases_we_had_get_the_same_statements(backend):
    assert statements(backend) == json.loads(RECORDED.read_text(encoding="utf-8"))[backend]


def test_every_row_still_asks_for_the_same_types():
    assert every_row.NUMBERS == ("AADHAAR", "PAN", "CARD", "UPI", "HEALTH")
