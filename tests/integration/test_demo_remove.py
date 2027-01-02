"""Remove demo data: every way of loading it is remembered, and removing it leaves everything else exactly as it was."""

import json
import re
import threading
import uuid

import pytest
from helpers import as_user, member, older_demo, older_scenario

from dpdp_guard import demo, demo_data, demo_db, scenarios

OWN = {"category": "EMAIL", "purpose": "Our own purpose", "basis": "Consent (s.6)", "retention": "2 years"}
OURS = {"dpo_name": "Our DPO", "dpo_email": "dpo@ours.example"}


@pytest.fixture
def store(env, monkeypatch):
    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 40))
    monkeypatch.setattr(demo_db, "tools", lambda: None)
    demo_db._state.clear()
    demo_db._state["state"] = "idle"
    return env[2]


def content(storage) -> dict:
    """Every table except the ones that only ever grow: audit, history and the list of demo loads."""
    grows = {
        "audit",
        "audit_head",
        "register_history",
        "policy_history",
        "demo_loads",
        "records_history",
        "sqlite_sequence",
    }
    tables = [r[0] for r in storage.db().execute("SELECT name FROM sqlite_master WHERE type='table'")]
    rows = lambda t: sorted(repr(tuple(r)) for r in storage.db().execute(f"SELECT * FROM {t}"))
    return {t: rows(t) for t in tables if t not in grows}


def on_time(work, seconds=20):
    """Run it in a thread of its own: a second lock inside a grouped save fails this test instead of hanging the run."""
    out: list = []

    def run():
        try:
            out.append(("ok", work()))
        except Exception as e:
            out.append(("error", e))

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    assert out, "it never came back: a grouped save asked for the lock again"
    if out[0][0] == "error":
        raise out[0][1]
    return out[0][1]


LOADS = {
    "register": lambda org="default": demo.load_demo_data("register", "asha", org),
    "register, replace": lambda org="default": demo.load_demo_data("register", "asha", org, replace=True),
    "policy": lambda org="default": demo.load_demo_data("policy", "asha", org),
    "policy, replace": lambda org="default": demo.load_demo_data("policy", "asha", org, replace=True),
    "older register": lambda org="default": older_demo("register", "asha", org),
    "older register, replace": lambda org="default": older_demo("register", "asha", org, replace=True),
    "older policy": lambda org="default": older_demo("policy", "asha", org),
    "older policy, replace": lambda org="default": older_demo("policy", "asha", org, replace=True),
    "older scenario": lambda org="default": older_scenario("negative", "asha", org),
    "older database": lambda org="default": older_scenario("negative", "asha", org, "database"),
    "scenario": lambda org="default": scenarios.load("negative", "asha", org),
    "database": lambda org="default": demo_db.prepare("negative", "asha", org),
}
WAYS = pytest.mark.parametrize("way", LOADS)


def own(storage, org="default"):
    """What an owner may have entered before: entries, answers, a source and an allowed host."""
    storage.register_save(OWN, "vera", org)
    storage.register_save({**OWN, "category": "HEALTH", "purpose": "Sick leave"}, "vera", org)
    storage.policy_save("contacts", OURS, "vera", org)
    storage.save_source(
        None, "database", "Our shop", "postgresql://10.0.0.5:5432/shop", {"host": "10.0.0.5"}, "vera", None, org
    )


# ---------------------------------------------------------------- saving several things as one
def test_a_group_of_saves_is_kept_completely_or_not_at_all(store):
    before = content(store)
    with pytest.raises(ZeroDivisionError), store.together() as conn:
        store.register_put(conn, OWN, "asha")
        store.policy_put(conn, "contacts", OURS, "asha")
        1 / 0  # noqa: B018
    assert content(store) == before and not store.audit_log()
    with store.together() as conn:
        store.register_put(conn, OWN, "asha")
        store.policy_put(conn, "contacts", OURS, "asha")
    assert store.register_rows()[0]["purpose"] == "Our own purpose" and store.policy_get()["contacts"] == OURS


def test_a_save_that_asks_for_the_lock_again_inside_a_group_says_so_and_never_hangs(store):
    def twice():
        with store.together():
            store.register_rows()

    with pytest.raises(RuntimeError, match="lock"):
        on_time(twice, 5)
    assert on_time(store.register_rows, 5) == []  # and the lock is free again


def test_two_people_saving_at_once_still_wait_for_each_other(store):
    inside, go, order = threading.Event(), threading.Event(), []

    def first():
        with store.together() as conn:
            inside.set()
            go.wait(5)
            store.register_put(conn, OWN, "asha")
            order.append("first")

    a = threading.Thread(target=first)
    b = threading.Thread(target=lambda: (inside.wait(5), store.register_rows(), order.append("second")))
    a.start(), b.start()
    inside.wait(5)
    b.join(0.3)
    assert not order
    go.set()
    a.join(5), b.join(5)
    assert order == ["first", "second"]


@WAYS
def test_every_load_takes_the_lock_only_once(store, way):
    own(store)
    on_time(LOADS[way])
    on_time(lambda: demo_data.plan())
    on_time(lambda: demo_data.remove("asha"))


# ---------------------------------------------------------------- load and remove
@WAYS
@pytest.mark.parametrize("start", ["empty", "own entries"])
def test_removing_leaves_everything_exactly_as_it_was(store, way, start):
    if start != "empty":
        own(store)
    before = content(store)
    LOADS[way]()
    assert content(store) != before
    demo_data.remove("asha")
    assert content(store) == before
    assert not demo_data.plan()["any"]


@pytest.mark.parametrize("first", LOADS)
@pytest.mark.parametrize("second", ["register, replace", "policy, replace", "scenario", "database"])
def test_a_demo_over_a_demo_keeps_what_the_owner_had_first(store, first, second):
    own(store)
    before = content(store)
    LOADS[first]()
    LOADS[second]()
    scenarios.load("positive", "asha")
    demo_data.remove("asha")
    assert content(store) == before


def test_the_history_and_the_audit_log_only_grow(store):
    own(store)
    LOADS["older scenario"]()
    count = lambda t: [tuple(r) for r in store.db().execute(f"SELECT * FROM {t} ORDER BY rowid")]
    was = {t: count(t) for t in ("audit", "register_history", "policy_history")}
    demo_data.remove("asha")
    for t, rows in was.items():
        assert count(t)[: len(rows)] == rows, t
    new = count("audit")[len(was["audit"]) :]
    assert len(new) == 1 and new[0][2] == "demo.removed"
    assert re.fullmatch(r"[\d a-z,]+", new[0][4]) and "Academy" not in new[0][4]  # numbers only


def test_an_entry_that_a_person_changed_stays_unless_it_is_ticked(store):
    own(store)
    before = content(store)
    LOADS["older scenario"]()
    rows = {r["category"]: r for r in store.register_rows()}
    store.register_save({**rows["EMAIL"], "purpose": "Changed by us"}, "vera", "default", rows["EMAIL"]["id"])
    store.policy_save("breach", {**store.policy_get()["breach"], "owner": "Our own owner"}, "vera")
    p = demo_data.plan()
    assert sorted(x["name"] for x in p["changed"]) == ["Breach response", "Email"]
    ticked = [x["key"] for x in p["changed"]]
    res = demo_data.remove("asha")
    assert res["stay"] == 2
    left = store.register_rows()
    assert [r["purpose"] for r in left if r["category"] == "EMAIL"] == ["Changed by us"]
    assert store.policy_get()["breach"]["owner"] == "Our own owner" and store.policy_get()["contacts"] == OURS
    demo_data.remove("asha", changed=ticked)
    assert content(store) == before


def test_a_tick_counts_only_for_the_text_the_person_saw(store):
    """Somebody changes the entry again while the dialog is open: the new text was never shown, so it stays."""
    LOADS["older register"]()
    row = store.register_rows()[0]
    store.register_save({**row, "purpose": "One"}, "vera", "default", row["id"])
    seen = [x["key"] for x in demo_data.plan()["changed"]]
    store.register_save({**row, "purpose": "Two"}, "vera", "default", row["id"])
    demo_data.remove("asha", changed=seen)
    assert [r["purpose"] for r in store.register_rows()] == ["Two"]


def test_an_own_entry_written_later_stays_and_is_not_overwritten(store):
    own(store)
    LOADS["older scenario"]()
    mail = next(r for r in store.register_rows() if r["category"] == "EMAIL")
    store.register_delete(mail["id"], "vera")
    new = store.register_save({**OWN, "purpose": "Written after the demo"}, "vera")
    res = demo_data.remove("asha")
    rows = {r["category"]: r for r in store.register_rows()}
    assert rows["EMAIL"]["id"] == new and rows["EMAIL"]["purpose"] == "Written after the demo"
    assert rows["HEALTH"]["purpose"] == "Sick leave" and len(rows) == 2
    assert res["own_newer"] == 1


def test_own_answers_that_are_the_same_as_the_demo_are_not_taken_for_demo_data(store):
    store.policy_save("protection", {"stricter": "No"}, "vera")
    before = content(store)
    LOADS["older policy, replace"]()
    demo_data.remove("asha")
    assert content(store) == before


def test_only_this_page(store):
    LOADS["scenario"]()
    demo_data.remove("asha", what="register")
    assert not store.register_rows() and len(store.policy_get()) > 5 and store.list_sources()
    demo_data.remove("asha", what="policy")
    assert set(store.policy_get()) == {"_meta"} and store.list_sources()
    demo_data.remove("asha")
    assert not store.list_sources()


def test_another_organisation_is_never_touched(store):
    own(store, "other")
    scenarios.load("negative", "olga", "other")
    before = content(store)
    own(store)
    mine = content(store)
    scenarios.load("negative", "asha")
    assert {s["org_id"] for s in store.list_sources()} == {"default"} and len(store.list_sources("other")) == 2
    demo_data.remove("asha")
    assert content(store) == mine and mine != before
    assert scenarios.db_file("negative").exists()  # the other organisation still scans this file
    demo_data.remove("olga", "other")
    assert not scenarios.db_file("negative").exists()


# ---------------------------------------------------------------- the demo database
def scan_of(storage, sid, status="done"):
    scan = uuid.uuid4().hex[:10]
    storage.create_scan(scan, "", "", "Demo", db_label="x", source_id=sid, scan_type="org", scan_mode="deep")
    storage.update_scan(scan, status=status)
    storage.record_add(scan, {"v": 1})
    storage.locators_save(scan, [{"table": "t", "keys": [1]}])
    storage._exec("INSERT INTO page_pictures VALUES(?,?,?,?,?,?)", (scan, "k", "t", "p", b"j", 1.0))
    storage.place_check_save(scan, "t.c", "fixed", "ok", "asha")
    storage.work_save("source:" + sid, "t", "Asha", "2027-01-01", "asha")
    storage.column_answer_save(sid, "t", "c", "not", "", "", "asha")
    storage.save_review("default", scan, "i1", "DB-SEC-001", "not_issue", "Test data", "asha")
    storage.request_resolution("default", scan, "DB-SEC-001", "i2", "na", "r", "e", "b", "asha")
    storage.grant_on_source("u1", "contributor", sid, {"name": "asha"})
    plan = storage.add_schedule("", "", "Demo", 7, "asha")
    storage._exec("UPDATE schedules SET source_id=? WHERE id=?", (sid, plan))
    return scan


def test_the_demo_database_goes_with_its_scans_and_all_that_hangs_on_them(store):
    own(store)
    keep = store.list_sources()[0]["id"]
    scan_of(store, keep)
    before = content(store)
    sid = demo_db.prepare("negative", "asha")["source_id"]
    scan_of(store, sid)
    p = demo_data.plan()
    assert [(s["name"], s["scans"]) for s in p["sources"]] == [(demo_db.NAMES["negative"], 1)]
    demo_data.remove("asha")
    assert content(store) == before


def test_a_running_scan_is_never_cut_off(store):
    sid = LOADS["database"]()["source_id"]
    scan = scan_of(store, sid, "running")
    before = content(store)
    with pytest.raises(demo_data.Refused, match="A scan of the demo database is running. Stop it first."):
        demo_data.remove("asha")
    assert content(store) == before and scenarios.db_file("negative").exists()
    store.update_scan(scan, status="done")
    demo_data.remove("asha")
    assert not store.list_sources()


def test_nothing_is_removed_while_the_demo_database_is_being_prepared(store):
    LOADS["register"]()
    demo_db._state.update(state="working")
    with pytest.raises(demo_data.Refused, match="being prepared"):
        demo_data.remove("asha")
    assert store.register_rows()


def test_an_error_in_the_middle_changes_nothing_and_deletes_no_file(store, monkeypatch):
    own(store)
    LOADS["database"]()
    before = content(store)
    monkeypatch.setattr(store, "source_drop", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        demo_data.remove("asha")
    assert content(store) == before and scenarios.db_file("negative").exists()


def test_the_demo_files_are_deleted_and_the_page_forgets_the_database(store):
    LOADS["database"]()
    demo_db._state.update(state="ready")
    other = demo.data_dir() / "notes.txt"
    other.write_text("ours", encoding="utf-8")
    demo_data.remove("asha")
    assert not scenarios.db_file("negative").exists() and other.read_text(encoding="utf-8") == "ours"
    assert demo_db.state() == {"state": "idle"}


def test_no_demo_file_stays_open_after_it_was_loaded(store, monkeypatch):
    """Windows does not delete a file that is still open, so "Remove demo data" left it there. Found on Windows only."""
    import gc
    import sqlite3

    opened, real = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: opened.append((str(a[0]), real(*a, **k))) or opened[-1][1])
    gc.disable()  # else luck decides when a forgotten connection is closed
    try:
        LOADS["database"]()
        demo_data.plan()
    finally:
        gc.enable()

    def is_open(c):
        try:
            c.execute("SELECT 1")
            return True
        except sqlite3.ProgrammingError:
            return False

    assert opened and not [name for name, c in opened if "scenario" in name and is_open(c)]


def test_a_link_in_the_demo_folder_is_never_followed_out_of_it(store, tmp_path):
    outside = tmp_path / "ours"
    outside.mkdir()
    (outside / "keep.db").write_text("ours", encoding="utf-8")
    LOADS["database"]()
    file = scenarios.db_file("negative")
    file.unlink()
    try:
        file.symlink_to(outside / "keep.db")
        demo_db.folder().symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this computer does not let the test make a link")
    res = demo_data.remove("asha")
    assert (outside / "keep.db").read_text(encoding="utf-8") == "ours" and file.is_symlink()
    assert res["files_left"]


def test_a_renamed_demo_source_stays_and_keeps_its_file(store):
    sid = LOADS["database"]()["source_id"]
    s = store.get_source(sid)
    store.save_source(sid, "database", "Our training database", s["target"], s["settings"], "vera")
    assert [x["name"] for x in demo_data.plan()["changed"]] == ["Our training database"]
    demo_data.remove("asha")
    assert store.get_source(sid)["name"] == "Our training database" and scenarios.db_file("negative").exists()
    demo_data.remove("asha", changed=[x["key"] for x in demo_data.plan()["changed"]])
    assert not store.list_sources() and not scenarios.db_file("negative").exists()


# ---------------------------------------------------------------- the address 127.0.0.1
@pytest.fixture
def server(store, monkeypatch):
    monkeypatch.setattr(demo_db, "_serve", lambda s, f: (55433, "x"))
    return store


def hosts(storage):
    return [(h["host"], h["note"], h["added_by"]) for h in storage.list_db_hosts()]


def test_the_demo_host_goes_with_the_demo(server):
    LOADS["database"]()
    assert [h[0] for h in hosts(server)] == ["127.0.0.1"]
    demo_data.remove("asha")
    assert hosts(server) == []


def test_an_own_entry_for_127_0_0_1_is_never_touched(server):
    server.add_db_host("127.0.0.1", "Our test server", "vera")
    before = content(server)
    LOADS["database"]()
    assert hosts(server) == [("127.0.0.1", "Our test server", "vera")]
    demo_data.remove("asha")
    assert content(server) == before


@pytest.mark.parametrize("org", ["default", "other"])
def test_the_host_stays_while_an_own_source_uses_it(server, org):
    LOADS["database"]()
    server.save_source(
        None, "database", "Our shop", "postgresql://127.0.0.1:5432/shop", {"host": "127.0.0.1"}, "v", None, org
    )
    res = demo_data.remove("asha")
    assert [h[0] for h in hosts(server)] == ["127.0.0.1"] and res["host_kept"]


# ---------------------------------------------------------------- demo data from before this version
def forget(storage):
    storage._exec("DELETE FROM demo_loads")


@pytest.mark.parametrize("way", ["older register", "older policy", "older scenario", "older database"])
def test_older_demo_data_is_named_but_stays_until_it_is_ticked(store, way):
    before = content(store)
    LOADS[way]()
    forget(store)
    now = content(store)
    p = demo_data.plan()
    assert p["any"] and p["looks"] and not p["register"] and not p["policy"] and not p["sources"]
    demo_data.remove("asha")
    assert content(store) == now
    demo_data.remove("asha", looks=[x["key"] for x in p["looks"]])
    assert content(store) == before


def test_older_demo_data_must_be_exactly_the_same(store):
    LOADS["older register"]()
    row = store.register_rows()[0]
    store.register_save({**row, "retention": row["retention"] + " "}, "vera", "default", row["id"])  # the same text
    store.register_save({**row, "retention": "9 years"}, "vera", "default", row["id"])
    forget(store)
    assert row["id"] not in str([x["key"] for x in demo_data.plan()["looks"]])


def test_the_entry_before_an_older_demo_comes_back_only_when_it_is_clear(store):
    own(store)
    rows = {r["category"]: r for r in store.register_rows()}
    LOADS["older register, replace"]()  # replaced in place: the history names the entry before
    LOADS["older policy, replace"]()
    forget(store)
    p = demo_data.plan()
    demo_data.remove("asha", looks=[x["key"] for x in p["looks"]])
    now = {r["category"]: r for r in store.register_rows()}
    assert now["EMAIL"] == rows["EMAIL"] and store.policy_get()["contacts"] == OURS
    assert store.policy_get()["_meta"]["contacts"]["by"] == "vera"

    LOADS["older scenario"]()  # deleted and written again: nobody can be sure which entry belongs where
    forget(store)
    p = demo_data.plan()
    said = {x["name"]: x["earlier"] for x in p["looks"]}
    assert said["Email"] == "history"
    demo_data.remove("asha", looks=[x["key"] for x in p["looks"]])
    assert "EMAIL" not in {r["category"] for r in store.register_rows()}


def test_a_new_demo_over_an_older_one_never_loses_an_entry(store):
    LOADS["older register"]()
    forget(store)
    old = content(store)["data_register"]
    LOADS["scenario"]()
    demo_data.remove("asha", what="register")
    assert content(store)["data_register"] == old  # shown again under "This looks like demo data"


# ---------------------------------------------------------------- demo seed and demo clear
def seeded(storage, **kw):
    """What `demo seed` writes, without running its scans."""
    lines: list[str] = []
    return demo.seed_records(storage, lines.append, **kw), lines


def test_demo_clear_removes_what_the_seed_made_and_names_what_stays(store):
    seeded(store, demo_data=True)
    assert len(store.list_sources()) == 6
    p = demo_data.plan()
    assert len(p["sources"]) == 6
    assert p["also"] == [
        "Organisation name: Vidya Online Academy",
        "People: Asha Rao, Dev Singh, Meera Iyer, Nila Das, Priya Menon, Ravi Kumar",
        "Products: Learner portal, Training records",
        "Documents: Breach response plan v2, Security measures and training record, Notice to earlier learners, delivery record",
    ]
    demo_data.remove("asha")
    assert not store.list_sources() and not store.register_rows() and set(store.policy_get()) == {"_meta"}
    assert not store.list_db_hosts()
    assert len(store.list_users()) == 6 and len(store.products()) == 2 and len(store.list_evidence()) == 3
    assert store.org_name() == demo.ORG


@pytest.mark.parametrize("change", ["name", "owner", "schedule", "password", "off", "scan", "decision"])
def test_a_seeded_source_stays_when_it_is_not_exactly_as_created(store, change):
    ids = seeded(store)[0]["sources"]
    sid = ids[3]
    s = store.get_source(sid)
    save = lambda **k: store.save_source(
        sid, s["kind"], k.get("name", s["name"]), s["target"], s["settings"], "v", k.get("pw")
    )
    {
        "name": lambda: save(name="Ours"),
        "owner": lambda: store.source_meta(sid, "v", owner_name="Vera"),
        "schedule": lambda: store.source_meta(sid, "v", every="daily"),
        "password": lambda: save(pw="sealed"),
        "off": lambda: store.set_source_enabled(sid, False, "v"),
        "scan": lambda: scan_of(store, sid),
        "decision": lambda: store.column_answer_save(sid, "t", "c", "not", "", "", "v"),
    }[change]()
    demo_data.remove("asha")
    assert [x["id"] for x in store.list_sources()] == [sid]


def test_the_command_asks_first(store, monkeypatch, capsys):
    import sys

    from dpdp_guard import cli

    LOADS["older register"]()
    row = store.register_rows()[0]
    store.register_save({**row, "purpose": "Changed by us"}, "vera", "default", row["id"])
    run = lambda *a: (monkeypatch.setattr(sys, "argv", ["dpdp-guard", "demo", "clear", *a]), cli.main())
    monkeypatch.setattr("builtins.input", lambda *_: "n")
    with pytest.raises(SystemExit):
        run()
    assert len(store.register_rows()) == 12
    with pytest.raises(SystemExit) as e:
        run("--yes")
    out = capsys.readouterr().out
    assert e.value.code == 0 and "Demo data removed" in out and "11 register entries" in out
    assert [r["purpose"] for r in store.register_rows()] == ["Changed by us"]  # changed entries always stay with --yes


def test_the_seed_says_what_reset_deletes(store, tmp_path, monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr(demo, "seed_records", lambda *a, **k: 1 / 0)  # stop before the scans
    with pytest.raises(ZeroDivisionError):
        demo.seed(reset=True, website=False, say=lines.append)
    assert lines[0] == "This deletes everything in this database, also your own data."


# ---------------------------------------------------------------- the pages
def people(env):
    storage = env[2]
    member(storage, "asha", [])  # the first sign-in is the Admin
    who = {
        r: member(storage, r, [r])["id"] for r in ("compliance_manager", "engineering_manager", "viewer", "contributor")
    }
    both = member(storage, "both", ["admin", "compliance_manager"])["id"]
    admin = next(u["id"] for u in storage.list_users() if u["name"] == "Asha")
    return {**who, "both": both, "admin": admin}


def test_the_button_is_there_only_while_there_is_demo_data(env, store):
    c = as_user(env, people(env)["both"])
    for page in ("/register", "/policy", "/systems/new"):
        assert "Remove demo data" not in c.get(page).text, page
    c.post("/register/demo")
    for page in ("/register", "/policy", "/systems/new"):
        assert "Remove demo data" in c.get(page).text, page
    for page in ("/home", "/prove"):
        assert "Remove demo data" not in c.get(page).text, page
    r = c.post("/demo/remove", data={"what": "all", "back": "/register"}, follow_redirects=True)
    assert "Demo data removed" in r.text and "6 activities, 6 vendors and 2 notices" in r.text
    assert "Remove demo data" not in r.text


def test_the_dialog_says_what_will_happen_with_the_right_numbers(env, store):
    c = as_user(env, people(env)["both"])
    own(store)
    sid = LOADS["database"]()["source_id"]  # the register holds own entries, so only the source is loaded
    LOADS["older scenario"]()
    scan_of(store, sid)
    rows = {r["category"]: r for r in store.register_rows()}
    for kind in ("PHONE", "EMAIL"):
        store.register_save({**rows[kind], "purpose": "Changed"}, "vera", "default", rows[kind]["id"])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c.get("/records/register").text.split('id="demo-rm"')[1]))
    for words in (
        "Will be removed",
        "Will be restored",
        "Will stay",
        "Remove them too",
        "Demo data on this page",
        "All demo data",
    ):
        assert words in text, words
    assert "1 demo database with 1 scan." in text and "2 demo entries that you changed" in text
    assert "Email, Phone number" in text and "1 of your register entries and your answers about 1 topic, which" in text


def test_who_may_remove_what(env, store):
    who = people(env)
    for r in ("viewer", "contributor", "admin"):
        LOADS["scenario"]()
        c = as_user(env, who[r])
        assert "Remove demo data" not in c.get("/records/register").text + c.get("/systems/new").text
        for what in ("all", "register", "policy"):
            assert c.post("/demo/remove", data={"what": what}, follow_redirects=False).status_code == 403
    assert store.register_rows() and store.list_sources()
    c = as_user(env, who["compliance_manager"])  # the register is theirs, the sources are not
    html = c.get("/records/register").text
    assert (
        "Demo data on this page" in html
        and "All demo data" not in html
        and "Remove demo data" not in c.get("/systems/new").text
    )
    assert c.post("/demo/remove", data={"what": "all"}, follow_redirects=False).status_code == 403
    assert c.post("/demo/remove", data={"what": "register"}, follow_redirects=False).status_code == 303
    assert not store.register_rows() and store.list_sources() and len(store.policy_get()) > 5
    c = as_user(env, who["engineering_manager"])
    assert c.post("/demo/remove", data={"what": "all"}, follow_redirects=False).status_code == 303
    assert not store.list_sources()


def test_the_page_gives_the_reason_when_a_scan_is_running(env, store):
    c = as_user(env, people(env)["both"])
    scan_of(store, LOADS["database"]()["source_id"], "running")
    r = c.post("/demo/remove", data={"what": "all"}, headers={"accept": "text/html"})
    assert r.status_code == 409 and "A scan of the demo database is running. Stop it first." in r.text


def test_the_way_back_is_never_another_site(env, store):
    c = as_user(env, people(env)["both"])
    LOADS["register"]()
    r = c.post("/demo/remove", data={"what": "all", "back": "https://evil.example/"}, follow_redirects=False)
    assert r.headers["location"].startswith("/records/register?")
    assert c.post("/demo/remove", data={"what": "everything"}, follow_redirects=False).status_code == 400


def test_what_was_loaded_is_kept_as_plain_content_without_a_password(server):
    LOADS["database"]()
    rows = [dict(r) for r in server.db().execute("SELECT * FROM demo_loads")]
    assert {r["kind"] for r in rows} == {"activity", "vendor", "notice", "facts", "policy", "source", "host"}
    assert all(json.loads(r["loaded"]) for r in rows) and "password" not in json.dumps(rows)
    # a fact of the security policy is called "secret": who checks whether a question of the Government must stay secret
    assert "secret" not in json.dumps([r for r in rows if r["kind"] != "facts"])
    sealed = server.db().execute("SELECT secret FROM sources WHERE secret IS NOT NULL").fetchone()[0]
    assert sealed and sealed not in json.dumps(rows)


def test_a_seeded_source_that_was_shared_with_a_real_person_stays(store):
    """The seed shares its systems with its made-up people. Somebody who shares one with a real person has used it."""
    sid = seeded(store)[0]["sources"][2]
    assert len(demo_data.plan()["sources"]) == 6
    asha = next(u for u in store.list_users() if u["name"] == "Asha Rao")
    real, _ = store.sign_in("nila", "nila@x.in", "Nila", ["team_member"])
    store.share_systems(real["id"], [sid], asha)
    demo_data.remove("asha")
    assert [x["id"] for x in store.list_sources()] == [sid]
