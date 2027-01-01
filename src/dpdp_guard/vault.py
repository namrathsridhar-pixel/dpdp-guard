"""Write-only secret storage for data-source credentials (RBAC phase 2, BR-12).

Secrets are encrypted with Fernet (AES-128-CBC + HMAC-SHA256, from the `cryptography` package).
The key comes from DPDP_SECRET_KEY, or a file `secret-key` (mode 600) created next to the database.
Nothing in the UI, API, logs or exports ever returns a decrypted secret; only the scan worker reads it.
Back up the key file with the database: without it, saved credentials must be entered again.
"""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def key(folder: Path | None = None) -> bytes:
    """The key of this server. folder: where the database lies; else the place that DPDP_DB names."""
    env = os.environ.get("DPDP_SECRET_KEY")
    if env:
        return env.encode()
    p = (folder or Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db")).parent) / "secret-key"
    if p.exists():
        return p.read_bytes().strip()
    p.parent.mkdir(parents=True, exist_ok=True)
    k = Fernet.generate_key()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k)
    return k


def seal(secret: str) -> str:
    """Encrypt a secret for storage; the plain value is never kept."""
    return Fernet(key()).encrypt(secret.encode()).decode() if secret else ""


def open_sealed(token: str) -> str:
    """Decrypt a sealed secret for immediate use."""
    if not token:
        return ""
    try:
        return Fernet(key()).decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("The saved credential cannot be read with this server's key. Ask an Admin to enter it again.")
