"""The one way out of the scan browser (scanners/gate.py), without a browser: made-up servers on this computer."""

import os
import socket
import threading
from urllib.parse import urlparse

import pytest

from dpdp_guard.scanners import gate


@pytest.fixture(autouse=True)
def no_office(monkeypatch):
    monkeypatch.setattr(gate, "_office", lambda host, secure: None)


@pytest.fixture
def server():
    """Notes what it gets, and answers each connection with the next answer of the list."""
    s = socket.create_server(("127.0.0.1", 0))
    got, answers = [], []

    def run():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            with c:
                got.append(c.recv(65536))
                c.sendall(answers.pop(0) if answers else b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")

    threading.Thread(target=run, daemon=True).start()
    yield type("Server", (), {"port": s.getsockname()[1], "got": got, "answers": answers})
    s.close()


def ask(g, data, more=None):
    with socket.create_connection(("127.0.0.1", urlparse(g.address).port), timeout=5) as c:
        c.sendall(data)
        out = b""
        while part := c.recv(65536):
            out += part
            if more:
                c.sendall(more)
                more = None
        return out


@pytest.mark.parametrize(
    "ip, public",
    [
        ("8.8.8.8", True),
        ("2606:4700::1111", True),
        ("10.0.0.5", False),
        ("127.0.0.1", False),
        ("169.254.169.254", False),  # the address where a cloud hands out its keys
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("fd00::1", False),
        ("::ffff:10.0.0.5", False),
        ("::ffff:8.8.8.8", True),
        ("2002:0a00:0005::1", False),  # 10.0.0.5 packed into 6to4
        ("64:ff9b::a00:5", False),  # 10.0.0.5 packed into NAT64
        ("64:ff9b::808:808", True),
    ],
)
def test_what_counts_as_public(ip, public):
    assert gate.ip_is_public(ip) is public


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "localhost", "[::1]", "169.254.169.254", "0.0.0.0", "2130706433", "LOCALHOST."]
)
def test_nothing_goes_inside(server, host):
    with gate.Gate() as g:
        at = f"{host}:{server.port}"
        assert ask(g, f"GET http://{at}/x HTTP/1.1\r\nHost: {at}\r\n\r\n".encode()) == b""  # no page of our own
        assert ask(g, f"CONNECT {at} HTTP/1.1\r\nHost: {at}\r\n\r\n".encode()).startswith(b"HTTP/1.1 502")
        assert g.refused or g.failed
    assert server.got == []


def test_one_inside_address_among_public_ones_is_enough(monkeypatch):
    both = [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("10.0.0.5", 443))]
    monkeypatch.setattr(gate.socket, "getaddrinfo", lambda *a, **k: both)
    with gate.Gate() as g, pytest.raises(gate.Refused):
        g._addresses("shop.test", 443)


def test_a_name_is_asked_once_and_the_checked_address_is_used(monkeypatch):
    """A name server that answers "public" first and "inside" a moment later gets no second question."""
    asked, went = [], []

    def name(host, *a, **k):
        asked.append(host)
        return [(2, 1, 6, "", ("93.184.216.34" if len(asked) == 1 else "127.0.0.1", 443))]

    def connect(address, timeout=None):
        went.append(address)
        raise ConnectionRefusedError

    with gate.Gate() as g:
        monkeypatch.setattr(gate.socket, "getaddrinfo", name)
        monkeypatch.setattr(gate.socket, "create_connection", connect)
        with pytest.raises(gate.Refused):
            g.reach("moving.test", 443, secure=True)
    assert asked == ["moving.test"] and went == [("93.184.216.34", 443)]
    assert g.failed == {"moving.test": "CONNECTION_REFUSED"}


def test_a_plain_page_passes_and_the_line_is_not_used_twice(server):
    with gate.Gate({"shop.test": ("127.0.0.1", server.port)}) as g:
        server.answers.append(b"HTTP/1.1 200 OK\r\nConnection: keep-alive\r\nContent-Length: 2\r\nX-A: 1\r\n\r\nok")
        out = ask(g, b"GET http://shop.test/a?b=1 HTTP/1.1\r\nHost: shop.test\r\nProxy-Connection: keep-alive\r\n\r\n")
    assert server.got[0].startswith(b"GET /a?b=1 HTTP/1.1\r\n") and b"Proxy-" not in server.got[0]
    assert out.endswith(b"\r\n\r\nok") and b"Connection: close" in out and b"keep-alive" not in out and b"X-A: 1" in out


@pytest.mark.skipif(not hasattr(os, "fork"), reason="Windows counts open files in another way")
def test_it_works_in_a_program_with_more_than_a_thousand_open_files(server):
    """GitHub's long run has that many, and so can a busy server. select() fails then."""
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if hard != resource.RLIM_INFINITY and hard < 2000:
        pytest.skip("this computer allows too few open files")
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 2000), hard))
    many = [os.open(os.devnull, os.O_RDONLY) for _ in range(1100)]
    try:
        with gate.Gate({"shop.test": ("127.0.0.1", server.port)}) as g:
            assert ask(g, b"GET http://shop.test/ HTTP/1.1\r\nHost: shop.test\r\n\r\n").endswith(b"ok")
            assert ask(g, b"CONNECT shop.test:443 HTTP/1.1\r\n\r\n", more=b"hello").endswith(b"ok")
    finally:
        for fd in many:
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_an_early_hint_is_not_the_answer(server):
    with gate.Gate({"shop.test": ("127.0.0.1", server.port)}) as g:
        server.answers.append(
            b"HTTP/1.1 103 Early Hints\r\nLink: </a>\r\n\r\nHTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
        )
        out = ask(g, b"GET http://shop.test/ HTTP/1.1\r\nHost: shop.test\r\n\r\n")
    assert out.count(b"Connection: close") == 1 and out.endswith(b"ok") and out.startswith(b"HTTP/1.1 103")


def test_a_tunnel_carries_both_ways(server):
    with gate.Gate({"shop.test": ("127.0.0.1", server.port)}) as g:
        out = ask(g, b"CONNECT shop.test:443 HTTP/1.1\r\n\r\n", more=b"hello")
    assert server.got == [b"hello"] and out.startswith(b"HTTP/1.1 200") and out.endswith(b"ok")


@pytest.mark.parametrize("bad", [b"", b"\r\n\r\n", b"GET\r\n\r\n", b"GET ftp://x/ HTTP/1.1\r\n\r\n", b"GET /x HTTP/1.1\r\n\r\n", b"CONNECT :99999 HTTP/1.1\r\n\r\n", b"A" * 70_000], ids=["empty", "blank", "one-word", "ftp", "no-host", "port", "long"])  # fmt: skip
def test_a_broken_request_ends_quietly(bad, capfd):
    with gate.Gate() as g:
        try:
            with socket.create_connection(("127.0.0.1", urlparse(g.address).port), timeout=5) as c:
                c.sendall(bad)
                c.shutdown(socket.SHUT_WR)
                c.recv(100)
        except ConnectionError:
            pass
    assert capfd.readouterr() == ("", "")


def test_through_the_proxy_of_the_company(server, monkeypatch):
    """The name goes to the proxy with its login, after our own look at the address. Inside addresses never get there."""
    monkeypatch.setattr(gate, "_office", lambda host, secure: urlparse(f"http://u:p%40ss@127.0.0.1:{server.port}"))
    ask_really, names = socket.getaddrinfo, {"shop.test": "93.184.216.34", "wiki.corp": "10.0.0.5"}
    monkeypatch.setattr(gate.socket, "getaddrinfo", lambda h, *a, **k: ask_really(names.get(h, h), *a, **k))
    with gate.Gate() as g:
        server.answers += [b"HTTP/1.1 200 OK\r\n\r\n", b"HTTP/1.1 403 Forbidden\r\n\r\n"]
        assert ask(g, b"CONNECT shop.test:443 HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 200")
        assert server.got[0].startswith(b"CONNECT shop.test:443 HTTP/1.1") and b"Basic dTpwQHNz" in server.got[0]
        assert ask(g, b"CONNECT shop.test:443 HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 502")
        assert g.failed["shop.test"] == "TUNNEL_CONNECTION_FAILED"
        n = len(server.got)
        assert ask(g, b"CONNECT wiki.corp:443 HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 502") and len(server.got) == n
        assert "wiki.corp" in g.refused


def test_everything_is_closed_when_the_scan_ends(server):
    g = gate.Gate({"shop.test": ("127.0.0.1", server.port)}).__enter__()
    c = socket.create_connection(("127.0.0.1", urlparse(g.address).port), timeout=5)
    c.sendall(b"CONNECT shop.test:443 HTTP/1.1\r\n\r\n")
    assert c.recv(100).startswith(b"HTTP/1.1 200")
    g.__exit__()
    assert c.recv(100) == b""
    c.close()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", urlparse(g.address).port), timeout=1)
