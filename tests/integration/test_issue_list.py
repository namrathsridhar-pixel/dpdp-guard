"""The list of issues of an organisation (issues.every): which scans count, who sees what, decisions, and the path from
Found to Accepted by member ID (SPEC 4, sections 4 and A3)."""

import sqlite3

import pytest
from helpers import as_user, member

from dpdp_guard import points, scenarios


def _scan(storage, sid, path, created, *, source="", kind="org", who=None, mode="standard"):
    from dpdp_guard import record
    from dpdp_guard.report import run_scan

    report = run_scan(db_url=f"sqlite:///{path}", mode=mode)
    label = f"sqlite: {path.name}"
    more = {"source_id": source or None, "scan_type": kind, "scan_mode": mode}
    storage.create_scan(sid, "", "", label, db_label=label, initiated_by=who, **more)
    storage.update_scan(sid, status="done", report=report)
    storage._exec("UPDATE scans SET created_at=? WHERE id=?", (created, sid))
    record.save(sid, report)


@pytest.fixture
def shop(tmp_path):
    """A function that writes the made-up database, with full or with masked numbers."""
    import random

    def write(masked=False):
        path, r = tmp_path / "shop.db", random.Random(3)
        path.unlink(missing_ok=True)
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE buyers(id INTEGER PRIMARY KEY, aadhaar_number TEXT, note TEXT)")
        full = [scenarios.aadhaar_like(r) for _ in range(60)]
        c.executemany(
            "INSERT INTO buyers(aadhaar_number) VALUES(?)", [("XXXXXXXX" + x[-4:] if masked else x,) for x in full]
        )
        c.commit()
        c.close()
        return path

    return write


@pytest.fixture
def org(env):
    from dpdp_guard import issues

    _, _, storage = env
    people = {
        n: member(storage, n, [r])
        for n, r in (("asha", "admin"), ("priya", "compliance_manager"), ("ravi", "engineering_manager"))
    }
    source = storage.save_source(None, "database", "Shop", "sqlite:///shop.db", {}, "Asha")
    return issues, storage, people, source


def _number(issues, **kw):
    return next(i for i in issues.every(**kw) if i["place"] == "buyers.aadhaar_number")


def test_quick_checks_never_count(org, shop):
    issues, storage, people, source = org
    _scan(storage, "q1", shop(), 1000, kind="public", who=people["asha"]["id"])
    assert issues.every() == [] and issues.open_issues()["words"] == "No open issue"
    _scan(storage, "s1", shop(), 2000, source=source)
    assert issues.open_issues()["fix"] == 1


def test_two_scans_of_one_system_count_once(org, shop):
    issues, storage, _people, source = org
    _scan(storage, "s1", shop(), 1000, source=source)
    once = issues.open_issues()
    _scan(storage, "s2", shop(), 2000, source=source)
    assert issues.open_issues() == once
    i = _number(issues)
    assert (i["first"], i["last"], i["system"]) == (1000, 2000, "Shop")


def test_the_path_from_found_to_accepted_by_a_second_person(org, shop, monkeypatch):
    issues, storage, people, source = org
    monkeypatch.setattr(issues.auth, "mode", lambda: "oidc")
    _scan(storage, "s1", shop(), 1000, source=source)
    assert _number(issues)["state"] == "found"
    issues.assign(_number(issues), people["priya"], people["ravi"]["id"], "2027-01-20")
    i = _number(issues)
    assert (i["state"], i["owner_id"], i["owner"], i["due"]) == ("assigned", people["ravi"]["id"], "Ravi", "2027-01-20")
    with pytest.raises(issues.Refused):
        issues.accept(i, people["priya"])  # no scan has looked again
    issues.repaired(i, people["ravi"])
    i = _number(issues)
    assert i["state"] == "repaired" and i["open"]  # said by a person: it still counts
    import time

    _scan(storage, "s2", shop(masked=True), time.time() + 60, source=source)
    i = _number(issues)
    assert (i["state"], i["life"], i["open"]) == ("checked", "fixed", False)
    with pytest.raises(issues.Refused, match="another person"):
        issues.accept(i, people["ravi"])
    issues.accept(i, people["priya"])
    assert _number(issues)["state"] == "checked"  # accepted before the (later dated) scan does not count
    storage._exec("UPDATE scans SET created_at=? WHERE id='s2'", (time.time() - 1,))
    storage._exec("UPDATE issue_notes SET repaired_at=?", (time.time() - 5,))
    i = _number(issues)
    assert (i["state"], i["alone"]) == ("accepted", False)
    assert [e["what"] for e in storage.issue_events(i["id"])] == ["assigned", "repaired", "accepted"]


def test_an_issue_that_a_scan_finds_again_after_the_repair_is_open_again(org, shop):
    import time

    issues, storage, people, source = org
    _scan(storage, "s1", shop(), 1000, source=source)
    issues.repaired(_number(issues), people["ravi"])
    _scan(storage, "s2", shop(), time.time() + 60, source=source)
    i = _number(issues)
    assert i["state"] == "found" and i["found_again"] and i["open"]


def test_one_person_alone_may_accept_and_the_list_says_so(org, shop):
    """Without a sign-in there is one person. Nobody else can look, and that is said."""
    import time

    issues, storage, _people, source = org
    issues.auth.mode, had = (lambda: "open"), issues.auth.mode
    try:
        me = issues.auth.owner_user()
        _scan(storage, "s1", shop(), 1000, source=source)
        issues.repaired(_number(issues), me)
        storage._exec("UPDATE issue_notes SET repaired_at=2000")
        _scan(storage, "s2", shop(masked=True), time.time() - 5, source=source)
        issues.accept(_number(issues), me)
        assert (_number(issues)["state"], _number(issues)["alone"]) == ("accepted", True)
    finally:
        issues.auth.mode = had


def test_an_accepted_risk_does_not_count_until_its_end_date(org, shop):
    issues, storage, people, source = org
    _scan(storage, "s1", shop(), 1000, source=source)
    before = issues.open_issues()["fix"]
    with pytest.raises(issues.Refused):
        issues.accept_risk(_number(issues), people["priya"], "", "2099-01-01")
    issues.accept_risk(_number(issues), people["priya"], "The table goes away next month", "2099-01-01")
    assert _number(issues)["state"] == "risk" and issues.open_issues()["fix"] == before - 1
    storage._exec("UPDATE issue_notes SET until='2020-01-01'")
    assert _number(issues)["state"] == "found" and issues.open_issues()["fix"] == before


def test_not_an_issue_leaves_the_list(org, shop):
    """A decision about a result of the latest scan, as it was made until now."""
    issues, storage, people, source = org
    path = shop()
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE persons(id INTEGER, passport_number TEXT)")
    c.executemany("INSERT INTO persons VALUES(?,?)", [(i, "secret text") for i in range(40)])
    c.commit()
    c.close()
    _scan(storage, "s1", path, 1000, source=source)
    asked = [i for i in issues.every() if i["result"] == "review" and i["kind"] == "database"]
    assert asked, "the test needs an issue that asks"
    before = issues.open_issues()
    i = asked[0]
    r = as_user(env_of(org), people["priya"]["id"]).post(
        "/scan/s1/place/decision",
        data={"place": i["place"], "decision": "not_issue", "reason": points.DISMISS_REASONS[0]},
    )
    assert r.status_code in (200, 303)
    after = next(x for x in issues.every() if x["id"] == i["id"])
    assert after["state"] == "not_issue" and issues.open_issues()["review"] == before["review"] - 1


def env_of(org):
    from fastapi.testclient import TestClient

    import dpdp_guard.app as app_mod

    return TestClient, app_mod.app, org[1]


def test_a_viewer_sees_only_the_issues_of_shared_scans(org, shop):
    issues, storage, _people, source = org
    viewer = member(storage, "vik", ["viewer"])
    _scan(storage, "s1", shop(), 1000, source=source)
    assert issues.every(user=viewer) == []
    storage.set_shared("s1", True)
    assert _number(issues, user=storage.get_user(viewer["id"]))


def test_a_scan_from_before_gets_its_locations_from_its_report(org, shop):
    issues, storage, _people, source = org
    _scan(storage, "s1", shop(), 1000, source=source)
    assert not storage.scan_places(["s1"])
    assert _number(issues)["open"] and storage.scan_places(["s1"])["s1"]["n"] >= 1
