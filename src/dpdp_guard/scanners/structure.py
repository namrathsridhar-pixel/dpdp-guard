"""The structure of a database for the Data map: data types in plain words, keys, and links between tables.

Names and structure only. A list type (ENUM, SET) carries its values inside its own name: they are never kept."""

from __future__ import annotations

import re

from .. import categories

HOW = {
    "declared": "a key in the database",
    "name": "found by its name",
    "values": "found by the same values",
}
_PLAIN = [  # the first match wins
    (r"^(TINYINT\(1\)|BOOL|BIT(\(1\))?$)", "yes or no"),
    (r"^(ENUM|SET)\b", "one of a list"),
    (r"JSON", "JSON"),
    (r"^OBJECTID", "ID (made by the database)"),
    (r"^(UUID|UNIQUEIDENTIFIER)", "ID (UUID)"),
    (r"(ARRAY|\[\])", "list"),
    (r"(BLOB|BYTEA|BINARY|IMAGE|RAW)", "file or binary"),
    (r"^(TIMESTAMP|DATETIME|SMALLDATETIME)", "date and time"),
    (r"^DATE", "date"),
    (r"^(TIME|INTERVAL|YEAR)", "time"),
    (r"(INT|SERIAL)", "whole number"),
    (r"^(NUMERIC|DECIMAL|FLOAT|DOUBLE|REAL|NUMBER|MONEY|SMALLMONEY)", "number"),
    (r"^(LONGTEXT|MEDIUMTEXT|TINYTEXT|TEXT|CLOB|NTEXT|NCLOB|CITEXT)", "long text"),
    (r"(CHAR|STRING)", "text"),
    (r"^(INET|CIDR|MACADDR)", "network address"),
    (r"^(POINT|GEOMETRY|GEOGRAPHY|POLYGON|LINESTRING)", "place on a map"),
]


def plain_type(ty: str) -> str:
    """VARCHAR(12) -> "text, up to 12". Never the values of a list type."""
    up = (ty or "").strip().upper()
    word = next((w for pattern, w in _PLAIN if re.search(pattern, up)), "")
    if not word:
        return "" if up in ("", "NULL") else "other"
    size = re.match(r"^[A-Z ]*CHAR[A-Z ]*\((\d+)\)", up)
    return f"{word}, up to {size.group(1)}" if word == "text" and size else word


def describe(edges: dict, declared: dict, matched: dict, keys: dict, tables: dict) -> dict:
    """{table: {"key": [columns], "links": [{"column", "to", "how"}], "steps": to a person or None, "about": the category
    that the table's own name shows, for tables about people}}.

    edges: linkage.edges(...); declared: {(table, column): parent} from the database's own keys; matched: links found
    by their values; tables: linkage.account(...)["tables"]."""
    name = lambda k: ".".join(filter(None, k))  # noqa: E731
    out = {name(k): {"key": list(keys.get(k) or []), "links": [], "steps": t["about"]} for k, t in tables.items()}
    for k, t in tables.items():
        if t["about"] is not None and (about := categories.of_table(k[1])):
            out[name(k)]["about"] = about
    for k in tables:
        links = {
            c: (parent, "declared" if (k, c) in declared else "name") for c, (parent, _) in edges.get(k, {}).items()
        }
        for (t, c), m in (matched.get("links") or {}).items():
            if t == k and c not in links:
                links[c] = (m["to"], "values")
        out[name(k)]["links"] = [
            {"column": c, "to": name(parent), "how": how} for c, (parent, how) in links.items() if parent in tables
        ]
    return out
