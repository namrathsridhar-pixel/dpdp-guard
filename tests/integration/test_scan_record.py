"""History from end to end: written once, private to who may see the scan, and downloadable. Local fixtures only."""

import copy
import re

import pytest
from helpers import as_user, member, whole
from test_simple_screens import run

from dpdp_guard import record


@pytest.fixture
def app(env, monkeypatch):
    storage = env[2]
    admin = member(storage, "asha", [])
    sid = storage.save_source(None, "website", "Acme website", "https://acme.example/", {}, "Asha")
    return as_user(env, admin["id"]), storage, sid


def put(storage, scan_id, rep, at, **row):
    storage.create_scan(scan_id, "", "https://acme.example/", "Acme website", **{"scan_type": "org", **row})
    storage.update_scan(scan_id, status="done", step="Done", report=rep)
    storage._exec("UPDATE scans SET created_at=? WHERE id=?", (at, scan_id))


@pytest.fixture
def three(app, env, monkeypatch):
    """Open on day 1 and 2, fixed on day 3."""
    client, storage, sid = app
    good = run(env, monkeypatch, "seed")[0]["report"]
    bad = copy.deepcopy(good)
    bad["checks"]["WEB-CON-001"].update(outcome="Failed", status="FAIL", evidence=["loaded"])
    for i in bad["website"]["rules"]["WEB-CON-001"]["instances"]:
        i["outcome"] = "Failed"
    bad["website"]["rules"]["WEB-CON-001"]["summary"]["outcome"] = "Failed"
    day = 1_760_000_000
    for n, (name, rep) in enumerate((("d1", bad), ("d2", bad), ("d3", good))):
        put(storage, name, rep, day + n * 86400, source_id=sid, initiator="Asha")
    storage._exec("DELETE FROM scans WHERE id='seed'", ())
    return client, storage, sid


def test_a_finished_scan_writes_its_entry_and_nothing_can_change_it(app, env, monkeypatch):
    _, storage, _ = app
    row, _ = run(env, monkeypatch, "w1")
    first = storage.record_get(["w1"])["w1"]
    assert first["results"]["WEB-SEC-001"]["s"] == "pass" and "late" not in first
    changed = copy.deepcopy(row["report"])
    changed["checks"]["WEB-SEC-001"]["outcome"] = "Failed"
    record.save("w1", changed)
    assert storage.record_get(["w1"])["w1"] == first


def test_scans_from_before_the_record_are_added_from_their_stored_report(three):
    client, storage, _ = three
    assert storage.record_get(["d1", "d2", "d3"]) == {}
    assert client.get("/history").status_code == 200
    kept = storage.record_get(["d1", "d2", "d3"])
    assert set(kept) == {"d1", "d2", "d3"} and all(e["late"] for e in kept.values())


def test_a_row_does_not_change_when_the_policy_or_register_changes(three):
    client, storage, _ = three
    numbers = lambda: client.get("/history.csv").text.splitlines()[1:]
    before = numbers()
    storage.policy_save("contacts", {"grievance_days": "400"}, "asha")
    storage.register_save({"category": "EMAIL", "purpose": "x"}, "asha", "default", None)
    assert numbers() == before and len(before) == 3


def test_scans_and_issues_tell_the_story(three):
    client, _, sid = three
    html = client.get(f"/systems/{sid}").text
    assert "All scans (3)" in html and re.findall(r"\?scan=(d\d)", html)[:2] == ["d2", "d1"]
    waiting = client.get(
        f"/issues?system={sid}&show=waiting"
    ).text  # a scan did not find it, and nobody accepted it yet
    assert "Trackers load before people choose" in waiting
    assert "Trackers load before people choose" not in client.get(f"/issues?system={sid}&show=closed").text
    assert "Trackers load before people choose" not in client.get(f"/issues?system={sid}").text
    page = client.get("/scan/d2/finding/WEB-CON-001").text
    assert "A scan did not find it any more" in page and "Found by a scan" in page


def test_dates_choose_what_is_shown_not_what_is_known(three):
    client, _, _ = three
    from datetime import datetime

    third = datetime.fromtimestamp(1_760_000_000 + 2 * 86400).strftime("%Y-%m-%d")
    lines = client.get(f"/history.csv?since={third}&until={third}").content.decode("utf-8-sig").splitlines()
    assert len(lines) == 2 and "Trackers load before people choose" in lines[1]  # still compared with the day before
    assert client.get("/history.csv?since=<script>x</script>").status_code == 200


def test_the_issue_says_when_it_was_first_seen(three):
    from dpdp_guard import dates

    client, _, sid = three
    page = client.get("/scan/d2/finding/WEB-CON-001").text
    history = page[page.index('id="history"') :]
    assert dates.moment(1_760_000_000) in history and "Seen again by a scan" in history


def test_the_download_has_the_same_rows_and_is_audited(three, env):
    client, storage, sid = three
    gaps = client.get(f"/history.csv?view=gaps&source={sid}&status=fixed")
    assert (
        gaps.headers["content-type"].startswith("text/csv")
        and "dpdp-guard-gaps-" in gaps.headers["content-disposition"]
    )
    line = gaps.content.decode("utf-8-sig").splitlines()[1]
    assert line.startswith("Trackers load before people choose,To fix,") and ",Fixed," in line and ",d1,d2,d3" in line
    scans = client.get(f"/history.csv?source={sid}").content.decode("utf-8-sig").splitlines()
    assert len(scans) == 4 and "Trackers load before people choose" in scans[1]
    assert any(a["action"] == "history.export" for a in storage.audit_log(20))


def test_people_see_only_the_record_of_scans_they_may_see(three, env):
    _, storage, _ = three
    viewer = as_user(env, member(storage, "vera", ["viewer"])["id"])
    assert "Acme website" not in viewer.get("/systems").text and "/issues/" not in viewer.get("/issues").text
    assert viewer.get("/history.csv").status_code == 403


def test_a_reviewer_decision_shows_without_touching_the_record(three, env):
    from dpdp_guard import engine, points

    _, storage, _ = three
    reviewer = as_user(env, member(storage, "cara", ["compliance_manager"])["id"])
    storage._exec("DELETE FROM scans WHERE id='d3'", ())  # the gap is still open in the latest scan
    show = {"open": "/issues", "decided": "/issues?show=closed"}
    line = lambda status: "Trackers load before people choose" in reviewer.get(show[status]).text
    assert line("open")
    kept = storage.record_get(["d2"])
    for i in engine.reviewable(storage.get_scan("d2")["report"]):
        if i["rule_id"] == "WEB-CON-001":
            data = {"rule_id": i["rule_id"], "instance_id": i["id"], "decision": "not_issue"}
            data["reason"] = points.DISMISS_REASONS[0]
            r = reviewer.post("/scan/d2/decision", data=data, follow_redirects=False)
            assert r.status_code == 303, r.text
    assert line("decided") and storage.record_get(["d2"]) == kept


def test_the_summary_sets_policy_answers_beside_the_scan(three):
    client, storage, _ = three
    assert 'id="sm-claims"' not in whole(client, "d1")  # nothing answered yet
    storage.policy_save("consent", {"affirmative": "Yes", "records": "Yes"}, "Asha")
    bad, good = whole(client, "d1"), whole(client, "d3")
    assert "Does not match" in bad and "Does not match" not in good
    row = storage.get_scan("d1")
    put(storage, "ext", row["report"], 1_760_000_000, scan_type="public")
    ext = client.get("/scan/ext")
    assert 'id="sm-claims"' not in ext.text
