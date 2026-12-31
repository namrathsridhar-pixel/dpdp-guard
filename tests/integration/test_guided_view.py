"""The guided view (Scan, Fix, Prove): each person chooses it, it shows the problems of the result pages, and it saves an
answer as the full questionnaire does. The classic view stays as it is."""

import importlib
import json
import random
import re
import sqlite3
from html import unescape

import pytest
from fastapi.testclient import TestClient

from bench.corpus import aadhaar, pan

NAV = '<div class="gd-nav">'


def database(path, protected=False):
    rng = random.Random(3)
    rows = [
        (i, "Asha Verma", "tok_x9" if protected else aadhaar(rng).replace(" ", ""), pan(rng), "2026-01-01")
        for i in range(30)
    ]
    c = sqlite3.connect(path)
    c.execute("DROP TABLE IF EXISTS people")
    c.execute("CREATE TABLE people(id INTEGER PRIMARY KEY, full_name TEXT, aadhaar_no TEXT, pan TEXT, created_at TEXT)")
    c.executemany("INSERT INTO people VALUES(?,?,?,?,?)", rows)
    c.commit()
    c.close()
    return [v for r in rows for v in r[2:4] if v != "tok_x9"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("DPDP_SCHEDULER", "0")
    monkeypatch.setenv("DPDP_VIEW", "choice")
    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from dpdp_guard.report import run_scan

    values = database(tmp_path / "s.db")
    report = run_scan(db_url=f"sqlite:///{tmp_path / 's.db'}")
    c = TestClient(app_mod.app, base_url="http://127.0.0.1")

    def scan(name="Customers", **more):
        src = storage.save_source(None, "database", name, "x", {"db_kind": "sqlite"}, "me")
        sid = f"s{len(storage.list_sources()):09d}"
        storage.create_scan(sid, "", "", name, source_id=src, scan_type="org")
        storage.update_scan(sid, status="done", report={**report, **more})
        return sid

    yield c, storage, scan, values, app_mod
    monkeypatch.undo()
    importlib.reload(storage)
    importlib.reload(app_mod)


def test_everybody_starts_with_the_classic_view_and_can_switch(app):
    c, *_ = app
    classic = c.get("/").text
    assert "Is your website ready" in unescape(classic) and NAV not in classic
    c.get("/view/guided")
    html = c.get("/").text
    assert "What would you like to check first?" in html and NAV in html
    assert re.findall(r'<div class="gd-nav">.*?</div>', html, re.S)[0].count("<a ") == 3
    assert "Is your website ready" in unescape(c.get("/scan-new").text)
    c.get("/view/classic")
    strip = lambda t: re.sub(r'value="[0-9a-f]{32}"', "", t)  # noqa: E731  (a new number for each form)
    assert strip(c.get("/").text) == strip(classic)
    assert c.get("/view/other").status_code == 404


def test_the_owner_can_make_it_the_first_view(app, monkeypatch):
    c, *_ = app
    monkeypatch.setenv("DPDP_VIEW", "guided")
    assert NAV in c.get("/").text
    c.get("/view/classic")
    assert NAV not in c.get("/").text


def test_the_problems_are_those_of_the_result_pages(app):
    from dpdp_guard import lead, places
    from dpdp_guard.routes_lead import _entries

    c, storage, scan, values, app_mod = app
    ids = [scan("Customers"), scan("Archive")]
    listed = {
        f"{i}:{p['key']}"
        for i in ids
        for b in places.builds(app_mod._reviewed(storage.get_scan(i)))
        for p in b["places"]
    }
    user = {"id": "owner", "roles": ["admin"], "org_id": "default", "owner": True, "full_demo": True}
    todo = lead.problems(_entries(user))
    assert {p["id"] for p in todo} == listed and len(listed) >= 4
    assert [p["status"] for p in todo] == sorted((p["status"] for p in todo), key=lambda s: s != "fix")
    html = c.get("/fix").text
    assert f"1 of {len(listed)}" in html and "full Aadhaar numbers, not masked or encrypted" in html
    assert "As per the DPDP Act" in html and "virtual tokens" in html  # the official words
    assert not [v for v in values if v in html + c.get("/view/guided").text + c.get("/prove").text]


def test_a_second_look_that_finds_it_fixed_moves_on(app, monkeypatch):
    c, storage, scan, *_ = app
    sid = scan()
    assert "people.aadhaar_no" in c.get("/fix").text
    import dpdp_guard.routes_places as rp

    seen = []
    monkeypatch.setattr(rp, "check_again", lambda request, s, place: seen.append((s, place)))
    storage.place_check_save(sid, "people.aadhaar_no", "fixed", "no readable number was found", "me", "default")
    r = c.post("/fix/check", data={"scan_id": sid, "place": "people.aadhaar_no"})
    assert seen == [(sid, "people.aadhaar_no")] and "Fixed. We checked it again." in r.text
    assert '<h2 style="font-size:25px">30 full PANs, not masked or encrypted' in r.text
    storage.place_check_save(sid, "people.pan", "fix", "nothing changed", "me", "default")
    r = c.post("/fix/check", data={"scan_id": sid, "place": "people.pan"})
    assert "It is still there." in r.text and "30 full PANs, not masked or encrypted" in r.text


def test_a_report_of_older_rules_asks_for_a_new_scan(app):
    c, _, scan, *_ = app
    scan("Old", rulepack_version="0.0.1")
    c.get("/view/guided")
    assert "needs a new scan" in c.get("/").text and "not masked or encrypted" not in c.get("/fix").text


def test_one_answer_changes_nothing_else(app):
    from dpdp_guard import lead, policy

    c, storage, *_ = app
    storage.policy_save("consent", {"affirmative": "Yes", "x": "kept"}, "me")
    storage.policy_save("processors", [{"name": "Printer Ltd"}], "me")
    q = next(q for q in lead.questions(policy.upgraded(storage.policy_get("default")))[0] if q["section"] == "consent")
    before = storage.policy_get("default")
    r = c.post("/ask", data={"key": q["key"], "value": "No"})
    after = storage.policy_get("default")
    assert after["consent"] == {**before["consent"], q["id"]: "No"} and after["processors"] == before["processors"]
    assert "This is a gap" in r.text
    assert c.post("/ask", data={"key": q["key"], "value": "Yes"}).status_code == 400  # answered: no longer open
    assert c.post("/ask", data={"key": "consent.nonsense", "value": "Yes"}).status_code == 400


def test_a_fact_is_never_called_a_gap(app):
    from dpdp_guard import lead

    c, *_ = app
    key = next(q["key"] for q in lead.questions({})[0] if "Consent Manager" in q["text"])
    r = c.post("/ask", data={"key": key, "value": "No"})
    assert "Saved." in r.text and "gap" not in re.search(r'class="gd-say.*?</div>', r.text, re.S).group(0)


def test_every_short_question_can_be_answered_to_the_end(app):
    from dpdp_guard import lead, policy

    c, storage, *_ = app
    for _ in range(120):
        left = lead.questions(policy.upgraded(storage.policy_get("default")))[0]
        if not left:
            break
        assert c.get("/ask").status_code == 200
        assert c.post("/ask", data={"key": left[0]["key"], "value": "Yes"}).status_code == 200
    assert "All short questions are answered" in c.get("/ask").text
    assert c.get("/policy").status_code == 200 and json.dumps(storage.policy_get("default"))


def test_names_from_a_database_stay_text(app):
    c, _, scan, *_ = app
    scan("<img src=x onerror=alert(1)>")
    c.get("/view/guided")
    for url in ("/", "/fix", "/prove"):
        assert "<img src=x" not in c.get(url).text


def test_without_a_sign_in_nothing_is_shown(env):
    make, app_, _ = env
    c = make(app_)
    for url in ("/fix", "/prove", "/ask"):
        assert c.get(url, follow_redirects=False).status_code in (302, 303, 307, 401, 403)


def test_a_check_that_is_not_marked_as_yours_is_named(app):
    """A person uploads a file and opens Fix: the page must not say that there is nothing."""
    c, storage, scan, *_ = app
    sid = scan("a list.csv")
    storage._exec(
        "UPDATE scans SET scan_type='external', source_id=NULL, db_label=? WHERE id=?", ("upload:///a list.csv", sid)
    )
    c.get("/view/guided")
    for url in ("/", "/fix"):
        html = c.get(url).text
        assert "Single checks" in html and f'href="/scan/{sid}"' in html
        assert "<b>a list.csv</b>" in html and "Nothing to fix" not in html


def test_from_fix_the_form_opens_with_the_box_ticked(app):
    c, *_ = app
    box = lambda html: re.search(r'<input type="checkbox" name="scan_type"[^>]*>', html).group(0)  # noqa: E731
    assert 'href="/scan-new?own=1"' in c.get("/fix").text
    mine = c.get("/scan-new?own=1").text
    assert "checked" in box(mine) and 'id="more" open' in mine
    assert "checked" not in box(c.get("/scan-new").text) and "checked" not in box(c.get("/").text)


def test_a_website_problem_says_what_the_scan_saw():
    """The first facts of the finding, in the words of its own page. More than three are counted, not dropped."""
    from dpdp_guard.lead import _seen

    item = {"say": "Trackers were contacted.", "evidence": {"facts": ["A loaded", "B loaded.", "C loaded", "D loaded"]}}
    assert _seen(item) == "Trackers were contacted. A loaded; B loaded; C loaded and 1 more."
    assert _seen({"say": "Only this.", "evidence": {}}) == "Only this."


def test_prove_uses_the_words_of_readiness_for_an_area_that_only_answers_cover(app, monkeypatch):
    """No scan can test breach response: good answers are "Answered", never "Met" and never "Not proven yet"."""
    from dpdp_guard import criteria

    c, _, scan, _, app_mod = app
    scan()
    real = app_mod._readiness

    def one_answered(user):
        entries, x, R = real(user)
        area = next(a for a in R["areas"] if a["label"] == "Breach response")
        area["status"] = criteria.ANSWERED
        return entries, x, {**R, "answered": 1}

    monkeypatch.setattr(app_mod, "_readiness", one_answered)
    html = c.get("/prove").text
    row = next(x for x in html.split('<div class="gd-area">') if "Breach response" in x)
    assert "Answered, keep your documents" in row and "Not proven yet" not in row and "1 answered" in html


def test_it_is_off_until_the_owner_switches_it_on(app, monkeypatch):
    c, _, scan, *_ = app
    scan()
    c.get("/view/guided")  # an old choice, from the time when the view was on
    monkeypatch.delenv("DPDP_VIEW")
    html = c.get("/").text
    assert NAV not in html and 'class="gd-switch"' not in html and "Is your website ready" in unescape(html)
    for url in ("/fix", "/prove", "/ask", "/scan-new", "/view/guided"):
        assert c.get(url).status_code == 404
    assert c.post("/ask", data={"key": "consent.affirmative", "value": "Yes"}).status_code == 404
    for url in ("/readiness", "/journey", "/whats-new", "/history", "/policy"):
        page = c.get(url)
        assert page.status_code == 200 and not re.search(r'href="/(fix|prove|ask|scan-new|view)\b', page.text)
