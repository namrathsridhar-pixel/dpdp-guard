"""Open models that run on this computer. They read what a rule cannot: a name in Tamil, an address, a column called f_7.

- Installed once, by a command of the owner (dpdp-guard models install). Never downloaded by a scan or by the web app.
- The exact version and the SHA-256 of every file are fixed in models.yaml. A file that differs is not used.
- A scan works without them, and says so. No text ever leaves the computer.
- What a model says is a question for a person or a category, never proof (docs/user/models.md)."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path

import yaml

SOURCE = "https://huggingface.co/{repo}/resolve/{revision}/{path}"
CHUNK = 1 << 20
_LOCK = threading.Lock()


class ModelError(Exception):
    """In plain words, for the person who runs the command."""


@lru_cache(maxsize=1)
def catalogue() -> dict:
    """{name: {"for" (one purpose or several), "title", "repo", "revision", "licence", "base", "files": [{"path", "sha256", "size"}]}}"""
    return yaml.safe_load(Path(__file__).with_name("models.yaml").read_text(encoding="utf-8"))["models"]


def folder() -> Path:
    """Beside the database of the app, or DPDP_MODELS: one folder for every scan on this computer."""
    own = os.environ.get("DPDP_MODELS")
    return Path(own) if own else Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db")).resolve().parent / "models"


def place(name: str) -> Path:
    return folder() / f"{name}-{catalogue()[name]['revision'][:12]}"


def size_of(name: str) -> int:
    return sum(f["size"] for f in catalogue()[name]["files"])


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def problem(name: str, thorough: bool = False) -> str:
    """Why a model cannot be used, or "". thorough: read every file again and compare its checksum."""
    at = place(name)
    if not (at / "ready").is_file():
        return "not installed"
    for f in catalogue()[name]["files"]:
        file = at / Path(f["path"]).name
        if not file.is_file() or file.stat().st_size != f["size"]:
            return f"{file.name} is missing or incomplete"
        if thorough and _digest(file) != f["sha256"]:
            return f"{file.name} is not the file we tested"
    return ""


def installed(purpose: str) -> str | None:
    """The installed model for a purpose (values, names, notices, facts), or None. DPDP_MODELS_OFF=1 switches all off."""
    if os.environ.get("DPDP_MODELS_OFF") == "1":
        return None
    return next((n for n, m in catalogue().items() if purpose in _purposes(m) and not problem(n)), None)


def _purposes(m: dict) -> list[str]:
    return [m["for"]] if isinstance(m["for"], str) else m["for"]


def install(name: str, say=print, opener=urllib.request.urlopen) -> Path:
    """Download one model, compare every file with its checksum, then make it usable in one step."""
    if name not in catalogue():
        raise ModelError(f"There is no model called {name}. Known: {', '.join(catalogue())}")
    m, at = catalogue()[name], place(name)
    if not problem(name, thorough=True):
        say(f"{name} is already installed: {at}")
        return at
    free = shutil.disk_usage(_first_that_exists(at)).free
    if free < size_of(name) * 1.2:
        raise ModelError(f"{name} needs {size_of(name) // 1_000_000} MB, but only {free // 1_000_000} MB are free.")
    at.mkdir(parents=True, exist_ok=True)
    (at / "ready").unlink(missing_ok=True)
    for f in m["files"]:
        target = at / Path(f["path"]).name
        if target.is_file() and target.stat().st_size == f["size"] and _digest(target) == f["sha256"]:
            continue
        say(f"Downloading {target.name} ({max(1, f['size'] // 1_000_000)} MB) ...")
        part = target.with_name(target.name + ".part")
        try:
            with opener(SOURCE.format(repo=m["repo"], revision=m["revision"], path=f["path"]), timeout=60) as src:
                h, got = hashlib.sha256(), 0
                with part.open("wb") as out:
                    while block := src.read(CHUNK):
                        got += len(block)
                        if got > f["size"]:
                            break
                        h.update(block)
                        out.write(block)
        except OSError as e:
            part.unlink(missing_ok=True)
            raise ModelError(
                f"{target.name} could not be downloaded ({type(e).__name__}). This computer needs to reach huggingface.co "
                f"once. Without it: copy the folder {at.name} from another computer into {folder()}."
            ) from None
        if got != f["size"] or h.hexdigest() != f["sha256"]:
            part.unlink(missing_ok=True)
            raise ModelError(f"{target.name} is not the file that we tested, so it was deleted. Nothing was installed.")
        part.replace(target)
    (at / "ready").write_text(f"{m['repo']} {m['revision']}\n", encoding="utf-8")
    say(f"Installed: {at}")
    return at


def _first_that_exists(p: Path) -> Path:
    while not p.exists():
        p = p.parent
    return p


def remove(name: str) -> bool:
    at = place(name)
    if not at.is_dir():
        return False
    shutil.rmtree(at)
    return True
