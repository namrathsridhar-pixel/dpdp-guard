"""The line to a database: is it encrypted, and is it proven that the right server is at its end?

auto      encrypted when the server offers it (as before). The certificate is not checked, except in clouds that we know
required  no connection without encryption, and no password over an open line
checked   also proves that it is the right server: its certificate must be signed by somebody we trust, for this name

A company can add its own certificate (a PEM text; it is public, not a secret). Then only that one counts."""

from __future__ import annotations

import os
import ssl
import tempfile
from contextlib import contextmanager

CHOICES = {
    "auto": "Automatic: encrypted when the server offers it",
    "required": "Required",
    "checked": "Required, and check the certificate",
}
ORDER = list(CHOICES)
MOST = 300_000  # characters of a certificate text; the largest known file of a cloud has about half of it
NO_CHOICE = {"oracle"}  # an encrypted line to Oracle was not proven, so it is not offered


try:
    from OpenSSL.SSL import Error as SSLFault  # what the driver for SQL Server raises
except ImportError:  # pragma: no cover
    SSLFault = ssl.SSLError


class NotEncrypted(Exception):
    """The server offers no encrypted line, and one was asked for."""


def of(settings: dict | None) -> dict:
    """{"mode", "ca"} from the saved settings of a source, or from a scan policy."""
    s = settings or {}
    mode = s.get("line") if s.get("line") in CHOICES else "auto"
    return {"mode": mode, "ca": s.get("ca") or "" if mode == "checked" else ""}


def fault(engine: str, mode: str, ca: str = "") -> str:
    """Why this choice cannot be saved, or ""."""
    if mode not in CHOICES:
        return "Choose one of the three kinds of line"
    if engine in NO_CHOICE and mode != "auto":
        return "For Oracle we can only open a line without encryption. Choose Automatic, and use a private network"
    if not ca:
        return ""
    if mode != "checked":
        return ""
    if "PRIVATE KEY" in ca:
        return "This text holds a private key. Add only the certificate: it starts with BEGIN CERTIFICATE"
    if len(ca) > MOST:
        return "This certificate text is too long. Add only the certificate of your server or region"
    try:
        _trust(ca)
    except (ssl.SSLError, ValueError):
        return "This is not a certificate that we can read. It must start with BEGIN CERTIFICATE"
    return ""


def weaker(old: dict, new: dict) -> bool:
    """Would a saved password travel over a line that is less sure than before?"""
    a, b = of(old), of(new)
    return ORDER.index(b["mode"]) < ORDER.index(a["mode"]) or (a["mode"] == b["mode"] and a["ca"] != b["ca"])


def _trust(ca: str) -> ssl.SSLContext:
    import certifi

    ctx = ssl.create_default_context(**({"cadata": ca} if ca else {"cafile": certifi.where()}))
    # certificates that companies make for themselves often lack a field that this newer, optional test asks for
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    return ctx


def context(line: dict | None) -> ssl.SSLContext | None:
    """For PostgreSQL and MySQL. None: the driver does it as before."""
    mode = (line or {}).get("mode", "auto")
    if mode == "checked":
        return _trust(line["ca"])
    if mode == "required":
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        return ctx
    return None


def is_encrypted(raw) -> bool:
    """Is the line of this open connection encrypted? raw: the connection of the driver (pg8000 or PyMySQL)."""
    for name in ("_usock", "_sock"):
        sock = getattr(raw, name, None) or getattr(getattr(raw, "_c", None), name, None)
        if sock is not None:
            return isinstance(sock, ssl.SSLSocket)
    return False


@contextmanager
def as_file(ca: str):
    """The certificate as a file, for a driver that reads only files. It is gone when the block ends."""
    if not ca:
        import certifi

        yield certifi.where()
        return
    fd, path = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "w", encoding="ascii", errors="ignore") as f:
            f.write(ca)
        yield path
    finally:
        os.unlink(path)


def name_fits(cert, name: str) -> bool:
    """Is this certificate (pyOpenSSL) made for this server? Only the list of names in it counts, as in every browser."""
    import ipaddress

    from cryptography import x509

    try:
        names = cert.to_cryptography().extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return False
    try:
        return ipaddress.ip_address(name) in names.get_values_for_type(x509.IPAddress)
    except ValueError:
        pass
    name = name.lower().rstrip(".")
    for known in names.get_values_for_type(x509.DNSName):
        known = known.lower()
        if known == name or (known.startswith("*.") and "." in name and name.split(".", 1)[1] == known[2:]):
            return True
    return False
