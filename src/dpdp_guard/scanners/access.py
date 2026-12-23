"""Who can read a table (Rule 6(1)(b): control access to the systems that hold personal data).

Counts only. The names of accounts are often the names of people, so they are counted in memory and never kept: the
result page gives a query that shows them to whoever runs it."""

from __future__ import annotations

_PG = """
SELECT n.nspname, c.relname,
  count(*) FILTER (WHERE r.rolcanlogin AND has_schema_privilege(r.oid, n.oid, 'USAGE')
                     AND has_table_privilege(r.oid, c.oid, 'SELECT')),
  count(*) FILTER (WHERE r.rolcanlogin AND r.rolsuper),
  EXISTS (SELECT 1 FROM aclexplode(c.relacl) a WHERE a.grantee = 0 AND a.privilege_type = 'SELECT')
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace CROSS JOIN pg_roles r
WHERE c.relkind IN ('r', 'p') AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg\\_%'
GROUP BY n.nspname, c.relname, c.relacl"""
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
