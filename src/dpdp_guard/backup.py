"""`dpdp-guard backup` and `dpdp-guard restore`: the whole database in one file, and back again. Works while the app runs
(backup) and only while it does not (restore)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

from . import __version__, migrations

DATABASE, ABOUT = "dpdp-guard.db", "about.json"
KEYS = ("secret-key", "signing-key.pem")  # opens the saved passwords; signs the evidence packs


class Refused(Exception):
    """Why nothing was written, in words for the person at the command line."""


def _open(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise Refused(f"There is no database at {path}")
    return sqlite3.connect(path, timeout=10)


def _digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def backup(path: Path, to: Path | None = None, with_key: bool = False) -> Path:
    """Write a backup of the database at path. to: a file or a folder. with_key: also the key that opens saved passwords."""
    name = f"dpdp-guard-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    to = (to / name) if to and to.is_dir() else to or Path.cwd() / name
    if to.exists():
        raise Refused(f"{to} exists already. Choose another name")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with closing(_open(path)) as c:
            migrations.write(c, db := Path(tmp) / DATABASE)
            number = migrations.version(c)
        keys = [k for k in KEYS if with_key and (path.parent / k).is_file()]
        about = {"made_at": int(time.time()), "app": __version__, "database": number, "sha256": _digest(db)}
        part = to.with_name(to.name + ".part")
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(db, DATABASE)
                z.writestr(ABOUT, json.dumps(about | {"keys": keys}, indent=1))
                for k in keys:
                    z.write(path.parent / k, k)
            part.chmod(0o600)
            part.rename(to)
        except OSError as e:
            part.unlink(missing_ok=True)
            raise Refused(f"The backup could not be written to {to.parent} ({type(e).__name__})") from None
    return to


def restore(path: Path, file: Path) -> dict:
    """Put a backup in the place of the database at path. What stands there now is copied first. Returns what the backup
    says about itself, with "copy": where the database of before is."""
    try:
        z = zipfile.ZipFile(file)
        about = json.loads(z.read(ABOUT))
        z.getinfo(DATABASE)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        raise Refused(f"{file} is not a backup of DPDP Guard") from None
    with z, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        with z.open(DATABASE) as a, (db := Path(tmp) / DATABASE).open("wb") as b:
            shutil.copyfileobj(a, b)
        if _digest(db) != about.get("sha256"):
            raise Refused("The backup is damaged: its contents do not match its own checksum. Nothing was changed")
        with closing(_open(db)) as new:
            if new.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise Refused("The database in the backup is damaged. Nothing was changed")
            if migrations.version(new) > migrations.latest():
                raise Refused("The backup is from a newer version of DPDP Guard. Install that version first")
            before = None
            path.parent.mkdir(parents=True, exist_ok=True)
            if had := path.is_file():
                _nobody_uses(path)
            with closing(sqlite3.connect(path, timeout=10)) as now:
                if had:
                    before = migrations.copy(now, path, "before-restore")
                new.backup(now)
        for k in KEYS:
            if k in about.get("keys", ()) and k in z.namelist():
                (path.parent / k).write_bytes(z.read(k))
                (path.parent / k).chmod(0o600)
    return about | {"copy": str(before) if before else ""}


def _nobody_uses(path: Path) -> None:
    """Refuse while the app has the database open: it would go on with what it remembers."""
    with closing(sqlite3.connect(path, timeout=1)) as c:
        try:
            c.execute("PRAGMA journal_mode=DELETE").fetchone()  # possible only when no other program has it open
            c.execute("BEGIN EXCLUSIVE")
            c.rollback()
        except sqlite3.OperationalError:
            raise Refused("DPDP Guard is running. Stop it first, then restore") from None
