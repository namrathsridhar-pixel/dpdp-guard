"""A table that is not there any more, on every page that could call it a repair (specs/17). Made-up data only.

SQLite stands in for a database that hides tables (dialects.lists_every_table); test_lost_access_live.py does the same
with real servers."""

import csv
import html
import io
import random
import re
import sqlite3

import pytest
from helpers import as_user, member

from dpdp_guard import diff, journey, record, scenarios
from dpdp_guard.scanners import dialects

RULE = "DB-SEC-001"


class Shop:
    def __init__(self, env, path, monkeypatch):
        self.env, self.path, self.storage, self.n, self.r = env, path, env[2], 0, random.Random(4)
        self.admin = as_user(env, member(self.storage, "asha", [])["id"])
        self.officer = as_user(env, member(self.storage, "meera", ["compliance_manager"])["id"])
        self.sid = self.storage.save_source(None, "database", "Shop", "sqlite:///s.db", {"db_kind": "sqlite"}, "asha")
        monkeypatch.setattr(dialects, "lists_every_table", lambda _: False)
        self.do("CREATE TABLE orders(id INTEGER PRIMARY KEY, city TEXT, created_at TEXT)")
        self.do("INSERT INTO orders VALUES(?,?,?)", [(i, "Pune", "2026-11-02") for i in range(60)])
        self.bad("dealers")

    def do(self, sql, rows=None):
        with sqlite3.connect(self.path) as c:
            c.executemany(sql, rows) if rows is not None else c.execute(sql)
        c.close()

    def bad(self, table):
        self.do(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY, full_name TEXT, aadhaar_number TEXT, created_at TEXT)")
        rows = [(i, "Asha Rao", scenarios.aadhaar_like(self.r), "2026-11-02") for i in range(60)]
        self.do(f"INSERT INTO {table} VALUES(?,?,?,?)", rows)

    def scan(self):
        from dpdp_guard import app

        self.n += 1
        name = f"s{self.n}"
        self.storage.create_scan(
            name,
            "",
            "",
            "db",
            db_label="s.db",
            scan_mode="standard",
            scan_type="org",
            source_id=self.sid,
            run_kind="run",
        )
        self.storage._exec("UPDATE scans SET created_at=? WHERE id=?", (1_790_000_000 + self.n * 86400, name))
        app._work(name, "", "", "", db_url=f"sqlite:///{self.path}", mode="standard")
        assert self.storage.get_scan(name)["status"] == "done"
        return name

    def report(self, name):
        return self.storage.get_scan(name)["report"]

    def gaps(self, client=None, **more):
        said = (client or self.officer).get("/history", params={"view": "gaps", "source": self.sid, **more}).text
        rows = re.findall(r'data-gap="([\w-]+)" data-status="(\w+)">(.*?)<!-- gap -->', said, re.S)
        return {rid: (status, words(text)) for rid, status, text in rows}, words(said)


def words(page):
    page = re.sub(r"<(script|style).*?</\1>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


@pytest.fixture
def shop(env, tmp_path, monkeypatch):
    return Shop(env, tmp_path / "shop.db", monkeypatch)


@pytest.fixture
def lost(shop):
    shop.scan()
    shop.do("DROP TABLE dealers")
    shop.scan()
    return shop


def test_the_result_says_at_the_top_which_tables_were_not_there(lost):
    said = "1 table of the last scan was not there this time: dealers."
    page = words(lost.admin.get("/scan/s2").text)
    assert said in page and "A check that passed says nothing about it." in page
    assert "was not there this time" not in words(lost.admin.get("/scan/s1").text)
    assert lost.report("s2")["lost_tables"] == {"tables": ["dealers"], "earlier": False}
    from dpdp_guard.report import render_html

    assert said in words(render_html(lost.report("s2"), printable=True))  # the PDF and the evidence pack
    lost.scan()
    assert "1 table of earlier scans was not there this time: dealers." in words(lost.admin.get("/scan/s3").text)


def test_history_says_not_checked_again_and_asks_what_happened(lost):
    rows, page = lost.gaps()
    status, text = rows[RULE]
    assert status == "unchecked" and "Not checked again since 22 Sep 2026" in text
    assert "The table dealers was not there in the last scan." in text
    assert "It was deleted on purpose" in text and "We lost the right to read it" in text
    assert "0 fixed, and confirmed by a scan" in page and RULE not in lost.gaps(status="fixed")[0]
    scans = words(lost.officer.get(f"/history?source={lost.sid}").text)
    assert "1 table was not there" in scans and "1 fixed" not in scans
    assert "Tables that were not there" in lost.officer.get(f"/history.csv?source={lost.sid}").text


def answer(client, said, table="dealers", scan="s2", column=""):
    data = {"table": table, "column": column, "said": said}
    return client.post(f"/scan/{scan}/table/missing", data=data, follow_redirects=False)


def test_deleted_on_purpose_is_said_by_a_person_and_is_never_a_repair(lost):
    assert answer(lost.admin, "deleted").status_code == 403  # the same right as "Not an issue"
    assert lost.gaps(lost.admin)[0][RULE][0] == "unchecked" and "deleted on purpose" not in lost.gaps(lost.admin)[1]
    for bad in ({"table": "orders"}, {"table": "no_such_table"}, {"said": "fixed"}, {"scan": "s1"}):
        assert answer(lost.officer, **{"said": "deleted", **bad}).status_code == 400
    r = answer(lost.officer, "deleted")
    assert r.status_code == 303 and r.headers["location"].startswith("/history?view=gaps")
    rows, page = lost.gaps()
    assert rows[RULE][0] == "gone" and "No longer applies" in rows[RULE][1]
    assert re.search(r"Meera said on \d\d \w+ \d{4} that this table was deleted on purpose\.", rows[RULE][1])
    assert "0 fixed, and confirmed by a scan" in page
    text = lost.officer.get(f"/history.csv?view=gaps&source={lost.sid}").content.decode("utf-8-sig")
    row = next(r for r in csv.DictReader(io.StringIO(text)) if r["Check"] == RULE)
    assert row["Status"] == "No longer applies" and not row["Fixed on"] and "Meera said" in row["Said by a person"]
    assert any(a["action"] == "table.missing" and "dealers" in str(a) for a in lost.storage.audit_log(20))
    # a wrong click can be taken back
    assert answer(lost.officer, "withdraw").status_code == 303 and lost.gaps()[0][RULE][0] == "unchecked"


def test_the_answer_ends_when_the_table_is_there_again(lost):
    answer(lost.officer, "deleted")
    lost.bad("dealers")
    lost.scan()
    status, text = lost.gaps()[0][RULE]
    assert status == "open" and "deleted on purpose" not in text and "came back after a fix" not in text
    lost.do("DROP TABLE dealers")
    lost.scan()
    assert lost.gaps()[0][RULE][0] == "unchecked"


def test_we_lost_the_right_keeps_it_open_with_a_hint(lost):
    answer(lost.officer, "lost")
    status, text = lost.gaps()[0][RULE]
    assert status == "unchecked" and "Give the account the right to read it and scan again" in text
    assert "It was deleted on purpose" in text  # the other answer can still be given


def test_what_changed_never_calls_a_lost_table_better(lost):
    d = diff.changes(lost.report("s2"), lost.report("s1"))
    assert not any("no longer holding" in x or RULE in x for x in d["better"]), d["better"]
    assert any("dealers.aadhaar_number" in x and "not read again" in x for x in d["lines"])
    lost.bad("dealers")
    lost.do("UPDATE dealers SET aadhaar_number = 'XXXXXXXX' || substr(aadhaar_number, 9)")
    lost.scan()
    d = diff.changes(lost.report("s3"), lost.report("s1"))
    assert any(RULE in x for x in d["better"])  # a real repair is still good news


def test_whats_new_does_not_say_no_longer_seen(lost):
    n = journey.news(lost.report("s1"), lost.report("s2"))
    assert not n["gone"] and n["unread"] and "dealers.aadhaar_number" in str(n["unread"])
    page = words(lost.officer.get("/whats-new").text)
    assert "Not read again: Aadhaar" in page and "No longer seen" not in page
    lost.bad("dealers")
    lost.do("UPDATE dealers SET aadhaar_number = 'none'")
    lost.scan()
    n = journey.news(lost.report("s1"), lost.report("s3"))
    assert not any("dealers.aadhaar_number" in str(x) for x in n["unread"])


def test_the_guided_view_does_not_say_that_nothing_is_open(lost):
    lost.officer.cookies.set("dpdp_view", "guided")
    page = words(lost.officer.get("/").text)
    assert "1 table of the last scan of Shop was not there: dealers" in page


@pytest.mark.parametrize("change", ["column", "table", "rows"])
def test_a_second_look_never_calls_a_missing_place_fixed(shop, change):
    from dpdp_guard import app, routes_places
    from dpdp_guard.scanners import database

    shop.scan()
    sql = {"column": "ALTER TABLE dealers DROP COLUMN aadhaar_number", "table": "DROP TABLE dealers"}
    shop.do(sql.get(change, "DELETE FROM dealers"))
    from dpdp_guard import engine, places

    p = places.one(app._reviewed(shop.storage.get_scan("s1")), "dealers.aadhaar_number")
    d = database.scan_database(f"sqlite:///{shop.path}", max_values=100, only="dealers")
    status, says = routes_places.judge(p, d, engine)
    assert (
        status != "fixed" and says and (status == "unknown" or change == "rows")
    )  # its name alone is still a question


def test_scans_before_this_change_still_open(shop):
    """An entry and a report of an older version hold no list of tables."""
    shop.scan()
    rep = shop.report("s1")
    rep["inventory"]["database"].pop("looked")
    shop.storage.update_scan("s1", report=rep)
    shop.storage._exec("DELETE FROM scan_record WHERE scan_id='s1'", ())
    old = {k: v for k, v in record.entry(rep).items() if k != "looked"} | {"v": 1}
    for row in old["results"].values():
        row.pop("p", None)
    shop.storage.record_add("s1", old)
    shop.do("DROP TABLE dealers")
    shop.scan()
    status, text = shop.gaps()[0][RULE]
    assert status == "unchecked" and "The table dealers was not there in the last scan." in text
    assert "1 table of the last scan was not there this time: dealers." in words(shop.admin.get("/scan/s2").text)
    assert answer(shop.officer, "deleted").status_code == 303 and shop.gaps()[0][RULE][0] == "gone"


def test_an_answer_goes_when_its_scan_is_deleted(lost):
    answer(lost.officer, "deleted")
    with lost.storage.together() as conn:
        lost.storage.source_drop(conn, lost.sid)
    assert not lost.storage._all("SELECT * FROM missing_places", ())
