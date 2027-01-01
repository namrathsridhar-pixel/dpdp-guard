"""A website result with the same screens as a database or a repository: Overview, Fix list, Data map."""

import csv
import io

import pytest
from helpers import as_user, member, whole

from dpdp_guard import places_site, points
from dpdp_guard.report import places_of


@pytest.fixture
def site(env, monkeypatch):
    from test_simple_screens import run

    row, _visit = run(env, monkeypatch)
    r = row["report"]
    for rid, outcome in (("WEB-SEC-001", "Failed"), ("WEB-DPR-004", "Needs Review"), ("WEB-CON-003", "Needs Review")):
        for i in r["website"]["rules"][rid]["instances"]:
            i["outcome"] = outcome
        r["website"]["rules"][rid]["summary"].update(outcome=outcome)
        r["checks"][rid].update(outcome=outcome, evidence=["seen"])
    env[2].update_scan(row["id"], report=r)
    env[2]._exec("DELETE FROM scan_places WHERE scan_id=?", (row["id"],))  # the result was changed by hand
    return as_user(env, member(env[2], "asha", [])["id"]), row


def test_the_same_tabs_and_the_same_numbers_as_the_checks(site, env):
    client, row = site
    page = whole(client, row["id"])
    for words in ("Issues", "Data found", "Checks", "What a scan like this cannot see"):
        assert words in page
    from dpdp_guard import app as web

    r = web._reviewed(env[2].get_scan(row["id"]))
    screen = places_of(r, row["id"])
    todo = [i for i in points.compute(r)["todo"] if i["rule_id"].startswith("WEB-") and i["state"] in ("fix", "review")]
    assert sorted(p["key"] for p in screen["places"]) == sorted(i["rule_id"] for i in todo) and todo
    assert screen["fix"] == sum(i["state"] == "fix" for i in todo)
    for p in screen["places"]:
        r = client.get(f"/scan/{row['id']}/{p['href']}")
        assert r.status_code == 200 and "/issues/" in str(r.url)
    group = screen["places"][0]["group"]
    r = client.post(f"/scan/{row['id']}/place/work", data={"group": group, "owner": "Web team", "due": "2027-03-01"})
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(client.get(f"/scan/{row['id']}/plan.csv").text.lstrip("\ufeff"))))
    assert len(rows) == len(screen["places"]) + 1 and any("Web team" in x for x in rows)


@pytest.mark.parametrize(
    "rule, part",
    [
        ("WEB-CON-001", "Cookies and consent"),
        ("WEB-CON-003", "Forms"),
        ("WEB-NOT-013", "Forms"),
        ("WEB-GRV-001", "Privacy notice"),
        ("WEB-SEC-001", "Connection"),
    ],
)
def test_every_check_belongs_to_one_part_of_the_site(rule, part):
    assert places_site.part_of(rule) == part


def test_what_you_said_is_still_beside_what_we_found():
    """The comparison of policy answers with the scan is on the new Overview too."""
    from pathlib import Path

    from dpdp_guard import report

    folder = Path(report.__file__).parent / "templates"
    assert '{% include "_claims.html" %}' in (folder / "_place_overview.html").read_text(encoding="utf-8")
    assert "What you said, and what we found" in (folder / "_claims.html").read_text(encoding="utf-8")
