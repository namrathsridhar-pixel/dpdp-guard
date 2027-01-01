"""Queries that a person can copy to see a place with their own eyes. They show counts, or the last 4 characters at most,
and only read. DPDP Guard never runs them. Table and column names are quoted, so a strange name cannot change a query."""

from __future__ import annotations

import json
import re

from .scanners import dialects, mongo, sampling

LAST4 = {"AADHAAR", "CARD", "BANK", "PHONE", "PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE", "HEALTH"}


def _quote(backend: str, name: str) -> str:
    if backend in ("mysql", "mariadb"):
        return "`" + name.replace("`", "``") + "`"
    if backend == "mssql":
        return "[" + name.replace("]", "]]") + "]"
    if backend == "oracle" and re.fullmatch(r"[a-z][a-z0-9_$#]*", name):
        name = name.upper()  # Oracle keeps a name that was written without quotes in capitals
    return '"' + name.replace('"', '""') + '"'


def _text(value: str, backend: str = "") -> str:
    value = value.replace("'", "''")
    if backend == "mssql":
        return "N'" + value + "'"
    return "'" + (value.replace("\\", "\\\\") if backend in ("mysql", "mariadb") else value) + "'"


def _table(backend, table: str) -> str:
    return ".".join(_quote(backend, p) for p in table.split(".", 1))


def _in_documents(place: dict) -> dict | None:
    """For MongoDB, to paste into mongosh."""
    types = [k for k in place["types"] if sampling.pattern(k)]
    if not place.get("name") or not types or place["lead"] not in ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004"):
        return None
    say = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
    field = re.sub(r" \(\d+\)$", "", place["name"]).replace(mongo.BETWEEN, ".")
    tests = [{field: {"$regex": sampling.pattern(types[0])}}]
    tests += [{field: {"$gte": low, "$lt": high}} for low, high in mongo.SIZES.get(types[0], ())]
    return {
        "note": "It counts the documents. It shows no text from them.",
        "sql": f"db.getCollection({say(place['group'])}).countDocuments({say({'$or': tests})})",
    }


def look(place: dict, backend: str) -> dict | None:
    """{"note": what it shows, "sql": the query} for a place, or None when a query would not help."""
    if backend == "mongodb" and place.get("group"):
        return _in_documents(place)
    if backend not in ("postgresql", "mysql", "mariadb", "sqlite", "mssql", "oracle") or not place.get("group"):
        return None
    mine = backend in ("mysql", "mariadb")
    t = _table(backend, place["group"])
    c = _quote(backend, place["name"]) if place.get("name") else ""
    lead, types = place["lead"], [k for k in place["types"] if sampling.pattern(k)]
    if "CREDENTIAL" in place["types"]:
        size = {"sqlite": "length", "oracle": "length", "mssql": "len"}.get(backend, "char_length")
        by = "1" if backend not in ("mssql", "oracle") else f"{size}({c})"
        return {
            "note": "It shows only how long the stored text is. A hash is long, 60 characters or more. A code of 4 to 8 "
            "characters is stored as it is, not as a hash.",
            "sql": f"SELECT {size}({c}) AS length, count(*)\nFROM {t}\nGROUP BY {by};",
        }
    if lead == "DB-CHD-001" and c:
        when = {
            "postgresql": "current_date - interval '18 years'",
            "sqlite": "date('now', '-18 years')",
            "mssql": "DATEADD(year, -18, CAST(GETDATE() AS date))",
            "oracle": "ADD_MONTHS(TRUNC(SYSDATE), -216)",
        }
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
    elif backend == "mssql":
        found: dict = {}
        tail, where = f"N'•••• ' + RIGHT(CAST({c} AS nvarchar(max)), 4)", dialects.like_edges(c, types[0], found)
        for name in sorted(found, key=len, reverse=True):
            where = where.replace(f":{name}", _text(found[name], backend))
    elif backend == "oracle":
        tail, where = f"'•••• ' || SUBSTR({c}, -4)", f"REGEXP_LIKE({c}, {_text(sampling.pattern(types[0]), backend)})"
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
        "sql": dialects.limit(backend, f"SELECT {tail} AS last_4\nFROM {t}\nWHERE {where}\n", 20)
        .replace("\n ", "\n")
        .strip()
        + ";",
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
    if backend == "mssql":
        return (
            "SELECT m.name AS account, r.name AS through\nFROM sys.database_role_members x\n"
            "JOIN sys.database_principals r ON r.principal_id = x.role_principal_id\n"
            "JOIN sys.database_principals m ON m.principal_id = x.member_principal_id\n"
            "WHERE r.name IN ('db_owner', 'db_datareader')\nUNION\n"
            "SELECT USER_NAME(grantee_principal_id), 'its own right'\nFROM sys.database_permissions\n"
            f"WHERE permission_name = 'SELECT' AND major_id = OBJECT_ID({_text(_table(backend, table), backend)});"
        )
    if backend == "mongodb":
        return "db.getUsers({ showPrivileges: true })"
    if backend == "oracle":
        owner, _, name = table.rpartition(".")
        exact = lambda n: _text(_quote(backend, n)[1:-1].replace('""', '"'), backend)  # noqa: E731
        return (
            "SELECT grantee AS account\nFROM dba_tab_privs\nWHERE privilege IN ('SELECT', 'READ')\n"
            f"  AND owner = {exact(owner)} AND table_name = {exact(name)}\nUNION\n"
            "SELECT grantee FROM dba_sys_privs WHERE privilege IN ('SELECT ANY TABLE', 'READ ANY TABLE');"
        )
    return ""
