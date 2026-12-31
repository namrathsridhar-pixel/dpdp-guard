import json
from pathlib import Path

from dpdp_guard import report
from dpdp_guard.scanners.website import build_result


def sample():
    fixture = Path(__file__).resolve().parents[1] / "fixtures/website/obs_good.json"
    return build_result(json.loads(fixture.read_text(encoding="utf-8")))


def test_worker_combines_v1_evidence_score_and_activity(env, monkeypatch):
    from helpers import as_user, member

    from dpdp_guard import app

    storage = env[2]
    admin = member(storage, "asha", [])
    client = as_user(env, admin["id"])
    url = "https://acme.example/"
    storage.create_scan("joined", "", url, "Test")
    events = []

    def visit(target, detail, settings, picture=None):
        assert target == url and settings["page_limit"] == 5
        detail("Testing Reject on the homepage")
        events.append(storage.get_scan("joined"))
        return sample()

    monkeypatch.setattr(report, "scan_website", visit)
    app._work("joined", None, None, url, site_settings={"page_limit": 5})
    row = storage.get_scan("joined")
    assert events[0]["step"] == "Testing consent banner"
    assert events[0]["detail"] == "Testing cookie consent: Reject"  # standard wording (friendly())
    assert row["status"] == "done" and row["score"] == 100
    assert "website_readiness" not in row["report"] and len(row["report"]["website"]["rules"]) == 35
    html = client.get("/scan/joined").text
    assert (
        ">Overview</button>" in html
        and ">Fix list" in html
        and ">Data map</button>" in html
        and ">All checks</button>" in html
        and "areas met" in html
        and "checks gave a clear result" in html
    )  # v3: no score
    assert ">Scans</a>" in client.get("/systems/new").text  # v3: the home page is Scans
