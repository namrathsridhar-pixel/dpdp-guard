"""The website benchmark cases of stage A2 give their expected result (they join the corpus later)."""

import pytest

from bench.cases_website import cases
from dpdp_guard.scanners import website_rules


@pytest.mark.parametrize("case", cases(), ids=lambda c: c.id)
def test_case(case):
    assert website_rules.evaluate(case.build())["rules"][case.rule]["summary"]["outcome"] == case.expected
