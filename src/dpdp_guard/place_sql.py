"""Queries that a person can copy to see a place with their own eyes. They show counts, or the last 4 characters at most,
and only read. DPDP Guard never runs them. Table and column names are quoted, so a strange name cannot change a query."""

from __future__ import annotations

from .scanners import sampling

LAST4 = {"AADHAAR", "CARD", "BANK", "PHONE", "PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "HEALTH"}


def _quote(backend: str, name: str) -> str:
    if backend in ("mysql", "mariadb"):
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


def _text(value: str, backend: str = "") -> str:
    value = value.replace("'", "''")
    return "'" + (value.replace("\\", "\\\\") if backend in ("mysql", "mariadb") else value) + "'"


def _table(backend, table: str) -> str:
    return ".".join(_quote(backend, p) for p in table.split(".", 1))


def look(place: dict, backend: str) -> dict | None:
    """{"note": what it shows, "sql": the query} for a place, or None when a query would not help."""
    if backend not in ("postgresql", "mysql", "mariadb", "sqlite") or not place.get("group"):
        return None
    mine = backend in ("mysql", "mariadb")
    t = _table(backend, place["group"])
    c = _quote(backend, place["name"]) if place.get("name") else ""
    lead, types = place["lead"], [k for k in place["types"] if sampling.pattern(k)]
    if "CREDENTIAL" in place["types"]:
        size = "char_length" if backend != "sqlite" else "length"
        return {
            "note": "It shows only how long the stored text is. A hash is long, 60 characters or more. A code of 4 to 8 "
            "characters is stored in plain text.",
            "sql": f"SELECT {size}({c}) AS length, count(*)\nFROM {t}\nGROUP BY 1;",
        }
    if lead == "DB-CHD-001" and c:
        when = {"postgresql": "current_date - interval '18 years'", "sqlite": "date('now', '-18 years')"}
        return {
            "note": "It counts the people who are under 18 today. It shows nobody.",
            "sql": f"SELECT count(*)\nFROM {t}\nWHERE {c} > {when.get(backend, 'CURDATE() - INTERVAL 18 YEAR')};",
        }
    if not c or not types or lead not in ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004"):
        return None
    if backend == "sqlite":
        if place.get("long"):
            return None
        tail, where = f"'•••• ' || substr({c}, -4)", f"{c} IS NOT NULL AND {c} <> ''"
    else:
        tail = f"CONCAT('•••• ', RIGHT({c}, 4))" if mine else f"'•••• ' || right({c}::text, 4)"
        where = f"{c} REGEXP " if mine else f"{c}::text ~ "
        where += _text(sampling.pattern(types[0]), backend)
    if place.get("long") or len(place["types"]) > 1 or types[0] not in LAST4:
        return {
            "note": "It counts the rows. It shows no text from them.",
            "sql": f"SELECT count(*)\nFROM {t}\nWHERE {where};",
        }
    return {
        "note": "Run it with a read-only user. It shows the last 4 characters only.",
        "sql": f"SELECT {tail} AS last_4\nFROM {t}\nWHERE {where}\nLIMIT 20;",
    }


def readers(table: str, backend: str) -> str:
    """The query that names the accounts that can read a table. We keep only how many there are."""
    if backend == "postgresql":
        return (
            "SELECT rolname AS account, rolsuper AS administrator\nFROM pg_roles\n"
            f"WHERE rolcanlogin AND has_table_privilege(oid, {_text(_table(backend, table))}, 'SELECT');"
        )
    if backend in ("mysql", "mariadb"):
        schema, _, name = table.rpartition(".")
        where = f" AND table_schema = {_text(schema, backend)}" if schema else ""
        return (
            "SELECT grantee FROM information_schema.user_privileges WHERE privilege_type = 'SELECT'\nUNION\n"
            f"SELECT grantee FROM information_schema.schema_privileges WHERE privilege_type = 'SELECT'{where}\nUNION\n"
            "SELECT grantee FROM information_schema.table_privileges\n"
            f"WHERE privilege_type = 'SELECT' AND table_name = {_text(name, backend)}{where};"
        )
    return ""
