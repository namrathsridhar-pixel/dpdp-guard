# DPDP Guard: handoff

The first section is the current state. Earlier handovers follow, newest first, kept as history: names and screens in
them may have changed since (for example "Owner" is now "Administrator", "Public check" is now "External check").

## Handover: files as a source (built on `feat/file-source`, not in `main` yet)

The scanner (`scanners/files.py`) came first, on `feat/file-source`, and was not changed here. This branch puts it into the app.

| Part | Where |
|---|---|
| Which folders may be read, how much may be uploaded, the files of an upload | `file_source.py`, `jobs.hold`, `/scan/files` in `app.py` |
| Limits of each mode: those of a database | `modes.files` |
| What was read, the words for files, the place in a file, the second look | `places_files.py`, `ui_copy.json` under `files`, `places.yaml` under `files`, `templates/_files_read.html` |
| Tests | `tests/integration/test_files_source.py`, `test_files_screens.py`, `tests/unit/test_file_source.py`, `tests/e2e/test_files_browser.py` |

Rules for the next change:
- Inside a report a files scan stays under `inventory["database"]`, so every screen of a database works. "files" is the kind of
  the source and of the scan row; a label that begins with `files:///` or `upload:///` says which one it was.
- The browser never sends a path, only the key of a folder on the list, and the list is read again before every scan.
- An upload is never written to a disk. Whoever takes it from `jobs` closes it, also after an error.
- `places_files.overview(report)["missed"]` is the one answer to "was something not read?". No screen may say that nothing was
  found while it is true. A new note of the scanner counts as "not read" until it is named in `HARMLESS` or `APART`, and a new
  reason needs words in `ui_copy.json` (a test asks for them).
- `places_files.judge` says "fixed" only when the same file and sheet were read to the end.

### Decisions for the owner
1. Which folders go on the list: `DPDP_FILE_FOLDERS`. Everyone who may add sources can then scan them.
2. An uploaded file cannot be scanned again, because it is not kept. That is on purpose.

## Handover: the scan record, branch `feat/scan-record` (in `main` since 22 Dec 2026)

`record.py` writes one entry per scan (`scan_record`, `INSERT OR IGNORE`: never changed) and works out the life of each gap
from the entries; nothing about a gap is stored. `record._closes` is the one rule for calling something fixed. Entries hold
check names, results, counts and up to three places. A reviewer's decision is shown beside the record, never in it. Policy
answers are not in it: they have their own history (`policy_history`).

## Handover: simple screens, branches `fix/website-policy-reading` and `feat/simple-screens`

In `main` since 22 Dec 2026, merged with the owner's approval. `feat/simple-screens` holds both. The full list is at the top
of `CHANGELOG.md`.

Open: the demo server ("Load demo") was tested on Linux; the owner tries it on Windows. The mapping to the law and the
wording to copy have not been read by counsel. Next step for accuracy: 10 to 15 real Indian websites checked by hand.

| Part | Where |
|---|---|
| Plain words for every check, and the questions on the start screen | `plain.yaml` (a test requires an entry for every counted check) |
| Summary and finding pages | `findings.py`, `templates/_summary.html`, `templates/finding.html`, `/scan/{id}/finding/{rule}` |
| What to check | `scope.py`, column `scans.left_out`, `meta.left_out` in the report |
| Load demo on the Database tab | `demo_db.py`, `/demo/database`; the real server run is `tests/e2e/test_demo_database_server.py` (skipped as root) |
| Page pictures | `Collector._take` and `PREPARE_PICTURE_JS` in `scanners/website.py`, table `page_pictures`, `/scan/{id}/picture/{key}` |

Rules for the next change: `findings.py` never judges, it only words what the checks decided; a Needs review result uses
the `maybe` or `by` words, never a clear failure; a picture is taken only after `_prepare` succeeded, and never enters
the report dictionary.

### Decisions for the owner
1. An earlier security decision kept screenshots off. Masked pictures of public pages are now on by default. Names and
   faces that a site itself publishes are not masked. Set `DPDP_PAGE_PICTURES=0` where that is not wanted.
2. The wording to copy in `plain.yaml` is a draft. Have counsel read it once.

## Handover: personal-data detection, branch `feat/pii-complete` (in `main` since 22 Dec 2026)

Built from `DPDP-PII-detection-brief.md`, parts A to G and I, one commit each. Part H (optional local AI) is not built: it
needs the owner's approval for a model download. The full list is in `CHANGELOG.md` under Unreleased.

| Part | What | Where |
|---|---|---|
| A | Each column is judged by the protection its type needs (tiers A, B, C) and the kind of table it is in | `protection.py`, `dictionaries/protection.yaml` |
| B | A type may fail a check only after its look-alikes gave no false alarm | `bench/entity_corpus.py`, `identifiers.proven` in `code_patterns.yaml` |
| C | Hindi names, birth dates, bank accounts, names in text, the organisation's own types | `datatypes.py`, `gazetteer.py`, `dictionaries/columns.yaml` |
| D | Links to a person (up to 3), column statistics, identifying combinations | `scanners/linkage.py` |
| E | Random samples, exact counts by the database, JSON fields, stored files | `scanners/sampling.py`, `scanners/jsonwalk.py` |
| F | Rows to fix: primary keys, encrypted, 30 days, from In-depth scans of an organisation source only; `DPDP_ROW_LOCATORS=0` turns it off | `storage.locators_wanted` (the one rule), `scanners/rowlocators.py`, `/scan/{id}/fix-list.csv` |
| G | The same list of types for code and website forms | `datatypes.CodeClassifier`, `datatypes.field_type` |
| I | Coverage box, how each type is found, DPDP controls table | `report.coverage_box`, `datatypes.catalogue` |

Rules for the next change: a type goes into `identifiers.proven` only with 50 or more look-alikes at 0 false alarms over
several random sets; row locators never enter the report dictionary; `found_by` in `protection.yaml` is what the page, the
report and the documentation say, so change it with the recogniser.

`main` (v5 forms and docs, `3b5a4d8`) was merged into this branch on 22 Dec 2026. The protection settings are now step 8 of the Policy profile
questionnaire, "Protection by data type" (`policy._protection_step`): the types, defaults and choices come from the rule
pack, answers are stored as `tier_<TYPE>`, and only choices stricter than the default are kept.

### Decisions and checks for the owner
1. UIDAI's site could not be opened from the build machine, so nothing cites UIDAI. Someone should read its rules on storing
   Aadhaar numbers before a citation is added.
2. A hashed Aadhaar number gives Needs review, not Passed: 12 digits are few enough to guess back from a plain hash.
3. The tiers are this product's reading of "appropriate" in Rule 6(1)(a). Have counsel confirm them.
4. Windows: the full tests, ruff, mypy and the app were not run on the laptop. Use the regression prompt in the brief.

## Handover: 2026-12-22, product v4 and v5 on `main`

`main` has v4 (`1195721`) and v5 (`8ddec04`), both merged with the owner's approval after the full suite passed (535
tests). What the product is today is in the [README](README.md) and [docs/user/guide.md](docs/user/guide.md); how each
scan works stage by stage is in [docs/user/how-it-works.md](docs/user/how-it-works.md); the decisions are in
[specs/12-v5.md](specs/12-v5.md).

### Where things are
| Item | Where |
|---|---|
| Organisation source or External check (New scan tick box, labels everywhere) | `app.py` `start`, `_save_typed_source`, `_launch_saved`; `index.html`; `report.html` |
| Policy profile questionnaire: 12 steps, 66 questions, checks POL-001 to POL-015 | `policy.py` `STEPS`, `answers`, `answered`, `step_state`, `checks`; `policy.html` |
| Guided data register and four-step Add data type | `register.html`, `register.py` |
| Load demo data (top-right) and the two scenarios | `_demo_data.html`, `scenarios.py` (`POLICY`, `REGISTER`, `load`), `demo.py` (`POLICY`) |
| DPDP readiness page | `app.py` `readiness_page`, `_readiness`; `readiness.html` |
| DPDP controls, linked to questionnaire steps | `app.py` `controls`, `controls.html`, `coverage.py` |
| Areas counted out of the areas a scan tests | `criteria.py`, `dashboard.py`, `_verdict.html`, `_criteria.html` |
| Live scan page | `app.py` `ACTIVITY`, `/scan/{id}/status`; `progress.html` |
| Detection (Presidio, Indian recognisers, column context) | `validators.py`, `scanners/database.py` |

### Verified
- Full suite 535 passed; CI type check clean; accuracy benchmark unchanged (1,572 cases, 100% precision, 0 false
  Failed, 0 false passes).
- End to end on a fresh install: both scenarios (positive meets all 10 areas with 12 of 12 questionnaire steps complete;
  negative fails as planted), website, code and database scans, every page and every export.

### In progress elsewhere
- **`feat/pii-complete`**: complete personal-data detection. It has brought in the latest `main` and moved its protection
  settings into a questionnaire step (see the section above). It asks the owner before merging.

### Not done / next (priority order)
1. Merge or close the Dependabot pull requests (#9 to #16), each after the full suite.
2. SQL Server and MongoDB scanners; a note on BigQuery and Snowflake.
3. Windows verification of v5 on the owner's laptop (`start-local.ps1 -Reset`, both scenarios).
4. Screen walk at 1280 and 768 pixels wide.
5. Bot-challenge pages counted as a one-page scan (see the 2026-12-20 handover).

### Decisions waiting for the owner
1. A readable phone number in an application table fails on `main` as critical. `feat/pii-complete` builds the protection
   tiers of the owner's brief (readable allowed in application tables, failed in logs), so this is decided by merging it.
2. Legal review of the duty mapping by a DPDP lawyer (status "text-verified").

### Warnings
- Organisations that have not answered the questionnaire now see more areas as Needs review (POL-008 to POL-015).
- Run `start-local.ps1 -Reset` once after updating, so the demo picks up the new source names and answers.

## Handover: v3, branch `feat/simplify-v3` (merged into `main` as `536db65`)

A simpler app for one person on a laptop. The full list is in `CHANGELOG.md` under Product v3. In short:

| Item | Where | Setting to switch back |
|---|---|---|
| One full-access Owner and no sign-in screen in local mode | `app.SINGLE_USER` | `DPDP_SINGLE_USER=0` |
| Menu without Products, Learn pages (Glossary, How we test, What we check) and Users; hidden pages return 404 | `app.SHOW` | `DPDP_SHOW_PRODUCTS`, `DPDP_SHOW_LEARN`, `DPDP_SHOW_USERS` = `1` |
| Scans home and History list | `dashboard.py`, `history.html` | none |
| Quick 45 s and In-depth 2 minutes for websites and code; Partial with the reason when the limit is reached | `modes.py`, `scanners/website.py`, `scanners/repo.py`, `scanners/repo_worker.py` | none |
| No score: 10 areas with a state and reason, issues to fix, clear results, release gate; no score fields in JSON, SARIF or PR summary | `criteria.area_state`, `report.without_score`, `_verdict.html`, `_criteria.html` | `DPDP_SHOW_SCORE=1` |
| Database findings: what, where (database, table.column), how much (counts), why; "Personal data found" table; no example value stored | `scanners/database.py` `explain`, `personal_data_found` | none |
| Data register and Policy profile start empty; "Load demo data" asks first and never overwrites without a second confirmation | `demo.load_demo_data`, `_demo_data.html` | `demo seed --demo-data` |

`points.py` still decides each check's state and the release gate; only the score display is hidden. The scanner
detection rules and the rule pack are unchanged.

## Handover: 2026-12-20, owner's Windows laptop

Branch `feat/product-v2`, pushed, then merged into `main` with a normal merge (owner approval, 20 Dec 2026; no PR).
This session ran **on the owner's laptop**
(`C:\Users\Namrath HS\Desktop\DPDP\dpdp-guard\dpdp-guard`), in a real headed Chromium. Phase 4 results are in
`docs/dev/verification.md` §2; the real-world scans are in `docs/dev/real-world-validation.md`.

### Done this session
| Item | Where |
|---|---|
| Phase 4 laptop verification: every step run in the browser, `remediation.sql` included | `docs/dev/verification.md` §2 |
| Fix: a report compared itself with a scan in another mode of the same address ("Not comparable"); the baseline is now the same mode and, for a saved source, its own runs | `storage.previous_scan` |
| Fix: links that start a file download (`.chm`, `.zip`, …) no longer count as failed page loads | `scanners/website.py` |
| Fix: repository locations use forward slashes relative to the repo (Windows `app\models.py` broke GitHub links; Gitleaks paths kept the user's folder) | `scanners/repo.py` `_rel` |
| Fix: saving a database source's Settings no longer erases its confirmed consent links | `app.py` `SOURCE_SETTINGS_KEPT` |
| Fix: an expired or out-of-scope GitHub token made public repositories fail as "Repository not found": the clone is retried without the token, with a note | `scanners/repo.py` `scan_repo` |
| Test and sample data: matches in tests, mocks, fixtures, examples and docs are never Confirmed or Failed; listed as Needs review under "Test and sample data", not scored; Gitleaks hits there say "example key" | `repo.is_sample`, `engine.evaluate` `sample_findings`, `_score.html`, findings CSV |
| Library or SDK detection: no route framework plus a package manifest or a client name. CODE-CON-*, CODE-DPR-*, CODE-RET-001 become Not applicable with the reason shown ("Does not apply here") | `repo.repo_kind`, `_criteria.html`, report "Repository type" |
| Fewer than half the checks decided: the headline is "Provisional" and the range (report, board PDF, home table), never one big number | `points.explain` `range_only`/`headline`, `_verdict.html`, `_board.html`, `index.html` |
| Every Needs review shows "Why it needs review" (one line per rule in `ui_copy.json` `review_reason`; also a CSV column) | `_score.html`, `report.html`, `app.py` |
| Board PDF heading no longer repeats "Not compliant: Not compliant in …" | `_board.html` |
| Benchmark: 12 cases from public-repository patterns (split `realworld`); the old scanner got 5 false Failed and 1 false pass on them, the new one 0 | `bench/corpus.py` `realworld()`, `accuracy.json` (blind kept) |
| Share with viewers (owner decision): Compliance manager and Admin share a finished organisation report, off by default, audited; Viewers see only shared reports, read-only; the demo seed shares the latest repository, database and after-fix website reports | `auth.is_shared`/`can_view_scan`, `POST /scan/{id}/share`, `storage.set_shared`, `report.html`, `index.html`, `products.html`, `demo.py` |
| Public check (owner decision): register and policy checks only on an organisation scan of one of the organisation's own saved sources; any other scan is DPDP rules only and says so in the header. frappe/hrms now reads "Needs decision: no failures found" | `app.own_source`, `app._reviewed`, `points.compute` (`meta.public_check`) |
| "Not compliant" always comes from at least one visible failed check (test over own and public websites, clean and failing, and the sample repository) | `tests/integration/test_sharing.py` |
| Score and verdict never contradict each other: on the organisation's own sources the REG and POL checks count in the Compliance score with their severity weights (also in the stored score); any failed check keeps the grade below A ("Shown as B: N checks failed"). Public checks unchanged | `points.compute`, `points.assess_controls`, `points.explain`, `app.org_checks`, `specs/08-criteria.md`, `tests/integration/test_score_match.py` |
| A typed New scan address of a saved source (same repository URL, or same website host; longest path wins, a tie matches none) is linked to that source and runs as an organisation scan, if the person may run that source. "Matched to saved source: <name>" on the progress page and the report; audited | `app.match_source`, `start`, `progress.html`, `report.html`, `tests/integration/test_score_match.py` |

### Verified
- Laptop, real Chromium: Phase 4 steps (see `docs/dev/verification.md` §2), rescans of razorpay-python, frappe/hrms and
  six websites; every Failed result reviewed by hand (`docs/dev/real-world-validation.md`).
- Tests on Windows: see `docs/dev/verification.md` §4. Three tests were Windows-unsafe and were fixed: a file read
  without `encoding="utf-8"`, a symlink test that now skips when the account cannot create symlinks, and a POSIX
  file-mode check now skipped on Windows.
- `python -m bench.accuracy --publish src/dpdp_guard/accuracy.json`: tuning and held-out unchanged, `realworld`
  12 of 12, blind kept as measured. The harness now tolerates Windows keeping the SQLite file open.

### Not done / next (priority order)
1. **Run history labels** every run of a source "First run"; and the seed's Windows asyncio tracebacks. Small.
2. **Bot-challenge pages**: swiggy.com served a 107-character HTTP 202 challenge that counted as a one-page scan.
   Treat it as a failed page attempt ("blocked by bot protection"). Small.
3. **Container check** of the "Repository not found" fix (no Docker on the laptop). Small.
4. Earlier list below (blind set for syntax-tree signals, SQL Server, MongoDB, BigQuery/Snowflake note, 768 px walk).

### Decisions waiting for the owner
1. A saved database source can only run Standard from the UI; In-depth needs New scan with a typed connection.

(Decided 20 Dec 2026 and built: Share with viewers; Public check for third-party code; register and policy checks in
the score; typed addresses matched to saved sources. See "Done this session".)

### Warnings
- `repo.SAMPLE_DIRS` includes `docs` and `examples`: a real secret committed there is listed under Test and sample
  data (Needs review), not Failed. That is the owner's rule; the reason line tells the reviewer to confirm.
- Library detection needs no route framework **and** (a package manifest or a client-style name). A service that
  publishes a package and has routes stays a service. Frappe `@frappe.whitelist` counts as a route.
- Register and policy checks now count in the score of the organisation's own sources, so every demo score changed
  (Learner portal API 91 · B, after-fix website 83 · C, before-fix website Provisional 55, SQLite copy Provisional 72).
  Every demo source is "Not compliant" until REG-002, POL-005 and POL-006 are fixed, which the DPO walk-through does;
  `docs/user/demo-script.md` is updated.

## Earlier handover: 2026-12-20 11:00 UTC

Branch `feat/product-v2`, pushed. Not merged; no PR. This session ran in the cloud container
(`/home/user/dpdp-guard`), **not** on the owner's laptop: no computer was connected, so Phase 4 is not run.

### Done this session
| Item | Commit |
|---|---|
| 1. Home "Your sources" lists the source name, target underneath | `f230b6c` |
| 2. Demo screens polished at 1280 px (home table, data register, connection page, report) | `219e1b7` |
| 3. Connection form: PostgreSQL, MySQL; SQLite demo copy in demo mode only; SQL Server preview removed | `b708f87` |
| 4. Connection page explains scheduled rescans need `DPDP_SCHEDULES=1` and how to set it (still opt-in) | `cb96e30` |
| 5. CODE-SEC-004 back to Needs review; `syntax.PROMOTED` is empty until a blind test proves a signal | `9152b5d` |
| 6. Full suite: **394 passed** (6 min) | (run on `219e1b7` + demo script) |
| 8. `docs/user/demo-script.md` matches the app (scores, labels, Export menu, schedules note) | `90b65fc` |
| 9. This handover and `docs/dev/verification.md` | this commit |

### Verified
- Tests: 394 passed in the container (20 Dec 2026 10:55 UTC).
- Browser (Chromium in the container, 1280 px): home, report, data register and connection page after the polish;
  screenshots in the session scratchpad `review/v3b/` (outside the repository).
- Laptop: nothing yet.

### Not done / next (priority order)
1. **Laptop verification (Phase 4)**: steps below. Owner. Medium.
2. **Blind set for syntax-tree signals** (needed before any becomes Confirmed): `bench/blind.py`, then
   `syntax.PROMOTED`. Small.
3. **SQL Server scanner** and 4. **MongoDB sampler**: see the earlier handover below. Large each. Not touched.
5. **BigQuery and Snowflake note**: `docs/strategy/bigquery-snowflake.md`. Small.
6. **768 px walk** of the polished screens (1280 px done). Small.

### In progress
None.

### Decisions waiting for the owner
1. Merge `feat/product-v2` into `main`: only after Phase 4 passes.
2. Letter grade A–E next to the score: keep?
3. Schedules stay opt-in (`DPDP_SCHEDULES=1`): confirmed by the owner this session.

### Laptop verification (Phase 4)
Passed: none. Failed: none. **Not run: all.** Run in Windows PowerShell, in
`C:\Users\Namrath HS\Desktop\DPDP\dpdp-guard\dpdp-guard`, one block at a time. Type passwords only into the app.

```bash
git fetch origin
```
```bash
git checkout feat/product-v2
```
```bash
git pull
```
```bash
python -m pip install -e .
```
```bash
python -m playwright install chromium
```
```bash
$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DEMO_SITE="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; dpdp-guard demo seed --reset
```
```bash
& "C:\Users\Namrath HS\pgsql\bin\pg_ctl.exe" -D "C:\Users\Namrath HS\pgsql\data" -o "-p 55432" start
```
```bash
$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DEMO_SITE="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; python -m uvicorn dpdp_guard.app:app
```
In the browser at http://127.0.0.1:8000 (screenshot each):
1. Overview, Products, Policy profile, and a source's run history.
2. Data sources → Run on both demo websites; New scan → one public website.
3. Run on "Learner portal API"; New scan → one public GitHub repository; open a file:line link.
4. "Academy database (PostgreSQL)" → Settings → type the `academy_reader` password → Test connection → Run
   (Standard), then New scan in In-depth.
5. In a second PowerShell window (it asks for the password; do not put it in the command):
```bash
& "C:\Users\Namrath HS\pgsql\bin\psql.exe" -h 127.0.0.1 -p 55432 -U postgres -d academy -f remediation.sql
```
   then Run again and read "What changed since the last scan" and the trend.
6. Data register: Declare an item, import the template CSV, use Declare on a REG-001 finding.
7. Export → PDF, Findings (CSV), Evidence pack; open each.
8. Stop the app, add `$env:DPDP_DEMO_ROLES="1"` to the start command, and sign in as each role.

### Warnings
- `src/dpdp_guard/accuracy.json` keeps the blind result as measured (rule pack 1.10.0); `--publish` preserves it.
- The demo-site exemption (`is_demo_site`) is deliberately narrow. Do not widen it.
- `tests/integration/test_points.py` totals and `tests/unit/test_classification.py` rule counts change with every new check.
- SQL Server and MongoDB scanners: not started; the owner asked that they not be touched this session.
- No unexplained file changes: "changed on disk" notices in this session were this session's own edits, all committed.

---

## Earlier handover: 2026-12-20 10:30 UTC

Branch `feat/product-v2` (pushed; not merged; no PR). The commit that contains this section is listed in the
latest `git log`; it also adds syntax-tree analysis and the speed test (item 12 below).

### Done this session
| # | Item | Commit |
|---|---|---|
| 1 | Research (`specs/10-research.md`) and plan (`specs/11-plan.md`) | `c50e8b6` |
| 2 | Database: use after consent withdrawn (DB-CON-001; Academy 857 rows), retention against the register (DB-RET-002), issued identifiers (DB-INV-002), error tables as logs | `8a27565` |
| 3 | Score grade A–E, cap reason, Provisional range, "How this score works", criterion scores and dates; What we check, How we test, Glossary pages | `da50de2` |
| 4 | Policy profile, register CSV/Excel import, Declare from a finding, source owners and opt-in schedules, diff and trend, Products readiness, demo seed and demo site | `cd686e7`, `28bae9d` |
| 5 | Website checks WEB-CON-007/008, WEB-NOT-013/014; own tracker list extended | `f2b1c60` |
| 6 | Repository PR mode (`--changed-since`), fix examples, board PDF page, findings CSV, home readiness, docs | `eb5b5b2` |
| 7 | Phase 0.1: the three "changed on disk" files were checked: `git diff` empty, all edits were this session's own and already committed; nothing kept or discarded | — |
| 8 | Phase 0.2: blind held-out set (132 cases, 6 new sectors) committed before its single run | `041f710` |
| 9 | How we test: blind and tuning results shown as counts with date and a 95% bound; no "100%" claims anywhere | `29bbc16` |
| 10 | Live findings on the progress page, counters, percentage, time left; in-app notice when a watched scan finishes | `d2e69d4` |
| 11 | Syntax trees (tree-sitter) for JS/TS, Java and Go: logs, weak hashing, routes; data flows field → log / third-party / storage (also Python); new checks CODE-TP-002 and CODE-INV-001; "Data flows in code" table; CODE-SEC-004 promoted to Confirmed only for MD5/SHA-1 applied directly to a password argument (tuning corpus 16 of 16, 0 false; **reverted to Needs review in `9152b5d`**) | `ce50239` |
| 12 | Speed: report with 1,521 findings renders under 1 s (matches capped at 50 per check with "Show all", PDF lists 200), CSV has one row per match including informational findings, PDF completes | `ce50239` |

### Verified
- Full test suite in the cloud container: 392 passed (20 Dec 2026 10:40 UTC), including the tuning benchmark (512 cases) and the blind set check.
- Real Chromium in the container: demo site before/after scans; live progress page (findings list, counters, 46%, time left, no script errors); screenshots of every main screen.
- **Nothing has been verified on the owner's laptop.**

### Not done / next (priority order)
1. **Laptop verification (Phase 4)**: brief §14 steps below. Owner-run or Remote Control. Size: medium.
2. **SQL Server scanner**: four passes via `mssql+pytds` (python-tds, MIT, pure Python); read-only enforced by refusing logins with INSERT/UPDATE/DELETE permission (`HAS_PERMS_BY_NAME`), every read in a rolled-back transaction, `SET LOCK_TIMEOUT 1000`, query timeout; remove "preview" from `sources.html`. Files: `scanners/database.py`, `app.py` (`build_db_url`, `DB_PORTS`, `_test_database`), `templates/_srcform.html`, `sources.html`, tests with `mcr.microsoft.com/mssql/server:2022-latest` (image already pulls in this container). Size: large.
3. **MongoDB sampler**: pymongo (Apache-2.0); `$sample`-bounded reads, `readPreference=secondaryPreferred`, `maxTimeMS`, field inference from sampled documents, same identifier checks and register comparison; tests against `mongo:7` in Docker plus `mongomock` for unit tests. Files: new `scanners/mongo.py`, `report.py` (`run_scan`), `app.py`, `_srcform.html`. Size: large.
4. **BigQuery and Snowflake design note**: `docs/strategy/bigquery-snowflake.md` (metadata via INFORMATION_SCHEMA, TABLESAMPLE / SAMPLE clauses, cost caps, service-account read roles). Size: small.
5. **Schedules explained on the connection page**: say that rescans need `DPDP_SCHEDULES=1` and how to set it. File: `templates/source.html`. Size: small.
6. **Page walk at 1280 and 768 px**: clutter, empty-state guidance, vocabulary; known issue: the home "Your sources" table shows the target instead of the source name. Files: `templates/index.html`, `dashboard.py`, others. Size: medium.
7. **Demo script refresh**: `docs/user/demo-script.md` must match the app after items 2–6 (scores shift with the new checks: re-seed and re-read). Size: small.
8. **Blind set for the new syntax-tree checks**: the current blind set predates them; write a new one before judging them. File: `bench/blind.py`. Size: small.

### In progress
None. No SQL Server or MongoDB code was written; nothing partial is on the branch.

### Decisions waiting for the owner
1. Scheduled rescans stay opt-in (`DPDP_SCHEDULES=1`)? You chose manual-only in iteration 1.
2. Keep the letter grade A–E next to the score?
3. Promotion policy: CODE-SEC-004 became Confirmed on 16 tuning cases (0 false). Accept this threshold, or require a blind measurement first?
4. Merge `feat/product-v2` into `main` once Phase 4 passes?

### Laptop verification (Phase 4)
Passed: none. Failed: none. Not run: all. Run in Windows PowerShell from the repository folder:

```bash
git fetch origin
```
```bash
git checkout feat/product-v2
```
```bash
git pull
```
```bash
python -m pip install -e .
```
```bash
python -m playwright install chromium
```
```bash
$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DEMO_SITE="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; dpdp-guard demo seed --reset
```
```bash
$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DEMO_SITE="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; python -m uvicorn dpdp_guard.app:app
```
```bash
& "C:\Users\Namrath HS\pgsql\bin\pg_ctl.exe" -D "C:\Users\Namrath HS\pgsql\data" -o "-p 55432" start
```
Then in the browser (http://127.0.0.1:8000): (1) home, Products, Policy profile and source history; (2) scan both demo websites and one public website; (3) scan the demo repository and one public GitHub repository, open a file:line link; (4) on "Academy database (PostgreSQL)" add the `academy_reader` password, Test connection, scan Standard then In-depth, run `remediation.sql` in psql, rescan, read "What changed" and the trend; (5) declare data, import the register template CSV, use Declare on a finding; (6) download and open the PDF, CSV and evidence pack; (7) restart with `$env:DPDP_DEMO_ROLES="1"` added and sign in as each role. Report each as pass or fail with a screenshot.

### Warnings
- `src/dpdp_guard/accuracy.json` holds the blind result **as measured** (rule pack 1.10.0, `041f710`). `--publish` keeps it; never recompute or edit it by hand. Write a new blind set before re-measuring.
- The demo-site exemption in `scanners/website.py` (`is_demo_site`, `DPDP_DEMO_SITE`) is deliberately narrow: only `/demo-site/` on the app's own loopback port. Do not widen it.
- Score totals in `tests/integration/test_points.py` and rule counts in `tests/unit/test_classification.py` change whenever a check is added; update them deliberately.
- The full suite takes about 7 minutes (the PDF stress test and the benchmark are the slow parts).
- No unexplained file changes remain.

---

- **Repository:** https://github.com/namrathsridhar-pixel/dpdp-guard
- **Working branch:** `feat/product-v2`, cut from `feat/criteria-report`. Not merged; nothing is pushed to `main`.
- **Brief:** `specs/09-product-v2-brief.md`. Research: `specs/10-research.md`. Plan: `specs/11-plan.md`.
- **Status:** see `docs/dev/verification.md` for the pass/fail table against brief §13 and §14.
- **Owner's setup:** Windows PowerShell, portable PostgreSQL on port 55432 holding the Academy dataset.

## 1. What the product is

A scanner for websites, GitHub repositories and databases, checked against India's DPDP Act 2023 and DPDP Rules
2025. It also checks the organisation's declared policy (data register and policy profile) against both the law
and what the scans find. Every result carries evidence, the Act section and the Rules clause, and the fix. It never
claims certification, never shows penalty amounts and always keeps the disclaimer.

## 2. Run

Windows (PowerShell), from the project folder: updates `main`, installs, and starts the app with fresh demo data.

```bash
.\scripts\start-local.ps1 -Reset -SkipWebsite
```

Linux or macOS:

```bash
python -m pip install -e ".[dev]"
```

```bash
scripts/demo.sh --reset
```

Checks, as CI runs them (`--all` adds the slow tests):

```bash
scripts/check.sh
```

Accuracy report (refresh after changing rules or the corpus; a test checks it is current):

```bash
python -m bench.accuracy --publish src/dpdp_guard/accuracy.json
```

## 3. Settings

Every setting is listed in the [README](README.md#configuration). The ones a demo or test needs:

| Setting | Effect |
|---|---|
| `DPDP_DEMO_SITE=1` | Serves the before/after demo website at `/demo-site/`, allows only that path on the app's own port (`DPDP_DEMO_PORT`, default 8000) through the private-address guard, and enables the demo repository, the sample SQLite databases and the scenarios |
| `DPDP_DB_ALLOWED_HOSTS` | Database hosts the web app may reach |
| `DPDP_SINGLE_USER=0` with `DPDP_DEMO_ROLES=1` | Local sign-in offering each role, instead of one Administrator |
| `DPDP_SCHEDULES=1` | Daily and weekly rescans of saved sources (off by default) |
| `DPDP_ALLOW_PRIVATE=1` | Tests only |

## 4. What v2 added (history; scores and the Products page were hidden in v3)

| Area | Change | Code |
|---|---|---|
| Database | DB-CON-001 use after consent withdrawn (Academy: 857 rows), DB-RET-002 retention against the register, DB-INV-002 issued identifiers (Rule 14(5)); error tables are logs; parental-consent link across tables | `scanners/database.py`, `policy.py` |
| Website | WEB-CON-007 withdrawal as easy as giving (Rule 3(c)(i)), WEB-CON-008 session recording on form pages, WEB-NOT-013 notice at collection, WEB-NOT-014 consent manager mention; own tracker database extended (no NC-licensed lists) | `scanners/website_rules.py`, `rulepack/dictionaries/website*.yaml` |
| Repository | Honest "N of M files scanned"; PR mode `--changed-since`; `summary.md` for a PR comment; fix examples per language | `scanners/repo.py`, `report.py`, `rulepack/fixes.yaml`, `docs/user/examples/github-pr-gate.yml` |
| Score | Grade A–E from the same score; never a bare 0; cap reason; Provisional range; "How this score works" drawer; criterion scores; applies-from dates | `points.explain`, `criteria.py`, `_verdict.html` |
| Vocabulary | One set of terms; glossary page; retired labels kept out by a test | `vocab.py`, `/glossary` |
| Coverage | Every legal requirement mapped to website / repository / database / documents; validator rejects a rule whose duties cite a Rule when it cites none | `coverage.py`, `/what-we-check`, `packcheck.py` |
| Accuracy | Tuning set 440 cases (8 sectors, seen during development): 0 false "Failed" in 127, 9 of 136 problems left to review. Blind set 132 cases (6 new sectors, committed before its single run on 20 Dec 2026): 0 false "Failed" in 66, 0 missed. Shown as counts with a 95% bound, never as "100%" | `bench/`, `/how-we-test` |
| Policy | Policy profile with history; POL-001..007; processors count for REG-003; CSV/Excel import; purpose suggestions; one-click Declare | `policy.py`, `register.py`, `/policy` |
| Sources | Owner, team, product, schedule, confirmed consent links, guided read-only setup SQL, diff since the last scan, trend | `diff.py`, `schedule.py`, `source.html` |
| Readiness | Products page: readiness per product and organisation, top risks, countdown | `products.py`, `/products` |
| UX | Home: readiness, three starts, what changed, onboarding checklist; report: top 3 actions; board PDF page; findings CSV | `index.html`, `_board.html` |
| Demo | `dpdp-guard demo seed`: Academy Learning Platform, people in every role, 2 products, 5 sources, policy, 3 real back-dated scans per demo source | `demo.py`, `demo_site/`, `docs/user/demo-script.md` |

## 5. Rules that must hold

- Never store or log personal values, cookie values, credentials, query strings, raw HTML or raw network bodies.
  Database passwords and tokens are write-only.
- Never claim certification or "100% compliant"; never show penalty amounts; keep the disclaimer.
- Tests use local fixtures only. No model identifiers in code, commits or PRs.
- Do not push to `main`, deploy or open PRs without the owner's approval.

## 6. Open items

The current list is under "Not done / next" in the first section. The SQL Server role SQL is provided; scanning it is
not built yet.
