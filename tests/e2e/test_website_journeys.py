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


TWO_STEP = """b.querySelector('#reject').onclick=()=>{b.innerHTML='<h2>Cookie preferences</h2>'
  +'<label><input type="checkbox" id="perf" %s> Performance and insights</label>'
  +'<button id="save">Save preferences</button> <button id="back">Back</button>';
  b.querySelector('#save').onclick=()=>{store.setItem(KEY, b.querySelector('#perf').checked ? 'all' : 'none');b.remove();};};"""


@pytest.mark.parametrize("ticked", ["", "checked"])
def test_a_refusal_with_a_second_panel_is_finished_and_counted_as_two_clicks(local, tmp_path, ticked):
    root = site(tmp_path, GOOD)
    page = (root / "index.html").read_text()
    one_step = "b.querySelector('#reject').onclick=()=>{store.setItem(KEY,'none');b.remove();};"
    assert one_step in page
    (root / "index.html").write_text(
        page.replace(one_step, TWO_STEP % ticked).replace("Reject all</button>", "Allow necessary only</button>")
    )
    res = scan_website(local(root).url)
    j = res["website"]["observations"]["journeys"]["reject"]
    assert j["state"] == "completed" and j["steps"] == 2 and j["control"] == "allow necessary only", j
    assert res["website"]["rules"]["WEB-CON-004"]["summary"]["outcome"] == "Passed"  # nothing optional loaded after it
    i = res["website"]["rules"]["WEB-CON-005"]["instances"][0]
    assert i["reason"] == "reject_in_two_steps" and i["outcome"] == "Passed"


def test_a_form_page_that_links_to_the_notice_passes(local, tmp_path):
    """The links of a page were dropped before the rule ran, so a real site could never pass."""
    root = tmp_path / "f"
    root.mkdir()
    form = '<form><label>Email <input name="email" type="email"></label><button>Send</button></form>'
    (root / "index.html").write_text(
        '<html lang="en"><body><a href="/a.html">Contact</a> <a href="/b.html">Support</a></body></html>'
    )
    (root / "a.html").write_text(
        f'<html lang="en"><body>{form}<a href="/privacy.html">Privacy notice</a></body></html>'
    )
    (root / "b.html").write_text(f'<html lang="en"><body>{form}<a href="/a.html">Contact</a></body></html>')
    (root / "privacy.html").write_text((FIX / "good" / "privacy.html").read_text())
    res = scan_website(local(root, tracker=False).url)
    got = {i["page"].rsplit("/", 1)[1]: i["outcome"] for i in res["website"]["rules"]["WEB-NOT-013"]["instances"]}
    assert got == {"a.html": "Passed", "b.html": "Needs Review"}
    assert "links" not in json.dumps(res["website"]["observations"]["pages"])


def test_a_banner_that_slid_out_of_the_window_is_gone(local, tmp_path):
    """Many banners stay in the page after the choice, moved below the window or fully transparent."""
    for n, hidden in enumerate(("transform:translateY(110%)", "opacity:0;pointer-events:none")):
        root = tmp_path / str(n)
        root.mkdir()
        (root / "index.html").write_text(
            f"""<html lang="en"><body><h1>Shop</h1>
<div class="cookiealert" id="b" style="position:fixed;bottom:0;left:0;right:0;height:200px;{hidden}"><p class="cookie-text">We use cookies. <a href="#more">More</a></p>
<button id="n">Reject all</button> <button>Allow all</button></div>
<script>const b=document.getElementById('b'), show=()=>{{b.style.transform='none';b.style.opacity=1}};
if(!document.cookie.includes('choice')) show();
document.getElementById('n').onclick=()=>{{document.cookie='choice=none;path=/';b.style.cssText+=';{hidden}'}};</script></body></html>"""
        )
        j = scan_website(local(root, tracker=False).url)["website"]["observations"]["journeys"]["reject"]
        assert j["state"] == "completed" and j["persisted"] is True, (hidden, j)
