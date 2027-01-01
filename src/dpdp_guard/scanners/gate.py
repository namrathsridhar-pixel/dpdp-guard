"""The one way out of the scan browser.

A page decides what the browser asks for: a redirect inside a frame, a script, a WebSocket. Looking at the first address of
a request is therefore not enough. Here every connection of the browser passes one small proxy on this computer. It looks up
the address of a host once, refuses everything inside a network, and connects to exactly the address it has checked. A name
server that gives another answer a second later changes nothing.

Nothing of the traffic is kept: only the host of a refused connection, and why a connection failed."""

from __future__ import annotations

import base64
import contextlib
import ipaddress
import selectors
import socket
import socketserver
import threading
import time
import urllib.request
from collections.abc import Callable
from urllib.parse import unquote, urlparse

HEAD = 64 * 1024  # bytes: a longer head of a request or an answer is refused
CONNECT_FOR = 15.0  # seconds to reach a website, over all of its addresses
IDLE = 120.0  # seconds without a byte
NAT64 = ipaddress.ip_network("64:ff9b::/96")
INSIDE = "private, local or reserved destination"


def ip_is_public(ip: str) -> bool:
    """True for a public IP address; private and reserved ranges are refused, also when they are packed into IPv6."""
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address):
        inner = [a.ipv4_mapped, a.sixtofour, *(a.teredo or ())]
        if a in NAT64:
            inner.append(ipaddress.IPv4Address(int(a) & 0xFFFFFFFF))
        for v4 in filter(None, inner):
            if not ip_is_public(str(v4)):
                return False
        if a.ipv4_mapped or a in NAT64:
            return True
    return a.is_global and not (a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast)


METADATA = {"metadata", "metadata.google.internal", "instance-data", "instance-data.ec2.internal"}
_NEVER = [ipaddress.ip_network(n) for n in ("169.254.0.0/16", "fe80::/10", "100.100.100.200/32", "fd00:ec2::254/128")]
_INSIDE = [
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7")
]


def never(ip: str, port: int, laptop: bool, own_ports) -> str:
    """Why this address may not be scanned although an Admin put its name on the list, or "". laptop: one person uses the
    app on their own computer; then their own websites on it may be scanned, but never this app itself."""
    a = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    if any(a in n for n in _NEVER if n.version == a.version):
        return "servers in a cloud get their keys there"
    if a.is_unspecified or a.is_multicast:
        return "it is a reserved address"
    if a.is_loopback or _this_computer(str(a)):
        if port in own_ports:
            return "this is DPDP Guard itself"
        return "" if laptop else "it is on the server of DPDP Guard itself"
    if ip_is_public(str(a)) or any(a in n for n in _INSIDE if n.version == a.version):
        return ""
    return "it is a reserved address"


def _this_computer(ip: str) -> bool:
    """Only an address of this computer can be taken for a connection of our own."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind((ip, 0))
        return True
    except OSError:
        return False


class Refused(Exception):
    """This connection is not made. The text says why."""


class Gate:
    """with Gate(...) as gate: the browser is started with gate.address as its proxy.

    maps: {host: (address, port)} for the demo and for tests, where a known host is answered on this computer.
    also: address of a plain request that may go to this computer, asked with the whole address (the demo site).
    everything: no check at all. Only for tests with local pages (DPDP_ALLOW_PRIVATE=1).
    inside: the one internal website that an Admin allowed for this scan (inside.for_website). Its address is looked up
    once and kept for the whole scan."""

    def __init__(
        self,
        maps: dict[str, tuple[str, int] | None] | None = None,
        also: Callable[[str], bool] = lambda url: False,
        everything: bool = False,
        inside: dict | None = None,
    ):
        self.maps, self.also, self.everything, self.inside = maps or {}, also, everything, inside
        self._kept: list[tuple[str, int]] = []  # the checked addresses of the internal website
        self.refused: dict[str, str] = {}  # host -> why, for the result of the scan
        self.failed: dict[str, str] = {}  # host -> the browser's own word for it, so that the reason can be explained
        self._open: set[socket.socket] = set()
        self._lock = threading.Lock()
        self._closed = False

    def __enter__(self) -> Gate:
        self._server = _Server(("127.0.0.1", 0), _Talk)
        self._server.gate = self
        threading.Thread(target=self._server.serve_forever, args=(0.1,), daemon=True, name="scan-gate").start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()
        with self._lock:
            self._closed = True
            for s in self._open:
                with contextlib.suppress(OSError):
                    s.shutdown(socket.SHUT_RDWR)

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    # ---------------------------------------------------------------- where a connection may go
    def _addresses(self, host: str, port: int, url: str = "") -> list[tuple[str, int]]:
        """The checked addresses of a host. Asked once: the connection goes to one of these and to no other."""
        for name in (host, "*"):
            if name in self.maps:
                to = self.maps[name]
                if to is None:
                    self.failed[host] = "NAME_NOT_RESOLVED"
                    raise Refused("no such host")
                return [to]
        here = self.inside
        ours = bool(here) and (host, port) == (here["host"], here["port"])
        if ours and self._kept:
            return self._kept
        try:
            found = [str(ipaddress.ip_address(host))]
        except ValueError:
            try:
                asked = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except (OSError, UnicodeError):
                self.failed[host] = "NAME_NOT_RESOLVED"
                raise Refused("no such host") from None
            found = list(dict.fromkeys(str(a[4][0]) for a in asked))
        if ours and here:
            why = "" if found else "no address"
            for a in found:
                why = why or never(a, port, here["laptop"], here["own_ports"])
            if why:
                self.refused[host] = f"this address can never be scanned: {why}"
                raise Refused(self.refused[host])
            self._kept = [(a, port) for a in found]
            return self._kept
        if not (self.everything or (url and self.also(url)) or (found and all(map(ip_is_public, found)))):
            self.refused[host] = INSIDE
            raise Refused(INSIDE)
        return [(a, port) for a in found]

    def reach(self, host: str, port: int, secure: bool, url: str = "") -> tuple[socket.socket, str]:
        """A connection to the host, and the login for a company proxy that answers plain requests ("" without one)."""
        to = self._addresses(host, port, url)
        direct = host in self.maps or "*" in self.maps or bool(url and self.also(url))
        direct = direct or bool(self.inside and (host, port) == (self.inside["host"], self.inside["port"]))
        office = None if direct else _office(host, secure)
        if office:
            s = self._connect(host, [(str(office.hostname), office.port or 80)])
            login = _login(office)
            if secure:
                self._tunnel(s, host, port, login)
                return s, ""
            return s, login or "-"
        return self._connect(host, to), ""

    def _connect(self, host: str, to: list[tuple[str, int]]) -> socket.socket:
        end, last = time.monotonic() + CONNECT_FOR, "CONNECTION_FAILED"
        for n, address in enumerate(to):
            left = end - time.monotonic()
            if left <= 0:
                break
            try:
                s = socket.create_connection(address, timeout=left / (len(to) - n))
            except TimeoutError:
                last = "CONNECTION_TIMED_OUT"
            except ConnectionRefusedError:
                last = "CONNECTION_REFUSED"
            except OSError:
                last = "ADDRESS_UNREACHABLE"
            else:
                return s
        self.failed[host] = last
        raise Refused(last)

    def _tunnel(self, s: socket.socket, host: str, port: int, login: str):
        """Through the proxy of the company. It gets the name, because such a proxy decides by names."""
        at = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        s.sendall(
            f"CONNECT {at} HTTP/1.1\r\nHost: {at}\r\n{_proxy_line(login)}\r\n".encode("latin-1", "replace"),
        )
        head, rest = _head(s)
        if not head or rest or head.split(None, 2)[1:2] != [b"200"]:
            s.close()
            self.failed[host] = "TUNNEL_CONNECTION_FAILED"
            raise Refused("the proxy of the network refused it")

    # ---------------------------------------------------------------- open connections, to close them all at the end
    def keep(self, s: socket.socket):
        with self._lock:
            if self._closed:
                raise Refused("the scan is over")
            self._open.add(s)

    def forget(self, s: socket.socket):
        with self._lock:
            self._open.discard(s)


def _office(host: str, secure: bool):
    """The proxy that this computer uses for the internet, from its settings. None: it goes there directly."""
    if urllib.request.proxy_bypass(host):
        return None
    said = urllib.request.getproxies()
    address = said.get("https" if secure else "http") or said.get("all") or ""
    if not address:
        return None
    u = urlparse(address if "://" in address else "http://" + address)
    return u if u.scheme == "http" and u.hostname else None


def _login(u) -> str:
    if not u.username:
        return ""
    return base64.b64encode(f"{unquote(u.username)}:{unquote(u.password or '')}".encode()).decode()


def _proxy_line(login: str) -> str:
    return f"Proxy-Authorization: Basic {login}\r\n" if login.strip("-") else ""


def _head(s: socket.socket) -> tuple[bytes, bytes]:
    """The head of a request or an answer, and what came after it. b"" when there is none."""
    got = b""
    while b"\r\n\r\n" not in got:
        try:
            more = s.recv(16384)
        except OSError:
            return b"", b""
        if not more or len(got) + len(more) > HEAD:
            return b"", b""
        got += more
    head, _, rest = got.partition(b"\r\n\r\n")
    return head, rest


def _without(lines: list[bytes], *names: bytes) -> list[bytes]:
    return [x for x in lines if x.partition(b":")[0].strip().lower() not in names]


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads, allow_reuse_address, block_on_close, request_queue_size = True, False, False, 128
    gate: Gate

    def handle_error(self, request, client_address):  # a page that went away is no fault, and no address is printed
        pass


class _Talk(socketserver.BaseRequestHandler):
    server: _Server

    def handle(self):
        gate, me = self.server.gate, self.request
        me.settimeout(IDLE)
        there = None
        try:
            gate.keep(me)
            head, rest = _head(me)
            line, *lines = head.split(b"\r\n")
            method, target, version = line.decode("latin-1").split(" ", 2)
            if method == "CONNECT":
                u = urlparse("//" + target)
                there, _ = gate.reach((u.hostname or "").rstrip("."), u.port or 443, secure=True)
                me.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                plain = False
            else:
                u = urlparse(target)
                if u.scheme != "http" or not u.hostname:
                    return
                there, office = gate.reach(u.hostname.rstrip("."), u.port or 80, secure=False, url=target)
                path = target if office else (u.path or "/") + (f"?{u.query}" if u.query else "")
                lines = _without(lines, b"proxy-connection", b"proxy-authorization", b"connection")
                first = f"{method} {path} {version}\r\n{_proxy_line(office)}Connection: close\r\n".encode("latin-1")
                rest = first + b"\r\n".join(lines) + b"\r\n\r\n" + rest
                plain = True
            gate.keep(there)
            there.settimeout(IDLE)
            if rest:
                there.sendall(rest)
            _carry(me, there, plain)
        except Refused:
            # No page of our own: the scan would take it for a page of the website. A tunnel has a word for "no".
            if there is None and head.startswith(b"CONNECT"):
                with contextlib.suppress(OSError):
                    me.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except (OSError, ValueError):
            pass
        finally:
            for s in (me, there):
                if s is not None:
                    gate.forget(s)
                    with contextlib.suppress(OSError):
                        s.close()


def _carry(me: socket.socket, there: socket.socket, plain: bool):
    """Bytes in both directions until one side ends. A plain answer gets "Connection: close", so that the browser does not
    use the line for a second address that nobody has checked."""
    with selectors.DefaultSelector() as look:  # not select(): it fails when a program has more than 1,023 files open
        look.register(me, selectors.EVENT_READ)
        look.register(there, selectors.EVENT_READ)
        _pass_on(look, me, there, plain)


def _pass_on(look, me: socket.socket, there: socket.socket, plain: bool):
    waiting, got = plain, b""
    while True:
        ready = [key.fileobj for key, _ in look.select(IDLE)]
        if not ready:
            return
        for s in ready:
            data = s.recv(65536)
            if s is me:
                if not data:
                    return
                there.sendall(data)
                continue
            if not data:
                if got:
                    me.sendall(got)
                return
            if waiting:
                got += data
                while waiting and b"\r\n\r\n" in got:
                    head, _, got = got.partition(b"\r\n\r\n")
                    first, *lines = head.split(b"\r\n")
                    early = first.split(None, 2)[1:2] in ([b"100"], [b"103"])  # the real answer is still to come
                    lines = _without(lines, b"connection", b"keep-alive", b"proxy-connection")
                    me.sendall(b"\r\n".join([first, *lines, *([] if early else [b"Connection: close"])]) + b"\r\n\r\n")
                    waiting = early
                if waiting and len(got) > HEAD:
                    return
                if waiting:
                    continue
                data, got = got, b""
            if data:
                me.sendall(data)
