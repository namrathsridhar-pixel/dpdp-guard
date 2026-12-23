"""Every open item of a result is somewhere on the new screens: a place, a question about the whole system, the checklist
of a code result, or the data register. Only the policy answers are left out: they are on DPDP readiness."""

import re
import sqlite3

import pytest

from dpdp_guard import engine, findings, points, register, scenarios
from dpdp_guard.report import places_of, render_html, run_scan


def results(tmp_path):
    for name in ("negative", "positive"):
        db = tmp_path / f"{name}.db"
        scenarios.write_database(db, name)
        yield run_scan(db_url=f"sqlite:///{db}")
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).executescript("CREATE TABLE t(id INTEGER PRIMARY KEY, colour TEXT);")
    yield run_scan(db_url=f"sqlite:///{empty}")
    for k, source in enumerate(
        ("def f():\n    return 1\n", "import logging\ndef f(email):\n    logging.info(email)\n")
    ):
        root = tmp_path / f"repo{k}"
        root.mkdir()
        (root / "a.py").write_text(source, encoding="utf-8")
        yield run_scan(str(root), allow_local=True)


@pytest.mark.parametrize("declared", [False, True])
def test_every_open_item_is_on_the_screens(tmp_path, declared):
    for report in results(tmp_path):
        rows = [{"id": "r1", "category": "NAME", "purpose": "", "legal_basis": "", "retention": ""}] if declared else []
        report["register_checks"] = register.compare(report, rows, [], [])
        r = engine.reviewed(report, {})
        summary = findings.build(r, points.compute(r))
        screen = places_of(r, "x")
        shown = {rule for p in screen["places"] for rule in p["rules"]}
        shown |= {i["rule_id"] for i in screen["asks"] + screen["register"]} | {
            c["rule_id"] for c in screen["checklist"]
        }
        shown |= {"REG-001"} if screen["undeclared"] else set()
        missing = {i["rule_id"] for i in summary["items"] if not i["policy"]} - shown
        assert not missing, missing
        html = render_html(r, scan_id="x")
        for i in screen["asks"] + screen["register"] + [c for c in screen["checklist"] if c["open"]]:
            assert re.search(rf'href="/scan/x/finding/{i["rule_id"]}"', html), i["rule_id"]
