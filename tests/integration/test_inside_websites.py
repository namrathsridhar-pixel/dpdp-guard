"""Internal websites that an Admin allowed (SPEC 5, point 5). Everything inside is a made-up server on this computer."""

import http.server
import json
import threading
from datetime import date, timedelta

import pytest
from helpers import as_user, member

from dpdp_guard import auth
from dpdp_guard.scanners import gate, website

SOON = (date.today() + timedelta(days=30)).isoformat()


@pytest.fixture
def org(env):
    _, _, storage = env
    asha = member(storage, "asha", [])
    roles = {"priya": "compliance_manager", "ravi": "team_member", "eng": "engineering_manager"}
    ids = {"asha": asha["id"], **{n: member(storage, n, [r])["id"] for n, r in roles.items()}}
    return lambda n: as_user(env, ids[n]), storage


def allow(c, address, reason="Employee portal", until=SOON):
    r = c.post("/settings/inside", data={"address": address, "reason": reason, "until": until}, follow_redirects=True)
    return r.text.split('id="inside"')[1] if r.status_code == 200 else r.status_code


# ---------------------------------------------------------------- the list
def test_only_an_admin_allows_and_it_is_written_down(org):
    c, storage = org
    for who in ("priya", "ravi", "eng"):
        assert allow(c(who), "http://10.1.2.3") == 403
        assert c(who).post("/settings/inside/remove", data={"n": 1}).status_code == 403
    page = allow(c("asha"), "https://portal.example.internal:8443/start")
    assert "portal.example.internal:8443" in page and "Employee portal" in page and "Asha" in page
    c("asha").post("/settings/inside/remove", data={"n": 1})
    assert [a["action"] for a in storage.audit_log()][:2] == ["inside.removed", "inside.allowed"]


@pytest.mark.parametrize("address, why", [
    ("10.0.0.0/24", "not a range"),
    ("http://*.example.internal", "one address"),
    ("http://a.internal, http://b.internal", "one address"),
    ("ftp://a.internal", "one address"),
    ("http://user:pw@a.internal", "one address"),
    ("http://a.internal:99999", "one address"),
    ("", "one address"),
    ("http://169.254.169.254", "never be scanned"),
    ("http://metadata.google.internal", "never be scanned"),
    ("http://[fd00:ec2::254]", "never be scanned"),
    ("http://100.100.100.200", "never be scanned"),
    ("http://127.0.0.1:3000", "never be scanned"),
    ("http://[::1]:3000", "never be scanned"),
    ("http://0.0.0.0", "never be scanned"),
    ("http://224.0.0.1", "never be scanned"),
])  # fmt: skip
def test_what_cannot_be_allowed(org, address, why):
    c, _ = org
    assert why in allow(c("asha"), address)
    from dpdp_guard import inside

    assert inside.every() == []


@pytest.mark.parametrize("reason, until, why", [
    ("x", SOON, "Say why"),
    ("Employee portal", "", "last day"),
    ("Employee portal", "2020-01-01", "past"),
    ("Employee portal", (date.today() + timedelta(days=900)).isoformat(), "within one year"),
])  # fmt: skip
def test_a_reason_and_a_last_day_are_needed(org, reason, until, why):
    c, _ = org
    assert why in allow(c("asha"), "http://10.1.2.3", reason, until)


def test_it_ends_after_the_last_day_and_counts_only_for_this_port(org, monkeypatch):
    c, storage = org
    from dpdp_guard import inside

    allow(c("asha"), "http://10.1.2.3:8080")
    assert inside.for_website("http://10.1.2.3:8080/a?b=1")
    for other in (
        "http://10.1.2.3",
        "https://10.1.2.3:8443",
        "http://10.1.2.4:8080",
        "http://10.1.2.3:8080@evil.example",
    ):
        assert inside.for_website(other) is None, other
    monkeypatch.setattr(storage, "_today", lambda: "2099-01-01")
    assert inside.for_website("http://10.1.2.3:8080/") is None
    assert "Ended" in c("asha").get("/systems/servers").text


# ---------------------------------------------------------------- the forms
def test_a_system_can_be_saved_and_a_quick_check_stays_refused(org):
    c, storage = org
    new = {"kind": "website", "name": "Portal", "url": "http://10.1.2.3:8080"}
    r = c("asha").post("/sources", data=new)
    assert r.status_code == 400 and "An Admin can allow an internal website" in r.text.replace("an Admin", "An Admin")
    allow(c("asha"), "http://10.1.2.3:8080")
    assert c("asha").post("/sources", data=new, follow_redirects=False).status_code == 303
    r = c("asha").post(
        "/quick", data={"kind": "website", "url": "http://10.1.2.3:8080", "site_url": "http://10.1.2.3:8080"}
    )
    assert r.status_code in (400, 404, 405, 422) or "inside a network" in r.text
    assert not [s for s in storage.list_scans(9) if s["scan_type"] == "public"]


def test_only_the_app_says_what_is_inside(org, monkeypatch):
    """A form, or a saved setting, that brings its own list changes nothing. A quick check never gets one."""
    import dpdp_guard.app as app_mod

    c, storage = org
    got = []
    monkeypatch.setattr(app_mod, "run_scan", lambda **k: got.append(k["site_settings"]) or {"meta": {}, "checks": {}})
    allow(c("asha"), "http://10.1.2.3")
    mine = {"inside": {"host": "10.9.9.9", "port": 80, "laptop": True, "own_ports": []}}
    for sid, kind, url in (
        ("a", "org", "https://example.in"),
        ("b", "public", "http://10.1.2.3"),
        ("c", "org", "http://10.1.2.3"),
    ):
        storage.create_scan(sid, "", url, sid, scan_type=kind, initiator="Asha")
        app_mod._work(sid, None, None, url, site_settings=dict(mine))
    assert "inside" not in got[0] and "inside" not in got[1]
    assert (got[2]["inside"]["host"], got[2]["inside"]["port"], got[2]["inside"]["laptop"]) == ("10.1.2.3", 80, False)
    assert [(a["target"], a["detail"]) for a in storage.audit_log() if a["action"] == "inside.scanned"] == [
        ("10.1.2.3:80", "c")
    ]


# ---------------------------------------------------------------- the connection
LINE = {"host": "portal.test", "port": 80, "laptop": False, "own_ports": [8000]}


@pytest.mark.parametrize("ip, port, laptop, fine", [
    ("10.1.2.3", 80, False, True),
    ("192.168.1.9", 80, False, True),
    ("fd12::1", 80, False, True),
    ("93.184.216.34", 80, False, True),
    ("169.254.169.254", 80, True, False),
    ("::ffff:169.254.169.254", 80, True, False),
    ("fe80::1", 80, True, False),
    ("127.0.0.1", 3000, False, False),
    ("127.0.0.1", 3000, True, True),
    ("127.0.0.1", 8000, True, False),
    ("::1", 8000, True, False),
    ("0.0.0.0", 80, True, False),
    ("224.0.0.1", 80, True, False),
])  # fmt: skip
def test_where_an_allowed_name_may_lead(ip, port, laptop, fine):
    assert (gate.never(ip, port, laptop, [8000]) == "") is fine


def test_the_address_is_looked_up_once_for_the_whole_scan(monkeypatch):
    answers = iter(["10.1.2.3", "169.254.169.254", "10.9.9.9"])
    monkeypatch.setattr(gate.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (next(answers), 80))])
    g = gate.Gate(inside=LINE)
    assert g._addresses("portal.test", 80) == [("10.1.2.3", 80)] == g._addresses("portal.test", 80)
    with pytest.raises(gate.Refused):
        gate.Gate(inside=LINE)._addresses("portal.test", 80)  # a name that leads to the keys of a cloud


def test_nothing_else_inside_opens(monkeypatch):
    monkeypatch.setattr(gate.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.1.2.3", 1))])
    g = gate.Gate(inside=LINE)
    for host, port in (("portal.test", 8080), ("wiki.test", 80), ("10.1.2.3", 80)):
        with pytest.raises(gate.Refused):
            g._addresses(host, port)


@pytest.mark.slow
def test_an_allowed_website_is_scanned_and_its_neighbour_is_not(monkeypatch):
    """With a real browser: the portal shows a picture and a frame from another internal server."""
    asked = []

    def serve(text):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append((self.server.server_address[1], self.path))
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(text().encode())

            def log_message(self, *a):
                pass

        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    wiki = serve(lambda: "secret wiki")
    w = wiki.server_address[1]
    portal = serve(lambda: f'<html lang="en"><title>Portal</title><h1>Portal</h1><p>Welcome to the made-up portal.</p><iframe src="http://127.0.0.1:{w}/x"></iframe><img src="http://127.0.0.1:{w}/y"></html>')  # fmt: skip
    p = portal.server_address[1]
    monkeypatch.delenv("DPDP_ALLOW_PRIVATE", raising=False)
    line = {"host": "127.0.0.1", "port": p, "laptop": True, "own_ports": []}
    r = website.scan_website(f"http://127.0.0.1:{p}/", settings={"page_limit": 1, "inside": line})
    assert r["website"]["run_state"] in ("Completed", "Partial") and (p, "/") in asked
    assert not [a for a in asked if a[0] == w]
    asked.clear()
    r = website.scan_website(f"http://127.0.0.1:{p}/", settings={"page_limit": 1})
    assert r["website"]["run_state"] == "Failed" and asked == []
    assert "127.0.0.1" not in json.dumps(r["website"].get("settings", {}))


def test_the_right_belongs_to_the_admin():
    assert auth.PERMISSIONS["settings.inside"] == {auth.ADMIN}
