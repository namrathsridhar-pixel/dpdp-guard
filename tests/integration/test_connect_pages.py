"""The four steps to connect a database (specs/18), on both pages. Made-up servers, names and passwords only."""

import importlib
import json
import logging
import re
import sqlite3

import pytest
import stand_ins

WORD = "Made-up_pw_77"


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "app.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    for k in ("DPDP_PASSWORD", "DPDP_OIDC_ISSUER", "DPDP_DB_ALLOWED_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app, base_url="http://127.0.0.1")
    c.app_mod, c.storage, c.file = app_mod, storage, tmp_path / "app.db"
    yield c
    importlib.reload(storage)
    importlib.reload(app_mod)


FORM = {"kind": "database", "name": "Shop", "db_kind": "postgresql", "host": "localhost", "port": "5432"}
FORM |= {"database": "shop", "user": "reader", "secret": WORD}


def save(web, **more):
    r = web.post("/sources", data=FORM | more, follow_redirects=False)
    assert r.status_code == 303, re.findall(r'role="alert">([^<]+)<', r.text)
    return web.storage.get_source(r.headers["location"].rsplit("/", 1)[1])


# ---------------------------------------------------------------- the pages
@pytest.mark.parametrize("path", ["/systems/new", "/sources"])
def test_both_pages_offer_the_same_twelve_tiles(web, path):
    html = web.get(path).text
    names = re.findall(r'name="db_service" value="([^"]+)"', html)
    assert names == ["postgresql", "mysql", "mariadb", "mssql", "oracle", "mongodb"] + [
        "amazon-rds",
        "azure",
        "google-cloud-sql",
        "supabase",
        "neon",
        "mongodb-atlas",
    ]
    assert "Export the tables as CSV and use Files." in html and "How do I make a read-only account?" in html
    assert "Test connection" in html and "Choose what to scan" in html and "Always include new tables" in html
    assert not re.search(r"coming soon|snowflake|bigquery", html, re.I)
    seen = re.sub(r"<script.*?</script>|<[^>]+>", " ", html[html.index("data-connect") :], flags=re.S)
    assert not re.search(r"\b(connector|OAuth|tenant)\b", seen, re.I)


def test_every_tile_has_an_engine_that_we_ship(web):
    from dpdp_guard import connectors
    from dpdp_guard.scanners import dialects, line

    for t in connectors.databases():
        assert set(t["engines"]) <= set(dialects.FORM) and t["line"] in line.CHOICES
        assert not t["cloud"] or (t["line"] != "auto" and t["where"] and "oracle" not in t["engines"])
        assert t["cloud"] or t["line"] == "auto"
    assert set(connectors.accounts()) == set(dialects.FORM)
    assert connectors.tile("", "mysql")["key"] == "mysql" and connectors.tile("neon", "mysql")["key"] == "mysql"


# ---------------------------------------------------------------- the list of allowed servers
@pytest.mark.parametrize("host", ["db.example.in", "DB.Example.IN", "10.1.2.3"])
def test_a_server_that_is_not_allowed_is_never_contacted(web, monkeypatch, host):
    asked = []
    monkeypatch.setattr("socket.create_connection", lambda *a, **k: asked.append(a))
    r = web.post("/database/test", data={"db_kind": "postgresql", "db_host": host, "db_name": "x", "db_user": "r"})
    d = r.json()
    assert r.status_code == 400 and d["host"] == host.lower() and d["may_allow"] and "not contacted" in d["detail"]
    assert not asked and not web.storage.list_db_hosts()  # never allowed silently
    web.post("/settings/databases", data={"host": d["host"], "note": ""})
    assert [h["host"] for h in web.storage.list_db_hosts()] == [host.lower()]


def test_a_name_counts_as_it_is_written_and_not_by_its_address(web, monkeypatch):
    """A dot at the end, or another name that leads to an allowed server today, is another name."""
    web.post("/settings/databases", data={"host": "db.example.in"})
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 5432))])
    for host in ("db.example.in.", "other.example.in"):
        assert web.app_mod.db_url_error(f"postgresql://r:p@{host}/x")
        assert (
            web.post("/database/test", data={"db_input": "url", "db_url": f"postgresql://r:p@{host}/x"}).status_code
            == 400
        )
    assert not web.app_mod.db_url_error("postgresql://r:p@DB.example.in/x")


def test_parameters_in_a_pasted_address_stay_closed(web):
    url = "postgresql://r:p@localhost/x?sslmode=disable"
    assert web.post("/database/test", data={"db_input": "url", "db_url": url}).status_code == 400


# ---------------------------------------------------------------- the test
def test_the_test_answers_in_points_and_never_with_the_password(web):
    s = stand_ins.postgres()
    data = {"db_kind": "postgresql", "db_host": "localhost", "db_port": str(s.port), "db_name": "shop"}
    r = web.post("/database/test", data=data | {"db_user": "reader", "db_password": WORD, "db_line": "required"})
    s.close()
    d = r.json()
    assert r.status_code == 200 and not d["ok"] and [p["state"] for p in d["points"]] == ["good", "bad"]
    assert WORD not in r.text and WORD.encode() not in s.got


def test_a_choice_that_cannot_work_is_said_before_anything_is_sent(web):
    data = {"db_host": "localhost", "db_name": "x", "db_user": "r"}
    r = web.post("/database/test", data=data | {"db_kind": "oracle", "db_line": "required"})
    assert r.status_code == 400 and "Oracle" in r.json()["detail"]
    r = web.post("/database/test", data=data | {"db_kind": "mysql", "db_line": "checked", "db_ca": "hello"})
    assert r.status_code == 400 and "not a certificate" in r.json()["detail"]


# ---------------------------------------------------------------- saving
def test_the_choice_is_part_of_the_version_and_reaches_the_scanner(web, tmp_path):
    from dpdp_guard import policy

    _, pem = stand_ins.certificate(tmp_path)
    s = save(
        web,
        db_service="amazon-rds",
        db_line="checked",
        db_ca=pem,
        tables_out='["public.old"]',
        tables_known='["public.old", "public.customers"]',
    )
    pol = policy.database_policy(s)
    assert pol["line"] == {"mode": "checked", "ca": pem.strip()} and s["settings"]["service"] == "amazon-rds"
    assert pol["tables"] == {"out": ["public.old"], "known": ["public.customers", "public.old"]}
    with sqlite3.connect(web.file) as c:
        kept = [json.loads(x) for (x,) in c.execute("SELECT settings FROM source_versions")]
    assert kept[-1]["tables_out"] == ["public.old"] and kept[-1]["line"] == "checked"
    html = web.get(f"/systems/{s['id']}").text
    assert "Left out by you:</b> public.old" in html and "New tables are <b>not</b> scanned" in html


def test_a_source_without_a_choice_is_saved_as_before(web):
    from dpdp_guard import policy

    old = save(web)
    assert set(old["settings"]) == {"db_kind", "host", "port", "database", "user"}
    new = save(web, name="Two", database="two", db_line="auto", db_ca="", tables_out="", tables_known="")
    assert set(new["settings"]) == set(old["settings"])
    assert not {"line", "tables"} & set(policy.database_policy(old))
    assert "No table is left out" in web.get(f"/systems/{old['id']}").text


def test_an_edit_that_does_not_speak_about_the_choice_keeps_it(web):
    s = save(web, db_line="required", tables_out='["old"]')
    edit = {k: v for k, v in FORM.items() if k not in ("kind", "secret")} | {"name": "Shop 2"}
    web.post(f"/sources/{s['id']}/edit", data=edit)
    now = web.storage.get_source(s["id"])
    assert (
        now["name"] == "Shop 2" and now["settings"]["line"] == "required" and now["settings"]["tables_out"] == ["old"]
    )
    web.post(f"/sources/{s['id']}/edit", data=edit | {"db_line": "required", "tables_out": ""})
    assert "tables_out" not in web.storage.get_source(s["id"])["settings"]


def test_a_saved_password_does_not_go_over_a_less_safe_line(web, tmp_path):
    a, b = stand_ins.certificate(tmp_path)[1], stand_ins.certificate(tmp_path, name="b")[1]
    s = save(web, db_line="checked", db_ca=a)
    edit = {k: v for k, v in FORM.items() if k not in ("kind", "secret")}
    for weak in (
        {"db_line": "auto"},
        {"db_line": "required"},
        {"db_line": "checked", "db_ca": b},
        {"db_line": "checked"},
    ):
        r = web.post(f"/sources/{s['id']}/edit", data=edit | weak, follow_redirects=False)
        assert "error=" in r.headers["location"], weak
    assert web.storage.get_source(s["id"])["version"] == s["version"]
    r = web.post(
        f"/sources/{s['id']}/edit", data=edit | {"db_line": "required", "secret": WORD}, follow_redirects=False
    )
    assert "error=" not in r.headers["location"]
    r = web.post(f"/sources/{s['id']}/edit", data=edit | {"db_line": "checked", "db_ca": a}, follow_redirects=False)
    assert "error=" not in r.headers["location"]  # look-alike: a safer line needs no password


@pytest.mark.parametrize("bad", ["{", '{"a": 1}', "[1, 2]", '"x"'])
def test_a_broken_list_of_tables_is_refused_and_not_ignored(web, bad):
    """An ignored list would read tables that somebody left out."""
    r = web.post("/sources", data=FORM | {"tables_out": bad}, follow_redirects=False)
    assert r.status_code == 400 and "did not arrive" in r.text and not web.storage.list_sources()


# ---------------------------------------------------------------- a scan from the start page
def test_a_check_that_is_not_saved_keeps_to_the_choice_too(web, monkeypatch):
    got = []
    monkeypatch.setattr(web.app_mod, "_queue_ad_hoc", lambda *a: got.append(a))
    data = {"mode": "database", "db_kind": "postgresql", "db_host": "localhost", "db_name": "shop", "db_user": "reader"}
    data |= {"db_password": WORD, "db_line": "required", "tables_out": '["public.old"]', "scan_mode": "standard"}
    r = web.post("/scan", data=data, follow_redirects=False)
    assert r.status_code == 303 and got[0][-1] == {
        "line": {"mode": "required", "ca": ""},
        "tables": {"out": ["public.old"], "known": None},
    }
    bad = web.post("/scan", data=data | {"db_host": "elsewhere.example", "db_service": "neon"}, follow_redirects=False)
    assert bad.status_code == 400 and WORD not in bad.text
    assert 'value="neon" checked' in bad.text and "public.old" in bad.text


# ---------------------------------------------------------------- roles
def test_only_who_may_allow_a_server_gets_the_button(web, monkeypatch):
    from dpdp_guard import auth

    real = auth.can
    monkeypatch.setattr(auth, "can", lambda u, p: p != "settings.databases" and real(u, p))
    r = web.post(
        "/database/test", data={"db_kind": "mysql", "db_host": "db.example.in", "db_name": "x", "db_user": "r"}
    )
    assert not r.json()["may_allow"] and "Ask an Admin or Engineer" in r.json()["detail"]
    assert web.post("/settings/databases", data={"host": "db.example.in"}).status_code == 403


# ---------------------------------------------------------------- the password is nowhere
def test_the_password_is_nowhere(web, caplog):
    caplog.set_level(logging.DEBUG)
    s = stand_ins.postgres()
    src = save(web, port=str(s.port), db_line="required")
    web.post(f"/sources/{src['id']}/test")
    web.post(f"/sources/{src['id']}/run")
    scan = web.storage.scans_for_source(src["id"], 1)[0]["id"]
    for _ in range(100):
        if web.storage.get_scan(scan)["status"] != "running":
            break
        import time

        time.sleep(0.1)
    s.close()
    pages = [web.get(p).text for p in ("/", "/sources", f"/sources/{src['id']}", f"/scan/{scan}", "/history", "/audit")]
    assert WORD not in "".join(pages) + caplog.text + json.dumps(web.app_mod.ACTIVITY)
    assert WORD.encode() not in web.file.read_bytes() and WORD.encode() not in s.got
    assert (
        "asked for one, so we stopped" in web.get(f"/scan/{scan}").text
        or web.storage.get_scan(scan)["status"] == "error"
    )


# ---------------------------------------------------------------- the result page
def page_of(web, rep, sid):
    web.storage.create_scan(sid, "", "", "shop", db_label="sqlite:///shop.db")
    web.storage.update_scan(sid, status="done", report=rep, score=rep["score"], risk=rep["risk"])
    return web.get(f"/scan/{sid}").text


def test_the_result_names_what_was_left_out_and_what_is_new(tmp_path, web):
    from dpdp_guard import record, report
    from dpdp_guard.scanners import chosen

    db = tmp_path / "shop.db"
    with sqlite3.connect(db) as c:
        for t in ("customers", "dealers"):
            c.execute(f"CREATE TABLE {t}(id INTEGER PRIMARY KEY, email TEXT, created_at TEXT)")
            c.execute(f"INSERT INTO {t} VALUES(1, 'asha@example.com', '2026-11-02')")
    first = report.run_scan(db_url=f"sqlite:///{db}", mode="standard")
    entry = json.loads(json.dumps(record.entry(first))) | {"id": "s1", "at": 1.0}
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE agents(id INTEGER PRIMARY KEY, email TEXT, created_at TEXT)")
        c.execute("INSERT INTO agents VALUES(1, 'ravi@example.com', '2026-11-02')")
    rep = report.run_scan(db_url=f"sqlite:///{db}", mode="standard", db_policy={"tables": chosen.clean(["dealers"])})
    assert record.new_tables([entry], rep) == ["agents"] and record.new_tables([], rep) == []
    assert record.new_tables([entry], first) == []
    rep["new_tables"] = ["agents"]
    html = page_of(web, rep, "s2")
    assert "What this database knows" not in html
    assert "Left out by you: 1 table.</b> dealers." in html and "New since the last scan: 1 table.</b> agents." in html
    text = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    # how far an answer about record dates reaches is no sentence about what was read
    text = re.sub(r"confirm once for (this|the whole) database", "", text, flags=re.I)
    assert not re.search(r"(this|whole|your) database", text, re.I)
    plain = page_of(web, first, "s1")
    assert "Left out by you" not in plain and "this database" in plain


def test_a_second_look_does_not_open_a_table_that_was_left_out_later(web, monkeypatch):
    """The place comes from an older result. Reading it now would ignore what the person chose since."""
    from dpdp_guard import places, routes_places
    from dpdp_guard.scanners import database

    s = save(web, tables_out='["public.old"]')
    place = {"key": "public.old.email", "group": "public.old", "name": "email", "title": "Email in plain text"}
    row = {"id": "s1", "source_id": s["id"], "org_id": "default", "scan_mode": "standard", "db_label": "x"}
    monkeypatch.setattr(
        routes_places, "_open", lambda *a: ({"id": "local", "name": "asha", "org_id": "default"}, row, {})
    )
    monkeypatch.setattr(places, "can_check_alone", lambda p: True)
    monkeypatch.setattr(web.app_mod, "_check_run", lambda *a: None)
    read, kept = [], []
    monkeypatch.setattr(database, "scan_database", lambda *a, **k: read.append(k["only"]) or {})
    monkeypatch.setattr(web.storage, "place_check_save", lambda *a: kept.append(a))
    monkeypatch.setattr(routes_places.storage, "place_check_save", lambda *a: kept.append(a))
    monkeypatch.setattr(places, "one", lambda r, key: place)
    r = web.post("/scan/s1/place/check", data={"place": place["key"]}, follow_redirects=False)
    assert r.status_code == 303 and not read
    assert kept[-1][2] == "unknown" and "left this table out" in kept[-1][3]
    monkeypatch.setattr(places, "one", lambda r, key: place | {"group": "public.customers"})  # look-alike
    web.post("/scan/s1/place/check", data={"place": "x"}, follow_redirects=False)
    assert read == ["public.customers"]
