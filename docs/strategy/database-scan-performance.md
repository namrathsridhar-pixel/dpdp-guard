# Database scanning at scale: speed, load and safety

Goal: scan databases with **lakhs to crores of rows** (1 lakh = 100,000; 1 crore = 10 million) quickly, **without slowing the customer's production system**, and store our results efficiently. Status: design for Step 17, December 2026.

## 1. Principles

1. **Never read whole tables.** Cost should depend on the number of columns, not rows. Use metadata, database statistics, small random samples and index-friendly aggregate queries.
2. **Do the work inside the database.** Counting and date checks run as SQL aggregates. We fetch numbers, not rows.
3. **Be a polite guest.** Read-only transaction, statement and lock timeouts, low concurrency, a replica when available, no locks that block writers, and a stop button.
4. **Fixed budgets.** Rows per column, time per table, total time and bytes. When a budget runs out, the result says **partial**, never pass.
5. **Incremental by default.** Re-scan only tables whose structure or statistics changed since the last scan.

## 2. The four passes (cheapest first)

| Pass | What it reads | Cost on a 1-crore-row table | What it gives |
|---|---|---|---|
| **1. Metadata** | Catalog: tables, columns, types, comments, indexes, foreign keys, encryption hints (e.g. `bytea`/`varbinary`, `pgcrypto` use), estimated row counts (`pg_class.reltuples`, `information_schema.TABLES.TABLE_ROWS`) | Milliseconds, no table reads | Candidate personal-data columns by name and type; table sizes; links between tables |
| **2. Statistics** (optional) | What the database already keeps: null fraction, distinct count (`pg_stats`; MySQL histograms if present) | Milliseconds | Which columns are empty or unique. Values from statistics are never exported |
| **3. Sample** (opt-in) | A random sample of up to N values (default 100) per candidate column: PostgreSQL `TABLESAMPLE`; MySQL random primary-key ranges. A random sort only up to 20,000 rows (`scanners/sampling.py`) | About 10–100 ms per table; reads a few pages, not the table | Confirms the column really holds Aadhaar, PAN or phone, using Presidio and phonenumbers **inside the agent** |
| **4. Aggregates** (only for confirmed columns) | `COUNT(*) WHERE created_at < now() - <retention>`, `MAX(last_login)`, counts of minors by DOB, clear-text versus encrypted share | Fast when the date column is indexed. Otherwise uses a sample, or the planner's estimate (`EXPLAIN`), marked **estimate** | Retention, dormancy, children and encryption findings, as counts |

Per-column sampling avoids scanning every row: **work grows with the number of columns (hundreds), not rows (crores).**

## 3. Protecting the customer's database

| Control | Setting (default) |
|---|---|
| Connection | Read-only role; a read replica if provided; `SET TRANSACTION READ ONLY` |
| Timeouts | `statement_timeout` 5 s per query; `lock_timeout` 1 s; MySQL `MAX_EXECUTION_TIME` |
| Locks | Only plain `SELECT` (shared read locks). No DDL, no `LOCK TABLE`, no temp tables in the customer schema |
| Concurrency | 2 queries at a time per database (configurable 1–8) |
| Load guard | Pause if the database reports high active sessions or replica lag (checked between tables) |
| Scheduling | Customer-chosen window (e.g. 1–5 am) |
| Budgets | 100 values per column; 30 s per table; 30 min per database; 50 MB transferred |
| Cancellation | The stop button cancels running queries (`pg_cancel_backend` on our own session / `KILL QUERY`) |
| No AI-written SQL | All queries come from fixed, reviewed templates with bound parameters |

## 4. Speed inside our agent

- **Streaming:** server-side cursors and fetch in batches (`yield_per` in SQLAlchemy), so memory stays flat whatever the table size.
- **Parallelism:** tables are processed in a worker pool (bounded by the concurrency limit). Detection runs in a separate process pool, so CPU work doesn't block reading.
- **Batch detection:** a column's sample is checked as one batch. A column the name and type pass has already ruled out (e.g. `amount numeric`) is skipped.
- **Early stop:** once the sample confirms a column type with enough matches (e.g. 20 of 100 valid Aadhaar checksums), stop sampling that column.
- **Incremental:** remember a fingerprint of each table's structure plus its row-count estimate or modification counter (`pg_stat_user_tables.n_mod_since_analyze`; MySQL `UPDATE_TIME` where available). Unchanged tables reuse the previous result, marked with its date.

## 5. Writing our results fast

| Concern | Design |
|---|---|
| What we store | Counts, column names, categories and masked examples only. **Never raw values.** A few KB per column |
| App database | PostgreSQL in production; bulk writes (`COPY` / `executemany`), not one insert per finding |
| Size over time | Findings partitioned by scan date; old scans summarised and archived by retention policy |
| Reads in the dashboard | Indexes on (tenant, scan, rule) and (tenant, table, column); report summaries precomputed when the scan finishes |
| Many customers | Scans run as background jobs (Celery + Valkey). The web app stays responsive |

## 6. Targets (to prove with benchmarks before release)

Measured on synthetic data: 500 tables, the largest 1 crore rows, Aadhaar, PAN, phone, DOB and timestamps mixed in.

| Measure | Target |
|---|---|
| Metadata pass, 500 tables | under 10 s |
| Full scan (metadata + sampling + aggregates), 500 tables | under 10 min |
| Time per 1-crore-row table | under 5 s (sample + aggregates on indexed columns) |
| Extra load on the source database | under 5% CPU on average; no blocked writer queries |
| Agent memory | under 500 MB, independent of table size |
| Re-scan with no changes | under 1 min |
| Detection quality on labelled fixtures | Precision and recall published per category |

Benchmark set-up: PostgreSQL and MySQL in Docker, a data generator (e.g. Faker, MIT) for 1 lakh / 10 lakh / 1 crore rows, pgbench running alongside to measure the effect on a live workload.

## 7. Honest limits (shown in the report)

- A sample that finds nothing proves nothing about rows outside the sample, so the result is shown as **"not found in sample of N"**, not pass.
- Estimates (planner row counts, sampled aggregates) are labelled **estimate**.
- Columns we could not read (permission denied, timeout) are listed as **not scanned**, with the reason.
