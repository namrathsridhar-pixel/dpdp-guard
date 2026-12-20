# Verification against the v2 brief

Branch `feat/product-v2`. Each row says what was run and what was seen. Nothing is marked "Pass" without being
observed. Screenshots are kept outside the repository (owner's rule); this page lists them.

## 1. Section 13: acceptance criteria (verified in the cloud container)

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Fresh clone + `dpdp-guard demo seed` + app gives a complete demo for six personas, no empty or broken screens | **Pass (container)** | `tests/test_demo_seed.py` seeds into a clean folder and opens every main page and every scan as Full access: all 200, no "TODO", "lorem", retired labels or tracebacks. Manual seed run: about 2 minutes, real scans of every demo source, 3 back-dated scans each |
| 2 | All three scan types run end to end in the UI on the demo sources; results match `docs/demo-script.md`, including Academy "use after withdrawal" | **Pass (container)**, PostgreSQL not run here | Website: real Chromium scans of `/demo-site/before/` (41, trackers before consent, pre-ticked box, notice gaps) and `/after/` (87; only plain HTTP remains). Repository: demo portal v1→v3, 50→99. Database: SQLite demo copy 0→62 after remediation. Academy full dataset (SQLite copy of the release): DB-CON-001 857 rows Failed with a confirmed link and Needs review when auto-detected; 0 after `remediation.sql`; dataset checksum unchanged. The PostgreSQL run is part of §14 |
| 3 | No bare 0 score, unexplained label or placeholder text | **Pass** | The grade letter leads; a 0 shows "E · 0 of N points" with the reason (`tests/test_score_presentation.py`). Retired labels are blocked by `tests/test_v2_pages.py::test_report_uses_one_vocabulary` and the seed test |
| 4 | Accuracy: ≥ 300 labelled cases; precision ≥ 0.97 for Failed, recall ≥ 0.90; per-rule report in the app | **Pass** | Tuning set 440 cases (0 false "Failed" in 127; 9 of 136 problems left to review, none passed). Blind set 132 cases in six new sectors, committed (`041f710`) before a single run on 20 Dec 2026: 0 false "Failed" in 66 (95% bound: below 4.5%), 0 missed in 66. Both shown at `/how-we-test` with split and date |
| 5 | Every rule cites the Act, and a Rule where one applies; the coverage map is complete | **Pass** | The pack validator rejects a rule whose duties cite a Rule when the rule cites none. `/what-we-check` maps all 52 requirements; the declared check type matches the rules (`tests/test_v2_pages.py`) |
| 6 | Full test suite green; new tests for every new check, the policy profile, saved connections, schedules and the seed | **Pass** | See §4 for the final run. New test files: `test_db_v2`, `test_score_presentation`, `test_v2_pages`, `test_policy`, `test_sources_v2`, `test_demo_seed`, `test_exports_v2`, `test_repo_v2`, plus website rule contracts |
| 7 | `specs/10-research.md`, `specs/11-plan.md`, updated HANDOFF and README, screenshots of every main screen | **Pass** | All four documents are on the branch. Screenshots: §5 |

## 2. Section 14: the owner's Windows machine

**Not run (checked again 20 Dec 2026 11:00 UTC: this session runs in the cloud container and no laptop was connected).** This cloud session had no connection to the owner's computer (no Remote Control or computer-use folder
was available), so none of these steps were observed on Windows. Each step below is listed with the exact command;
each must be marked Pass only when seen on the laptop.

| Step | What to do | Status |
|---|---|---|
| 1 | `git fetch origin` then `git checkout feat/product-v2` | Not run |
| 2 | `python -m pip install -e .` | Not run |
| 3 | `$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; $env:DPDP_DEMO_SITE="1"; python -m uvicorn dpdp_guard.app:app` (`DPDP_DEMO_SITE=1` is needed for the demo website) | Not run |
| 4 | In a second terminal with the same variables: `dpdp-guard demo seed --reset`, then open http://127.0.0.1:8000 and check Overview, Products, Policy profile and the source history | Not run |
| 5 | Website: scan the before and after demo sources, plus one real public site; watch progress; read the report | Not run |
| 6 | Repository: scan the demo repository and one public GitHub repository; check that file and line links open the right line | Not run |
| 7 | Database: start PostgreSQL (`pg_ctl.exe -D ..\data -o "-p 55432" start`), add the `academy_reader` password to the saved connection, Test connection, scan in Standard and In-depth, apply `remediation.sql`, rescan, and check What changed and the trend | Not run |
| 8 | Register and policy: declare items, import a CSV, use Declare from a finding, check the report updates | Not run |
| 9 | Exports: board PDF, findings CSV, evidence pack; open each | Not run |
| 10 | Roles: restart with `$env:DPDP_DEMO_ROLES="1"` and sign in as each role | Not run |
| 11 | Screenshots and this table updated with what was seen | Not run |

By the brief's definition of done, the build is **not done** until §14 passes on the laptop.

## 3. Not done or partial (honest list, 20 Dec 2026 10:30 UTC)

| Brief item | Status |
|---|---|
| §14 Windows verification | Not run (see §2 and HANDOFF "Laptop verification") |
| §7 Repository: syntax trees for JS/TS, Java and Go | **Done**: tree-sitter for logs, weak hashing and routes; Python uses `ast` |
| §7 Repository: data flows | **Done**: field → log, third-party SDK or API, and storage, for Python, JS/TS, Java and Go, shown under "Data flows in code" with file:line |
| §11 Live findings, notification on finish | **Done**: previews stream to the progress page; in-app notice on finish |
| §11 1,000+ findings | **Done**: `tests/test_scale.py` (1,521 findings: page under 1 s, CSV one row per match, PDF completes) |
| §7 Database: SQL Server, MongoDB | Not built (next, large each). SQL Server role SQL is in the guided setup, marked preview |
| BigQuery and Snowflake design note | Not written (small) |
| §7 Website: data sent to third parties while typing | Partial: WEB-CON-008 flags session recorders; typing is never simulated |
| §6 Schedules | Opt-in (`DPDP_SCHEDULES=1`); the connection page does not yet explain how to switch it on |
| Page walk at 1280/768 and demo script refresh | Not done after the latest changes |
| Blind measurement of the new syntax-tree checks | Not done: the blind set predates them |

## 4. Final test run (cloud container, 20 Dec 2026 10:40 UTC)

| Run | Result |
|---|---|
| `python -m pytest -q` | **394 passed** (6 min, 20 Dec 2026 10:55 UTC), including the tuning benchmark, the blind-set check, the 1,521-finding speed test, syntax-tree tests and a real Chromium scan of the demo site |
| `dpdp-guard validate-pack` | Rule pack 1.11.0 is valid: 56 rules, 52 duties |
| `python -m bench.accuracy` | Tuning 512 cases: 0 false "Failed" in 127, 9 left to review of 136, 0 leaks. Blind 132 cases (rule pack 1.10.0, 20 Dec 2026): 0 false in 66, 0 missed. CODE-SEC-004 is Needs review again (no blind proof yet) |
| Browser at 1280 px (container) | Home, report, data register and connection page re-checked after the polish (screenshots outside the repository) |
| `dpdp-guard demo seed` (clean folder) | Completed in about 2 minutes; 12 back-dated real scans |

## 5. Screenshots (outside the repository)

Saved in the session scratchpad `review/v2/` at 1280 px and 768 px: Overview, Products, a database report (verdict
band, How this score works, top actions, criteria), a website report, a repository report with fix examples, the
source page (What changed, trend, owner and schedule, consent links), Data register, Policy profile, What we check,
How we test, Glossary, and the board PDF first page.
