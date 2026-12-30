"""Small servers on this computer that behave like a database for the first few bytes, and remember what reached them."""

import datetime
import socket
import ssl
import struct
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def certificate(folder, names=("localhost",), name="made-up"):
    """(path of certificate and key, the certificate as text). It is signed by itself."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(who)
        .issuer_name(who)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    secret = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    path = folder / f"{name}.pem"
    path.write_text(pem + secret)
    return path, pem


class Server:
    """talk(connection, server) runs once for each connection. got: every byte that came in, also inside the encryption."""

    def __init__(self, talk):
        self.talk, self.got = talk, b""
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            c.settimeout(3)
            try:
                self.talk(c, self)
            except OSError:
                pass
            finally:
                c.close()

    def read(self, c, n=4096) -> bytes:
        data = c.recv(n)
        self.got += data
        return data

    def close(self):
        self.sock.close()


def postgres(cert=None):
    """Answers the question for an encrypted line with yes (with this certificate) or no, then listens."""

    def talk(c, server):
        if server.read(c, 8)[4:8] != struct.pack("!i", 80877103):
            return
        c.sendall(b"S" if cert else b"N")
        if cert:
            ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            ctx.load_cert_chain(cert)
            c = ctx.wrap_socket(c, server_side=True)
        while server.read(c):
            pass

    return Server(talk)


def mysql():
    """Greets like MariaDB and does not offer an encrypted line."""

    def talk(c, server):
        offers = 0x00000001 | 0x00000200 | 0x00008000 | 0x00080000  # and not 0x800, the encrypted line
        hello = b"\x0a10.11.0-MariaDB\x00" + struct.pack("<I", 7) + b"12345678\x00" + struct.pack("<H", offers & 0xFFFF)
        hello += b"\x21" + struct.pack("<H", 2) + struct.pack("<H", offers >> 16) + b"\x15" + bytes(10)
        hello += b"123456789012\x00mysql_native_password\x00"
        c.sendall(struct.pack("<I", len(hello))[:3] + b"\x00" + hello)
        while server.read(c):
            pass

    return Server(talk)
