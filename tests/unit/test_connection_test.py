"""The connection test and the encrypted line (specs/18). Every text has a case that causes it, on small stand-in servers.
The same on real servers: tests/integration/test_line_live.py. Made-up data and passwords only."""

import json
import ssl

import pg8000.exceptions
import pymysql.err
import pytest
import stand_ins
from sqlalchemy.engine import make_url

from dpdp_guard.scanners import connect, database, dialects, line, mongo

WORD = "made-up-word-9"


def points(url, how=None):
    got = connect.test(url, how, seconds=4)
    assert WORD not in json.dumps(got)
    return got, {p["point"]: p for p in got["points"]}


@pytest.fixture
def certs(tmp_path):
    return stand_ins.certificate(tmp_path), stand_ins.certificate(tmp_path, name="another")


# ---------------------------------------------------------------- the server and the line
def test_a_name_that_does_not_exist():
    got, p = points(f"postgresql://reader:{WORD}@nowhere.invalid:5432/shop")
    assert p["server"] == {"point": "server", "state": "bad", "text": connect.NAME} and len(p) == 1 and not got["ok"]


def test_a_server_that_does_not_answer():
    s = stand_ins.postgres()
    s.close()
    assert points(f"postgresql://reader:{WORD}@127.0.0.1:{s.port}/shop")[1]["server"]["text"] == connect.SILENT


@pytest.mark.parametrize("kind,server", [("postgresql", stand_ins.postgres), ("mysql", stand_ins.mysql)])
@pytest.mark.parametrize("mode", ["required", "checked"])
def test_no_password_goes_out_when_the_server_offers_no_encrypted_line(kind, server, mode):
    s = server()
    _, p = points(f"{kind}://reader:{WORD}@localhost:{s.port}/shop", {"mode": mode, "ca": ""})
    s.close()
    assert p["line"] == {"point": "line", "state": "bad", "text": connect.OPEN_LINE} and "login" not in p
    assert b"reader" not in s.got and WORD.encode() not in s.got


def test_no_password_goes_to_a_server_with_another_certificate(certs):
    (path, _own), (_, another) = certs
    s = stand_ins.postgres(path)
    for ca in (another, ""):
        _, p = points(f"postgresql://reader:{WORD}@localhost:{s.port}/shop", {"mode": "checked", "ca": ca})
        assert p["line"]["text"] == connect.WRONG_CERTIFICATE and "login" not in p
    s.close()
    assert b"reader" not in s.got and WORD.encode() not in s.got


def test_the_right_certificate_for_another_name_is_refused(tmp_path):
    path, pem = stand_ins.certificate(tmp_path, names=("db.elsewhere.example",))
    s = stand_ins.postgres(path)
    how = {"mode": "checked", "ca": pem}
    assert points(f"postgresql://reader:{WORD}@localhost:{s.port}/shop", how)[1]["line"]["state"] == "bad"
    s.close()
    assert b"reader" not in s.got


def test_with_the_right_certificate_the_sign_in_starts(certs):
    """Look-alike: the same stand-in, and now the user name arrives."""
    (path, own), _ = certs
    s = stand_ins.postgres(path)
    points(f"postgresql://reader:{WORD}@localhost:{s.port}/shop", {"mode": "checked", "ca": own})
    s.close()
    assert b"reader" in s.got


# ---------------------------------------------------------------- what the drivers say, in our words
@pytest.mark.parametrize(
    "error,point,text",
    [
        (pg8000.exceptions.DatabaseError({"S": "FATAL", "C": "28P01", "M": f"for {WORD}"}), "login", connect.REFUSED),
        (pg8000.exceptions.DatabaseError({"C": "3D000", "M": "x"}), "tables", connect.NO_DATABASE),
        (pymysql.err.OperationalError(1045, "Access denied"), "login", connect.REFUSED),
        (pymysql.err.OperationalError(1049, "Unknown database"), "tables", connect.NO_DATABASE),
        (pymysql.err.OperationalError(1044, "Access denied to database"), "tables", connect.NO_DATABASE),
        (TimeoutError("timed out"), "server", connect.SILENT),
        (RuntimeError(f"something else {WORD}"), "login", connect.OTHER),
    ],
)
def test_an_error_of_a_driver_gets_our_words(monkeypatch, error, point, text):
    monkeypatch.setattr(connect, "_reach", lambda *a: None)
    monkeypatch.setattr(database, "_engine", lambda *a: (_ for _ in ()).throw(error))
    got, p = points(f"postgresql://reader:{WORD}@db.internal/shop")
    assert (p[point]["state"], p[point]["text"]) == ("bad", text) and got["points"][-1]["point"] == point


def test_the_codes_of_the_other_drivers():
    import pymongo.errors as mongo_errors
    import pytds

    login = pytds.LoginError("Login failed")
    login.number = 18456
    assert connect.why(login, "mssql").text == connect.REFUSED
    closed = pytds.OperationalError("Cannot open database")
    closed.number = 4060
    assert connect.why(closed, "mssql").text == connect.NO_DATABASE
    assert connect.why(mongo_errors.OperationFailure("no", 18), "mongodb").text == connect.REFUSED
    silent = mongo_errors.ServerSelectionTimeoutError("x:27017: timed out")
    assert connect.why(silent, "mongodb").text == connect.SILENT
    wrong = mongo_errors.ServerSelectionTimeoutError("x: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    assert connect.why(wrong, "mongodb").text == connect.WRONG_CERTIFICATE


# ---------------------------------------------------------------- the rights and the tables
def facts(monkeypatch, tables, may_write=False, encrypted=True):
    monkeypatch.setattr(connect, "_reach", lambda *a: None)
    out = {"encrypted": encrypted, "mode": "auto", "may_write": may_write, "tables": tables, "word": "table"}
    monkeypatch.setattr(connect, "_sql", lambda *a: out)
    return points(f"postgresql://reader:{WORD}@db.internal/shop")


def test_all_five_points_are_good_and_tables_about_people_come_first(monkeypatch):
    got, p = facts(monkeypatch, [["public", "orders", False, True], ["shop", "customers", True, True]])
    assert got["ok"] and [x["state"] for x in got["points"]] == ["good"] * 5
    assert [x["point"] for x in got["points"]] == list(connect.POINTS)
    assert p["tables"]["text"] == "2 tables in 2 schemas can be read" and got["tables"][0][1] == "customers"
    assert p["line"]["text"] == "Line is encrypted (certificate checked: no)"


def test_an_account_that_can_write_or_read_nothing(monkeypatch):
    got, p = facts(monkeypatch, [["public", "orders", False, True]], may_write=True, encrypted=False)
    assert got["ok"] and p["rights"] == {"point": "rights", "state": "look", "text": connect.MAY_WRITE}
    assert p["line"]["state"] == "look" and p["tables"]["text"] == "1 table in 1 schema can be read"
    assert facts(monkeypatch, [], may_write=None)[1]["rights"]["state"] == "look"
    got, p = facts(monkeypatch, [["public", "orders", False, False]])
    assert not got["ok"] and p["tables"]["text"] == connect.NO_TABLE


def test_tables_that_are_listed_but_closed_are_said(monkeypatch):
    got, p = facts(monkeypatch, [["public", "orders", False, True], ["public", "payroll", True, False]])
    assert got["ok"] and p["tables"]["state"] == "look" and "1 more cannot be read" in p["tables"]["text"]


class Grants:
    def __init__(self, *lines):
        self.lines = lines

    def execute(self, _):
        return [(x,) for x in self.lines]


def test_the_rights_of_a_mysql_account():
    ask = lambda *lines: dialects.can_change(Grants("GRANT USAGE ON *.* TO `r`@`%`", *lines), "mysql")
    assert ask("GRANT SELECT, SHOW VIEW ON `shop`.* TO `r`@`%`") is False
    assert ask("GRANT SELECT ON `update_log`.`delete me` TO `r`@`%`") is False  # look-alike: only a name
    assert ask("GRANT SELECT, INSERT ON `shop`.* TO `r`@`%`") is True
    assert ask("GRANT ALL PRIVILEGES ON `shop`.* TO `r`@`%`") is True
    assert ask("GRANT `writers`@`%` TO `r`@`%`") is None  # what a role may do is not told here


# ---------------------------------------------------------------- the choice of the line
def test_what_can_be_saved_as_a_line(certs, tmp_path):
    (path, own), _ = certs
    assert not line.fault("postgresql", "auto") and not line.fault("mysql", "checked", own)
    assert "Choose one" in line.fault("postgresql", "off")
    assert "private key" in line.fault("postgresql", "checked", path.read_text())
    assert "not a certificate" in line.fault("postgresql", "checked", "hello")
    assert "too long" in line.fault("postgresql", "checked", own * 1000)
    assert "Oracle" in line.fault("oracle", "required") and not line.fault("oracle", "auto")
    assert line.of({}) == line.of({"line": "nonsense"}) == {"mode": "auto", "ca": ""}


def test_a_weaker_line_is_noticed():
    a, b, c = {}, {"line": "required"}, {"line": "checked", "ca": "x"}
    assert line.weaker(c, b) and line.weaker(b, a) and line.weaker(c, {"line": "checked", "ca": "y"})
    assert not line.weaker(a, b) and not line.weaker(b, c) and not line.weaker(c, dict(c)) and not line.weaker(a, {})


def test_without_a_choice_the_drivers_are_asked_as_before(monkeypatch):
    seen = []
    monkeypatch.setattr("sqlalchemy.create_engine", lambda url, **k: seen.append(k) or (_ for _ in ()).throw(KeyError))
    for how in (None, {"mode": "auto", "ca": ""}, {"mode": "required", "ca": ""}):
        for kind in ("postgresql", "mysql"):
            with pytest.raises(KeyError):
                database._engine(f"{kind}://reader:p@db.internal/shop", how)
    assert [k["connect_args"] for k in seen[:4]] == [{}] * 4
    assert isinstance(seen[4]["connect_args"]["ssl_context"], ssl.SSLContext) and "ssl" in seen[5]["connect_args"]


# ---------------------------------------------------------------- SQL Server and MongoDB
def test_sql_server_checks_the_certificate_when_asked(monkeypatch, certs):
    seen = {}
    monkeypatch.setattr("sqlalchemy.create_engine", lambda url, **k: seen.update(k) or (_ for _ in ()).throw(KeyError))
    (_, own), _ = certs
    for how, file, checked in (
        (None, "any", False),
        ({"mode": "required", "ca": ""}, "any", False),
        ({"mode": "checked", "ca": ""}, "public", True),
        ({"mode": "checked", "ca": own}, f"own:{own}", True),
    ):
        with pytest.raises(KeyError):
            database._engine("mssql://reader:p@db.internal/shop", how)
        args = seen["connect_args"]
        assert (args["cafile"], args["validate_host"]) == (file, checked)
        import pytds.tls

        assert pytds.tls.create_context(args["cafile"]).get_verify_mode() == (1 if checked else 0)


def test_sql_server_may_not_send_us_to_another_server(monkeypatch):
    """The driver goes to every server that the first one names, with the password. Only Azure's own servers may."""
    import pytds

    went = []

    def real(host, to="", **k):
        went.append(host)
        return pytds._connect(host=to) if to else "signed in"

    monkeypatch.setattr(pytds, "_connect", real)
    monkeypatch.setattr("sqlalchemy.create_engine", lambda *a, **k: (_ for _ in ()).throw(KeyError))
    with pytest.raises(KeyError):
        dialects.sql_server(make_url("mssql+pytds://r:p@db.internal/shop"), 1000, 1000, 1)
    with pytest.raises(pytds.Error, match="another server") as e:
        pytds._connect(host="db.internal", to="evil.example")
    assert went == ["db.internal"] and connect.why(e.value, "mssql").text == connect.SENT_ON
    with pytest.raises(pytds.Error):
        pytds._connect(host="x.database.windows.net", to="database.windows.net.evil.example")
    assert pytds._connect(host="x.database.windows.net", to="y.worker.database.windows.net") == "signed in"
    assert pytds._connect(host="db.internal", to="DB.internal") == "signed in"


@pytest.mark.parametrize(
    "name,fits",
    [("db.internal", True), ("DB.internal", True), ("a.shop.example", True), ("a.b.shop.example", False)]
    + [("shop.example", False), ("db.internal.evil.example", False), ("made-up", False), ("10.0.0.1", False)],
)
def test_a_certificate_counts_only_for_its_names(tmp_path, name, fits):
    from OpenSSL.crypto import FILETYPE_PEM, load_certificate

    _, pem = stand_ins.certificate(tmp_path, names=("db.internal", "*.shop.example"))
    assert line.name_fits(load_certificate(FILETYPE_PEM, pem.encode()), name) is fits


def test_mongodb_never_goes_on_without_the_line_that_was_asked_for(monkeypatch, certs):
    import pymongo
    from pymongo.errors import ServerSelectionTimeoutError

    asked = []

    class Client:
        def __init__(self, url, **options):
            asked.append(options)

        def __getitem__(self, _):
            return self

        def command(self, *_a, **_k):
            raise ServerSelectionTimeoutError("no")

        def close(self):
            pass

    monkeypatch.setattr(pymongo, "MongoClient", Client)
    ask = lambda how: (asked.clear(), pytest.raises(ServerSelectionTimeoutError, mongo.client, url, how=how))
    url = "mongodb://reader:p@db.internal:27017/shop"
    ask(None)
    assert any("tls" not in o for o in asked)  # as before: then without encryption
    ask({"mode": "required", "ca": ""})
    assert asked and all(o["tls"] and o["tlsAllowInvalidCertificates"] for o in asked)
    ask({"mode": "checked", "ca": certs[0][1]})
    assert asked and all(o["tls"] and o["tlsCAFile"] and "tlsAllowInvalidCertificates" not in o for o in asked)


def test_a_table_with_personal_columns_is_marked_whatever_its_name_is(tmp_path, monkeypatch):
    """ "dealers" says nothing about people by its name, but a column named aadhaar_number does. A list of cities is not personal. Names only, no value."""
    import sqlite3

    from sqlalchemy import create_engine

    from dpdp_guard.scanners import connect

    path = tmp_path / "shop.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE dealers(id INTEGER, full_name TEXT, aadhaar_number TEXT)")
        c.execute("CREATE TABLE cities(id INTEGER, city TEXT)")
    with create_engine(f"sqlite:///{path}").connect() as conn:
        monkeypatch.setattr(
            connect,
            "_column_names",
            lambda conn, backend: [
                ("", "dealers", "id"),
                ("", "dealers", "aadhaar_number"),
                ("", "cities", "city"),
                ("", "cities", "id"),
            ],
        )
        assert connect._personal_tables(conn, "postgresql") == {("", "dealers")}

    def broken(conn, backend):
        raise RuntimeError("no right to see the columns")

    with create_engine(f"sqlite:///{path}").connect() as conn:
        monkeypatch.setattr(connect, "_column_names", broken)
        assert connect._personal_tables(conn, "postgresql") == set()  # then the name of the table decides, as before
