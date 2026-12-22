> **Record of the v1 engine iteration (18 December 2026).** Kept as history: the score shown here was hidden in v3.
> What is built today is in the [changelog](../../CHANGELOG.md) and [specs/12-v5.md](../../specs/12-v5.md).

# Implementation status

- **Branch:** `feat/unified-compliance-engine-v1`, from `main` (`a3eb4c8`) with PR #3 (`fix/evidence-based-scoring-v3`, `4be3912`) merged in.
- **Spec:** *DPDP Guard · Product and engineering specification, edition 1.0* (18 Dec 2026).
- **Scope agreed for this iteration:**
  - unified engine
  - Compliance Score and coverage
  - classification
  - Quick, Standard and Deep modes
  - website, repository and database improvements
  - RBAC compatibility
  - the UI for all of the above
  - tests
- **Tests:** `python -m pytest -q` passes in full (see the PR for the exact count). Only local fixtures are used; no live customer system is touched.

## Done in this iteration

| Area | Spec | What changed | Tests |
|---|---|---|---|
| Reconciliation | §1 | PR #3 merged into `main`'s state. Main's scan types, visibility checks and screens are kept. v3's explicit check records, observation-level review decisions and retirement of blanket suppression are kept. Hunks where v3 would have dropped access checks were resolved in main's favour. | full suite |
| Assessment model 4.0 | §9–10, SCORE-01..06 | Score, coverage, rating ladder or Limited assessment, scope pending, provisional, deterministic gate, exact fractions, separate Evidence Readiness ledger, CLI exit codes. | `test_assessment_model.py` (every §10 example), `test_points.py` |
| Manual scans only | RUN-02, T03 | Scheduler thread, startup hook and job replay removed. Schedule routes return 410. Legacy rows are kept disabled and can be removed. | `test_packs_cases_and_schedules.py` |
| Scan modes | §5, T10, T21 | `modes.py`. The form shows reads, never-does and keeps per mode before running. Deep needs confirmation and is organisation-only. Mode is stored per run, kept on rescan and available in the CLI (`--mode`). | `test_scan_modes.py` |
| Website | WEB-02, WEB-05, RUN-02 | Notices published as PDFs are read locally (pypdf, bounded, every hop checked). A 404 on an ordinary link no longer makes a run partial; required flows, timeouts and server errors still do. Mode limits are applied. | `test_website_browser.py`, `test_assessment_model.py` |
| Repository | CODE-02, CODE-03, T08 | Priority file selection under the mode cap. Absence rules become Not Tested when the read is cut short. Syntax-tree check for personal data in Python logs (comments, plain strings and masking helpers never count). | `test_scan_modes.py` |
| Database | DB-01, DB-02, T10 | Quick reads metadata only. Per-column and total-cell budgets. Credential columns are never sampled. Values capped at 512 characters. | `test_scan_modes.py` |
| Classification | Appendix B, DEC-01 | Missing security headers are advisory. Dismissal never earns points. Old reports are historical, never regraded. | `test_classification.py` |
| Rule pack | LAW-03, T20 | `packcheck.py`: IDs, references, citations, enums, dates, weights and an honest review status. Invalid packs are rejected at load. `dpdp-guard validate-pack`. | `test_packcheck.py` |
| Roles | RBAC-02 | `engineering_manager` is shown as **Engineer** (same ID and permissions). Contributor is kept for existing members, never offered when onboarding and never converted. | `test_role_personas.py` |
| UI | §12 | Home: score, coverage and gate per source, ratings breakdown, no averaging. Report: score, coverage and gate in one row, earned / lost / outstanding / available, Fix first, per-observation review with controlled reasons, historical-scan notice, mode label. | browser screenshots, route tests |
| Bugs fixed | T04, RBAC-01 | The double-submit key was never stored. Rescanning a public check made it an organisation scan. A running scan was joined across different types or modes. Alerts named scans the person could not see. | `test_scan_modes.py`, `test_scan_access.py` |

## Owner decisions on PR #4 (18 Dec 2026)

| # | Decision | Status |
|---|---|---|
| 1 | Rating labels Strong, Good, Needs improvement, High risk, Critical attention, or Limited assessment | Accepted |
| 2 | Score from conclusive Passed and Failed controls only; coverage reported independently; score withheld below 80% coverage; counts always shown; Quick never gives release assurance; unresolved mandatory controls block a Pass; Critical/Blocker cap kept; never 100 while anything is unresolved | **Modified, implemented** |
| 3 | A partial run has no score | Accepted |
| 4 | Simple dismissal never earns points; evidence-backed false positive and justified Not Applicable need an independent approver; history, audit and revalidation on evidence change | **Modified, implemented** |
| 5 | Release gate visible in report, home page and CLI | Accepted |
| 6 | Scan sizes follow the modes | Accepted |
| 7 | Missing security headers are advisory | Accepted |
| 8 | Attestation credit | **Deferred**: tracked separately, no numerical credit until a duty-specific policy is validated |

Verified for this decision round: regression tests for every revised scenario (`test_assessment_model.py`,
`test_resolutions.py`, `test_consistency.py`), screen/PDF/JSON/SARIF/CLI consistency, and no horizontal overflow on
8 screens at 320, 768, 1280 and 1440 px and at 200% zoom (1280 px).


## Iteration 2: scanner reliability (branch `feat/scanner-reliability-v2`, base PR #4 head `47f78d4`)

| Brief § | Requirement | Code | Tests or evidence | Status |
|---|---|---|---|---|
| 8 | Labelled corpus: 40/40/32 positives, 120 clean, dev and held-out splits | `bench/corpus.py`, `bench/accuracy.py` | `tests/e2e/test_accuracy_benchmark.py`, `docs/dev/scanner-accuracy.md` | Done |
| 8 | Precision ≥ 95%, recall ≥ 90%, 0 leaks, 0 false passes, 0 duplicates | detector fixes in `validators.py`, `scanners/database.py` | Standard: 100% / 92.0%, all zeros | Met for Standard and Deep. Quick recall 63.4% by design |
| 5 | False positives: employee IDs, order numbers, placeholders, masked and empty values | `validators.placeholder`, `_glued`, `database.column_supports` | corpus negatives | Done |
| 5 | Deep: expanded, spread sampling (since replaced by random sampling for every mode that reads values) | `scanners/sampling.py` | Academy run: Deep 105,528 values, found the rare row | Done (spread on SQLite; TABLESAMPLE on PostgreSQL) |
| 5 | Never sample credential columns; no writes; no persistence | `database.is_credential`, read-only session | `test_scan_modes.py`, Academy run: 0 write statements, SHA-256 unchanged | Done |
| 9 | Performance: 100k / 1M / 8M rows; 100 / 1k / 10k files; 10 / 50 / 100 pages | `bench/perf.py`, `bench/academy.py` | `docs/dev/scanner-performance.md` | Done (SQLite only; synthetic local sites) |
| 9 | Academy dataset v1.0.0: expected findings, remediation and rescan | `bench/academy.py` | `docs/dev/scanner-accuracy.md` §4 | Done: all expected cases match |
| 10 | Canary leak checks on reports | `bench/accuracy.py` (planted values) | 0 leaks across 792 runs | Partial: reports only; no log, SQLite or PDF canary sweep yet |
| 3 | Website: depth enforcement, withdrawal and revisit journeys, Hindi and Kannada fixtures | — | — | **Remaining** |
| 4 | Repository: commit SHA and branch, JS/TS data flow, persistence, analytics and transfer flows | — | — | **Remaining** |
| 6 | One-time credential handles (10-minute expiry), connection test, full job states, interrupted-job recovery | — | — | **Remaining** |
| 7 | Every finding carries a control ID, evidence strength and verification instructions | partly present (rule, severity, outcome, legal reference, fix) | — | **Remaining**: add control ID and verification text |
| 12 | UI for connection test, progress, coverage, cancel and retry | existing progress screen and Stop | — | **Remaining** with §6 |

**Continuation:** check out `feat/scanner-reliability-v2` and run `python -m pytest -q` and `python -m bench.accuracy`. Then do §6 (credential handles and job states) first, then §3 and §4, then the canary sweep across logs, the SQLite store and the PDF. Keep `tests/e2e/test_accuracy_benchmark.py` green throughout.

## Remaining for the next iteration

**Workflow and evidence**
- Applications and environments (the Application, Environment and SourceBinding model), source-to-application mapping, and application and organisation roll-ups (SCORE-02).
- Questionnaire bank: Q-01 and the 52 Appendix A prompts with conditional presentation, delegation, "why am I asked", and reopening only affected answers.
- Evidence library: EV-01 versioning, one document mapped to several controls, independent review checklists, expiry and per-mapping credit.
- Processing activity register (REG-01/02) and cross-source correlation (REG-03, T16, T22).

**Scanning and jobs**
- One-time credential handles with 10-minute expiry, `/sources/{id}/test`, and the job states Validating, Discovering, Inspecting and Interrupted (RUN-01, RUN-03, RUN-04).
- Repository:
  - immutable commit SHA display
  - Tree-sitter for JS/TS
  - source → sanitiser → sink tracing beyond single calls
  - incremental analysis
  - a pinned Gitleaks binary in CI
- Website:
  - link-depth enforcement (the current discovery is start page plus sitemap)
  - the withdrawal journey
  - locale variants
  - a Hindi or Kannada fixture before claiming language support

**Quality and assurance**
- Finding workflow states (DEC-03) and risk acceptance on findings. Independent review now exists for false positives and Not Applicable; a second reviewer for plain dismissals of Critical or Blocker items is still to do.
- Report schema `dpdp-guard-report/3.0` migration notes. PDF, JSON and SARIF fields for coverage and gate (they use the same model but the field names aren't final). The signed pack includes the new snapshot fields.
- A labelled accuracy corpus across the 8 sectors, precision and recall reporting (ACC-01) and benchmarks on a recorded 4 vCPU, 8 GiB profile. No accuracy or speed claim is made yet.
- A screen-reader and contrast review. Layout at 320, 768, 1280 and 1440 px and 200% zoom has been checked automatically for overflow.

## Legal review items

- Every rule-to-duty mapping (legal review status: `text-verified`, mapping not approved).
- A duty-specific attestation policy (decision 8) before any attestation earns credit.
- The severity of WEB-SEC-001 escalation to Critical for plain-HTTP personal-data forms.
- The 80% coverage threshold and the rating ladder (pilot policy).

## How to resume

```bash
git checkout feat/unified-compliance-engine-v1
```

```bash
pip install -e .
```

```bash
python -m pytest -q
```

```bash
dpdp-guard validate-pack
```

Start with the first item under "Remaining for the next iteration": applications and environments.
