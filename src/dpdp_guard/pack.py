"""Verifiable evidence packs (Step 19).

A pack is a zip with:
  manifest.json      - every file with its SHA-256, the scan id, tool and rule-pack versions, time, signer key id
  manifest.sig       - Ed25519 signature over manifest.json (raw bytes, base64)
  public_key.pem     - the signer's public key (also served at /pack/public-key for out-of-band checks)
  report.json, report.html, assessment.json, audit.json, evidence/<id>-<file>

`dpdp-guard verify pack.zip [--public-key key.pem]` checks the signature and every hash offline.
Pass --public-key with a key obtained separately; the key inside the pack only proves integrity, not origin.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from . import __version__


def _key_path() -> Path:
    return Path(
        os.environ.get(
            "DPDP_SIGNING_KEY", Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db")).parent / "signing-key.pem"
        )
    )


def signing_key() -> Ed25519PrivateKey:
    """Load the Ed25519 key, creating one (file mode 600) on first use."""
    p = _key_path()
    if p.exists():
        return serialization.load_pem_private_key(p.read_bytes(), password=None)
    p.parent.mkdir(parents=True, exist_ok=True)
    k = Ed25519PrivateKey.generate()
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return k


def public_pem(key: Ed25519PrivateKey | None = None) -> bytes:
    """PEM-encoded public key that verifies evidence packs."""
    k = key or signing_key()
    return k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def key_id(pub_pem: bytes) -> str:
    """Short identifier of a public key (first 16 hex characters of its SHA-256)."""
    return hashlib.sha256(pub_pem).hexdigest()[:16]


def build(files: dict[str, bytes], meta: dict) -> bytes:
    """files: {path in zip: bytes}. Returns the zip bytes."""
    key = signing_key()
    pub = public_pem(key)
    manifest = {
        "format": "dpdp-guard-pack/1",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool_version": __version__,
        "signer_key_id": key_id(pub),
        **meta,
        "files": {
            name: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
            for name, data in sorted(files.items())
        },
    }
    mbytes = json.dumps(manifest, indent=2, sort_keys=True).encode()
    sig = base64.b64encode(key.sign(mbytes))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", mbytes)
        z.writestr("manifest.sig", sig)
        z.writestr("public_key.pem", pub)
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    return buf.getvalue()


def verify(pack: bytes | str | Path, public_key_pem: bytes | None = None) -> dict:
    """Return {'ok': bool, 'problems': [...], 'manifest': {...}, 'trusted_key': bool}."""
    data = Path(pack).read_bytes() if isinstance(pack, (str, Path)) else pack
    problems = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        for need in ("manifest.json", "manifest.sig", "public_key.pem"):
            if need not in names:
                return {"ok": False, "problems": [f"{need} is missing"], "manifest": {}, "trusted_key": False}
        mbytes = z.read("manifest.json")
        sig = base64.b64decode(z.read("manifest.sig"))
        inner_pub = z.read("public_key.pem")
        pub_pem = public_key_pem or inner_pub
        try:
            pub = serialization.load_pem_public_key(pub_pem)
            assert isinstance(pub, Ed25519PublicKey)
            pub.verify(sig, mbytes)
        except Exception:
            problems.append(
                "Signature does not match the manifest" + (" with the key you supplied" if public_key_pem else "")
            )
        manifest = json.loads(mbytes)
        listed = manifest.get("files", {})
        for name, info in listed.items():
            if name not in names:
                problems.append(f"Missing file: {name}")
                continue
            if hashlib.sha256(z.read(name)).hexdigest() != info["sha256"]:
                problems.append(f"Changed file: {name}")
        extra = names - set(listed) - {"manifest.json", "manifest.sig", "public_key.pem"}
        problems += [f"File not in the manifest: {n}" for n in sorted(extra)]
    return {"ok": not problems, "problems": problems, "manifest": manifest, "trusted_key": bool(public_key_pem)}
