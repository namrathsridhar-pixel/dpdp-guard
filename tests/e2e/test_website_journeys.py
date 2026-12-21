"""Website iteration 2: link depth, withdrawal and revisit journeys, Hindi and Kannada sites (local fixtures only)."""

import json

import pytest
from test_website_browser import FIX, local, rules  # noqa: F401

from dpdp_guard.scanners.website import scan_website

pytestmark = pytest.mark.slow  # browser, benchmark or large-report test

BANNER = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Journey test</title></head><body>
<nav><a href="/privacy.html">Privacy notice</a></nav><h1>Journey test</h1>
<footer><button id="settings">Cookie settings</button></footer>
<script>
const KEY = '%(key)s', store = %(store)s;
function load(){const s=document.createElement('script');s.src='http://www.google-analytics.com/analytics.js';document.head.appendChild(s);}
function banner(){
  if (document.getElementById('cookie-banner')) return;
  const b=document.createElement('div'); b.id='cookie-banner'; b.setAttribute('role','dialog'); b.setAttribute('aria-label','Cookie consent');
  b.innerHTML='<p>We use analytics cookies with your consent.</p><button id="reject">Reject all</button> <button id="accept">Accept all</button>';
  document.body.appendChild(b);
  b.querySelector('#reject').onclick=()=>{store.setItem(KEY,'none');b.remove();%(on_reject)s};
  b.querySelector('#accept').onclick=()=>{store.setItem(KEY,'all');b.remove();load();};
}
const c=store.getItem(KEY);
if(!c) banner(); else { %(on_load)s }
document.getElementById('settings').onclick=()=>banner();
</script></body></html>"""

GOOD = {"key": "consent", "store": "localStorage", "on_reject": "", "on_load": "if(c==='all') load();"}
BAD_WITHDRAW = {**GOOD, "on_load": "if(c) load();"}  # still loads analytics after consent is withdrawn
SESSION_ONLY = {**GOOD, "store": "sessionStorage"}  # the refusal is forgotten in a new tab


def site(tmp_path, variant):
    root = tmp_path / "s"
    root.mkdir()
    (root / "index.html").write_text(BANNER % variant)
    (root / "privacy.html").write_text((FIX / "good" / "privacy.html").read_text())
    (root / "analytics.js").write_text("/* synthetic */")
    return root


def con004(res, journey):
    return [i for i in res["website"]["rules"]["WEB-CON-004"]["instances"] if i["journey"] == journey]


def test_withdrawal_and_revisit_pass_on_a_site_that_honours_them(local, tmp_path):
    s = local(site(tmp_path, GOOD))
    res = scan_website(s.url, settings={"accept_journey": True})
    j = res["website"]["observations"]["journeys"]
    assert j["withdraw"]["state"] == "completed" and j["withdraw"]["route"] == "cookie settings"
    assert j["revisit"]["state"] == "completed" and j["revisit"]["banner_reappeared"] is False
    assert [i["outcome"] for i in con004(res, "withdraw")] == ["Passed"]
    assert [i["outcome"] for i in con004(res, "revisit")] == ["Passed"]
    assert not s.posts  # nothing was submitted


def test_tracking_after_withdrawal_fails_with_evidence(local, tmp_path):
    s = local(site(tmp_path, BAD_WITHDRAW))
    res = scan_website(s.url, settings={"accept_journey": True})
    w = con004(res, "withdraw")
    assert any(i["outcome"] == "Failed" and i["reason"] == "optional_after_withdrawal" for i in w), w
    assert res["website"]["rules"]["WEB-CON-004"]["summary"]["outcome"] == "Failed"


def test_refusal_forgotten_in_a_new_tab_needs_review(local, tmp_path):
    s = local(site(tmp_path, SESSION_ONLY))
    res = scan_website(s.url)
    r = con004(res, "revisit")
    assert [i["reason"] for i in r] == ["choice_not_remembered"] and r[0]["outcome"] == "Needs Review"


def test_withdrawal_needs_the_accept_opt_in_and_never_guesses(local, tmp_path):
    s = local(site(tmp_path, GOOD))
    res = scan_website(s.url)  # Accept not approved
    j = res["website"]["observations"]["journeys"]["withdraw"]
    assert j["state"] == "not_run" and "approved Accept" in j["reason"] and not con004(res, "withdraw")
    plain = tmp_path / "p"
    plain.mkdir()
    (plain / "index.html").write_text(
        (BANNER % GOOD).replace('<footer><button id="settings">Cookie settings</button></footer>', "")
    )
    s2 = local(plain)
    res2 = scan_website(s2.url, settings={"accept_journey": True})
    w = con004(res2, "withdraw")
    assert [i["outcome"] for i in w] == ["Needs Review"] and "No visible control" in w[0]["observed"]


def test_link_depth_is_enforced_and_explained(local, tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    (root / "index.html").write_text('<html lang="en"><body><a href="/l1.html">Level 1</a></body></html>')
    for n in range(1, 7):
        (root / f"l{n}.html").write_text(
            f'<html lang="en"><body><h1>Level {n}</h1><a href="/l{n + 1}.html">Next</a>'
            f'<a href="/l{n}.html">Self</a><a href="/">Home</a></body></html>'
        )
    s = local(root, tracker=False)
    res = scan_website(s.url, settings={"max_depth": 3, "page_limit": 50})
    obs = res["website"]["observations"]
    paths = sorted(p["path"] for p in obs["pages"])
    assert paths == ["/", "/l1.html", "/l2.html", "/l3.html"]  # no loop back to /, nothing past depth 3
    assert obs["settings"]["max_depth"] == 3 and obs["scope"]["beyond_depth"] == 1
    deep = scan_website(s.url, settings={"max_depth": 6, "page_limit": 50})
    assert len(deep["website"]["observations"]["pages"]) == 7


def test_hindi_site_notice_is_found_and_meaning_is_left_for_review(local):
    s = local(FIX / "hindi", tracker=False)
    res = scan_website(s.url)
    obs = res["website"]["observations"]
    assert any(d.get("inspected") and d["url"].endswith("/privacy.html") for d in obs["notice_docs"])
    out = rules(res)
    assert out["WEB-NOT-001"] == "Passed"
    for rid in ("WEB-NOT-002", "WEB-NOT-003", "WEB-NOT-004"):
        assert out[rid] in ("Needs Review", "Passed"), (
            rid,
            out[rid],
        )  # never a confirmed failure on unsupported wording
    assert out["WEB-NOT-006"] == "Passed"  # Hindi is an Eighth Schedule language
    assert "privacy@example.in" not in json.dumps(res["website"])


def test_kannada_site_is_never_failed_on_wording_it_cannot_read(local):
    s = local(FIX / "kannada", tracker=False)
    res = scan_website(s.url)
    out = rules(res)
    for rid in ("WEB-NOT-002", "WEB-NOT-003", "WEB-NOT-004", "WEB-NOT-005", "WEB-DPO-001", "WEB-GRV-001"):
        assert out[rid] != "Failed", (rid, out[rid])
    assert out["WEB-NOT-001"] in ("Passed", "Needs Review")
    assert out["WEB-NOT-006"] in ("Passed", "Needs Review")
