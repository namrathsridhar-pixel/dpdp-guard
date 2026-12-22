# Verification against the v2 brief

> **Verification record.** Each section is dated; results are as the app showed them then. Since v3 no score or
> grade is shown, and since v5 a "Public check" is called an External check. Current results: [demo script](../user/demo-script.md).

Branch `feat/product-v2`. Each row says what was run and what was seen. Nothing is marked "Pass" without being
observed. Screenshots are kept outside the repository (owner's rule); this page lists them.

## 1. Section 13: acceptance criteria (verified in the cloud container)

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Fresh clone + `dpdp-guard demo seed` + app gives a complete demo for six personas, no empty or broken screens | **Pass (container)** | `tests/e2e/test_demo_seed.py` seeds into a clean folder and opens every main page and every scan as Full access: all 200, no "TODO", "lorem", retired labels or tracebacks. Manual seed run: about 2 minutes, real scans of every demo source, 3 back-dated scans each |
| 2 | All three scan types run end to end in the UI on the demo sources; results match `docs/user/demo-script.md`, including Academy "use after withdrawal" | **Pass (container)**, PostgreSQL not run here | Website: real Chromium scans of `/demo-site/before/` (41, trackers before consent, pre-ticked box, notice gaps) and `/after/` (87; only plain HTTP remains). Repository: demo portal v1→v3, 50→99. Database: SQLite demo copy 0→62 after remediation. Academy full dataset (SQLite copy of the release): DB-CON-001 857 rows Failed with a confirmed link and Needs review when auto-detected; 0 after `remediation.sql`; dataset checksum unchanged. The PostgreSQL run is part of §14 |
| 3 | No bare 0 score, unexplained label or placeholder text | **Pass** | The grade letter leads; a 0 shows "E · 0 of N points" with the reason (`tests/unit/test_score_presentation.py`). Retired labels are blocked by `tests/integration/test_reference_pages.py::test_report_uses_one_vocabulary` and the seed test |
| 4 | Accuracy: ≥ 300 labelled cases; precision ≥ 0.97 for Failed, recall ≥ 0.90; per-rule report in the app | **Pass** | Tuning set 440 cases (0 false "Failed" in 127; 9 of 136 problems left to review, none passed). Blind set 132 cases in six new sectors, committed (`041f710`) before a single run on 20 Dec 2026: 0 false "Failed" in 66 (95% bound: below 4.5%), 0 missed in 66. Both shown at `/how-we-test` with split and date |
| 5 | Every rule cites the Act, and a Rule where one applies; the coverage map is complete | **Pass** | The pack validator rejects a rule whose duties cite a Rule when the rule cites none. `/what-we-check` maps all 52 requirements; the declared check type matches the rules (`tests/integration/test_reference_pages.py`) |
| 6 | Full test suite green; new tests for every new check, the policy profile, saved connections, schedules and the seed | **Pass** | See §4 for the final run. New test files: `test_db_v2`, `test_score_presentation`, `test_v2_pages`, `test_policy`, `test_sources_v2`, `test_demo_seed`, `test_exports_v2`, `test_repo_v2`, plus website rule contracts |
| 7 | `specs/10-research.md`, `specs/11-plan.md`, updated HANDOFF and README, screenshots of every main screen | **Pass** | All four documents are on the branch. Screenshots: §5 |

## 2. Section 14: the owner's Windows machine

**Run on the owner's Windows 11 laptop, 20 Dec 2026**, in a real headed Chromium driven step by step, Python 3.13,
PostgreSQL on port 55432, branch at `4073d41` and later. Screenshots:
`C:\Users\Namrath HS\Desktop\DPDP\phase4-screenshots` (outside the repository). Passwords were typed into the app
only; the `academy_reader` password was given by the owner for this session and was never written to a file.

| Step | What was done | Result |
|---|---|---|
| 1 | `git pull` of `feat/product-v2` (at `4073d41`) | **Pass** |
| 2 | `pip install -e ".[dev]"`, `playwright install chromium` | **Pass** |
| 3 | `dpdp-guard demo seed --reset` | **Pass** (exit 0). Prints harmless Windows asyncio `ConnectionResetError` tracebacks on shutdown (not fixed) |
| 4 | PostgreSQL started with `pg_ctl … -o "-p 55432"`; app started with the HANDOFF variables | **Pass** |
| 5 | Overview, Products, Policy profile, a source's history | **Pass** |
| 6 | Websites: before-fix and after-fix demo sources | **Pass**: 49 Provisional and 89 (capped at C by plain HTTP), as the demo script says. (The before-fix source now shows "Provisional 21–78": see §2.1) |
| 7 | Website: a public site (python.org) | **Failed, fixed, Pass.** First run was "partly complete": 20 `.chm` download links counted as failed page loads. Fixed (download links are skipped; "Download is starting" is not a failure). Rescan complete: 47 pages |
| 8 | Repository: demo "Learner portal API" | **Pass**: 100 Strong (the demo script said 99; 99 applies only without Gitleaks; script corrected) |
| 9 | Repository: a public GitHub repository (miguelgrinberg/microblog) and a file:line link | **Failed, fixed, Pass.** On Windows the link opened `app%5Cmodels.py` (a backslash path) and Gitleaks paths kept the local folder. Fixed (forward slashes relative to the repository). The link now opens GitHub at `app/models.py#L141` |
| 10 | Database: password on the saved PostgreSQL source, Test connection | **Pass**: "Connected · Read-only session verified" |
| 11 | Database: Standard scan | **Failed, fixed, Pass.** Saving Settings had erased the confirmed consent links, so DB-CON-001 fell back to Needs review. Fixed (Settings keep the links). After re-entering the link: DB-CON-001 **Failed, 857 rows**; DB-SEC-001 and DB-SEC-003 Failed; DB-SEC-002 and DB-RET-001 Needs review |
| 12 | Database: In-depth (New scan, typed connection) | **Pass**: 105,528 values read; finds the rare pattern in `import_errors.diagnostic` (1 of 1,000 rows) |
| 13 | `remediation.sql` in psql (password given by the owner, passed through `PGPASSWORD` for that one command), Run, What changed and trend | **Pass, with one fix.** psql: 200 + 200 + 1 rows redacted, 857 queued notifications cancelled. Source page: "Compliance score 19 → 99"; DB-CON-001, DB-SEC-001 and DB-SEC-003 Failed → Passed; 2 columns no longer hold card data; trend 23, 19, 99. The report itself said "Not comparable": it had picked the In-depth New scan of the same address as its baseline. Fixed (same mode, and a saved source's own runs); the next run's report says "Same score as the previous scan (99)" |
| 14 | Data register: Declare (Aadhaar), template CSV import, Declare from a REG-001 finding | **Pass**: 12 → 13 declared; "1 row imported"; undeclared 2 → 1 and the button leaves the report |
| 15 | Exports: board PDF, findings CSV, evidence pack, `dpdp-guard verify` | **Pass**: PDF 26 pages (board summary first, disclaimer), CSV 22 rows, pack 8 files, VERIFIED. Board heading repeated "Not compliant: Not compliant in …": fixed |
| 16 | Roles with `DPDP_DEMO_ROLES=1`: Admin, Compliance Manager, Engineer, Viewer | **Failed, fixed, Pass.** Admin, Compliance Manager and Engineer as expected. The Viewer first saw no report (home empty, every scan 404, Products said "Sources: none yet"). Built "Share with viewers" (§2.2). Rechecked in the browser: the Compliance manager shared the latest Learner portal API and SQLite reports; the Viewer's Overview lists exactly those two under "Shared with you", each opens read-only with "Shared with viewers (read-only)" and no Rescan, Export, Share or review controls; an unshared report answers 404; Rescan and Share requests answer 403; Products explains that readiness needs every source instead of "none yet" |
| 17 | Repository by URL: "Repository not found" for public repositories | **Reproduced with an expired or invalid token, fixed** (retry without the token). Not reproducible without a token. Container not tested (no Docker here). See `docs/dev/real-world-validation.md` §5 |
| 18 | Real-world scans (2 repositories, 6 websites), every Failed result reviewed by hand | **Done**: `docs/dev/real-world-validation.md` |

Every step now passes. The owner's decisions on the Viewer and on third-party code (20 Dec 2026) are built: §2.2.

### 2.1 Changes made after the real-world scans (owner rules, 20 Dec 2026)

| Change | Checked by |
|---|---|
| Test and sample data never Confirmed or Failed; separate "Test and sample data" group, not scored; Gitleaks there = "example key" | `tests/integration/test_credibility.py`; razorpay-python and frappe/hrms rescans |
| Library or SDK: consent, rights and deletion checks Not applicable with the reason | `tests/integration/test_credibility.py`; razorpay-python rescan ("Does not apply here") |
| Fewer than half of the checks decided: "Provisional" and the range in the report, board PDF and home table | `tests/integration/test_credibility.py`; tarento.com, zerodha.com, razorpay.com, swiggy.com reports |
| "Why it needs review" on every Needs review (56 rules) | `tests/integration/test_credibility.py`; every stored website, database and repository report re-rendered: none missing |
| 12 benchmark cases from public-repository patterns (split `realworld`) | `python -m bench.accuracy`: 12 of 12; tuning and held-out unchanged; blind kept as measured |

### 2.2 Viewer sharing and public checks (owner decisions, 20 Dec 2026)

| Change | Checked by |
|---|---|
| "Share with viewers" on each finished organisation report: Compliance manager and Admin only (`scan.share`), off by default, audited (`scan.shared` / `scan.unshared`). A public check is never shared | `tests/integration/test_sharing.py` (each role; off by default; stop sharing; public and unfinished scans refused) |
| Viewers see only shared reports, read-only: no Rescan, Export, Share, review or resolution controls; every such request answers 403; unshared reports 404. Overview shows "Shared with you" and no setup steps; Products explains why readiness is not shown | `tests/integration/test_sharing.py`; browser, step 16 |
| The demo seed shares the latest repository, database and (when Chromium is available) after-fix website reports: 2 or 3 | `tests/e2e/test_demo_seed.py` |
| Register and policy checks run only on an organisation scan of one of the organisation's own saved sources. Any other repository or website scan is a "Public check": DPDP rules only, no register, policy or documents comparison, labelled in the report header | `tests/integration/test_sharing.py`, `tests/integration/test_policy_profile.py`; frappe/hrms rescan |
| "Not compliant" always comes from at least one visible failed check: every Not met area renders a failed check card, and the verdict count equals the number of such areas | `tests/integration/test_sharing.py` (own and public websites, clean and failing, and the sample repository) |

### 2.3 Score and verdict agree; typed addresses of saved sources (owner rules, 20 Dec 2026)

| Change | Checked by |
|---|---|
| On the organisation's own sources the REG and POL checks count in the Compliance score with their severity weights, live and in the stored score; "How this score works" says so and lists them | `tests/integration/test_score_match.py`; browser, below |
| A report with any Not met area never shows 100 or grade A: any failed check keeps the grade at B or lower ("Shown as B: N checks failed") | `tests/integration/test_score_match.py` (own and public websites, clean and failing, the sample repository, policy gaps, a 98 with one Minor failure) |
| Public checks unchanged | `tests/integration/test_score_match.py` |
| A typed New scan address of a saved source runs as that source's organisation scan, with "Matched to saved source: <name>" | `tests/integration/test_score_match.py`; browser, below |

Laptop, after `dpdp-guard demo seed --reset` into a fresh database (163 s, 3 reports shared with viewers):
the Learner portal API report shows **B · 91/100 · Good**, "Shown as B: 3 checks failed", beside "Not compliant in
3 of 9 areas checked"; the Not met areas show REG-002, POL-006 and POL-005 as failed check cards; "How this score
works" lists them (118 ÷ 130 × 100 = 90.8 → 91); the stored score is 91 too. Typing
`http://127.0.0.1:8000/demo-site/after/` in Scan a website as the Compliance manager showed "Matched to saved
source: Academy website (after fix)" on the progress page and the report, which ran as "Our organisation" (C · 82).

## 3. Not done or partial (honest list, 20 Dec 2026 10:30 UTC)

| Brief item | Status |
|---|---|
| §14 Windows verification | **Run on the laptop** (§2): every step passes, Viewer included |
| §7 Repository: syntax trees for JS/TS, Java and Go | **Done**: tree-sitter for logs, weak hashing and routes; Python uses `ast` |
| §7 Repository: data flows | **Done**: field → log, third-party SDK or API, and storage, for Python, JS/TS, Java and Go, shown under "Data flows in code" with file:line |
| §11 Live findings, notification on finish | **Done**: previews stream to the progress page; in-app notice on finish |
| §11 1,000+ findings | **Done**: `tests/e2e/test_large_reports.py` (1,521 findings: page under 1 s, CSV one row per match, PDF completes) |
| §7 Database: SQL Server, MongoDB | Not built (next, large each). SQL Server role SQL is in the guided setup, marked preview |
| BigQuery and Snowflake design note | Not written (small) |
| §7 Website: data sent to third parties while typing | Partial: WEB-CON-008 flags session recorders; typing is never simulated |
| §6 Schedules | Opt-in (`DPDP_SCHEDULES=1`); the connection page does not yet explain how to switch it on |
| Page walk at 1280/768 and demo script refresh | Not done after the latest changes |
| Blind measurement of the new syntax-tree checks | Not done: the blind set predates them |

## 4. Test runs

Owner's Windows laptop, 20 Dec 2026 (Python 3.13): `python -m pytest -q` **456 passed, 1 skipped** (9 min 33 s, with the demo seed test rerun after its fix)
after the Viewer sharing and public-check changes (§2.2); earlier the same day 426 passed, 1 skipped. The skipped
test needs symbolic links, which this Windows account cannot create. `python -m bench.accuracy`:
tuning and held-out unchanged, `realworld` 12 of 12, blind kept as measured.

### Earlier: cloud container, 20 Dec 2026 10:40 UTC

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
