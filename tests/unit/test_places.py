"""One list of places behind every screen: a place is listed once, its status comes from the checks, and the numbers
agree with the detailed report."""

import json

import pytest

from dpdp_guard import engine, findings, places, points, scenarios
from dpdp_guard.scanners.database import scan_database


@pytest.fixture(scope="module", params=["negative", "positive"])
def report(request, tmp_path_factory):
    db = tmp_path_factory.mktemp("places") / "a.db"
    scenarios.write_database(db, request.param)
    d = scan_database(f"sqlite:///{db}", max_values=100)
    r = engine.evaluate({"database": d}, {"database": "demo"})
    r["inventory"], r["stats"] = {"database": d["inventory"]}, {"database": d["stats"]}
    r["meta"] = {"scan_date": "2026-12-23"}
    return engine.reviewed(r, {})


def test_a_place_is_listed_once(report):
    keys = [p["key"] for p in places.build(report)["places"]]
    assert len(keys) == len(set(keys))


def test_every_open_check_has_a_place_with_the_same_status(report):
    """The new list can never disagree with the detailed report."""
    built = places.build(report)
    todo = [
        i for i in points.compute(report)["todo"] if i["rule_id"].startswith("DB-") and i["state"] in ("fix", "review")
    ]
    listed = {r for p in built["places"] for r in p["rules"]}
    with_place = {i["rule_id"] for i in todo if any(f["rule_id"] == i["rule_id"] for f in report["findings"])}
    assert with_place <= listed
    for i in todo:
        if i["state"] == "fix":
            assert any(i["rule_id"] in p["rules"] and p["status"] == "fix" for p in built["places"]), i["rule_id"]
    for p in built["places"]:
        sure = any(f["confidence"] == "Confirmed" for f in p["findings"])
        assert p["status"] == ("fix" if sure else "check")


def test_every_column_is_counted_once(report):
    m = places.build(report)["map"]
    t = m["totals"]
    assert (
        t["columns"]
        == report["inventory"]["database"]["totals"]["columns"]
        == sum(len(x["columns"]) for x in m["tables"])
    )
    assert t["columns"] == sum(t[k] for k in ("known", "other", "technical", "waiting", "unread"))
    for x in m["tables"]:
        assert len(x["named"]) + len(x["rest"]) + len(x["open"]) == len(x["columns"])


def test_the_map_and_the_list_show_the_same_statuses(report):
    built = places.build(report)
    in_map = {c["key"]: c["status"] for t in built["map"]["tables"] for c in t["columns"] if c.get("key")}
    in_map |= {t["whole"]["key"]: t["whole"]["status"] for t in built["map"]["tables"] if t["whole"]}
    assert in_map == {p["key"]: p["status"] for p in built["places"]}
    assert built["fix"] + built["check"] == len(built["places"])


def test_the_words_of_the_demo(tmp_path):
    db = tmp_path / "n.db"
    scenarios.write_database(db, "negative")
    d = scan_database(f"sqlite:///{db}", max_values=100)
    r = engine.evaluate({"database": d}, {"database": "demo"})
    r["inventory"], r["stats"], r["meta"] = (
        {"database": d["inventory"]},
        {"database": d["stats"]},
        {"scan_date": "2026-12-23"},
    )
    said = {p["key"]: (p["status"], p["title"]) for p in places.build(engine.reviewed(r, {}))["places"]}
    assert said["learners.aadhaar_number"] == ("fix", "40,000 full Aadhaar numbers, not masked or encrypted")
    assert said["app_logs.message"][0] == "fix" and "log lines contain" in said["app_logs.message"][1]
    assert said["legacy_contacts"] == ("check", "Nothing shows when these 5,000 rows should be deleted")
    assert "under 18" in said["learners.date_of_birth"][1] and "learners.is_minor_user" not in said
    assert "kyc_records.ifsc_code" not in said, "an IFSC names a branch, not a person"


def test_a_place_that_the_team_closed_leaves_the_list(report):
    built = places.build(report)
    if not built["places"]:
        pytest.skip("nothing to close")
    p = built["places"][0]
    closed = {f["instance_id"]: {"decision": "not_issue", "reason": points.DISMISS_REASONS[0]} for f in p["findings"]}
    after = places.build(engine.reviewed(report, closed))
    assert p["key"] not in {x["key"] for x in after["places"]}
    assert after["map"]["totals"] == built["map"]["totals"]


def test_indian_numbers():
    assert [places.num(n) for n in (0, 7, 999, 1000, 30000, 120000, 12345678)] == [
        *("0", "7", "999", "1,000", "30,000", "1,20,000", "1,23,45,678"),
    ]


def test_every_place_has_a_way_to_fix_it(report):
    for p in places.build(report)["places"]:
        ways = places.fixes(p)
        assert ways and all(w["name"] and w["steps"] for w in ways)


def test_no_value_is_in_the_list(report):
    text = json.dumps(places.build(report), default=str)
    from dpdp_guard.validators import detect_all

    assert not [x for x in detect_all(text) if x[-1] and x[0] in ("AADHAAR", "CARD", "PAN", "UPI")]
    assert findings.build(report, points.compute(report)) is not None
