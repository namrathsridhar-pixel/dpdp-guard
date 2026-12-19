"""Database scanner (Step 17): find personal data in a database safely.

Design (docs/strategy/database-scan-performance.md):
  pass 1  metadata   - tables and columns from the catalogue (no row reads)
  pass 2  statistics - row-count estimates from the catalogue (no COUNT(*) on big tables)
  pass 3  sample     - mode limits with optional lower DPDP_DB_SAMPLE_ROWS cap
  pass 4  aggregate  - counts per category; no sample values are kept

Safety: read-only session, statement and lock timeouts, a table budget and a time budget,
low concurrency, and a stop flag. Raw values never leave this module; only masked examples do.
"""
from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .. import rulepack
from ..points import digest

from ..validators import find_identifiers
from .repo import Classifier

SAMPLE_ROWS = int(os.environ.get("DPDP_DB_SAMPLE_ROWS", "100"))
MAX_VALUES = 100  # per column
MAX_TABLES = int(os.environ.get("DPDP_DB_MAX_TABLES", "500"))
TIME_BUDGET_S = int(os.environ.get("DPDP_DB_TIME_BUDGET", "600"))
STATEMENT_TIMEOUT_MS = 5000
LOCK_TIMEOUT_MS = 1000
CONCURRENCY = 2
SYSTEM_SCHEMAS = {"information_schema", "pg_catalog", "pg_toast", "mysql", "performance_schema", "sys"}
LOG_WORDS = ("log", "audit", "event", "history", "trace")
TIME_WORDS = ("created", "updated", "modified", "timestamp", "_at", "date", "time", "expires", "retention", "deleted")
CONSENT_WORDS = ("consent",)  # a guardian's name is not a consent record
ENCRYPTED_HINTS = ("enc", "encrypted", "hash", "hashed", "cipher", "token", "masked", "digest")


def safe_label(url: str) -> str:
    """Connection label with no user name or password, e.g. 'postgresql://db.internal:5432/shop'."""
    from sqlalchemy.engine import make_url
    u = make_url(url)
    host = f"{u.host}:{u.port}" if u.host and u.port else (u.host or "")
    drv = u.get_backend_name()
    if drv == "sqlite":
        return f"sqlite:///{os.path.basename(u.database or '')}"
    return f"{drv}://{host}/{u.database or ''}"


def _engine(url: str):
    from sqlalchemy import create_engine, event
    from sqlalchemy.engine import make_url
    u = make_url(url)
    backend = u.get_backend_name()
    if backend == "sqlite":
        path = u.database or ""
        if not path or path == ":memory:" or not os.path.exists(path):
            raise ValueError("SQLite file not found")
        eng = create_engine(f"sqlite:///file:{path}?mode=ro&uri=true", pool_size=CONCURRENCY)
    elif backend == "postgresql":
        if u.drivername == "postgresql":
            u = u.set(drivername="postgresql+pg8000")
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True)

        @event.listens_for(eng, "connect")
        def _pg(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            cur.execute(f"SET statement_timeout = {STATEMENT_TIMEOUT_MS}")
            cur.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
            cur.execute("SET application_name = 'dpdp-guard'")
            cur.close()
            dbapi_conn.commit()
    elif backend in ("mysql", "mariadb"):
        if u.drivername in ("mysql", "mariadb"):
            u = u.set(drivername="mysql+pymysql")
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True)

        @event.listens_for(eng, "connect")
        def _my(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute(f"SET SESSION max_execution_time = {STATEMENT_TIMEOUT_MS}")
            cur.execute(f"SET SESSION innodb_lock_wait_timeout = {max(1, LOCK_TIMEOUT_MS // 1000)}")
            cur.close()
    else:
        raise ValueError(f"Unsupported database type: {backend}. Supported: PostgreSQL, MySQL/MariaDB, SQLite")
    return eng, backend


def _row_estimates(conn, backend, insp, tables):
    """Pass 2: row counts from catalogue statistics, never COUNT(*) on large tables."""
    from sqlalchemy import text
    est = {}
    try:
        if backend == "postgresql":
            for s, t, n in conn.execute(text(
                    "SELECT n.nspname, c.relname, c.reltuples::bigint FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p')")):
                est[(s, t)] = max(int(n), 0)
        elif backend in ("mysql", "mariadb"):
            for s, t, n in conn.execute(text(
                    "SELECT table_schema, table_name, table_rows FROM information_schema.tables "
                    "WHERE table_type='BASE TABLE'")):
                est[(s, t)] = int(n or 0)
        else:
            for s, t in tables:  # SQLite files are local and small enough for a bounded count
                q = f"SELECT COUNT(*) FROM (SELECT 1 FROM {conn.dialect.identifier_preparer.quote(t)} LIMIT 1000001)"
                est[(s, t)] = int(conn.execute(text(q)).scalar() or 0)
    except Exception:
        pass
    return est


def _sample_sql(backend, schema, table, cols, est_rows, q, rows=None, spread=False):
    """Bounded read: no ORDER BY RANDOM(). PostgreSQL uses TABLESAMPLE on large tables; Deep mode on SQLite spreads the
    sample across the table by rowid stride instead of reading only the first rows."""
    rows = rows or SAMPLE_ROWS
    sel = ", ".join(q(c) for c in cols)
    fq = f"{q(schema)}.{q(table)}" if schema else q(table)
    if backend == "sqlite" and spread and est_rows > rows * 10:
        return f"SELECT {sel} FROM {fq} WHERE rowid % {max(2, est_rows // rows)} = 0 LIMIT {rows}"
    if backend == "postgresql" and est_rows > rows * 100:
        # SYSTEM samples whole pages: ask for ~20x the rows needed so small tables never return an empty sample
        pct = max(0.0001, min(100.0, rows * 20 * 100.0 / est_rows))
        return f"SELECT {sel} FROM {fq} TABLESAMPLE SYSTEM ({pct:.4f}) LIMIT {rows}"
    return f"SELECT {sel} FROM {fq} LIMIT {rows}"


CREDENTIAL_NAME = re.compile(r"(passw|passwd|pwd|secret|token|otp|pin$|^pin|api_?key|private_?key|salt|hash)", re.I)


BUSINESS_ID = re.compile(r"(employee|emp_|staff|order|invoice|ref|sku|txn|transaction|ticket|tracking|serial|batch|"
                         r"voucher|coupon|booking|shipment|receipt)", re.I)
CATEGORY_WORDS = {"AADHAAR": ("aadhaar", "aadhar", "uid"), "PHONE": ("phone", "mobile", "contact", "msisdn", "whatsapp"),
                  "PAN": ("pan",), "CARD": ("card",), "PASSPORT": ("passport",), "VOTER_ID": ("voter", "epic")}


def column_supports(column: str, category: str, value: str = "", match: str = "") -> bool:
    """Column context (owner brief §5): a bare number in a business-identifier column (employee_id, order_number, ...)
    is that business identifier, not a government ID, phone or card, unless the column name names the category.
    Values that carry their own context ("Card 4111 ...") are still inspected."""
    name = (column or "").lower()
    if not BUSINESS_ID.search(name) or any(w in name for w in CATEGORY_WORDS.get(category, ())):
        return True
    bare = re.sub(r"[\s-]", "", value or "") == re.sub(r"[\s-]", "", match or "")
    return not bare


def is_credential(column: str) -> bool:
    return bool(CREDENTIAL_NAME.search(column or ""))


def scan_database(url: str, progress=lambda m: None, stop: threading.Event | None = None,
                  max_values: int = MAX_VALUES, max_cells: int | None = None, time_budget_s: int | None = None) -> dict:
    """max_values 0 is Quick mode: schema and metadata only, no row value is read (spec DB-02, T10)."""
    from sqlalchemy import inspect, text
    stop = stop or threading.Event()
    t0 = time.monotonic()
    errors, signals = [], []
    clf = Classifier(rulepack.load()["pii"])
    meta = rulepack.load()["pii"]["categories"]
    progress("Connecting to database")
    eng, backend = _engine(url)
    label = safe_label(url)
    try:
        with eng.connect() as conn:
            progress("Reading database structure")
            insp = inspect(conn)
            schemas = [None] if backend == "sqlite" else [s for s in insp.get_schema_names() if s not in SYSTEM_SCHEMAS]
            tables = []
            for s in schemas:
                for t in insp.get_table_names(schema=s):
                    tables.append((s, t))
            skipped_tables = max(0, len(tables) - MAX_TABLES)
            tables = tables[:MAX_TABLES]
            cols, links = {}, {}
            for s, t in tables:
                try:
                    cols[(s, t)] = [(c["name"], str(c["type"])) for c in insp.get_columns(t, schema=s)]
                except Exception as e:
                    errors.append(f"Could not read columns of {t}: {type(e).__name__}")
            # Foreign keys are schema evidence, never proof of identity or a violation.
            for schema, table in cols:
                try:
                    keys = insp.get_foreign_keys(table, schema=schema)
                except Exception:
                    continue
                for fk in keys:
                    parent = (fk.get("referred_schema") or schema, fk.get("referred_table"))
                    if any(clf.classify(col) in {"NAME", "EMAIL", "PHONE", "AADHAAR", "PAN"}
                           for col, _ in cols.get(parent, [])):
                        for col in fk["constrained_columns"]:
                            links[(schema, table, col)] = ".".join(filter(None, parent))
            est = _row_estimates(conn, backend, insp, tables) if max_values else {}
        q = eng.dialect.identifier_preparer.quote

        progress("Sampling columns" if max_values else "Reading metadata only (Quick mode)")

        counts = {}
        budget_s = min(TIME_BUDGET_S, time_budget_s) if time_budget_s else TIME_BUDGET_S
        cells = {"used": 0, "capped": False}

        reserve = threading.Lock()
        row_cap = max(1, int(os.getenv("DPDP_DB_SAMPLE_ROWS", str(max_values))))
        def sample(key):
            s, t = key
            if not max_values:
                return key, {}, "metadata"
            if max_cells is not None and cells["used"] >= max_cells:
                cells["capped"] = True
                return key, {}, "cells"
            if stop.is_set() or time.monotonic() - t0 > budget_s:
                return key, None, "budget"
            cl = cols.get(key) or []
            text_cols = [c for c, ty in cl if any(w in ty.upper() for w in ("CHAR", "TEXT", "CLOB", "STRING", "JSON", "NUMERIC", "BIGINT", "INT"))
                         and not is_credential(c)]  # never read password, token or secret values (spec DB-02)
            if not text_cols:
                return key, {}, None
            # Reserve before SELECT, including NULLs. No second fetch outside the budget.
            nrows = min(row_cap, max_values)
            with reserve:
                if max_cells is not None:
                    remaining = max_cells - cells["used"]
                    if remaining < nrows * len(text_cols):
                        cells["capped"] = True
                        text_cols = text_cols[:remaining]
                        if not text_cols:
                            return key, {}, "cells"
                        nrows = remaining // len(text_cols)
                cells["used"] += nrows * len(text_cols)
            try:
                with eng.connect() as c2:
                    rows = c2.execute(text(_sample_sql(backend, s, t, text_cols, est.get(key, 0), q, nrows,
                                                       spread=max_values > MAX_VALUES))).fetchall()
                with reserve:
                    cells["used"] -= (nrows - len(rows)) * len(text_cols)
            except Exception as e:
                return key, None, type(e).__name__
            found = {}
            counts[key] = 0
            for i, col in enumerate(text_cols):
                vals = [str(r[i]) for r in rows[:max_values] if r[i] is not None]
                counts[key] += len(vals)
                hits, inventory = {}, {}
                for v in vals:
                    if stop.is_set() or time.monotonic() - t0 > budget_s:
                        return key, None, "budget"
                    seen = set()
                    for cat, raw in find_identifiers(v[:4096], include_mask_only=True):
                        if cat in seen or not column_supports(col, cat, v, raw):
                            continue
                        seen.add(cat)
                        if cat in {"EMAIL", "GSTIN", "VEHICLE_REG"}:
                            inventory[cat] = inventory.get(cat, 0) + 1
                        else:
                            hit = hits.setdefault(cat, {"count": 0, "example": ""})
                            hit["count"] += 1
                found[col] = {"sampled": len(vals), "hits": hits, "inventory": inventory}
            return key, found, None

        with ThreadPoolExecutor(max_workers=1 if backend == "sqlite" else CONCURRENCY) as ex:
            sampled = dict((k, (f, err)) for k, f, err in ex.map(sample, tables))
    finally:
        eng.dispose()

    progress("Checking database findings")
    inv_tables, pii_cols, budget_hit = [], 0, False
    for key in tables:
        s, t = key
        name = f"{s}.{t}" if s else t
        found, err = sampled.get(key, ({}, None))
        if err == "budget":
            budget_hit = True
        elif err in ("metadata", "cells"):
            pass  # the mode's advertised scope: recorded in stats, not an error
        elif err:
            errors.append(f"Could not sample {name}: {err}")
        cl = cols.get(key, [])
        lower = [c.lower() for c, _ in cl]
        by_name = {c: clf.classify(c) for c, _ in cl}
        columns = []
        for c, ty in cl:
            cat_n = by_name.get(c)
            vh = (found or {}).get(c, {}).get("hits", {})
            related = links.get((s, t, c))
            extra = (found or {}).get(c, {}).get("inventory", {})
            if not cat_n and not vh and not related and not extra:
                continue
            protected = any(h in c.lower().split("_") or c.lower().endswith(h) for h in ENCRYPTED_HINTS)
            columns.append({"name": c, "type": ty, "related": related, "observed": extra, "category": cat_n, "label": meta.get(cat_n, {}).get("label") if cat_n else None,
                            "sensitive": bool(cat_n and meta[cat_n].get("sensitive")),
                            "child": bool(cat_n and meta[cat_n].get("child")),
                            "values": {k: {"count": v["count"], "example": v["example"]} for k, v in vh.items()},
                            "sampled": (found or {}).get(c, {}).get("sampled", 0), "protected": protected})
        if not columns:
            continue
        pii_cols += len(columns)
        rows = est.get(key, 0)
        inv_tables.append({"name": name, "rows_estimate": rows, "columns": columns})
        where = {"file": f"{label}/{name}", "table": name}
        if not any(c["category"] or c["values"] for c in columns):
            continue  # inventory-only additions never create retention or exposure findings
        # Rule: identifiers stored readable (values validated in the sample)
        for col in columns:
            for cat, v in col["values"].items():
                if v["count"]:  # a column name cannot outweigh observed readable values
                    signals.append({"rule_id": "DB-SEC-001", "evidence": {**where, "column": col["name"],
                                    "snippet": f"{col['name']}: {v['count']} of {col['sampled']} sampled values look like a valid {meta.get(cat, {}).get('label', cat.title())}",
                                    "categories": [cat]}})
        # Rule: sensitive-by-name column, no protection hint, but no readable value was confirmed
        for col in columns:
            if col["sensitive"] and not col["values"] and not col["protected"] and col["category"] != "CREDENTIAL":
                signals.append({"rule_id": "DB-SEC-002", "evidence": {**where, "column": col["name"],
                                "snippet": f"{col['name']} ({col['label']}) needs review. The column name cannot establish protection", "categories": [col["category"]]}})
            if col["category"] == "CREDENTIAL" and not col["protected"]:
                signals.append({"rule_id": "DB-SEC-002", "evidence": {**where, "column": col["name"],
                                "snippet": f"{col['name']} may contain credentials. Values were not inspected", "categories": ["CREDENTIAL"]}})
        # Rule: personal data in log-like tables
        if any(w in t.lower() for w in LOG_WORDS) and any(col["values"] for col in columns):
            signals.append({"rule_id": "DB-SEC-003", "evidence": {**where,
                            "snippet": f"Log-like table {name} holds readable personal identifiers", "categories": sorted({k for col in columns for k in col["values"]})}})
        # Rule: no timestamp -> retention and erasure cannot be applied
        dob_cols = {col["name"].lower() for col in columns if col["category"] == "DOB"}
        if not any(any(w in c for w in TIME_WORDS) for c in lower if c not in dob_cols and "birth" not in c):
            signals.append({"rule_id": "DB-RET-001", "evidence": {**where,
                            "snippet": f"{name} has personal data indicators but no recognised retention timestamp", "categories": sorted({col['category'] for col in columns if col['category']})}})
        # Rule: child data without a consent / guardian marker in the same table
        if any(col["child"] for col in columns) and not any(any(w in c for w in CONSENT_WORDS) for c in lower):
            signals.append({"rule_id": "DB-CHD-001", "evidence": {**where,
                            "snippet": f"{name} has a child-related field but no recognised consent column here", "categories": ["CHILD"]}})
    # Inventory only
    for tb in inv_tables:
        signals.append({"rule_id": "DB-INV-001", "evidence": {"file": f"{label}/{tb['name']}", "table": tb["name"],
                        "snippet": f"{tb['name']}: {len(tb['columns'])} personal-data columns, about {tb['rows_estimate']:,} rows",
                        "categories": sorted({c['category'] or next(iter(c['values']), '') for c in tb['columns']})}})
    if budget_hit:
        errors.append("Stopped by user; some tables were not sampled" if stop.is_set()
                      else f"Time budget of {budget_s}s reached; some tables were not sampled")
    if skipped_tables:
        errors.append(f"Table budget reached: {skipped_tables} tables were not scanned (limit {MAX_TABLES})")
    elapsed = round(time.monotonic() - t0, 2)
    executed = {}
    if sum(counts.values()) and not errors and not cells["capped"]:  # a bounded sample: "no matches in N inspected values", never "safe"
        executed["DB-SEC-001"] = f"No validated identifiers in {sum(counts.values())} sampled values"
        logs = sum(n for (_, t), n in counts.items() if any(w in t.lower() for w in LOG_WORDS))
        if logs:
            executed["DB-SEC-003"] = f"No validated identifiers in {logs} log-table values"
    return {
        "executed": executed, "signals": signals, "errors": errors,
        "skipped": set() if max_values else {"DB-SEC-001", "DB-SEC-003"},
        "inventory": {"label": label, "backend": backend, "tables": inv_tables},
        "stats": {"mode_values_per_column": max_values, "sampling": "metadata only" if not max_values else
                  "bounded sample", "cells_limit": max_cells, "cells_capped": cells["capped"],
                  "scope_hash": digest(["bounded-v2", row_cap, max_values, max_cells, sorted((s or "", t, cols.get((s, t), [])) for s, t in tables)]),
                  "values_sampled": sum(counts.values()), "tables_scanned": len(tables), "tables_with_personal_data": len(inv_tables),
                  "personal_data_columns": pii_cols, "seconds": elapsed, "complete": not errors},
    }
