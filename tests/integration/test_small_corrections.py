"""Corrections of 31 December 2026: a quick check stays apart from the organisation, clocks start on the day of
receipt, documents need a role, and a second program never stops a running scan."""

import io
import json
import time
import zipfile

import pytest
from helpers import as_user
from helpers import member as joined

DAY = 86400


def day(offset: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M", time.localtime(time.time() + offset * DAY))


def member(storage, sub, roles):
    """A member with exactly these roles: the first person of an installation always becomes the administrator."""
    joined(storage, "first", [])
    return joined(storage, sub, roles)


@pytest.fixture(scope="module")
def report():
    from pathlib import Path

    from dpdp_guard.report import run_scan

    return run_scan(repo_url=str(Path(__file__).resolve().parents[2] / "demo/sample-app"), allow_local=True)


# ---------------------------------------------------------------- clocks (s.13(2): "from the date of its receipt")
@pytest.mark.parametrize("kind", ["grievance", "rights_access", "rights_correction", "rights_nomination"])
def test_the_clock_starts_on_the_day_of_receipt(env, kind):
    _, _, storage = env
    c = as_user(env, member(storage, "priya", ["compliance_manager"])["id"])
    r = c.post("/cases", data={"type": kind, "title": "Made up", "received_at": day(-20)}, follow_redirects=False)
    case = storage.get_case(r.headers["location"].rsplit("/", 1)[1], "default")
    assert abs((case["due_at"] - time.time()) / DAY - 70) < 0.1  # 90 days, of which 20 are over
    assert "When did you receive it?" in c.get("/requests").text


def test_a_receipt_in_the_future_is_refused_and_an_empty_one_means_now(env):
    _, _, storage = env
    c = as_user(env, member(storage, "priya", ["compliance_manager"])["id"])
    assert c.post("/cases", data={"type": "grievance", "received_at": day(2)}).status_code == 400
    r = c.post("/cases", data={"type": "grievance"}, follow_redirects=False)
    case = storage.get_case(r.headers["location"].rsplit("/", 1)[1], "default")
    assert abs((case["due_at"] - time.time()) / DAY - 90) < 0.1


# ---------------------------------------------------------------- contact (s.8(9), Rule 9: "business contact information")
def test_a_name_alone_is_not_a_contact():
    from dpdp_guard import policy

    said = {
        "dpo_name": "A Person",
        "grievance_url": "https://x.example/help",
        "published": "Yes",
        "in_responses": "Yes",
    }
    by = lambda c: next(x for x in policy.checks({"contacts": c}) if x["rule_id"] == "POL-002")
    alone = by(said)
    assert alone["outcome"] == "Needs Review" and not alone.get("stated") and "only a name" in str(alone["evidence"])
    assert by({"grievance_url": said["grievance_url"]})["outcome"] == "Failed"  # no contact at all
    good = by({**said, "dpo_email": "privacy@x.example"})
    assert good["outcome"] != "Failed" and "Privacy contact: declared" in " ".join(good["evidence"])


def test_good_practice_is_not_called_law():
    from dpdp_guard import rulepack

    items = [i for c in rulepack.load()["checklists"]["checklists"].values() for i in c["items"]]
    items += rulepack.load()["checklists"]["generic"]
    for start in (
        "Requires the processor to tell you of a personal data breach",
        "Requires erasure or return",
        "Was tested in an exercise",
        "Includes CERT-In",
        "Erasure runs automatically",
        "Staff trained",
        "Age is checked before",
        "It is approved or signed",
        "The document is current",
    ):
        assert next(i for i in items if i.startswith(start)).endswith("(good practice)"), start
    for start in ("Requires reasonable security safeguards", "Has a template for the detailed report"):
        assert not next(i for i in items if i.startswith(start)).endswith("(good practice)"), start


# ---------------------------------------------------------------- a quick check stays apart
@pytest.fixture
def quick(env, report):
    import dpdp_guard.app as app_mod

    _, _, storage = env
    uid = member(storage, "priya", ["compliance_manager"])["id"]
    storage.create_scan("quick1", "", "https://quick.example/", "quick", scan_type="public", initiated_by=uid)
    storage.update_scan("quick1", status="done", step="Done", report=report)
    storage.set_answer("sdf", "no", "secret note of the organisation", "priya")
    eid = storage.add_evidence(
        {"obligation_id": "F1", "kind": "document", "status": "accepted", "title": "Internal", "filename": "in.txt",
         "media_type": "text/plain", "content": b"internal document"},
        "priya",
    )  # fmt: skip
    return as_user(env, uid), storage, app_mod, eid


def test_the_pack_of_a_quick_check_holds_nothing_of_the_organisation(quick):
    c, *_ = quick
    r = c.get("/scan/quick1/pack.zip")
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert not [n for n in names if "profile" in n or "audit" in n or n.startswith("evidence")], names
    whole = b"".join(zipfile.ZipFile(io.BytesIO(r.content)).read(n) for n in names)
    assert b"secret note" not in whole and b"Internal" not in whole


def test_a_quick_check_is_not_judged_with_the_profile_or_documents(quick):
    c, _, app_mod, _ = quick
    a = app_mod._reviewed(app_mod.storage.get_scan("quick1"))["assessment"]["duties"]["F1"]
    assert not a["evidence"] and a["applicability"]["state"] != "not_applicable"
    assert "Internal" not in c.get("/scan/quick1/obligation/F1").text
    assert "Internal" not in json.dumps(c.get("/scan/quick1/report.json").json() if c else {})


# ---------------------------------------------------------------- documents, sign-in, links
def test_a_viewer_cannot_open_a_document(env, quick):
    c, storage, _, eid = quick
    assert c.get(f"/evidence/{eid}/file").content == b"internal document"
    viewer = as_user(env, member(storage, "vik", ["viewer"])["id"])
    assert viewer.get(f"/evidence/{eid}/file").status_code == 403


def test_a_request_without_a_person_has_no_rights(env):
    from types import SimpleNamespace

    import dpdp_guard.app as app_mod
    from dpdp_guard import auth

    nobody = app_mod._user(SimpleNamespace(state=SimpleNamespace(user=None)))
    assert not any(auth.can(nobody, p) for p in auth.PERMISSIONS)


@pytest.mark.parametrize("back", ["//evil.example", "/\\evil.example", "https://evil.example"])
def test_back_never_leaves_the_app(env, quick, back):
    c, *_ = quick
    r = c.post(
        "/evidence/F1", data={"kind": "attestation", "note": "A made-up note", "back": back}, follow_redirects=False
    )
    assert "evil" not in r.headers["location"]


# ---------------------------------------------------------------- storage
def test_a_second_program_does_not_stop_a_running_scan(env):
    _, _, storage = env
    storage.create_scan("runs1", "", "https://x.example/", "x")
    storage.update_scan("runs1", status="running")
    storage._open().close()  # what the command line does beside the app
    assert storage.get_scan("runs1")["status"] == "running"
    storage.stopped_by_restart()  # the app itself, when it starts
    assert storage.get_scan("runs1")["status"] == "error"


def test_lists_of_scans_use_an_index(env):
    _, _, storage = env
    plan = lambda q: " ".join(str(tuple(r)) for r in storage.db().execute("EXPLAIN QUERY PLAN " + q))
    assert "USING INDEX" in plan("SELECT id FROM scans WHERE source_id='a' ORDER BY created_at DESC LIMIT 1")
    assert "USING INDEX" in plan("SELECT label FROM scans ORDER BY created_at DESC LIMIT 5")
    assert "USING INDEX" in plan("SELECT label FROM scans WHERE idem='a'")


def test_one_failed_name_lookup_does_not_block_a_site_for_ever(monkeypatch):
    import socket

    from dpdp_guard.scanners import website

    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    website._PUBLIC_CACHE.clear()
    answers = [socket.gaierror("no answer"), [(2, 1, 6, "", ("93.184.216.34", 0))]]

    def lookup(host, port):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(website.socket, "getaddrinfo", lookup)
    assert website._is_public("shop.example") is False  # not known to be public: refused this time
    assert website._is_public("shop.example") is True
