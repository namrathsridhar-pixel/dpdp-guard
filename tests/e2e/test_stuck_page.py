"""A script on the page never ends. The scan must end, and what it could not see is never a pass."""

import functools
import http.server
import threading
import time

import pytest

from dpdp_guard.report import run_scan
from dpdp_guard.scanners import website

pytestmark = pytest.mark.slow
FOREVER = "while(true){}"
BANNER = (
    '<div id=b style="position:fixed;bottom:0;background:#eee;padding:20px">We use cookies for analytics. '
    "<button id=y>Accept all</button><button id=n>Reject all</button></div>"
)
STUCK = {
    "after Reject": f"document.getElementById('n').onclick=()=>{{{FOREVER}}}",
    "at our fourth question": "const q=document.querySelectorAll.bind(document);let k=0;"
    f"document.querySelectorAll=x=>{{if(++k>3){{{FOREVER}}}return q(x)}}",
}


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DPDP_ALLOW_PRIVATE", "1")
    monkeypatch.setenv("DPDP_WEB_TIME_BUDGET", "60")
    monkeypatch.setattr(website, "ASK_S", 3)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "privacy.html").write_text("<h1>Privacy</h1><p>We use your email for orders.</p>")

    def page(script, body=BANNER):
        (tmp_path / "index.html").write_text(
            f'<html><body><h1>Shop</h1><a href="/privacy.html">Privacy</a>{body}<script>{script}</script></body></html>'
        )
        return f"http://127.0.0.1:{server.server_port}/"

    page.folder = tmp_path
    yield page
    server.shutdown()


@pytest.mark.parametrize("when", STUCK)
def test_the_scan_ends_and_passes_nothing_it_did_not_see(site, when):
    t0 = time.monotonic()
    r = run_scan(site_url=site(STUCK[when]))
    assert time.monotonic() - t0 < 80
    assert r["rule_status"].get("WEB-CON-004") != "PASS"  # "Reject" works: nobody could see that


def test_a_banner_in_a_frame_that_got_stuck_is_not_gone(site):
    url = site("", '<iframe src="/frame.html" style="position:fixed;bottom:0;width:100%;height:200px"></iframe>')
    (site.folder / "frame.html").write_text(
        f"<html><body>{BANNER}<script>{STUCK['after Reject']}</script></body></html>"
    )
    r = run_scan(site_url=url)
    assert r["rule_status"].get("WEB-CON-004") != "PASS"


def test_a_page_that_works_is_scanned_as_before(site):
    r = run_scan(site_url=site("document.getElementById('n').onclick=()=>document.getElementById('b').remove()"))
    assert r["rule_status"]["WEB-CON-002"] == "PASS"
