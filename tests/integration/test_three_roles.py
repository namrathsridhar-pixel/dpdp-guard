"""Three roles (SPEC 4, C1): the Admin sets it up, the privacy officer decides, a team member repairs. A team member sees the
systems that were shared with them and the issues that were given to them, and nothing else."""

import json
import re
import time
from datetime import timedelta

import pytest
import safety_net
from helpers import as_user, member

from dpdp_guard import auth, issues

# What every role could do before this change (version 39fb17c). Nobody may get more by an update.
BEFORE = {
    "admin": "audit.view pack.export register.view report.pdf scan.database scan.public_check scan.run scan.schedule scan.share settings.databases source.credentials source.grant source.manage source.view users.manage work.assign",
    "compliance_manager": "audit.view case.manage evidence.attest evidence.review evidence.submit finding.exclude finding.not_issue pack.export profile.edit register.edit register.view report.pdf risk.accept rows.view scan.database scan.public_check scan.run scan.share source.view work.assign",
    "engineering_manager": "evidence.attest evidence.submit finding.exclude finding.not_issue register.edit register.view report.pdf report.technical rows.view scan.database scan.public_check scan.run scan.schedule settings.databases source.manage source.view work.assign",
    "contributor": "evidence.submit scan.database scan.public_check scan.run",
    "viewer": "",
}


@pytest.mark.parametrize("role", BEFORE)
def test_nobody_gets_more_or_less_by_the_update(role):
    now = {p for p, who in auth.PERMISSIONS.items() if role in who}
    new = {"settings.inside"} if role == "admin" else set()  # a right that did not exist before
    assert now - new == set(BEFORE[role].split()) and new <= now


def test_a_team_member_has_one_right_everywhere_and_the_rest_by_sharing():
    assert [p for p, who in auth.PERMISSIONS.items() if auth.TEAM in who] == ["scan.public_check"]
    never = {
        "finding.not_issue",
        "finding.exclude",
        "risk.accept",
        "work.assign",
        "source.manage",
        "source.credentials",
    }
    assert not auth.SHARED & (never | {"register.view", "register.edit", "audit.view", "users.manage", "pack.export"})
    assert auth.SHARED <= set(auth.PERMISSIONS)


def test_only_three_roles_are_offered():
    assert [auth.ROLES[r] for r in auth.ONBOARDING] == ["Admin", "Privacy officer", "Team member"]
    assert set(auth.ROLES) == {*auth.ONBOARDING, *auth.OLDER}


# ---------------------------------------------------------------- what a team member sees
@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    root = tmp_path_factory.mktemp("roles")
    return [
        json.dumps(safety_net.scan(n, root / str(k)), default=list) for k, n in enumerate(("files", "code, sample app"))
    ]


@pytest.fixture
def org(env, reports):
    """Two systems, Shop and Payroll, both scanned. Nobody shared anything yet."""
    _, _, storage = env
    member(storage, "first", [])
    roles = {"asha": ["admin"], "priya": ["compliance_manager"], "ravi": ["team_member"], "dev": ["contributor"]}
    ids = {n: member(storage, n, r)["id"] for n, r in roles.items()}
    sids = {}
    for name, text in zip(("Shop", "Payroll"), reports, strict=True):
        kind, target = ("files", "files:x") if name == "Shop" else ("repo", "https://github.com/example/payroll")
        sids[name] = storage.save_source(None, kind, name, target, {}, "Asha")
        sids[name] = sids[name] if isinstance(sids[name], str) else sids[name]["id"]
        r = json.loads(text)
        r["meta"]["source_id"] = sids[name]
        storage.create_scan(f"s-{name}", target, "", name, source_id=sids[name], scan_type="org", db_label=r["meta"].get("db_label") or "", initiator="Asha")  # fmt: skip
        storage.update_scan(f"s-{name}", status="done", report=r, created_at=time.time())
    return {"c": lambda n: as_user(env, ids[n]), "ids": ids, "sids": sids, "storage": storage}


def all_issues(org, name):
    return [i for i in issues.every("default", org["storage"].get_user(org["ids"]["priya"])) if i["system"] == name]


def test_without_sharing_a_team_member_sees_nothing_of_the_organisation(org):
    c = org["c"]("ravi")
    for url in ("/home", "/systems", "/issues"):
        page = c.get(url).text
        assert "Payroll" not in page and "Shop" not in page, url
    assert "No system was shared with you yet" in c.get("/home").text
    for name, sid in org["sids"].items():
        assert c.get(f"/systems/{sid}").status_code == 403
        for end in (
            "",
            "/report.json",
            "/report.pdf",
            "/findings.csv",
            "/plan.csv",
            "/fix-list.csv",
            "/pack.zip",
            "/status",
        ):
            assert c.get(f"/scan/s-{name}{end}").status_code in (403, 404), end
        assert c.post(f"/sources/{sid}/run").status_code == 403
        assert c.get(f"/issues/{all_issues(org, name)[0]['id']}").status_code == 404
    for url in ("/records/register", "/records/policies", "/profile", "/prove", "/requests", "/audit", "/admin/users"):
        assert c.get(url).status_code == 403, url
    assert c.get("/quick").status_code == 200


def test_a_shared_system_opens_and_the_other_one_stays_closed(org):
    admin, c = org["c"]("asha"), org["c"]("ravi")
    r = admin.post(
        f"/admin/users/{org['ids']['ravi']}/systems", data={"system": org["sids"]["Shop"]}, follow_redirects=True
    )
    assert r.status_code == 200 and "error" not in str(r.url)
    assert c.get(f"/systems/{org['sids']['Shop']}").status_code == 200
    assert "Shop" in c.get("/home").text and "Payroll" not in c.get("/home").text
    assert (
        c.get("/scan/s-Shop/report.json").status_code == 200 and c.get("/scan/s-Payroll/report.json").status_code == 403
    )
    assert c.get("/scan/s-Shop/findings.csv").status_code == 200 and c.get("/scan/s-Shop/plan.csv").status_code == 200
    seen = {i["system"] for i in issues.every("default", org["storage"].get_user(org["ids"]["ravi"]))}
    assert seen == {"Shop"}
    page = c.get(f"/systems/{org['sids']['Shop']}").text
    assert (
        "/report.pdf" in page and "/pack.zip" not in page and 'id="access"' not in page
    )  # no evidence pack, no sharing
    no = all_issues(org, "Shop")[0]["id"]
    for what, data in {
        "accept": {},
        "risk": {"reason": "because", "until": "2099-01-01"},
        "not-issue": {"reason": "x"},
        "assign": {"owner": org["ids"]["ravi"]},
        "confirm": {},
    }.items():
        assert c.post(f"/issues/{no}/{what}", data=data).status_code == 403, what
    admin.post(f"/admin/users/{org['ids']['ravi']}/systems", data={})
    assert c.get(f"/systems/{org['sids']['Shop']}").status_code == 403


def test_an_issue_that_was_given_to_somebody_opens_alone(org):
    c, priya = org["c"]("ravi"), org["c"]("priya")
    mine, other = all_issues(org, "Payroll")[:2]
    assert (
        priya.post(
            f"/issues/{mine['id']}/assign", data={"owner": org["ids"]["ravi"]}, follow_redirects=False
        ).status_code
        == 303
    )
    assert [i["id"] for i in issues.every("default", org["storage"].get_user(org["ids"]["ravi"]))] == [mine["id"]]
    page = c.get(f"/issues/{mine['id']}")
    assert page.status_code == 200 and "What should be there" in page.text
    assert f"/systems/{org['sids']['Payroll']}" not in page.text and "/picture/" not in page.text
    assert mine["title"] in c.get("/home").text.replace("&#39;", "'")
    assert (
        c.get(f"/issues/{other['id']}").status_code == 404 and c.get("/scan/s-Payroll/report.json").status_code == 403
    )
    assert c.get(f"/systems/{org['sids']['Payroll']}").status_code == 403
    assert c.post(f"/issues/{mine['id']}/repaired", follow_redirects=False).status_code == 303
    assert c.post(f"/issues/{mine['id']}/accept").status_code == 403
    # taken away again: gone at the next click
    priya.post(f"/issues/{mine['id']}/assign", data={"owner": org["ids"]["priya"]})
    assert c.get(f"/issues/{mine['id']}").status_code == 404


def test_knowing_the_address_of_a_system_gives_nobody_a_scan(org):
    """An older Contributor could start a scan of a system that nobody shared with them."""
    for sid in org["sids"].values():
        assert org["c"]("dev").post(f"/sources/{sid}/run").status_code == 403
    dev = org["storage"].get_user(org["ids"]["dev"])
    assert not auth.can_source(dev, "scan.run", org["sids"]["Payroll"])


# ---------------------------------------------------------------- the page People
def test_an_older_role_stays_and_is_given_to_nobody_new(org):
    c, storage, ids = org["c"]("asha"), org["storage"], org["ids"]
    page = c.get("/admin/users").text
    invite = page.split('id="invite"')[1].split("</dialog>")[0]
    assert re.findall(r'name="role__(\w+)"', invite) == auth.ONBOARDING
    assert 'name="role__contributor" checked' in page.split(f'id="member-{ids["dev"]}"')[1].split("</dialog>")[0]
    c.post(f"/admin/users/{ids['ravi']}/roles", data={"role__engineering_manager": "on", "role__team_member": "on"})
    assert storage.get_user(ids["ravi"])["roles"] == ["team_member"]
    r = c.post("/admin/users/invite", data={"email": "new@x.in", "role__viewer": "on"}, follow_redirects=True)
    assert "Choose at least one role" in r.text
    c.post(f"/admin/users/{ids['dev']}/roles", data={"role__contributor": "on"})
    assert storage.get_user(ids["dev"])["roles"] == ["contributor"]


def test_only_an_admin_shares_and_never_with_themselves(org):
    sid = org["sids"]["Shop"]
    for who in ("priya", "ravi", "dev"):
        assert org["c"](who).post(f"/admin/users/{org['ids'][who]}/systems", data={"system": sid}).status_code == 403
    r = org["c"]("asha").post(f"/admin/users/{org['ids']['asha']}/systems", data={"system": sid}, follow_redirects=True)
    assert "yourself" in r.text and not org["storage"].source_grants(sid)
    org["c"]("asha").post(f"/admin/users/{org['ids']['ravi']}/systems", data={"system": [sid, sid, "not-there"]})
    org["c"]("asha").post(f"/admin/users/{org['ids']['ravi']}/systems", data={"system": sid})
    assert len(org["storage"].source_grants(sid)) == 1


# ---------------------------------------------------------------- the last day
def day(n):
    from datetime import datetime

    from dpdp_guard.dates import INDIA

    return (datetime.now(INDIA).date() + timedelta(days=n)).isoformat()


def test_access_ends_at_the_next_click_after_the_last_day(org, monkeypatch):
    storage, uid, c = org["storage"], org["ids"]["ravi"], org["c"]("ravi")
    storage.set_user_end(uid, day(0), {"id": org["ids"]["asha"], "name": "Asha"})
    assert c.get("/home").status_code == 200  # the last day itself still counts
    monkeypatch.setattr(storage, "_today", lambda: day(1))
    assert c.get("/home").status_code == 403
    assert storage.get_user(uid)["status"] == "ended" and uid not in {u["id"] for u in issues.members("default")}
    with pytest.raises(storage.AccessError):
        storage.sign_in("ravi", "ravi@x.in", "Ravi", [])
    assert "Ended" in org["c"]("asha").get("/admin/users").text


@pytest.mark.parametrize(
    "who, said, why", [("ravi", "2020-01-01", "past"), ("ravi", "soon", "date"), ("asha", "2099-01-01", "yourself")]
)
def test_a_wrong_last_day_is_refused(org, who, said, why):
    r = org["c"]("asha").post(f"/admin/users/{org['ids'][who]}/systems", data={"ends_on": said}, follow_redirects=True)
    assert why in r.text and not org["storage"].get_user(org["ids"][who]).get("ends_on")


def test_the_last_admin_gets_no_last_day(org):
    storage, ids = org["storage"], org["ids"]
    other = member(storage, "omar", ["admin"])
    first = next(u for u in storage.list_users() if u["name"] == "First")
    actor = {"id": other["id"], "name": "Omar"}
    storage.set_user_end(ids["asha"], day(30), actor)
    storage.set_user_end(first["id"], day(30), actor)
    with pytest.raises(storage.AccessError, match="last Admin"):
        storage.set_user_end(other["id"], day(30), {"id": ids["asha"], "name": "Asha"})


def test_an_invitation_carries_the_last_day(org):
    org["c"]("asha").post(
        "/admin/users/invite", data={"email": "ca@firm.in", "role__team_member": "on", "ends_on": day(20)}
    )
    user, how = org["storage"].sign_in("ca", "ca@firm.in", "Consultant", [])
    assert how == "invitation" and user["ends_on"] == day(20) and user["roles"] == ["team_member"]


# ---------------------------------------------------------------- the same person, and a second person (C2, C3)
def handed_in(org, who):
    c = org["c"](who)
    c.post(
        "/evidence/G2",
        data={"kind": "document", "title": "Contract", "note": "page 3"},
        files={"file": ("a.txt", b"made up text", "text/plain")},
    )
    return org["storage"].list_evidence("G2")[0]["id"]


def accept(org, who, eid):
    form = {"decision": "accepted"} | {f"check__{n}": "on" for n in range(1, 30)}
    return org["c"](who).post(f"/evidence/{eid}/review", data=form, follow_redirects=False).status_code


def test_a_new_name_does_not_make_another_person(org):
    """Shown in the review of the architecture: change the name at the provider, sign in again, approve your own proof."""
    eid = handed_in(org, "priya")
    org["storage"].sign_in("priya", "priya@x.in", "Somebody Else", [])
    assert accept(org, "priya", eid) == 403
    assert "Another person must accept it" in org["c"]("priya").get("/prove/G2").text


def test_two_people_with_one_name_are_two_people(org):
    storage = org["storage"]
    other = member(storage, "priya2", ["compliance_manager"])
    storage.sign_in("priya2", "p2@x.in", "Priya", [])
    org["ids"]["priya2"] = other["id"]
    assert accept(org, "priya2", handed_in(org, "priya")) == 303


def test_an_older_entry_without_an_id_takes_the_same_name_for_the_same_person(org):
    eid = org["storage"].add_evidence(
        {"obligation_id": "G2", "kind": "document", "status": "submitted", "title": "Old"}, "priya "
    )
    assert accept(org, "priya", eid) == 403
    eid = org["storage"].add_evidence(
        {"obligation_id": "G2", "kind": "document", "status": "submitted", "title": "Old"}, "Asha"
    )
    assert accept(org, "priya", eid) == 303


def test_a_ticket_is_approved_by_somebody_else_also_after_a_new_name(org):
    c, storage = org["c"]("priya"), org["storage"]
    r = c.post("/cases", data={"type": "grievance", "title": "Made-up request"}, follow_redirects=False)
    cid = r.headers["location"].rsplit("/", 1)[1]
    c.post(f"/cases/{cid}/ticket", data={"summary": "Send the copy"})
    oid = storage.list_outbox(cid)[0]["id"]
    storage.sign_in("priya", "priya@x.in", "Somebody Else", [])
    for decision in ("approve", "reject"):
        assert c.post(f"/outbox/{oid}/decide", data={"decision": decision}).status_code == 403


def test_the_only_person_can_go_on_and_everybody_sees_it(org):
    storage, ids = org["storage"], org["ids"]
    asha = {"id": ids["asha"], "name": "Asha"}
    for u in storage.list_users():
        if u["id"] not in (ids["priya"], ids["asha"]):
            storage.set_user_status(u["id"], "removed", asha)
    eid = handed_in(org, "priya")
    assert accept(org, "priya", eid) == 403  # an Admin is there as well, who could be made a second privacy officer
    storage._exec("UPDATE users SET status='removed' WHERE id=?", (ids["asha"],))
    assert accept(org, "priya", eid) == 303
    assert "Not checked by a second person" in org["c"]("priya").get("/prove/G2").text


# ---------------------------------------------------------------- the demo with its roles
def test_the_roles_of_the_demo_are_real_people(tmp_path, monkeypatch):
    """`demo seed` and DPDP_DEMO_ROLES=1: Priya and Ravi are two people, so a repair really has a second person."""
    import importlib

    from fastapi.testclient import TestClient

    for k, v in {
        "SINGLE_USER": "0",
        "LOCAL_LOGIN": "1",
        "DEMO_ROLES": "1",
        "DB": str(tmp_path / "t.db"),
        "DEMO_DIR": str(tmp_path),
    }.items():
        monkeypatch.setenv("DPDP_" + k, v)
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from dpdp_guard import demo

    def login(role):
        c = TestClient(app_mod.app)
        assert c.post("/login/local", data={"role": role}, follow_redirects=False).status_code == 303
        return c

    assert issues.alone("default")  # without the seed a role is only a role
    assert "Team member" in login("team_member").get("/home").text
    monkeypatch.setattr(demo, "data_dir", lambda: tmp_path)
    demo.seed_records(storage, lambda _: None)
    assert not issues.alone("default")
    ravi, priya = login("team_member"), login("compliance_manager")
    assert "Ravi Kumar" in ravi.get("/home").text and "Priya Menon" in priya.get("/home").text
    eid = handed_in({"c": lambda _: priya, "storage": storage}, "priya")
    assert accept({"c": lambda _: priya}, "priya", eid) == 403
    assert ravi.get("/records/register").status_code == 403 and ravi.get("/systems").text.count("Academy") >= 2
