"""The database benchmark cases of stage A3 give their expected result (they join the corpus later)."""

import pytest

from bench.cases_database import cases
from dpdp_guard.report import run_scan


@pytest.mark.parametrize("case", cases(), ids=lambda c: c.id)
def test_case(case, tmp_path):
    path = case.build(tmp_path / "case.db")
    r = run_scan(db_url=f"sqlite:///{path}", mode="standard", db_policy=case.policy)
    assert r["checks"][case.rule]["outcome"] == case.expected
