"""The encrypted line on real servers (specs/18). Runs only when addresses are given, with an account that may create
databases and users. The certificate of the servers must be made for "localhost" and signed by LINE_CA:

    LINE_PG_URL     postgresql://postgres:...@localhost:5432/postgres
    LINE_MYSQL_URL  mysql://root:...@localhost:3306/mysql
    LINE_CA         a file with the certificate; leave it out for servers without encryption

Run on PostgreSQL 16 and MariaDB 10.11, with and without encryption. Made-up data only."""

import json
import os
from pathlib import Path

import pytest
import stand_ins
from sqlalchemy import create_engine, text

from dpdp_guard import report
from dpdp_guard.scanners import connect

NAME, USER, WORD = "line_test", "line_reader", "made-up-8"
CA = os.environ.get("LINE_CA")
URLS = [u for k in ("LINE_PG_URL", "LINE_MYSQL_URL") if (u := os.environ.get(k))]
pytestmark = pytest.mark.skipif(not URLS, reason="no server given")


@pytest.fixture(params=URLS or ["none"], ids=lambda u: u.split(":")[0])
def shop(request):
    pg = request.param.startswith("postgresql")
    address = lambda db: (
        request.param.rsplit("/", 1)[0].replace("://", "+pg8000://" if pg else "+pymysql://") + "/" + db
    )

    def run(db, *sql):
        eng = create_engine(address(db))
        with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            for s in sql:
                c.execute(text(s))
        eng.dispose()

    first = request.param.rsplit("/", 1)[1]
    account = f"DROP ROLE IF EXISTS {USER}" if pg else f"DROP USER IF EXISTS {USER}@'%'"
    run(first, f"DROP DATABASE IF EXISTS {NAME}", account, f"CREATE DATABASE {NAME}")
    run(
        NAME,
        "CREATE TABLE customers(id INT PRIMARY KEY, email VARCHAR(80), created_at DATE)",
        "INSERT INTO customers VALUES (1, 'asha@example.com', '2026-11-02')",
        "CREATE TABLE orders(id INT PRIMARY KEY, city VARCHAR(80), created_at DATE)",
        "INSERT INTO orders VALUES (1, 'Pune', '2026-11-02')",
        f"CREATE ROLE {USER} LOGIN PASSWORD '{WORD}'" if pg else f"CREATE USER {USER}@'%' IDENTIFIED BY '{WORD}'",
        f"GRANT SELECT ON customers TO {USER}" if pg else f"GRANT SELECT ON {NAME}.* TO {USER}@'%'",
    )
    tail = request.param.split("@")[1].rsplit("/", 1)[0]
    shop = lambda host="localhost": f"{request.param.split(':')[0]}://{USER}:{WORD}@{tail}/{NAME}".replace(
        "localhost", host
    )
    shop.run, shop.pg = lambda *sql: run(NAME, *sql), pg
    yield shop
    run(first, f"DROP DATABASE IF EXISTS {NAME}", account)


def ask(url, mode, ca=""):
    got = connect.test(url, {"mode": mode, "ca": ca})
    assert WORD not in json.dumps(got)
    return got, {p["point"]: p for p in got["points"]}


def test_the_test_and_the_scan_agree(shop, tmp_path):
    own, other = Path(CA).read_text() if CA else "", stand_ins.certificate(tmp_path)[1]
    fine, bad = {"auto": ""}, {}
    if CA:
        fine |= {"required": "", "checked": own}
        bad = {
            connect.WRONG_CERTIFICATE: [
                ("checked", other, "localhost"),
                ("checked", "", "localhost"),
                ("checked", own, "127.0.0.1"),
            ]
        }
    else:
        bad = {connect.OPEN_LINE: [("required", "", "localhost"), ("checked", other, "localhost")]}
    for mode, ca in fine.items():
        got, p = ask(shop(), mode, ca)
        assert got["ok"] and p["rights"]["text"] == "Account can only read"
        assert p["line"]["state"] == ("good" if CA else "look")
        assert ("certificate checked: yes" in p["line"]["text"]) is (mode == "checked")
        rep = report.run_scan(db_url=shop(), mode="standard", db_policy={"line": {"mode": mode, "ca": ca}})
        assert rep["stats"]["database"]["values_sampled"] and WORD not in json.dumps(rep, default=str)
    for words, cases in bad.items():
        for mode, ca, host in cases:
            _, p = ask(shop(host), mode, ca)
            assert p["line"]["text"] == words and "login" not in p
            rep = report.run_scan(db_url=shop(host), mode="standard", db_policy={"line": {"mode": mode, "ca": ca}})
            assert rep["errors"] and not (rep["stats"].get("database") or {}).get("values_sampled")


def test_what_the_account_may_do(shop):
    got, p = ask(shop(), "auto")
    if shop.pg:  # PostgreSQL lists a table that this account may not read
        assert "1 table in 1 schema can be read. 1 more cannot" in p["tables"]["text"]
        assert {t[1]: t[3] for t in got["tables"]} == {"customers": True, "orders": False}
    else:
        assert p["tables"]["text"].startswith("2 tables")
    shop.run(f"GRANT INSERT ON customers TO {USER}" + ("" if shop.pg else "@'%'"))
    assert ask(shop(), "auto")[1]["rights"]["text"] == connect.MAY_WRITE


def test_words_for_a_wrong_password_and_a_wrong_name(shop):
    assert ask(shop().replace(WORD, "other"), "auto")[1]["login"]["text"] == connect.REFUSED
    assert ask(shop() + "_x", "auto")[1]["tables"]["text"] == connect.NO_DATABASE
    shop.run(f"REVOKE SELECT ON customers FROM {USER}" if shop.pg else f"REVOKE SELECT ON {NAME}.* FROM {USER}@'%'")
    p = ask(shop(), "auto")[1]["tables"]
    assert p["state"] == "bad" and p["text"] == (connect.NO_TABLE if shop.pg else connect.NO_DATABASE)
