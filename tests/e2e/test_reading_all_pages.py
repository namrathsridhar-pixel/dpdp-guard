"""An In-depth scan reads all its pages, several at a time, with the same evidence as one at a time (local site only)."""

import http.server
import threading
import time

import pytest
from test_website_browser import local  # noqa: F401  (sets the scanner up for local addresses)

from dpdp_guard.scanners.website import scan_website

pytestmark = pytest.mark.slow  # browser test

HEAD = '<!doctype html><html lang="en"><head><title>{0}</title></head><body><h1>{0}</h1>'
TAG = '<script src="http://www.google-analytics.com/analytics.js"></script>'


class Shop(http.server.ThreadingHTTPServer):
    """40 pages; only /p7 loads a tracker. strict: refuse (403) a page asked for within 0.3 s of the last one."""

    def __init__(self, strict=False):
        site, self.strict, self.last, self.refused, self.most = self, strict, 0.0, 0, 0
        self.open, self.lock = 0, threading.Lock()

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                n = self.path.strip("/")
                if self.path != "/" and n != "privacy" and not n.startswith("p"):
                    return self.reply(404, "", "text/plain")
                with site.lock:
                    soon, site.last = time.monotonic() - site.last < 0.3, time.monotonic()
                    site.open += 1
                    site.most = max(site.most, site.open)
                if site.strict and soon and self.path != "/":
                    site.refused += 1
                    self.reply(403, "slow down")
                else:
                    time.sleep(0.15)
                    links = "".join(f'<a href="/p{i}">Page {i}</a> ' for i in range(40)) if self.path == "/" else ""
                    links += '<a href="/privacy">Privacy notice</a>'
                    self.reply(200, HEAD.format(n or "Home") + links + (TAG if n == "p7" else "") + "</body></html>")
                with site.lock:
                    site.open -= 1

            def reply(self, status, body, kind="text/html"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body.encode())

        super().__init__(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server_port}/"
        threading.Thread(target=self.serve_forever, daemon=True).start()


@pytest.fixture
def shop(local, tmp_path):  # noqa: F811
    (tmp_path / "x").mkdir()
    local(tmp_path / "x")  # local addresses allowed, trackers mapped to an inert local answer
    made = []

    def start(**kw):
        made.append(Shop(**kw))
        return made[-1]

    yield start
    for s in made:
        s.shutdown()


def test_every_page_is_read_and_each_tracker_belongs_to_its_page(shop):
    s = shop()
    t = time.monotonic()
    res = scan_website(s.url, settings={"page_limit": 50, "time_budget_s": 300})
    took = time.monotonic() - t
    scope = res["website"]["observations"]["scope"]
    assert scope["inspected"] == 42 and not scope["failed"] and not scope.get("time_cut")
    assert res["website"]["run_state"] == "Completed"
    assert 2 <= s.most <= 5, s.most  # side by side, and never a flood
    assert took < 60, took
    services = res["website"]["observations"]["journeys"]["before_choice"]["services"]
    assert services and {x["page"] for x in services} == {s.url + "p7"}


def test_a_site_that_refuses_fast_visitors_is_still_read_in_full(shop):
    s = shop(strict=True)
    res = scan_website(s.url, settings={"page_limit": 10, "time_budget_s": 120})
    scope = res["website"]["observations"]["scope"]
    assert s.refused  # it did push back
    assert scope["inspected"] == 10 and not scope["failed"], res["website"]["observations"]["pages"]
