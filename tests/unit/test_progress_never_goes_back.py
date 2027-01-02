"""The percentage of a running scan never falls, also in the parts of a database scan that have no step of their own."""

import re
from pathlib import Path

import pytest

from dpdp_guard import app

DB = {"repo_url": "", "site_url": "", "db_label": "postgresql://db.example/shop", "status": "running", "step_log": {}}
FILES = {**DB, "db_label": app.file_source.UPLOAD + "learners.csv"}
ORDER = [
    "Sampling columns",
    "Looking for links between tables",
    "Searching every row for rare numbers",
    "Counting matching rows",
    "Comparing consent withdrawals and retention periods",
    "Checking what was repaired",
    "Listing rows to fix",
    "Checking database findings",
]


def test_the_order_names_every_message_of_the_database_scan():
    """A new message in the scanner must get its place here and in app.INNER, or the number jumps back."""
    source = (Path(app.__file__).parent / "scanners/database.py").read_text(encoding="utf-8")
    said = set(re.findall(r'progress\(\s*"([^"]+)"', source)) | {"Reading metadata only (Quick mode)"}
    assert said - set(app.INNER) == {"Connecting to database", "Reading database structure", "Sampling columns"}


def test_the_number_only_rises_in_a_database_scan():
    seen = [app.progress_pct({**DB, "step": s}) for s in ("Queued", "Connecting to database", *ORDER)]
    assert seen == sorted(seen)
    assert seen[-1] > app.progress_pct({**DB, "step": "Sampling columns"}) > 20


def test_the_page_still_marks_the_step_that_runs():
    assert app.step_shown({**DB, "step": "Counting matching rows"}) == "Sampling columns"
    assert app.step_shown({**DB, "step": "Connecting to database"}) == "Connecting to database"


@pytest.mark.parametrize("step", ORDER[1:])
def test_files_use_the_same_messages(step):
    row = {**FILES, "step": step}
    assert app.step_shown(row) == "Checking the values"
    assert app.progress_pct(row) >= app.progress_pct({**row, "step": "Checking the values"})
