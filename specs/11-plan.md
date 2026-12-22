# 11 · Build plan for DPDP Guard v2

> **Status:** Implemented · **Created:** 2026-12-20 · **Last updated:** 2026-12-20  
> All phases, including Phase 4 (verification on the owner's Windows laptop).  
> Written before v3: where it mentions a score, grade or the Overview page, see 12-v5.md for what is shown today.

This plan answers `09-product-v2-brief.md`, using `10-research.md`. It starts from branch `feat/product-v2`,
which is cut from `feat/criteria-report`. Each slice is a small commit, or a few, and the full suite must pass
before each commit. Section 4 of the brief stays as it is; section 12 is unchanged.

## 0. Principles for this build

- **One engine, one snapshot.** Every new number (grade, criterion scores, readiness, trend) is derived from the
  `points.compute` snapshot that is already stored. No second scoring path; everything can be reproduced from the
  stored report.
- **New checks follow the existing rule-pack shape.** Each has an id in `rules.yaml`, an Act section, and a Rules 2025
  clause where one applies. Each also has a linked obligation, a confidence level and a labelled corpus case. A check can
  produce "Failed" only when its signal is direct. Everything else is "Needs review".
- **The database stays read-only.** The new database checks use aggregate `COUNT` queries only, inside the existing
  read-only session and statement timeout. No values are fetched for them.
- **The policy profile never changes the Compliance score.** It adds declared-against-found and
  policy-against-law checks to the inventory and governance criteria, the same way REG-00x already does.

## 1. Slices, in build order

| # | Slice | Brief | Main files | Tests |
|---|---|---|---|---|
| 1 | **Vocabulary and glossary.** Map every UI and export label to the brief's terms (Verdict, Criterion status, Check result, Severity, Confidence). Add a `/glossary` page and a JSON vocabulary used by templates, PDF and API. Remove "Gap", "To fix" and "pts" from the screens. | §6.2 | `vocab.py`, templates, `report.py` | Vocabulary test: rendered pages contain no retired labels |
| 2 | **Score presentation.** Add a letter grade (A–E) from the same fraction. "Capped at …" with its reason. Never a bare 0. "Provisional" with the coverage reason. A "How this score works" drawer that rebuilds the score from the stored snapshot. Per-criterion scores. | §6.1, 6.3, 6.4 | `points.py` (presentation helpers only), `criteria.py`, `_score.html` | Golden tests: cap reason, a 0 never shown bare, drawer arithmetic equals the score, criterion scores |
| 3 | **Effective dates and countdown** per obligation and criterion ("applies from 13 May 2027, 144 days"). | §6.6 | `criteria.py`, `dashboard.py`, templates | Date math test |
| 4 | **Rules citations and coverage map.** A test fails if a rule's obligations cite a Rule that the rule omits. Every obligation is mapped to website / repo / database / documents / not automatable. A "What we check" page. | §7 general | `rules.yaml`, `obligations.yaml` (`check:`), `coverage.py`, `whatwecheck.html` | Citation test, coverage-map completeness test |
| 5 | **Database checks.** DB-CON-001 use after consent withdrawn (auto-detected consent table + processing tables sharing the subject key, overridable per connection). DB-RET-002 rows older than the declared retention. DB-SEC-004 identifier columns (`employee_code`, enrolment IDs, Rule 14(5)). Error and diagnostic tables treated as logs. DB-CHD-002 child records without a parental-consent link. A per-table summary row. | §7 database | `scanners/database.py`, `rules.yaml`, `obligations.yaml` | Fixture SQLite databases (good, bad); Academy expectation 857 rows |
| 6 | **Website checks.** WEB-CON-007 withdrawal as easy as giving (Rule 3(c)(i)). WEB-NOT-013 notice at or before collection: each personal-data form page links to the notice. WEB-NOT-002 tightened to itemised data *and* purpose. WEB-NOT-014 consent-manager mention when the site relies on one. WEB-CON-008 form data sent to third parties (network observation on form pages, hosts only). Own tracker database with categories. | §7 website | `website.py`, `website_rules.py`, `dictionaries/trackers.yaml`, fixtures | Local fixtures only |
| 7 | **Repository.** "N of M files scanned" shown honestly. A data-flow sink summary: personal field to log, third-party API or storage, for Python by AST and JS/TS by tokens. "Fix example" snippets per language. PR mode: `--changed-since <ref>` scans changed files, and the gate fails only on new failures. | §7 repo | `scanners/repo.py`, `cli.py`, `rulepack/fixes.yaml` | Fixture repo with a git history |
| 8 | **Policy profile and reconciliation.** Processors (contract status, country), retention schedule, consent purposes and notice versions, DPO and grievance contacts with response days, breach plan owner, children (yes/no, method), SDF status. History through audit. The three kinds of check: POL-001..006. CSV import for the register. One-click "Declare" from a finding. Pre-fill from scans. | §9 | `policy.py`, `storage.py`, `policy.html`, `register.html` | Policy tests, CSV import tests, declare-from-finding test |
| 9 | **Saved connections, owners, schedules and diff.** Test connection already exists (`/sources/{id}/test`). Add an owner (person and team) to each source. Daily or weekly schedules, run by an in-app ticker, off by default, behind `DPDP_SCHEDULER=1` in the owner's demo. A diff since the last scan ("3 new columns holding phone numbers"). Guided setup SQL for PostgreSQL, MySQL and SQL Server. | §8 | `storage.py`, `app.py`, `source.html`, `schedule.py` | Schedule tick test, diff test, owner test |
| 10 | **Organisation and product readiness.** Products group sources. Readiness per product and for the organisation, from criterion status. Trend over scans. | §6.5 | `products.py`, `index.html` | Roll-up test |
| 11 | **Demo seed.** `dpdp-guard demo seed`: organisation "Academy Learning Platform", 3 products, users in each role, a register with 12 categories (one undeclared, some without retention), 6 processors, retention schedule, contacts, breach plan document, consent purposes, and 3 historical scans per source showing improvement. A local demo site in "before" and "after" versions. The demo repo `demo/sample-app`. The Academy database (PostgreSQL, or a generated SQLite fallback built by the dataset generator if present). `docs/demo-script.md`. | §10 | `demo.py`, `demo/site-before`, `demo/site-after`, `cli.py` | Seed test: every main page renders with data and no empty states |
| 12 | **UX.** Home with three clear starts, readiness, countdown, "what changed", onboarding checklist. Live scan counters and streamed findings. Report: verdict and grade band, top 3 actions, criteria cards, finding cards (What / Where / Law / Fix with Declare and Mark reviewed). Pagination for 1,000+ findings. "Why us, not an LLM" panel. Design-system cleanup (WCAG AA tokens). | §3, §11 | templates, `_style.html` | Render tests; screenshots at 768, 1280, 1440 |
| 13 | **Exports.** Board PDF (one page for the director, then detail), CSV of findings, evidence pack zip (exists, extend). | §11 | `report.py`, `app.py` | Export tests |
| 14 | **Accuracy.** Grow the labelled corpus to at least 300 cases across sectors. Per-rule precision and recall, and a "How we test" page in the app. | §7, §13.4 | `bench/`, `tests/fixtures`, `howwetest.html` | Benchmark gate ≥ 0.97 precision on Failed, ≥ 0.90 recall |
| 15 | **Docs and verification.** README, HANDOFF, `docs/verification.md` (pass/fail table against §13), screenshots of every main screen (kept outside the repository, per the owner's earlier rule; the verification doc lists them). | §13.7, §14 | docs | — |

## 2. Section 14 (the owner's Windows machine)

Section 14 must run on the owner's laptop. This cloud session can do that only when the owner connects the machine
(Remote Control or a desktop session). If no machine is connected, the work stops after slice 15. The handover then
lists each §14 step as **not run**, with the exact PowerShell commands to run it. It never claims a step passed.

## 3. Risks and decisions for the owner

1. **Schedules.** In iteration 1 the owner chose manual-only scans, and the scheduler was removed. The v2 brief asks for
   daily or weekly rescans. The plan brings them back as an opt-in that is visible on each saved connection. This is
   flagged for approval in the PR.
2. **Letter grade.** A–E is derived from the same score, so it is not a second score. If the owner prefers the word
   ratings only, it is one flag to remove.
3. **MongoDB, SQL Server, BigQuery, Snowflake.** SQL Server is planned only as a dialect behind SQLAlchemy and is
   untested without a server, so it is labelled "preview" in the docs. MongoDB needs a non-SQL sampler: researched,
   and deferred with a written design. BigQuery and Snowflake: researched only.
4. **Real public sites and repos (§14.5–6)** are scanned only on the owner's machine, never in tests.
