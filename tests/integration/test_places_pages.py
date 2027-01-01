"""The pages of a database result shown as places: Overview, Fix list, one place, Data map, owners, a second look."""

import csv
import io
import re
import sqlite3
import time

import pytest
from helpers import as_user, member, whole

from dpdp_guard import app as web
from dpdp_guard import places, scenarios, storage


@pytest.fixture
def demo(env, monkeypatch):
    """A saved demo database, scanned once. Returns (client, scan id, path of the database file)."""
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    client = as_user(env, member(env[2], "asha", [])["id"])
    scenarios.load("negative", "asha")
    src = next(s for s in storage.list_sources() if s["kind"] == "database")
    _repo, _token, _site, url = web._source_job(src)
    r = client.post(f"/sources/{src['id']}/run", follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    for _ in range(3600):  # a busy computer may need more than half a minute for 340,000 rows
        row = next(iter(storage.list_scans(5)), None)
        if row and row["status"] != "running":
            break
        time.sleep(0.05)
    assert row and row["status"] == "done", row
    return client, row["id"], url.removeprefix("sqlite:///")


def test_the_walk_through_a_database_result(demo, env):
    client, sid, path = demo
    page = whole(client, sid)
    head = lambda c: tuple(
        map(int, re.search(r'class="f">(\d+)</b>to fix.*?class="r">(\d+)<', c.get(f"/scan/{sid}").text, re.S).groups())
    )
    assert head(client) == (7, 6)
    assert len(set(re.findall(r'href="(/issues/\w+)"', page))) == 13, "every place once"
    assert "Aadhaar" in page and "Informational matches" not in page

    key = "learners.aadhaar_number"
    place = client.get(f"/scan/{sid}/place/{key}").text
    for words in (
        "40,000 full Aadhaar numbers, not masked or encrypted",
        "See it yourself",
        "Very sure",
        "Replace with a token",
        "Rule 6",
    ):
        assert words in place
    assert "sqlite" not in place.lower() or "substr" in place

    # who and by when: kept for the table, shown on the list, the page and the plan
    r = client.post(f"/scan/{sid}/place/work", data={"group": "learners", "owner": "Data team", "due": "2027-01-15"})
    assert "Data team" in r.text and "2027-01-15" in client.get(f"/scan/{sid}/place/{key}").text
    rows = list(csv.reader(io.StringIO(client.get(f"/scan/{sid}/plan.csv").text.lstrip("\ufeff"))))
    assert len(rows) == 14 and next(r for r in rows if r[1] == key)[6:8] == ["Data team", "2027-01-15"]
    columns = list(csv.reader(io.StringIO(client.get(f"/scan/{sid}/columns.csv").text.lstrip("\ufeff"))))
    assert len(columns) == 55
    for bad in ({"group": "nope"}, {"group": "learners", "owner": "a@b.example"}, {"group": "learners", "due": "soon"}):
        assert client.post(f"/scan/{sid}/place/work", data=bad).status_code == 400

    # a second look: nothing changed, then fixed, and the scan itself stays as it was
    again = client.post(f"/scan/{sid}/place/check", data={"place": key}).text
    assert "nothing changed" in again
    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE learners SET aadhaar_number = 'tok_' || lower(hex(randomblob(12))) WHERE aadhaar_number <> ''"
        )
    again = client.post(f"/scan/{sid}/place/check", data={"place": key}).text
    assert "was not found any more" in again
    page = whole(client, sid)
    assert head(client) == (7, 6)  # only a scan of the whole system closes an issue
    # a consent check compares two tables: never offered alone
    assert client.post(f"/scan/{sid}/place/check", data={"place": "notification_queue.scheduled_at"}).status_code == 400

    # a decision takes the whole place off the list; an Admin who only runs the scans may not decide
    data = {"place": "support_tickets.description", "decision": "not_issue", "reason": web.points.DISMISS_REASONS[0]}
    assert client.post(f"/scan/{sid}/place/decision", data=data).status_code == 403
    client = as_user(env, member(env[2], "meera", ["compliance_manager"])["id"])
    gone = "support_tickets.description"
    reason = web.points.DISMISS_REASONS[0]
    assert client.post(f"/scan/{sid}/place/decision", data={"place": gone, "decision": "not_issue"}).status_code == 400
    client.post(f"/scan/{sid}/place/decision", data={"place": gone, "decision": "not_issue", "reason": reason})
    assert head(client) == (7, 5) and "Not an issue" in client.get(f"/scan/{sid}/place/{gone}").text
    client.post(f"/scan/{sid}/place/decision", data={"place": "kyc_records.id_scan", "decision": "confirmed"})
    assert head(client) == (8, 4)


def test_no_real_value_reaches_the_new_pages(demo):
    client, sid, path = demo
    with sqlite3.connect(path) as db:
        real = [r[0] for r in db.execute("SELECT aadhaar_number FROM learners WHERE aadhaar_number <> '' LIMIT 300")]
        real += [r[0] for r in db.execute("SELECT card_number FROM payments LIMIT 300")]
        real += [r[0] for r in db.execute("SELECT email FROM learners LIMIT 300")]
    built = places.build(web._reviewed(storage.get_scan(sid)))
    text = whole(client, sid) + client.get(f"/scan/{sid}/plan.csv").text + client.get(f"/scan/{sid}/columns.csv").text
    text += "".join(client.get(f"/scan/{sid}/place/{p['key']}").text for p in built["places"])
    digits = re.sub(r"[^0-9]+", " ", text)
    for v in real:
        assert v not in text, "a real value is on a page"
        if "@" not in v:
            assert re.sub(r"\D", "", v) not in digits
