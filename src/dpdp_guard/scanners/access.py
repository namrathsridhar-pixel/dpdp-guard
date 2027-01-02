"""Who can read a table (Rule 6(1)(b): control access to the systems that hold personal data).

Counts only. The names of accounts are often the names of people, so they are counted in memory and never kept: the
result page gives a query that shows them to whoever runs it.

And which tables this account can read only in part, because a rule of the database hides rows from it."""

from __future__ import annotations

_PG = """
SELECT n.nspname, c.relname,
  count(*) FILTER (WHERE r.rolcanlogin AND has_schema_privilege(r.oid, n.oid, 'USAGE')
                     AND has_table_privilege(r.oid, c.oid, 'SELECT')),
  count(*) FILTER (WHERE r.rolcanlogin AND r.rolsuper),
  EXISTS (SELECT 1 FROM aclexplode(c.relacl) a WHERE a.grantee = 0 AND a.privilege_type = 'SELECT')
    AND EXISTS (SELECT 1 FROM aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) s
                WHERE s.grantee = 0 AND s.privilege_type = 'USAGE')
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace CROSS JOIN pg_roles r
WHERE c.relkind IN ('r', 'p') AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\\_%'
GROUP BY n.nspname, n.nspacl, n.nspowner, c.relname, c.relacl"""
_MY = {
    "all": "SELECT grantee FROM information_schema.user_privileges WHERE privilege_type = 'SELECT'",
    "schema": "SELECT grantee, table_schema FROM information_schema.schema_privileges WHERE privilege_type = 'SELECT'",
    "table": "SELECT grantee, table_schema, table_name FROM information_schema.table_privileges "
    "WHERE privilege_type = 'SELECT'",
}


_MS = """
WITH held AS (
  SELECT principal_id AS who, principal_id AS via FROM sys.database_principals WHERE type IN ('S', 'U', 'E') AND principal_id > 4
  UNION ALL
  SELECT h.who, m.role_principal_id FROM held h JOIN sys.database_role_members m ON m.member_principal_id = h.via
), ways AS (
  SELECT who, via FROM held UNION ALL SELECT p.principal_id, 0 FROM sys.database_principals p
  WHERE p.type IN ('S', 'U', 'E') AND p.principal_id > 4
)
SELECT s.name, t.name,
  COUNT(DISTINCT CASE WHEN r.name IN ('db_owner', 'db_datareader') OR g.state IS NOT NULL THEN w.who END),
  COUNT(DISTINCT CASE WHEN r.name = 'db_owner' THEN w.who END),
  MAX(CASE WHEN g.grantee_principal_id = 0 THEN 1 ELSE 0 END)
FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id CROSS JOIN ways w
JOIN sys.database_principals r ON r.principal_id = w.via
LEFT JOIN sys.database_permissions g ON g.grantee_principal_id = w.via AND g.state IN ('G', 'W')
  AND g.type IN ('SL', 'CL') AND ((g.class = 0) OR (g.class = 3 AND g.major_id = s.schema_id)
  OR (g.class = 1 AND g.major_id = t.object_id AND g.minor_id = 0))
GROUP BY s.name, t.name"""
_ORA = """
WITH held (who, via) AS (
  SELECT username, username FROM dba_users WHERE oracle_maintained = 'N'
  UNION ALL SELECT h.who, p.granted_role FROM held h JOIN dba_role_privs p ON p.grantee = h.via
), ways AS (SELECT who, via FROM held UNION ALL SELECT username, 'PUBLIC' FROM dba_users WHERE oracle_maintained = 'N')
SELECT t.owner, t.table_name,
  COUNT(DISTINCT CASE WHEN w.via = t.owner OR a.grantee IS NOT NULL OR g.grantee IS NOT NULL THEN w.who END),
  COUNT(DISTINCT CASE WHEN a.grantee IS NOT NULL THEN w.who END),
  MAX(CASE WHEN g.grantee = 'PUBLIC' THEN 1 ELSE 0 END)
FROM dba_tables t JOIN dba_users o ON o.username = t.owner AND o.oracle_maintained = 'N' CROSS JOIN ways w
LEFT JOIN dba_sys_privs a ON a.grantee = w.via AND a.privilege IN ('SELECT ANY TABLE', 'READ ANY TABLE')
LEFT JOIN dba_tab_privs g ON g.grantee = w.via AND g.owner = t.owner AND g.table_name = t.table_name
  AND g.privilege IN ('SELECT', 'READ')
GROUP BY t.owner, t.table_name"""


def who_can_read(conn, backend: str, tables: list) -> dict:
    """{(schema, table): {"accounts": n, "admins": n, "everyone": bool}}. Empty when the database does not say."""
    from sqlalchemy import text

    try:
        if backend == "postgresql":
            return {
                (s, t): {"accounts": int(n), "admins": int(a), "everyone": bool(e)}
                for s, t, n, a, e in conn.execute(text(_PG))
            }
        if backend in ("mysql", "mariadb"):
            conn.execute(text("SELECT 1 FROM mysql.user LIMIT 1")).first()  # refused: we would see our own rights only
            whole = {r[0] for r in conn.execute(text(_MY["all"]))}
            schemas = [tuple(r) for r in conn.execute(text(_MY["schema"]))]
            single = [tuple(r) for r in conn.execute(text(_MY["table"]))]
            out = {}
            for s, t in tables:
                may = (
                    whole | {g for g, sc in schemas if _same(sc, s)} | {g for g, sc, tb in single if (sc, tb) == (s, t)}
                )
                out[(s, t)] = {
                    "accounts": len(may),
                    "admins": len(whole),
                    "everyone": any(g.startswith("''@") or g.strip("'\"").upper() == "PUBLIC" for g in may),
                }
            return out
        if backend == "mssql":
            if not conn.execute(text("SELECT HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'VIEW DEFINITION')")).scalar():
                return {}  # we would see our own rights only
            return {
                (s, t): {"accounts": int(n), "admins": int(a), "everyone": bool(e)}
                for s, t, n, a, e in conn.execute(text(_MS))
            }
        if backend == "oracle":  # refused without the right to read the dictionary: then nothing is said
            name = conn.dialect.normalize_name
            return {
                (name(s), name(t)): {"accounts": int(n), "admins": int(a), "everyone": bool(e)}
                for s, t, n, a, e in conn.execute(text(_ORA))
            }
    except Exception:
        return {}
    return {}


def _same(granted: str, schema: str) -> bool:
    """A right on a MySQL schema may be written with wildcards: shop\\_live, shop_%."""
    import re

    rule = "".join(
        re.escape(p[1])
        if p.startswith("\\") and len(p) > 1
        else ".*"
        if p == "%"
        else "."
        if p == "_"
        else re.escape(p)
        for p in re.findall(r"\\.|.", granted or "", re.S)
    )
    return bool(re.fullmatch(rule, schema or "", re.S))


# ---------------------------------------------------------------- rules that hide rows from the account of the scan
_RULES = {
    # what counts is this account: the owner of a table and an account with BYPASSRLS see every row
    "postgresql": "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE c.relkind IN ('r', 'p') AND c.relrowsecurity AND row_security_active(c.oid)",
    # a security policy applies to every account, the owner of the database included
    "mssql": "SELECT s.name, o.name FROM sys.security_policies p JOIN sys.security_predicates d ON d.object_id = p.object_id "
    "JOIN sys.objects o ON o.object_id = d.target_object_id JOIN sys.schemas s ON s.schema_id = o.schema_id "
    "WHERE p.is_enabled = 1 AND d.predicate_type_desc = 'FILTER'",
    # an account with EXEMPT ACCESS POLICY sees every row
    "oracle": "SELECT object_owner, object_name FROM all_policies WHERE enable = 'YES' AND sel = 'YES' AND NOT EXISTS "
    "(SELECT 1 FROM session_privs WHERE privilege = 'EXEMPT ACCESS POLICY')",
}
_SINCE = {"postgresql": (9, 5), "mssql": (13,)}  # older versions do not know such rules
# SQL Server shows its security policies only to an account that has one of these two rights
_MAY_SEE = {
    "mssql": "SELECT COALESCE(HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'VIEW DEFINITION'), 0) "
    "+ COALESCE(HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'ALTER ANY SECURITY POLICY'), 0)"
}
# every check that a hidden row could change
ABOUT_ROWS = ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-SEC-004", "DB-UID-001", "DB-INV-003", "DB-RET-001")
ABOUT_ROWS += ("DB-RET-002", "DB-CON-001", "DB-CHD-001")
UNSURE = (
    "This account may not see whether SQL Server hides rows from it. Ask the person who looks after the database, or give "
    "the account the right VIEW DEFINITION and scan again."
)


class CannotTell(Exception):
    """The database did not answer whether rules hide rows from this account."""


def _knows_rules(conn, backend: str) -> bool:
    version = getattr(conn.dialect, "server_version_info", None) or ()
    return backend in _RULES and (not version or tuple(version) >= _SINCE.get(backend, ()))


def row_rules(conn, backend: str) -> set[tuple]:
    """{(schema, table)} where this account may see only some of the rows. CannotTell when the question was refused.
    MySQL, MariaDB, SQLite and MongoDB have no such rules for a table."""
    from sqlalchemy import text

    if not _knows_rules(conn, backend):
        return set()
    name = conn.dialect.normalize_name if backend == "oracle" else str
    try:
        with conn.begin_nested():  # a refusal must not end the reading that goes on after it
            return {(name(s), name(t)) for s, t in conn.execute(text(_RULES[backend]))}
    except Exception as e:
        raise CannotTell from e


def rules_unseen(conn, backend: str) -> bool:
    """True when row rules may exist that this account cannot see: "no rule was found" is then no answer."""
    from sqlalchemy import text

    if backend not in _MAY_SEE or not _knows_rules(conn, backend):
        return False
    try:
        with conn.begin_nested():
            return not conn.execute(text(_MAY_SEE[backend])).scalar()
    except Exception:
        return True


def names(tables, most: int = 10) -> str:
    """a, b and 3 more"""
    shown = sorted(tables)
    more = len(shown) - most
    return ", ".join(shown[:most]) + (f" and {more} more" if more > 0 else "")


def hidden_rows(tables) -> str:
    """Why nothing may pass that depends on the rows of these tables."""
    one = len(tables) == 1
    return (
        f"Only a part of {names(tables)} was read: {'a row rule' if one else 'row rules'} (row level security) of the "
        "database can hide rows from this account"
    )


def not_whole(part, refused) -> str:
    """The tables that were read only in part or not at all, in one sentence."""
    said = [hidden_rows(part)] if part else []
    if refused:
        said.append(f"{names(refused)} could not be read")
    return ". ".join(said)


HOW = (
    "Give the account the right to read all rows (PostgreSQL: BYPASSRLS, Oracle: EXEMPT ACCESS POLICY) and scan again."
)
