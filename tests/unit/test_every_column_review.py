"""Cases from the review of "every column": a technical name may clear a column only when its values are technical too,
one click never clears a table named after people, and nothing the scan skipped goes unmentioned."""

import sqlite3

import pytest
from every_column_helpers import build, column, md5, person_name, scan, states

seq = ("INTEGER PRIMARY KEY", lambda r, i: i + 1)
name = ("TEXT", lambda r, i: person_name(r))
of = lambda *v: ("TEXT", lambda r, i: r.choice(v))
hashed = ("TEXT", lambda r, i: md5(r))


@pytest.mark.parametrize(
    "col, maker",
    [
        ("sync_status", of("hiv positive", "clear")),
        ("cdc_risk_group", of("low", "high", "mid")),
        ("cdc_stage", ("INTEGER", lambda r, i: r.randint(0, 3))),
        ("lsn", of("poor", "rich")),
        ("etag", of("divorced", "single", "widow")),
        ("face_digest", hashed),
        ("biometric_hash", hashed),
        ("patient_sha256", hashed),
    ],
)
def test_a_technical_name_alone_clears_nothing(col, maker):
    s = states(scan(build({"patients": {"id": seq, "full_name": name, col: maker}})))
    assert s[f"patients.{col}"] in ("Proven", "Likely", "About a person, type not known"), s


@pytest.mark.parametrize(
    "col, maker",
    [
        ("sync_status", of("pending", "synced", "failed")),
        ("cdc_op", of("1", "2", "3")),
        ("etl_batch_id", ("INTEGER", lambda r, i: r.randint(1, 4))),
        ("is_synced", ("INTEGER", lambda r, i: i % 2)),
        ("row_hash", hashed),
        ("record_checksum", hashed),
        ("md5", hashed),
    ],
)
def test_a_technical_name_with_technical_values_is_cleared(col, maker):
    s = states(scan(build({"patients": {"id": seq, "full_name": name, col: maker}})))
    assert s[f"patients.{col}"] == "Not personal", s


def test_a_table_named_after_people_is_never_in_the_one_click_list():
    ref = ("TEXT", lambda r, i: f"X{i:04d}")
    r = scan(
        build(
            {
                "customer_event": {"id": seq, "ref": ref, "what": of("opened loan page", "visited clinic page")},
                "student_form": {"id": seq, "ref": ref, "answer": of("father jobless", "none")},
                "products": {"id": seq, "sku": ref},
            }
        )
    )
    q = r["inventory"]["questions"]
    assert [x["tables"] for x in q if x["kind"] == "bulk"] == [["products"]]
    assert {x["table"] for x in q if x["kind"] == "table"} == {"customer_event", "student_form"}


def test_views_are_listed_and_not_read():
    url = build({"customers": {"id": seq, "full_name": name}})
    con = sqlite3.connect(url.removeprefix("sqlite:///"))
    con.execute("CREATE VIEW v_people AS SELECT full_name AS fn FROM customers")
    con.commit()
    con.close()
    inv = scan(url)["inventory"]
    assert "not_listed" not in inv  # listed with its columns, by name only: no value of it is read
    assert [(v["name"], [c["name"] for c in v["columns"]]) for v in inv["views"]] == [("v_people", ["fn"])]
    assert "v_people" not in {c["table"] for c in inv["columns"]}
    assert "not_listed" not in scan(build({"customers": {"id": seq, "full_name": name}}))["inventory"]


def test_a_table_over_the_limit_whose_columns_cannot_be_read_is_still_named(monkeypatch):
    from dpdp_guard.scanners import database

    monkeypatch.setattr(database, "MAX_TABLES", 1)
    monkeypatch.setattr(database, "MAX_LISTED", 0)
    r = scan(build({"customers": {"id": seq, "full_name": name}, "zz_other": {"id": seq}}))
    assert r["inventory"]["not_listed"] == ["1 table over the limit is not listed below: zz_other"]


def test_a_saved_answer_reaches_the_next_scan(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "app.db"))
    import importlib

    from dpdp_guard import policy, storage

    importlib.reload(storage)
    monkeypatch.setattr(policy, "storage", storage)
    url = build({"zz_x9": {"id": seq, "k1": ("TEXT", lambda r, i: f"v{i}")}})
    first = scan(url)
    assert column(first, "zz_x9.k1")["state"] == "Not checked"
    q = first["inventory"]["questions"][0]
    storage.column_answer_save("src1", "zz_x9", None, "not", "spare parts", q["fingerprint"], "asha")
    given = policy.database_policy({"id": "src1", "settings": {}})
    assert [a["table"] for a in given["column_answers"]] == ["zz_x9"]
    assert column(scan(url, policy=given), "zz_x9.k1")["state"] == "Not personal"
    assert policy.database_policy({})["column_answers"] == []
