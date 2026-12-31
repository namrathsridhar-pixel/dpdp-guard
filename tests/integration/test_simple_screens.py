"""The simple screens end to end: choose what to check, the Summary, one page per finding, and the page pictures.
Local fixtures only; no browser and no network."""

import json
import re

import pytest
from helpers import as_user, member
from test_scan_access import people, scan  # noqa: F401
from test_website_score_worker import sample

from dpdp_guard import findings, report, scope

JPEG = b"\xff\xd8\xff\xe0picture"
URL = "https://acme.example/"


@pytest.fixture
def admin(env):
    storage = env[2]
    return as_user(env, member(storage, "asha", [])["id"])


@pytest.fixture
def started(monkeypatch):
    import dpdp_guard.app as app_mod

    jobs = []
    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: jobs.append(a))
    return jobs


def post(client, **data):
    r = client.post("/scan", data={"mode": "website", "site_url": "acme.example", **data}, follow_redirects=False)
    return r, r.headers.get("location", "").rsplit("/", 1)[-1]


def run(env, monkeypatch, sid="w1", left_out=(), pictures=(), url=URL):
    """Run the real worker on a prepared website result."""
    from dpdp_guard import app

    def visit(target, detail, settings, picture=None):
        for key in pictures:
            if picture:
                picture({"key": key, "page": target + "privacy", "jpeg": JPEG})
        visit.settings = settings
        return sample()

    monkeypatch.setattr(report, "scan_website", visit)
    env[2].create_scan(sid, "", url, "Acme", scan_type="org", left_out=",".join(left_out))
    app._work(sid, None, None, url)
    return env[2].get_scan(sid), visit


# ---------------------------------------------------------------- what to check
def test_the_choice_is_stored_and_a_rescan_repeats_it(env, admin, started):
    storage = env[2]
    keep = ["WEB-CON-001", "WEB-CON-005"]
    r, sid = post(admin, scoped="1", check=keep)
    assert r.status_code == 303
    off = scope.parse(storage.get_scan(sid)["left_out"])
    assert set(off) == set(scope.checks("website")) - set(keep)
    storage.update_scan(sid, status="error", error="x")
    again = admin.post(f"/scan/{sid}/retry", follow_redirects=False).headers["location"].rsplit("/", 1)[-1]
    assert scope.parse(storage.get_scan(again)["left_out"]) == off


def test_everything_runs_unless_the_person_chose(env, admin, started):
    storage = env[2]
    assert storage.get_scan(post(admin)[1])["left_out"] == ""  # an integration that knows nothing about the choice
    r, sid = post(admin, site_url="other.example", scoped="1", check=scope.checks("website"))
    assert r.status_code == 303 and storage.get_scan(sid)["left_out"] == ""


def test_a_scan_of_nothing_is_refused(env, admin, started):
    assert post(admin, scoped="1")[0].status_code == 400
    assert post(admin, scoped="1", check=["DB-SEC-001"])[0].status_code == 400  # a check of another kind of scan
    assert not started


def test_the_start_screen_lists_the_questions_and_keeps_the_choice_after_an_error(admin):
    html = admin.get("/systems/new").text
    for kind in ("website", "repo", "database"):
        for g in scope.groups(kind):
            assert g["ask"].replace("'", "&#39;") in html, g["ask"]
    r, _ = post(admin, site_url="", scoped="1", check=["WEB-CON-001"])
    assert r.status_code == 400
    box = lambda rid: re.search(rf'name="check" value="{rid}"( checked)?', r.text).group(1)
    assert box("WEB-CON-001") and not box("WEB-NOT-001")


def test_left_out_checks_are_shown_as_left_out_never_as_passed(env, admin, monkeypatch):
    off = ["WEB-SEC-001", "WEB-NOT-001"]
    row, _ = run(env, monkeypatch, left_out=off)
    assert row["status"] == "done", row["error"]
    assert row["report"]["meta"]["left_out"] == sorted(off)
    assert all(row["report"]["checks"][rid]["outcome"] == "Not Tested" for rid in off)
    html = admin.get("/scan/w1").text
    assert html.count("(left out by you)") == len(off)
    place = html.split("No problem found in these checks</h3>")[1].split("What we did not see")[0]
    assert findings.words()["rules"]["WEB-SEC-001"]["good"] not in place


def test_leaving_out_the_cookie_checks_skips_the_cookie_journeys(env, admin, monkeypatch):
    assert run(env, monkeypatch, "a")[1].settings["cookie_choices"] is True
    assert run(env, monkeypatch, "b", left_out=scope.JOURNEYS)[1].settings["cookie_choices"] is False


def test_scans_with_a_different_choice_are_never_compared(env, monkeypatch):
    run(env, monkeypatch, "a")
    same = run(env, monkeypatch, "b")[0]["report"]["comparison"]
    other = run(env, monkeypatch, "c", left_out=["WEB-SEC-001"])[0]["report"]["comparison"]
    assert same["comparable"] and not other["comparable"]


# ---------------------------------------------------------------- Summary and finding pages
def test_the_summary_opens_first_and_every_finding_has_its_page(env, people):  # noqa: F811
    scan(env[2], "o1", "https://shop.example/", people["admin"])
    r = env[2].get_scan("o1")["report"]
    for rid, outcome in (("WEB-SEC-001", "Failed"), ("WEB-DPR-004", "Needs Review")):
        for i in r["website"]["rules"][rid]["instances"]:
            i["outcome"] = outcome
        r["website"]["rules"][rid]["summary"].update(outcome=outcome)
        r["checks"][rid].update(outcome=outcome, evidence=["seen"])
    env[2].update_scan("o1", report=r)
    c = as_user(env, people["admin"]["id"])
    html = c.get("/scan/o1").text
    assert html.index('id="p-summary"') < html.index('id="p-overview"') and re.search(r"needs? a look", html)
    listed = html.split('id="p-fixlist"')[1].split('id="p-overview"')[0]
    links = re.findall(r'class="pl-row" data-s="\w+" data-p="[A-Z0-9-]+" href="(/scan/o1/finding/[A-Z0-9-]+)"', listed)
    assert (
        len(links) == len(set(links))
        and "/scan/o1/finding/WEB-SEC-001" == links[0]
        and "/scan/o1/finding/WEB-DPR-004" in links
    )
    seen = set()
    for link in links:
        page = c.get(link)
        assert page.status_code == 200, link
        assert "As per the DPDP Act" in page.text and re.search(r'href="/legal/(act|rules)\.pdf#page=\d+"', page.text)
        seen.add(re.search(rf"(\d+) of {len(links)}\b", page.text)[1])
        assert "Check it yourself" in page.text and ("✕ Fix" in page.text or "? Check" in page.text)
    assert len(seen) == len(links)
    assert c.get("/scan/o1/finding/WEB-NOT-001", follow_redirects=False).status_code == 303  # nothing to fix there
    assert c.get("/scan/o1/finding/%3Cscript%3E", follow_redirects=False).status_code == 303


def test_a_finding_page_follows_the_access_rules_of_its_scan(env, people):  # noqa: F811
    scan(env[2], "o1", "https://shop.example/", people["admin"])
    env[2].pictures_save("o1", [{"key": "home", "page": URL, "jpeg": JPEG}])
    c = as_user(env, people["viewer"]["id"])  # the report is not shared with viewers
    assert c.get("/scan/o1/finding/WEB-DPR-004").status_code == 404
    assert c.get("/scan/o1/picture/home").status_code == 404
    assert as_user(env, people["admin"]["id"]).get("/scan/o1/picture/home").content == JPEG


# ---------------------------------------------------------------- pictures
def test_pictures_are_kept_beside_the_scan_and_never_leave_in_a_report(env, admin, monkeypatch):
    row, _ = run(env, monkeypatch, pictures=["home", "rights"])
    assert env[2].pictures_list("w1") == {"home": URL + "privacy", "rights": URL + "privacy"}
    r = admin.get("/scan/w1/picture/home")
    assert r.content == JPEG and r.headers["content-type"] == "image/jpeg" and "private" in r.headers["cache-control"]
    assert admin.get("/scan/w1/picture/nope").status_code == 404
    assert "/scan/w1/picture/home" in admin.get("/scan/w1").text
    assert "jpeg" not in json.dumps(row["report"]).lower()
    for path in ("report.json", "report.sarif", "findings.csv", "pack.zip"):
        body = admin.get(f"/scan/w1/{path}").content
        assert JPEG not in body and b"/picture/" not in body, path


def test_pictures_can_be_switched_off_which_also_deletes_them(env, admin, monkeypatch):
    run(env, monkeypatch, pictures=["home"])
    monkeypatch.setenv("DPDP_PAGE_PICTURES", "0")
    assert env[2].pictures_list("w1") == {} and admin.get("/scan/w1/picture/home").status_code == 404
    run(env, monkeypatch, "w2", pictures=["home"])
    monkeypatch.delenv("DPDP_PAGE_PICTURES")
    assert env[2].pictures_list("w1") == {} and env[2].pictures_list("w2") == {}


def test_only_the_latest_scans_of_a_website_keep_pictures(env, monkeypatch):
    for n in range(5):
        run(env, monkeypatch, f"s{n}", pictures=["home"])
    run(env, monkeypatch, "other", pictures=["home"], url="https://other.example/")
    kept = [n for n in range(5) if env[2].pictures_list(f"s{n}")]
    assert kept == [2, 3, 4] and env[2].pictures_list("other")
