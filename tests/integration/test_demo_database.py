""" "Load demo" on the Database tab: a private PostgreSQL when there is one, the built-in file when not, and never a
change to anything a person made. PostgreSQL itself is replaced here; its real run is in tests/e2e."""

import time

import pytest
from helpers import as_user, member

from dpdp_guard import demo_db, scenarios


@pytest.fixture
def demo(env, monkeypatch, tmp_path):
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    small = dict.fromkeys(scenarios.ROWS, 40)
    monkeypatch.setattr(scenarios, "ROWS", small)
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo_db._state.clear()
    demo_db._state["state"] = "idle"
    admin = member(env[2], "asha", [])
    return as_user(env, admin["id"]), env[2]


def load(client, scenario="negative"):
    r = client.post("/demo/database", data={"scenario": scenario})
    assert r.status_code == 200, r.text
    for _ in range(200):
        s = client.get("/demo/database").json()
        if s["state"] != "working":
            return s
        time.sleep(0.05)
    raise AssertionError("never ready")


def test_without_postgresql_the_same_data_comes_from_a_file_and_the_page_says_so(demo, monkeypatch):
    client, storage = demo
    s = load(client)
    assert s["state"] == "ready" and "not installed" in s["note"] and s["where"] == "Built-in database file"
    assert s["fields"]["database"].endswith(".db") and s["fields"]["host"] == "This computer"
    assert "password" not in str(s).lower()  # the page shows dots; the password itself never leaves the server
    src = storage.get_source(s["source_id"])
    assert src["name"] == demo_db.NAMES["negative"] and src["settings"]["db_kind"] == "sqlite"
    import dpdp_guard.app as app_mod

    jobs = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: jobs.append(a))
    r = client.post("/scan", data={"mode": "database", "demo_source": s["source_id"]}, follow_redirects=False)
    assert r.status_code == 303 and len(jobs) == 1
    assert storage.get_scan(r.headers["location"].rsplit("/", 1)[-1])["source_id"] == s["source_id"]


def test_loading_twice_keeps_one_source_for_each_demo(demo):
    client, storage = demo
    first, again, other = load(client), load(client), load(client, "positive")
    assert first["source_id"] == again["source_id"] != other["source_id"]
    assert len([x for x in storage.list_sources() if x["kind"] == "database"]) == 2


def test_the_register_is_filled_only_when_it_is_empty_or_holds_demo_entries(demo):
    storage = demo[1]
    fill = lambda s="negative": demo_db.prepare(s, "asha")["records"]
    assert fill() is True
    assert fill("positive") is True  # the other demo's entries make way
    storage.register_save({"category": "EMAIL", "purpose": "Our own entry"}, "asha", "default", None)
    before = storage.register_rows("default")
    assert fill() is False and storage.register_rows("default") == before


def test_someone_who_may_not_edit_the_register_does_not_fill_it(demo):
    client, storage = demo  # an Admin adds sources; the register belongs to the Compliance manager
    assert load(client)["records"] is False and not storage.register_rows("default")


def test_a_person_s_own_policy_answers_are_never_replaced(demo):
    storage = demo[1]
    storage.policy_save("contacts", {"dpo_name": "Our own answer"}, "asha")
    assert demo_db.prepare("negative", "asha")["records"] is False
    assert storage.policy_get()["contacts"] == {"dpo_name": "Our own answer"} and not storage.register_rows("default")


def test_an_answer_changed_during_the_demo_stays_and_the_register_follows_the_demo(demo):
    """The client demo corrects one policy answer and ends with the well-protected company: no left-over gap there."""
    from dpdp_guard import scenarios

    storage = demo[1]
    demo_db.prepare("negative", "asha")
    storage.policy_save("contacts", {**storage.policy_get()["contacts"], "response_days": 30}, "asha")
    assert demo_db.prepare("positive", "asha")["records"] is True
    assert storage.policy_get()["contacts"]["response_days"] == 30
    kinds = {r["category"] for r in storage.register_rows("default")}
    assert kinds == {r["category"] for r in scenarios.register_rows("positive")}


def test_a_server_that_will_not_start_falls_back_to_the_file(demo, monkeypatch, tmp_path):
    client, _ = demo
    monkeypatch.setattr(demo_db, "tools", lambda: tmp_path)
    monkeypatch.setattr(demo_db.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(demo_db, "_call", lambda *a, **k: 1)
    s = load(client)
    assert s["state"] == "ready" and "could not be set up" in s["note"]


def test_with_a_company_sign_in_only_in_demo_mode_and_for_people_who_may_add_sources(env, monkeypatch):
    admin, viewer = member(env[2], "asha", []), member(env[2], "vera", ["viewer"])
    assert as_user(env, admin["id"]).post("/demo/database", data={"scenario": "negative"}).status_code == 404
    assert as_user(env, admin["id"]).get("/demo/database").status_code == 404
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    assert as_user(env, viewer["id"]).post("/demo/database", data={"scenario": "negative"}).status_code == 403
    assert as_user(env, admin["id"]).post("/demo/database", data={"scenario": "../x"}).status_code == 400


def test_values_are_escaped_for_the_copy_into_postgresql():
    assert demo_db._text(None) == r"\N" and demo_db._text(b"\x01\xff") == r"\\x01ff"
    assert demo_db._text("a\tb\nc\\d") == "a\\tb\\nc\\\\d" and demo_db._text(5) == "5"


@pytest.mark.parametrize("scenario", ["positive", "negative"])
def test_personal_data_found_always_says_whether_it_is_safe(tmp_path, scenario):
    """ "No gaps found" next to "Aadhaar found" read like a contradiction: each type now says how it is protected."""
    from dpdp_guard import engine, findings, points, report

    path = scenarios.write_database(tmp_path / "x.db", scenario)
    r = report.run_scan(db_url=f"sqlite:///{path}", mode="standard")
    found = {x["label"]: x for x in findings.build(engine.reviewed(r, {}), points.compute(r))["found"]}
    assert all(x["says"] and x["columns"] for x in found.values())
    assert found["Name"]["tone"] == "ok" or scenario == "negative"
    if scenario == "positive":
        assert {x["tone"] for x in found.values()} == {"ok"}
        assert (
            found["Aadhaar number"]["says"] == "Protected: token"
            and found["Phone number"]["says"] == "Protected: hashed"
        )
        assert found["Email"]["says"] == "Readable, which is fine here"
    else:
        for bad in ("Aadhaar number", "PAN", "Payment card", "UPI ID", "Phone number"):  # the phone is in a log table
            assert found[bad]["tone"] == "bad", bad
        assert found["Email"]["tone"] == "ok"


def test_hidden_values_are_named_by_their_column_and_readable_ones_by_what_they_are(tmp_path):
    import hashlib
    import random
    import sqlite3

    from dpdp_guard import report

    rng, path = random.Random(3), tmp_path / "q.db"
    c = sqlite3.connect(path)
    c.execute(
        "CREATE TABLE people(id INTEGER PRIMARY KEY, pan_token TEXT, aadhaar_masked TEXT, mobile_hash TEXT, "
        "pan_encrypted TEXT, note_code TEXT, ref1 TEXT, created_at DATE)"
    )
    for i in range(200):
        aadhaar, pan = scenarios.aadhaar_like(rng), scenarios.pan_like(rng)
        code = hashlib.sha256(pan.encode()).hexdigest()
        row = (
            i,
            "tok_" + code[:24],
            "XXXX XXXX " + aadhaar[-4:],
            code,
            pan,
            aadhaar,
            "tok_" + code[24:48],
            "2026-01-01",
        )
        c.execute("INSERT INTO people VALUES(?,?,?,?,?,?,?,?)", row)
    c.commit()
    c.close()
    r = report.run_scan(db_url=f"sqlite:///{path}", mode="standard")
    seen = {x["name"]: (x["label"], x["state"]) for t in report.personal_data_view(r)["tables"] for x in t["columns"]}
    assert seen["pan_token"] == ("PAN", "protected") and seen["mobile_hash"] == ("Phone number", "protected")
    assert seen["aadhaar_masked"] == ("Aadhaar number", "protected")
    assert seen["pan_encrypted"] == ("PAN", "readable")  # the name says encrypted, the values say otherwise
    assert seen["note_code"] == ("Aadhaar number", "readable")  # an innocent name does not hide it
    assert "ref1" not in seen  # hidden values under a vague name: nothing can say what they stand for


@pytest.fixture
def plain(tmp_path, monkeypatch):
    """The app as people start it: no sign-in and no demo mode."""
    import importlib

    from fastapi.testclient import TestClient

    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 40))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo_db._state.clear()
    demo_db._state["state"] = "idle"
    yield TestClient(app_mod.app, base_url="http://127.0.0.1"), storage, app_mod
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


@pytest.mark.parametrize("scenario", ["negative", "positive"])
def test_both_databases_are_there_without_demo_mode_and_can_be_scanned(plain, scenario):
    c, storage, _ = plain
    page = c.get("/systems/new").text
    assert "Load demo database: with problems" in page and "Load demo database: without problems" in page
    ready = load(c, scenario)
    sid = c.post("/scan", data={"mode": "database", "demo_source": ready["source_id"]}).url.path.rsplit("/", 1)[-1]
    for _ in range(400):
        row = storage.get_scan(sid)
        if row["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert row["status"] == "done"
    failed = [k for k, v in row["report"]["rule_status"].items() if v == "FAIL"]
    assert bool(failed) == (scenario == "negative")


def test_without_demo_mode_no_other_file_can_be_opened(plain):
    """Also none that lies in the demo folder, and none outside it."""
    from dpdp_guard.demo import data_dir

    c, storage, app_mod = plain
    load(c)
    (data_dir() / "other.db").write_bytes(b"SQLite format 3")
    for name in ("other.db", "../t.db", "/etc/passwd", "sqlite:///../t.db", ""):
        assert app_mod._demo_path(name) is None
    assert app_mod._demo_path(scenarios.db_file("negative").name)
    assert c.get("/demo-site/before/").status_code == 404
    assert c.post("/demo/scenario", data={"scenario": "negative"}).status_code == 404


def test_they_can_be_switched_off(plain, monkeypatch):
    c, *_ = plain
    monkeypatch.setenv("DPDP_DEMO_DATABASES", "0")
    assert "Load demo database" not in c.get("/systems/new").text and c.get("/demo/database").status_code == 404
    assert c.post("/demo/database", data={"scenario": "negative"}).status_code == 404
