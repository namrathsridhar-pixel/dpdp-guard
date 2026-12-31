"""SQL Server, Oracle and MongoDB without a server: addresses, statements and structure. The same data on real servers:
tests/integration/test_more_databases_live.py."""

import random
import re
from datetime import datetime

import pytest

from dpdp_guard import app, place_sql
from dpdp_guard.scanners import database, dialects, every_row, mongo, sampling, worded

R = random.Random(11)


# ---------------------------------------------------------------- addresses
@pytest.mark.parametrize(
    "kind, host, port, expected",
    [
        ("mssql", "db.internal", "", "mssql://reader:p%40ss@db.internal:1433/shop"),
        ("oracle", "db.internal", "", "oracle://reader:p%40ss@db.internal:1521/shop"),
        ("mongodb", "db.internal", "27018", "mongodb://reader:p%40ss@db.internal:27018/shop"),
        ("mongodb", "c0.ab12.mongodb.net", "", "mongodb+srv://reader:p%40ss@c0.ab12.mongodb.net/shop"),
    ],
)
def test_the_form_gives_an_address_that_is_allowed(monkeypatch, kind, host, port, expected):
    monkeypatch.setattr(app, "allowed_db_hosts", lambda: {host})
    url = app.build_db_url(kind, host, port, "shop", "reader", "p@ss")
    assert url == expected and app.db_url_error(url) is None
    monkeypatch.setattr(app, "allowed_db_hosts", set)
    assert "not on the allowed list" in app.db_url_error(url)


@pytest.mark.parametrize(
    "url",
    [
        "mssql+pyodbc://u:p@db.internal/shop",
        "mssql://u:p@db.internal/shop?driver=x",
        "mongodb://u:p@db.internal/shop?tlsCAFile=/etc/passwd",
        "snowflake://u:p@db.internal/shop",
        "sqlite:///etc/passwd",
    ],
)
def test_other_drivers_and_parameters_are_refused(monkeypatch, url):
    monkeypatch.setattr(app, "allowed_db_hosts", lambda: {"db.internal", ""})
    assert app.db_url_error(url)


def test_an_account_that_can_change_data_is_named():
    assert "can change data" in app._tested(True)["message"] and "only read" in app._tested(False)["message"]


# ---------------------------------------------------------------- statements
def test_a_result_is_limited_in_each_language():
    assert dialects.limit("mssql", "SELECT DISTINCT a FROM t", 5) == "SELECT DISTINCT TOP (5) a FROM t"
    assert dialects.limit("oracle", "SELECT a FROM t", 5) == "SELECT a FROM t FETCH FIRST 5 ROWS ONLY"
    assert dialects.type_name('NVARCHAR(20) COLLATE "Latin1_General_CI_AS"') == "NVARCHAR(20)"


def test_every_pattern_for_oracle_is_short_enough():
    patterns, (latin, local) = every_row.pieces("oracle", (*every_row.NUMBERS, *every_row.CONTACTS))
    for p in (*(p for ps in patterns.values() for p in ps), *latin, *local):
        assert len(p.encode()) <= 512
    # no word is lost on the way
    for w in worded.names():
        assert any(re.search(p, f" {w} ") for p in (latin if w.isascii() else local)), w


def _as_regex(like: str) -> re.Pattern:
    out = re.sub(
        r"%|_|\[[^\]]*\]|.",
        lambda m: {"%": ".*", "_": "."}.get(m[0], m[0] if m[0][0] == "[" else re.escape(m[0])),
        like,
    )
    return re.compile(out, re.S)


@pytest.mark.parametrize("category", sorted(dialects._SHAPES))
def test_like_finds_what_the_pattern_finds(category):
    """SQL Server has no regular expressions: the written-out shapes must mean the same as sampling.FORMATS."""
    params: dict = {}
    dialects.like_edges("c", category, params)
    likes, rx = [_as_regex(v) for v in params.values()], re.compile(sampling.pattern(category))
    signs, both = ["9", "2", "6", "A", "P", " ", "-", "91", "0", "19", "20"], 0
    for _ in range(4000):
        shape = R.choice(dialects._SHAPES[category])
        text = "".join(
            {
                "9": str(R.randint(0, 9)),
                "2": str(R.randint(2, 9)),
                "3": str(R.randint(3, 6)),
                "6": str(R.randint(6, 9)),
            }.get(c, {"1": str(R.randint(1, 9)), "A": R.choice("ABCXYZ"), "H": R.choice("PCH")}.get(c, c.strip("[]")))
            for c in re.findall(r"\[.\]|.", shape)
        )
        if R.random() < 0.5:
            i = R.randrange(len(text))
            text = text[:i] + R.choice(signs) + text[i + R.randint(0, 1) :]
        text = R.choice(["", "no. ", "x"]) + text + R.choice(["", " ok", "7"])
        a, b = any(x.fullmatch(f" {text} ") for x in likes), bool(rx.search(text))
        both += a and b
        if category != "CARD":
            assert a == b, text
        elif a:  # a card number can be grouped in more ways than anybody writes: only the usual ones are listed
            assert b, text
    assert both > 500


def test_the_queries_to_copy_are_in_the_right_language():
    place = {"group": "dbo.customers", "name": "Aadhaar]No", "lead": "DB-SEC-001", "types": ["AADHAAR"]}
    ms = place_sql.look(place, "mssql")["sql"]
    assert (
        ms.startswith("SELECT TOP (20) N'•••• '")
        and "[dbo].[customers]" in ms
        and "[Aadhaar]]No]" in ms
        and ":k" not in ms
    )
    ora = place_sql.look(place | {"group": "shop.customers", "name": "aadhaar_no"}, "oracle")["sql"]
    assert '"SHOP"."CUSTOMERS"' in ora and "FETCH FIRST 20 ROWS ONLY;" in ora and "LIMIT" not in ora
    mo = place_sql.look(place | {"group": "people", "name": "contact > phone", "types": ["PHONE"]}, "mongodb")["sql"]
    assert mo.startswith('db.getCollection("people").countDocuments(') and '"contact.phone"' in mo
    for b in ("mssql", "oracle", "mongodb"):
        assert place_sql.readers("shop.customers", b)


# ---------------------------------------------------------------- MongoDB
def test_a_field_name_in_any_script_is_a_name_and_a_value_is_not():
    for name in ("email", "मोबाइल", "பெயர்", "2fa_on", "first name", "date-of-birth"):
        assert mongo._is_name(name), name
    for value in ("9812300001", "asha@example.in", "user9812300001", "a.b", "", "12"):
        assert not mongo._is_name(value), value


def test_numbers_are_compared_by_size_as_texts_by_format():
    for category, sizes in mongo.SIZES.items():
        rx = re.compile(sampling.pattern(category))
        for _ in range(3000):
            n = (
                R.randrange(10 ** R.randint(7, 18), 9 * 10**18)
                if R.random() < 0.5
                else R.randrange(10 ** R.randint(8, 19))
            )
            assert any(low <= n < high for low, high in sizes) == bool(rx.search(str(n))), (category, n)


def _types(**kinds):
    return {k: {"n": n, "most": 10, "all": 10 * n} for k, n in kinds.items()}


def test_a_secret_is_never_asked_for():
    source, t = mongo.Source.__new__(mongo.Source), mongo.Table("people", 5)
    for path in ("email", "password", "auth.token", "login.otp", "contact.phone"):
        t.fields[path.replace(".", mongo.BETWEEN)] = mongo.Field(path, _types(string=5))
    assert source._wanted(t) == {"_id": 1, "email": 1, "contact.phone": 1}
    text = mongo.cell({"who": "Asha", "password": "x1", "list": [{"otp": "2", "city": "Pune"}]})
    assert text == '{"who": "Asha", "list": [{"city": "Pune"}]}'


def test_types_in_the_copy():
    kind = lambda **k: mongo.Field("f", _types(**k)).sql_type  # noqa: E731
    assert (kind(string=3), kind(int=1, long=1), kind(int=1, double=1)) == ("TEXT", "INTEGER", "NUMERIC")
    assert (kind(date=2, null=1), kind(string=1, int=1), kind(array=1, string=1)) == ("DATETIME", "TEXT", "JSON")
    assert mongo.cell(datetime(1990, 5, 1)) == "1990-05-01 00:00:00" and mongo.cell(True) == 1


def test_two_fields_that_differ_in_capitals_only_are_both_kept():
    used: set = set()
    assert [mongo._free(n, used) for n in ("Email", "email", "EMAIL")] == ["Email", "email (2)", "EMAIL (3)"]


# ---------------------------------------------------------------- the number of rows on the screen
def test_rows_with_several_types_are_at_least_as_many_as_the_largest():
    from dpdp_guard import places

    def title(**exact):
        values = {k: {"count": 2, "exact": n} for k, n in exact.items()}
        return places._readable(
            {"values": values, "inside": 2, "sampled": 100}, {"rows_estimate": 6000}, "x", "DB-SEC-001"
        )

    assert title(PASSPORT=12, CARD=6).startswith("At least 12 rows contain ")  # 12 to 18: the same row can hold both
    assert title(PASSPORT=12).startswith("12 rows contain ")


# ---------------------------------------------------------------- only the host that was allowed
def test_mongodb_is_asked_directly_and_a_refused_account_is_said(monkeypatch):
    import pymongo
    from pymongo.errors import OperationFailure

    asked = []

    class Client:
        def __init__(self, url, **options):
            asked.append(options)

        def __getitem__(self, _name):
            return self

        def command(self, *_a, **_k):
            raise OperationFailure("Authentication failed.")

        def close(self):
            pass

    monkeypatch.setattr(pymongo, "MongoClient", Client)
    with pytest.raises(OperationFailure, match="Authentication failed"):
        mongo.client("mongodb://reader:p@db.internal:27017/shop")
    assert len(asked) == 2 and all(o["directConnection"] and o["tls"] for o in asked)  # never tried again unencrypted


def test_sql_server_is_not_asked_for_another_host(monkeypatch):
    seen = {}
    monkeypatch.setattr("sqlalchemy.create_engine", lambda url, **k: seen.update(k) or (_ for _ in ()).throw(KeyError))
    for host, strict in (("db.internal", False), ("x.database.windows.net", True)):
        with pytest.raises(KeyError):
            database._engine(f"mssql://reader:p@{host}/shop")
        args = seen["connect_args"]
        assert (
            "readonly" not in args
            and args["validate_host"] is strict
            and args["cafile"] == ("azure" if strict else "any")
        )
