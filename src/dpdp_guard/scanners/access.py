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
