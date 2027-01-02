"""Connect a database with one pasted line. Made-up servers, names and passwords only. The line is a secret: it is never
logged, never in an error text and never sent back."""

import json
import logging
from urllib.parse import quote

import pytest
from sqlalchemy.engine import make_url
from test_connect_pages import web  # noqa: F401  (a fixture)

from dpdp_guard import one_line

ODD = "p@s:s/w?o#r%d+&=é"
ENGINES = {  # how the line starts: (engine, the port when the line names none)
    "postgresql": ("postgresql", "5432"),
    "postgres": ("postgresql", "5432"),
    "postgresql+psycopg2": ("postgresql", "5432"),
    "mysql": ("mysql", "3306"),
    "mariadb": ("mysql", "3306"),
    "mssql": ("mssql", "1433"),
    "sqlserver": ("mssql", "1433"),
    "oracle": ("oracle", "1521"),
    "mongodb": ("mongodb", "27017"),
}
WORDS = {
    "plain": "Made-up_pw_77",
    "as typed": ODD,
    "encoded": ODD,
    "with +": "a+b c",
    "two @": "x@y@z",
    "ends with =": "k3y==",
}


def given(word, how):
    return quote(word, safe="") if how == "encoded" else word


@pytest.mark.parametrize("how", WORDS)
@pytest.mark.parametrize("port", ["", "7001"])
@pytest.mark.parametrize("start", ENGINES)
def test_each_engine_with_and_without_a_port(start, port, how):
    at = "db.example.in" + (f":{port}" if port else "")
    got = one_line.read(f"  {start}://reader:{given(WORDS[how], how)}@{at}/shop ")
    assert got == {
        "kind": ENGINES[start][0], "host": "db.example.in", "port": port, "database": "shop", "user": "reader",
        "password": WORDS[how], "line": "auto",
    }  # fmt: skip


def test_the_cloud_of_mongodb_gives_a_name_without_a_port():
    got = one_line.read(f"mongodb+srv://reader:{ODD}@c0.ab12.mongodb.net/shop?retryWrites=true&w=majority&appName=C0")
    assert (got["kind"], got["host"], got["port"], got["password"]) == ("mongodb", "c0.ab12.mongodb.net", "", ODD)
    got = one_line.read(
        "mongodb://shop:k3y==@shop.mongo.example.in:10255/x?ssl=true&replicaSet=globaldb&appName=@shop@"
    )
    assert (got["host"], got["port"], got["password"], got["line"]) == (
        "shop.mongo.example.in",
        "10255",
        "k3y==",
        "required",
    )


def test_what_the_line_says_about_encryption_counts():
    say = lambda q: one_line.read(f"postgres://r:p@db.example.in/x?{q}")["line"]  # noqa: E731
    assert say("sslmode=require&channel_binding=require") == "required" and say("sslmode=verify-full") == "checked"
    assert say("sslmode=prefer") == "auto" and say("application_name=shop") == "auto"
    assert one_line.read("oracle://r:p@db.example.in/?service_name=SHOPPDB")["database"] == "SHOPPDB"


def test_a_line_from_a_settings_file():
    assert one_line.read('DATABASE_URL="postgres://r:p@db.example.in/x"')["database"] == "x"


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", "Paste the line"),
        ("hello " + ODD, "We cannot read this line"),
        (f"redis://r:{ODD}@db.example.in/0", "a database that we cannot scan"),
        (f"jdbc:postgresql://db.example.in/x?user=r&password={ODD}", "another form"),
        (f"Server=tcp:db.example.in,1433;Database=x;User ID=r;Password={ODD};", "another form"),
        (f"host=db.example.in user=r password={ODD} dbname=x", "another form"),
        (f"postgresql://r:{ODD}@db.example.in", "names no database"),
        (f"postgresql://r:{ODD}@db.example.in:99999/x", "port"),
        (f"mongodb://r:{ODD}@a.example.in:27017,b.example.in:27017/x", "several servers"),
        (f"mongodb+srv://r:{ODD}@db.example.in/x", "mongodb+srv"),
        (f"postgresql://r:{ODD}@db.example.in/x?sslmode=disable", "without encryption"),
        (f"postgresql://r:{ODD}@db.example.in/x?options=-csearch_path", "after the question mark"),
        (f"postgresql://r:{ODD}@db example/x", "We cannot read this line"),
    ],
)
def test_what_we_cannot_read_is_said_without_the_line(text, words):
    with pytest.raises(one_line.Refused) as e:
        one_line.read(text)
    assert words in str(e.value)
    for part in (ODD, "w?o#r", "example.in", "hello"):
        assert part not in str(e.value)


# ---------------------------------------------------------------- through the app
@pytest.fixture
def app(web, monkeypatch, caplog):  # noqa: F811
    """The app, with the connection test and the start of a scan replaced: no server is contacted."""
    caplog.set_level(logging.DEBUG)
    web.tested, web.started = [], []
    answer = {"ok": True, "points": [], "tables": [], "more": 0}
    monkeypatch.setattr(web.app_mod.connect, "test", lambda url, how, *a: web.tested.append((url, how)) or answer)
    monkeypatch.setattr(web.app_mod, "launch", lambda user, src, **k: web.started.extend(src) or ["s1"])
    for host in ("db.example.in", "c0.ab12.mongodb.net"):
        web.post("/settings/databases", data={"host": host, "note": ""})
    web.log = caplog
    return web


def kept_secret(app, *answers, word=ODD):
    """The password is in no answer, no log line and nowhere in the file of the app, in no way of writing it."""
    import sqlite3

    c = sqlite3.connect(app.file)
    rows = [
        str(r)
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
        for r in c.execute(f'SELECT * FROM "{t}"')
    ]
    c.close()
    for where in (*[r.text + str(r.headers) for r in answers], app.log.text, *rows):
        for form in (word, quote(word, safe=""), quote(word), json.dumps(word)[1:-1], word.split("@")[-1]):
            assert form not in where


@pytest.mark.parametrize("start", [*ENGINES, "mongodb+srv"])
def test_the_line_connects_with_the_right_password_and_is_saved_sealed(app, start):
    host = "c0.ab12.mongodb.net" if "srv" in start else "db.example.in"
    engine, port = ENGINES.get(start, ("mongodb", None))
    text = f"{start}://reader:{ODD}@{host}/shop"
    r = app.post("/database/test", data={"db_input": "url", "db_url": text, "db_service": "postgresql"})
    u = make_url(app.tested[0][0])
    assert r.status_code == 200 and (u.host, u.database, u.username, u.password) == (host, "shop", "reader", ODD)
    assert str(u.port or "") == (port or "") and u.get_backend_name() == engine
    data = {"mode": "database", "scan_type": "org", "db_input": "url", "db_url": text, "db_service": "postgresql"}
    s = app.post("/scan", data=data, follow_redirects=False)
    assert s.status_code == 303, s.text[:300]
    (src,) = app.storage.list_sources()
    assert (src["settings"]["db_kind"], src["settings"]["host"], src["settings"].get("service", "")) == (
        engine, host, engine,
    )  # fmt: skip
    url = app.app_mod._source_job(app.storage.get_source(src["id"]))[3]
    assert make_url(url).password == ODD
    if engine == "mongodb":  # its driver reads the address in its own way
        from pymongo.uri_parser import parse_uri

        assert parse_uri(url.replace("mongodb+srv", "mongodb"))["password"] == ODD
    kept_secret(app, r, s, app.get(f"/systems/{src['id']}"), app.get("/systems"))


def test_encryption_that_the_line_asks_for_is_never_lost(app):
    text = f"postgresql://r:{ODD}@db.example.in/x?sslmode=require"
    for asked, used in (("auto", "required"), ("checked", "checked")):
        app.post("/database/test", data={"db_input": "url", "db_url": text, "db_line": asked})
        assert app.tested[-1][1]["mode"] == used
    app.post("/scan", data={"mode": "database", "scan_type": "org", "db_input": "url", "db_url": text}, follow_redirects=False)  # fmt: skip
    assert app.started[0]["settings"]["line"] == "required"


@pytest.mark.parametrize(
    "text",
    [
        f"postgresql://r:{ODD}@other.example.in/x",
        f"postgresql://r:{ODD}@db.example.in",
        f"postgresql://:{ODD}@db.example.in/x",
        f"mysql:/r:{ODD}@db.example.in/x",
        f"Server=db.example.in;Password={ODD}",
    ],
)
def test_an_error_names_the_line_and_never_shows_it(app, text):
    r = app.post("/database/test", data={"db_input": "url", "db_url": text})
    s = app.post("/scan", data={"mode": "database", "scan_type": "org", "db_input": "url", "db_url": text})
    assert r.status_code == s.status_code == 400 and not app.storage.list_sources()
    box = s.text.split('id="db_urlbox"')[1].split("</div>")[0]
    assert (
        'role="alert">' in box
        and 'role="alert"></' not in box
        and "value=" not in box.split('name="db_url"')[1].split(">")[0]
    )
    kept_secret(app, r, s)


def test_a_line_without_a_password_says_what_is_missing(app):
    data = {"mode": "database", "scan_type": "org", "db_input": "url", "db_url": "postgresql://r@db.example.in/x"}
    assert "The line holds no password" in app.post("/scan", data=data).text


@pytest.mark.parametrize(
    "text", [f"postgresql://r:{ODD}@db.example.in/x", f"Server=x;Password={ODD}", f"r:{ODD}@db.example.in"]
)
def test_a_line_in_the_field_server_is_never_sent_back(app, text):
    """The page moves it. When that did not happen, the app still does not show or keep it."""
    fields = {"db_kind": "postgresql", "db_host": text, "db_name": "x", "db_user": "r"}
    r = app.post("/database/test", data=fields)
    s = app.post("/scan", data=fields | {"mode": "database", "scan_type": "org"})
    old = {"kind": "database", "name": "Shop", "db_kind": "postgresql", "host": text, "database": "x", "user": "r"}
    t = app.post("/sources", data=old)
    assert r.status_code == s.status_code == t.status_code == 400
    assert "Paste one line" in s.text and "whole connection string" in s.text and not app.tested
    kept_secret(app, r, s, t)


def test_a_password_with_a_plus_reaches_mongodb(app):
    """Its driver reads a + as a space, so it must be written as %2B. Also from the separate fields."""
    from pymongo.uri_parser import parse_uri

    assert parse_uri(app.app_mod.build_db_url("mongodb", "db.example.in", "", "x", "r", "a+b c"))["password"] == "a+b c"


def test_the_page_offers_two_equal_choices(app):
    html = app.get("/systems/new").text
    step2 = html.split("Step 2: ")[1].split("Step 3: ")[0]
    assert step2.index("Paste one line") < step2.index("Fill in the fields") < step2.index('name="db_host"')
    assert "db_toggle" not in html and "Paste a connection string instead" not in html
    line = step2.split('id="db_url"')[1].split(">")[0]
    assert 'autocomplete="off"' in line and 'type="password" id="db_url"' in step2
