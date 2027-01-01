"""A scanned page must not lead the browser inside a network (SPEC 4, C4). A made-up shop, which counts as public, tries it in
six ways. The "internal" server on this computer writes down who knocked."""

import http.server
import socket
import threading

import pytest

from dpdp_guard.scanners import gate, website

pytestmark = pytest.mark.slow  # a real browser


class Web:
    """Answers what `say` gives for a path: (status, headers, text). Keeps the paths, and every connection."""

    def __init__(self, say=lambda path: (200, {}, "inside")):
        self.paths, outer = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.paths.append(self.path)
                status, headers, text = say(self.path)
                self.send_response(status)
                for k, v in (
                    {"Content-Type": "text/html", "Content-Length": str(len(text.encode()))} | headers
                ).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def inside():
    w = Web()
    w.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    w.udp.bind(("127.0.0.1", 0))
    w.udp.settimeout(0.3)
    yield w
    w.server.shutdown()
    w.udp.close()


PAGE = """<!doctype html><html lang="en"><title>Shop</title><body><h1>Made-up shop</h1><p>We sell tea.</p>
<iframe src="/frame"></iframe><img src="/picture">
<script>
fetch("/fetch", {{mode: "no-cors"}}).catch(() => 0);
try {{ new WebSocket("ws://127.0.0.1:{port}/socket") }} catch (e) {{}}
fetch("http://moving.test:{port}/moving", {{mode: "no-cors"}}).catch(() => 0);
try {{ const c = new RTCPeerConnection({{iceServers: [{{urls: "stun:127.0.0.1:{udp}"}}]}}); c.createDataChannel("x");
  c.createOffer().then(o => c.setLocalDescription(o)) }} catch (e) {{}}
</script><p><a href="/privacy">Privacy</a></p></body></html>"""


@pytest.fixture
def shop(inside, monkeypatch):
    to = {
        f"/{w}": (302, {"Location": f"http://127.0.0.1:{inside.port}/{w}"}, "") for w in ("frame", "fetch", "picture")
    }
    page = PAGE.format(port=inside.port, udp=inside.udp.getsockname()[1])
    w = Web(lambda path: to.get(path, (200, {}, page)))
    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    # moving.test: the first look says public, the name server then says 127.0.0.1
    look = website._is_public
    monkeypatch.setattr(website, "_is_public", lambda h: h in ("shop.test", "moving.test") or look(h))
    monkeypatch.setattr(
        website, "_gate", lambda demo=False, inside=None: gate.Gate({"shop.test": ("127.0.0.1", w.port)})
    )
    ask = socket.getaddrinfo
    monkeypatch.setattr(
        gate.socket, "getaddrinfo", lambda h, *a, **k: ask("127.0.0.1" if h == "moving.test" else h, *a, **k)
    )
    yield w
    w.server.shutdown()


def test_no_way_leads_inside(shop, inside):
    r = website.scan_website("http://shop.test/", settings={"page_limit": 2})
    assert "/" in shop.paths and {"/frame", "/fetch"} <= set(shop.paths)  # the page did try it
    assert inside.paths == []
    with pytest.raises(TimeoutError):  # no call between browsers (WebRTC) either: that goes past a proxy
        inside.udp.recvfrom(100)
    assert r["website"]["run_state"] in ("Completed", "Partial")
    assert "Made-up shop" not in str(r).replace("shop.test", "")  # as ever: no text of the page in the result


def test_the_first_page_that_leads_inside_is_said_so(inside, monkeypatch):
    w = Web(lambda path: (302, {"Location": f"http://127.0.0.1:{inside.port}/admin"}, ""))
    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    look = website._is_public
    monkeypatch.setattr(website, "_is_public", lambda h: h == "shop.test" or look(h))
    monkeypatch.setattr(
        website, "_gate", lambda demo=False, inside=None: gate.Gate({"shop.test": ("127.0.0.1", w.port)})
    )
    r = website.scan_website("http://shop.test/", settings={"page_limit": 1})
    assert inside.paths == [] and r["website"]["run_state"] == "Failed"
    assert "private, local or reserved" in str(r["website"]["run_reason"])
