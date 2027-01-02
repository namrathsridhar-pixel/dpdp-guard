"""One pasted line that connects to a database: postgresql://reader:password@db.example.in:5432/shop

The line is a secret. Nothing here keeps it, and no error repeats a part of it: a password with special characters can make
any part of the line hold a piece of the password.

People paste a line as they got it, so a password with @ : / ? # % in it is read with and without the percent signs that such
a line should have."""

from __future__ import annotations

import re
from urllib.parse import unquote

from .scanners import dialects, line

KINDS = {  # how a line can start, before a "+driver": the kind of database
    **{"postgresql": "postgresql", "postgres": "postgresql", "mysql": "mysql", "mariadb": "mysql"},
    **{"mssql": "mssql", "sqlserver": "mssql", "oracle": "oracle", "mongodb": "mongodb"},
}
EXAMPLE = "postgresql://user:password@server:5432/database"
_START = re.compile(r"""^(?:export\s+)?(?:\w+\s*=\s*)?["']?([a-z][\w.-]*)(\+[\w.-]+)?://(.*?)["']?;?$""", re.I | re.S)
_SECRET = re.compile(r"(?:^|[\s;?&])(?:password|pwd)\s*=", re.I)
_TAIL = re.compile(r"(?P<servers>[^\s/@?#]+)(?:/(?P<name>[^?#@]*))?(?:\?(?P<more>.*))?", re.S)
_SERVER = re.compile(r"([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)(?::(\d*))?")
# What a cloud adds after the question mark. We do all of it in our own way, so it can be left out. Anything else is refused.
_LEFT_OUT = {
    *("channel_binding", "target_session_attrs", "application_name", "connect_timeout", "charset", "appname", "w"),
    *("retrywrites", "retryreads", "replicaset", "readpreference", "maxidletimems", "directconnection"),
    *("trustservercertificate", "pgbouncer"),
}
_LINE = {"sslmode", "ssl-mode", "ssl_mode", "ssl", "tls", "encrypt"}
_ASKS = {
    **dict.fromkeys(("prefer", "preferred", "allow"), "auto"),
    **dict.fromkeys(("require", "required", "true", "yes", "1", "strict", "mandatory"), "required"),
    **dict.fromkeys(("verify-ca", "verify-full", "verify_ca", "verify_identity"), "checked"),
}


class Refused(ValueError):
    """Why the line cannot be used, in words that hold no part of it."""


def looks_like(text: str, server: bool = False) -> bool:
    """Is this a whole line, and not one field? server: the field for the server, where an @ has no place either."""
    return "://" in (text or "") or bool(_SECRET.search(text or "")) or (server and "@" in (text or ""))


def read(text: str) -> dict[str, str]:
    """{"kind", "host", "port", "database", "user", "password", "line"}. line: the encryption that the line asks for."""
    text = (text or "").strip()
    if not text:
        raise Refused("Paste the line first")
    if text.lower().startswith("jdbc:") or (_SECRET.search(text) and not _START.match(text)):
        raise Refused(f"This is another form of line. We read this form: {EXAMPLE}. Or fill in the fields")
    if not (m := _START.match(text)):
        raise Refused(f"We cannot read this line. It looks like this: {EXAMPLE}")
    start, driver, rest = m[1].lower(), (m[2] or "").lower(), m[3]
    if not (kind := KINDS.get(start)):
        raise Refused(
            f"This line is for a database that we cannot scan. We can scan {', '.join(dialects.FORM.values())}"
        )
    who, tail = _split(rest)
    user, _, word = who.partition(":")
    if not user:
        raise Refused(
            "The line names no user. Write the read-only user and the password before the server: user:password@server"
        )
    host, port = _server(tail["servers"])
    if kind == "mongodb" and driver == "+srv" and not (host.endswith(".mongodb.net") and not port):
        raise Refused(
            "A line with mongodb+srv works for MongoDB Atlas only. For another server use mongodb:// and its name"
        )
    name, asks = _more(tail["more"] or "", kind, _plain(tail["name"] or "").strip("/"))
    if not name:
        raise Refused("The line names no database. Add a slash and its name after the server")
    return {
        **{"kind": kind, "host": host, "port": port, "database": name},
        **{"user": _plain(user), "password": _plain(word), "line": asks},
    }


def _split(rest: str) -> tuple[str, re.Match]:
    """(user and password, the rest). The last @ that has a whole address behind it divides them."""
    for at in reversed([i for i, c in enumerate(rest) if c == "@"]):
        m = _TAIL.fullmatch(rest[at + 1 :])
        if m and all(_SERVER.fullmatch(s) for s in m["servers"].split(",")):
            return rest[:at], m
    m = _TAIL.fullmatch(rest) if "@" not in rest else None
    if not m or not all(_SERVER.fullmatch(s) for s in m["servers"].split(",")):
        raise Refused(f"We cannot read this line. It looks like this: {EXAMPLE}")
    return "", m


def _server(text: str) -> tuple[str, str]:
    if "," in text:
        raise Refused("The line names several servers. Keep only one of them: a scan reads from one server")
    m = _SERVER.fullmatch(text)
    assert m  # looked at in _split
    if m[2] and not 0 < int(m[2]) < 65536:
        raise Refused("The port in this line must be a number between 1 and 65535")
    return m[1].lower(), m[2] or ""


def _more(text: str, kind: str, name: str) -> tuple[str, str]:
    """(name of the database, the encryption) from what stands after the question mark."""
    asks = "auto"
    for part in filter(None, re.split("[&;]", text)):
        key, _, value = part.partition("=")
        key, value = key.strip().lower(), _plain(value).strip()
        if kind == "oracle" and key == "service_name":
            name = name or value
        elif key in _LINE:
            if value.lower() not in _ASKS:
                raise Refused(
                    "The line asks for a connection without encryption. Take that part out: we encrypt when the server can"
                )
            asks = max(asks, _ASKS[value.lower()], key=line.ORDER.index)
        elif key not in _LEFT_OUT and not (key == "authsource" and value in ("admin", name)):
            raise Refused(
                "The line has settings after the question mark that we do not use. Take them out and try again"
            )
    return name, asks


def _plain(text: str) -> str:
    """Without the percent signs. A text that was never written that way stays as it is."""
    try:
        return unquote(text, errors="strict")
    except UnicodeDecodeError:
        return text
