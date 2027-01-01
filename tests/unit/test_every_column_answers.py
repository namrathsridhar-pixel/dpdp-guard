"""Stage C1 of specs/16-every-column.md: answers are kept, reused at the next scan, and asked again on change.

One question per table, one list per database for tables that look like things. A saved answer is reused by the next
scan of the same saved database (through the scan's policy: policy.database_policy passes it, see the C1 report) and
asked again when the table's columns or the column's type, shape or link change. No value is ever stored."""

import importlib
import json

import pytest
from every_column_helpers import build, column, md5, person_name, phone, scan, states
from helpers import whole

seq = ("INTEGER", lambda r, i: i + 1)
ABOUT = "About a person, type not known"


def shop_tables(extra_fld=False):
    fld = {"fld_01": ("TEXT", lambda r, i: f"X{i:03d}"), "fld_02": ("INTEGER", lambda r, i: r.randint(1, 9))}
    if extra_fld:
        fld["fld_03"] = ("TEXT", lambda r, i: "y")
    return {
        "customers": {
            "id": seq,
            "full_name": ("TEXT", lambda r, i: person_name(r)),
            "mobile": ("TEXT", lambda r, i: phone(r)),
            "monthly_salary": ("INTEGER", lambda r, i: r.randint(8000, 90000)),
            "row_hash": ("TEXT", lambda r, i: md5(r)),
            "created_at": ("TIMESTAMP", lambda r, i: f"2026-01-{1 + i % 28:02d} 10:00:00"),
        },
        "fld_t001": fld,
        "kyc_queue": {
            "id": seq,
            "liveness": ("REAL", lambda r, i: r.random()),
            "decision": ("TEXT", lambda r, i: r.choice(["ok", "no"])),
        },
        "config": {"key": ("TEXT", lambda r, i: f"k{i}"), "value": ("TEXT", lambda r, i: "1")},
    }


def answers_from(first, at="2026-12-23"):
    """What a person answers after the first scan: as storage.column_answers returns it."""
    inv = first["inventory"]
    table_q = next(q for q in inv["questions"] if q["kind"] == "table" and q["table"] == "fld_t001")
    bulk = next(q for q in inv["questions"] if q["kind"] == "bulk")
    salary = column(first, "customers.monthly_salary")
    base = {"by": "asha", "at": at, "reason": ""}
    return [
        {**base, "table": "fld_t001", "column": None, "answer": "about", "fingerprint": table_q["fingerprint"]},
        {
            **base,
            "table": "kyc_queue",
            "column": None,
            "answer": "not",
            "fingerprint": bulk["fingerprints"]["kyc_queue"],
            "reason": "a queue of machine checks",
        },
        {
            **base,
            "table": "customers",
            "column": "monthly_salary",
            "answer": "not",
            "fingerprint": salary["fingerprint"],
            "reason": "a band code, not a salary",
        },
        {**base, "table": "*record_dates", "column": None, "answer": "not", "fingerprint": ""},
    ]


def test_answers_are_reused_by_the_next_scan():
    url = build(shop_tables())
    first = scan(url)
    second = scan(url, policy={"column_answers": answers_from(first)})
    s = states(second)
    assert s["fld_t001.fld_02"] == ABOUT
    assert s["kyc_queue.decision"] == "Not personal" and "asha" in column(second, "kyc_queue.decision")["reason"]
    assert s["customers.monthly_salary"] == "Not personal"
    assert s["customers.created_at"] == "Not personal"
    asked = {q.get("table") for q in second["inventory"]["questions"]} | {
        t for q in second["inventory"]["questions"] if q["kind"] == "bulk" for t in q["tables"]
    }
    assert "fld_t001" not in asked and "kyc_queue" not in asked and "config" in asked
    assert not [q for q in second["inventory"]["questions"] if q["kind"] == "record_dates"]


def test_an_answer_never_hides_a_proven_value():
    url = build(shop_tables())
    first = scan(url)
    fp = next(q for q in first["inventory"]["questions"] if q["kind"] == "bulk")["fingerprints"]
    customers_fp = __import__("dpdp_guard.scanners.linkage", fromlist=["x"]).table_fingerprint(
        [(c["column"], c["data_type"]) for c in first["inventory"]["columns"] if c["table"] == "customers"]
    )
    said = [
        {
            "table": "customers",
            "column": None,
            "answer": "not",
            "fingerprint": customers_fp,
            "by": "asha",
            "at": "2026-12-23",
            "reason": "",
        }
    ]
    assert fp  # the list exists
    second = scan(url, policy={"column_answers": said})
    assert states(second)["customers.mobile"] == "Proven"
    assert states(second)["customers.full_name"] in ("Likely", "Proven")


def test_a_changed_column_is_asked_again():
    url = build(shop_tables())
    first = scan(url)
    stale = [a | {"fingerprint": "TEXT|mixed|"} if a["column"] == "monthly_salary" else a for a in answers_from(first)]
    second = scan(url, policy={"column_answers": stale})
    c = column(second, "customers.monthly_salary")
    # the old answer no longer applies: the column's name decides again (income or salary since stage A of
    # feat/more-checks; it was "type not known")
    assert c["state"] == "Likely" and c["type"] == "INCOME" and "asked again" in c["reason"]


def test_a_changed_table_is_asked_again():
    first = scan(build(shop_tables()))
    changed = build(shop_tables(extra_fld=True))  # the table gained a column since the answer
    second = scan(changed, policy={"column_answers": answers_from(first)})
    q = next(q for q in second["inventory"]["questions"] if q["kind"] == "table" and q["table"] == "fld_t001")
    assert q["asked_again"] and states(second)["fld_t001.fld_02"] == "Not checked"


# ---------------------------------------------------------------- the app: kept per saved database, shown, refused
@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    return TestClient(app_mod.app), storage, app_mod


def seed(storage, app_mod, url, scan_id="s1", source=True):
    sid = (
        storage.save_source(None, "database", "Shop", "sqlite:///shop.db", {"db_kind": "sqlite"}, "asha")
        if source
        else ""
    )
    storage.create_scan(
        scan_id,
        "",
        "",
        "db",
        db_label="shop.db",
        scan_mode="standard",
        scan_type="org" if source else "public",
        source_id=sid,
        run_kind="run",
    )
    app_mod._work(scan_id, "", "", "", db_url=url, mode="standard")
    assert storage.get_scan(scan_id)["status"] == "done"
    return sid


def test_the_tab_shows_every_column_and_keeps_answers_for_the_saved_database(app_env):
    client, storage, app_mod = app_env
    sid = seed(storage, app_mod, build(shop_tables()))
    page = client.get("/scan/s1?tab=evidence").text
    assert "Data map" in page and "for your answer" in page and "fld_t001" in page
    assert "show you everything we do not recognise" in page
    r = client.post(
        "/scan/s1/columns/answer",
        data={"kind": "table", "table": "fld_t001", "answer": "about"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    r = client.post("/scan/s1/columns/answer", data={"kind": "bulk", "answer": "not"}, follow_redirects=False)
    assert r.status_code == 303
    kept = storage.column_answers(sid)
    assert {a["table"] for a in kept} >= {"fld_t001", "kyc_queue", "config"}
    assert all(a["fingerprint"] for a in kept)
    assert "Answered" in client.get("/scan/s1?tab=evidence").text
    listed = client.get(f"/sources/{sid}/column-answers").json()
    assert listed["given"] >= 3 and listed["answers"]
    assert storage.column_answers(sid, org_id="another-org") == []


@pytest.mark.parametrize("reason", ["ask 9823412765 about it", "mail asha.verma81@gmail.com"])
def test_a_reason_with_personal_details_is_refused_and_nothing_is_kept(app_env, reason):
    client, storage, app_mod = app_env
    sid = seed(storage, app_mod, build(shop_tables()))
    r = client.post(
        "/scan/s1/columns/answer", data={"kind": "table", "table": "fld_t001", "answer": "not", "reason": reason}
    )
    assert r.status_code == 400 and storage.column_answers(sid) == []
    assert not storage.db().execute("SELECT * FROM column_answers").fetchall()


def test_an_external_check_keeps_no_answer(app_env):
    client, storage, app_mod = app_env
    seed(storage, app_mod, build(shop_tables()), source=False)
    r = client.post("/scan/s1/columns/answer", data={"kind": "table", "table": "fld_t001", "answer": "about"})
    assert r.status_code == 400 and "external check" in r.text


def test_stored_answers_hold_no_value(app_env):
    client, storage, app_mod = app_env
    seed(storage, app_mod, build(shop_tables()))
    client.post("/scan/s1/columns/answer", data={"kind": "bulk", "answer": "not"})
    client.post(
        "/scan/s1/columns/answer",
        data={
            "kind": "column",
            "table": "customers",
            "column": "monthly_salary",
            "answer": "not",
            "reason": "band code",
        },
    )
    dumped = json.dumps([dict(r) for r in storage.db().execute("SELECT * FROM column_answers").fetchall()])
    for word in ("Verma", "Sharma", "X001", "k1"):
        assert word not in dumped


def test_an_answer_for_one_column_and_the_columns_that_look_the_same(app_env):
    """Stage C2: say what one column is, see the similar ones, tick them. Nothing is applied by itself."""
    client, storage, app_mod = app_env
    tables = shop_tables()
    batch = ("TEXT", lambda r, i: f"P{r.randint(100, 999)}")
    tables["customers"]["print_batch"] = batch
    tables["order_items_x"] = {
        "customer_id": ("INTEGER", lambda r, i: r.randint(1, 60)),
        "print_batch": batch,
        "seen": ("TEXT", lambda r, i: "ok"),
    }
    sid = seed(storage, app_mod, build(tables))
    page = whole(client, "s1")
    assert "Say what a column is" in page and "look the same" not in page
    data = {"kind": "column", "table": "customers", "column": "print_batch", "answer": "not", "reason": "print job"}
    assert client.post("/scan/s1/columns/answer", data=data, follow_redirects=False).status_code == 303
    page = whole(client, "s1")
    assert "look the same" in page and "order_items_x.print_batch" in page
    assert {(a["table"], a["column"]) for a in storage.column_answers(sid)} == {("customers", "print_batch")}
    pick = {"kind": "similar", "table": "customers", "column": "print_batch", "answer": "not"}
    bad = client.post("/scan/s1/columns/answer", data={**pick, "pick": ["order_items_x::seen"]}, follow_redirects=False)
    assert bad.status_code == 400, "only a column that was suggested"
    assert client.post("/scan/s1/columns/answer", data=pick, follow_redirects=False).status_code == 400, "tick one"
    client.post("/scan/s1/columns/answer", data={**pick, "pick": ["order_items_x::print_batch"]})
    kept = {(a["table"], a["column"]): a for a in storage.column_answers(sid)}
    assert kept[("order_items_x", "print_batch")]["answer"] == "not"
    assert "customers.print_batch" in kept[("order_items_x", "print_batch")]["reason"]
