"""Where to fix: the primary keys of up to 100 rows per problem, so the owner can find the rows without searching.

A key is the only thing read. It never enters the report, JSON, SARIF, PDF, logs or live findings: the caller receives
it through a callback and must store it encrypted. A primary key that is itself personal data is not kept."""

from __future__ import annotations

import time

from . import dialects, sampling

LIMIT = 100
SECONDS = 60  # for the whole scan
NO_KEY = "This table has no primary key, so rows cannot be listed"
PERSONAL_KEY = "The primary key is itself personal data, so it is not saved"
NO_FORMAT = "Rows cannot be listed for this type: it has no fixed format to search for"
NO_TIME = "The database did not answer in time, so rows are not listed"


def collect(eng, backend, q, items: list[dict], keys: dict, is_personal, stop, seconds: float) -> list[dict]:
    """items: {key: (schema, table), table, column, categories, check} for a flagged column, or with sql and params for
    rows found by a join (the processing table is called p). Returns the same facts plus keys, more and note."""
    from sqlalchemy import text

    out, end = [], time.monotonic() + min(seconds, SECONDS)
    for it in items:
        pk = keys.get(it["key"]) or []
        rec = {k: it[k] for k in ("table", "column", "categories", "check")} | {
            "pk": pk,
            "keys": [],
            "more": False,
            "note": "",
        }
        out.append(rec)
        names = [q(c) for c in pk]
        if not pk and backend == "sqlite" and "sql" not in it:
            rec["pk"], names = ["rowid"], ["rowid"]
        if not names:
            rec["note"] = NO_KEY
            continue
        s, t = it["key"]
        table = f"{q(s)}.{q(t)}" if s else q(t)
        cats = [c for c in it["categories"] if sampling.pattern(c)]
        if "sql" not in it and not cats:
            rec["note"] = NO_FORMAT
            continue
        found: dict[tuple, None] = {}
        for cat in cats or [""]:
            left = end - time.monotonic()
            if stop.is_set() or left <= 0:
                rec["note"] = NO_TIME
                break
            conn = eng.connect()
            raw = None
            try:
                if "sql" in it:
                    sel = ", ".join(f"p.{n}" for n in names)
                    sql, params = dialects.limit(backend, it["sql"](f"DISTINCT {sel}"), LIMIT + 1), it["params"]
                else:
                    if backend == "sqlite":
                        raw = conn.connection.driver_connection
                        sampling.register(raw, left)
                    params = {} if backend == "mssql" else {"p": cat if raw else sampling.pattern(cat)}
                    cond = sampling.match_sql(backend, q(it["column"]), cat, params)
                    sql = dialects.limit(backend, f"SELECT {', '.join(names)} FROM {table} WHERE {cond}", LIMIT + 1)
                for row in conn.execute(text(sql), params).fetchall():
                    found[tuple(str(v)[:120] for v in row)] = None
            except Exception:
                rec["note"] = NO_TIME
            finally:
                if raw:
                    raw.set_progress_handler(None, 0)
                conn.close()
        if any(is_personal(name, v) for k in found for name, v in zip(rec["pk"], k, strict=False)):
            rec["note"] = PERSONAL_KEY
            continue
        rec["keys"], rec["more"] = [list(k) for k in list(found)[:LIMIT]], len(found) > LIMIT
    return out
