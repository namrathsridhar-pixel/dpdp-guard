"""Load the learners of a partner office from a CSV file: python -m jobs.import_learners learners.csv"""

import csv
import sys
from datetime import datetime

from api.database import new_session
from api.models import Learner

COLUMNS = ("full_name", "employee_code", "email", "mobile")

# The staff list of the partner office has an extra column. Use this row to try the import.
TRY_ROW = {
    "full_name": "Learner One",
    "employee_code": "EMP-0001",
    "email": "learner.one@example.org",
    "aadhaar_number": "4987 5632 1010",
}


def rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as file:
        return [{name: (row.get(name) or "").strip() for name in COLUMNS} for row in csv.DictReader(file)]


def load(people: list[dict]) -> int:
    """Add who is not there yet. Returns how many were added."""
    session, now, added = new_session(), datetime.utcnow(), 0
    for person in people:
        if not person["email"] or session.query(Learner).filter_by(email=person["email"]).first():
            continue
        session.add(Learner(**person, created_at=now, last_active_at=now))
        added += 1
    session.commit()
    return added


if __name__ == "__main__":
    print(load(rows(sys.argv[1])), "learners added")
