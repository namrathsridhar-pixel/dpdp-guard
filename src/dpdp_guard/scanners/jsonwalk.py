"""Personal data inside JSON columns: every key is walked and reported by its path (profile.contact.phone).

A key can itself be personal data ({"asha@example.in": {...}}), so a key is shown only when it is an ordinary field name
that several rows share. Anything else is shown as *."""

from __future__ import annotations

import json
import re
from collections import Counter

_FIELD = re.compile(r"[A-Za-z_][A-Za-z_-]{0,39}\d?\Z")
MAX_LEAVES, MAX_DEPTH, MAX_LIST = 1000, 16, 200


def parse(value):
    """The object or list a cell holds, or None when the cell is not JSON."""
    if isinstance(value, dict | list):
        return value
    s = str(value or "").strip()
    if not (s[:1] in "{[" and s[-1:] in "}]") or len(s) > 200_000:
        return None
    try:
        got = json.loads(s)
    except (ValueError, RecursionError):
        return None
    return got if isinstance(got, dict | list) else None


def leaves(doc) -> list[tuple[tuple[str, ...], str]]:
    """(path, text) of every plain value, up to MAX_LEAVES of them. A list position is written []. A key that is no field
    name is a value too: {"ABCPK1234F": {...}}."""
    return _walk(doc)[0]


def is_cut(doc) -> bool:
    """True when leaves() leaves something out: too many values, or nested too deeply."""
    return _walk(doc)[1]


def _walk(doc):
    out, stack, cut = [], [((), doc)], False
    while stack:
        if len(out) >= MAX_LEAVES:
            return out, True
        path, node = stack.pop()
        if isinstance(node, dict | list) and len(path) >= MAX_DEPTH:
            cut = cut or bool(node)
        elif isinstance(node, dict):
            cut = cut or len(node) > MAX_LEAVES
            items = list(node.items())[:MAX_LEAVES]
            out += [((*path, "*"), str(k)) for k, _ in items if not _FIELD.match(str(k)) and re.search(r"\d|@", str(k))]
            stack += [((*path, str(k)), v) for k, v in reversed(items)]
        elif isinstance(node, list):
            cut = cut or len(node) > MAX_LIST
            stack += [((*path, "[]"), v) for v in reversed(node[:MAX_LIST])]
        elif node is not None and not isinstance(node, bool):
            out.append((path, str(node)))
    return out, cut


def key_counts(docs: list) -> Counter:
    """In how many rows each key appears, wherever it sits."""
    c: Counter = Counter()
    for doc in docs:
        c.update({k for path, _ in leaves(doc) for k in path})
    return c


def shown(path: tuple[str, ...], counts: Counter, known) -> str:
    """The path as text. known(key): the type a field name shows, for keys seen in one row only."""
    safe = lambda k: k == "[]" or (bool(_FIELD.match(k)) and (counts[k] >= 2 or bool(known(k))))
    return ".".join(k if safe(k) else "*" for k in path).replace(".[]", "[]")
