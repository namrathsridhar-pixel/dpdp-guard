"""The connections that a person can choose. Each one is one small file, so that a new one needs no change of a page.

databases/   one YAML file for each tile: its name, the engine behind it (scanners/dialects.py), and two lines of help.
             A cloud tile uses the same engine as a server of your own; it only fills in what is known.

A file is here only when the connection works in this installation. Nothing here is a plan."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from ..scanners import dialects

HERE = Path(__file__).parent


@lru_cache
def databases() -> list[dict]:
    """Every tile, in the order of the page: key, name, engines, ports, cloud, line, where, certificate, account."""
    out = []
    for path in sorted((HERE / "databases").glob("*.yaml"), key=lambda p: int(p.stem.split("-", 1)[0])):
        t = yaml.safe_load(path.read_text(encoding="utf-8"))
        engines = {k: dialects.FORM[k] for k in t["engines"]}
        out.append(
            {
                "key": path.stem.split("-", 1)[1],
                "name": t["name"],
                "engines": engines,
                "cloud": bool(t.get("cloud")),
                "line": t.get("line") or ("required" if t.get("cloud") else "auto"),
                "where": t.get("where", ""),
                "certificate": t.get("certificate", ""),
            }
        )
    return out


@lru_cache
def accounts() -> dict[str, str]:
    """{engine: the commands that make a read-only account}"""
    out = {}
    for path in (HERE / "databases").glob("*.yaml"):
        t = yaml.safe_load(path.read_text(encoding="utf-8"))
        if t.get("account"):
            out[t["engines"][0]] = t["account"].rstrip()
    return out


def tile(key: str, engine: str = "") -> dict:
    """The tile with this key. Without one (older sources): the first tile of the engine."""
    known = databases()
    fits = [t for t in known if t["key"] == key and (not engine or engine in t["engines"])]
    return next(iter(fits or [t for t in known if engine in t["engines"]] or known))
