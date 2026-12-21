# Changelog

All notable changes to DPDP Guard are recorded here. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). The application version (`pyproject.toml`) and the
rule-pack version (`rulepack/VERSION`) are versioned separately; rule-pack versions are noted where they changed.

This file was written from the Git history on 2026-12-20. No release has been tagged yet, so the dates below are the
dates the work landed, not release dates.

## [Unreleased]

### Changed
- Repository layout: user and developer documentation moved into `docs/user/` and `docs/dev/`; helper scripts in
  `scripts/`; standard project files (contributing guide, code of conduct, security policy, third-party notices,
  editor and Git attribute settings) added. No behaviour change.

### Removed
- Two unreferenced screenshots from `docs/`, three never-called scheduling helpers in the storage layer and one unused
  import.

## Product v2 — 2026-12-20 (merged into `main` as `cac29f5`, rule pack 1.9.0 → 1.11.0)

### Added
- Share a finished organisation report with Viewers (Compliance manager and Admin, off by default, audited).
- A New scan whose typed website or repository address matches a saved source runs as that source and says
  "Matched to saved source".
- Test and sample data (tests, mocks, fixtures, examples, docs) is never Confirmed or Failed; it is listed for
  review and not scored. Libraries and SDKs skip service-only checks, with the reason shown.
- "Why it needs review" on every Needs review result; 12 benchmark cases from public-repository patterns.
- Database checks: use of data after consent withdrawal, retention breaches, issued-identifier columns, error tables
  used as logs, and identifiers counted from sampled values as well as column names.
- Website checks: withdrawal as easy as giving consent, session recording on form pages, notice at collection and
  consent-manager detection.
- Repository: pull-request mode, per-language fix examples, and syntax-tree analysis for JavaScript, TypeScript, Java
  and Go with data flows from personal fields to logs, network calls and storage.
- Score grade (A–E) with the reason for any cap, a "How this score works" page, per-criterion scores with effective
  dates, "What we check", "How we test" and a glossary.
- Policy profile, data-register import, owners for saved connections, opt-in scheduled rescans (`DPDP_SCHEDULES=1`)
  and a readiness view on the home page.
- Board PDF page and findings CSV export.
- Live findings while a scan runs, time remaining, and a notice when a scan finishes in another tab.
- A blind, held-out accuracy set committed before its first run, and published counts with a 95% bound.
- A demo organisation with a before/after demo website, a demo repository and demo databases.

### Changed
- On organisation scans the data-register and policy checks count in the Compliance score; any failed check caps the
  grade at B (Critical or Blocker at C), so an area that is Not met never shows 100 or grade A.
- Scans of anything other than the organisation's own saved sources are Public checks: DPDP rules only, never
  compared with the organisation's register or policy.
- With fewer than half the checks decided, the headline is a Provisional range, never one number.
- The home page lists sources by the name people gave them.
- The connection form offers only PostgreSQL and MySQL (plus the SQLite demo copy in demo mode).
- CODE-SEC-004 stays *Needs review*: no syntax-tree signal is reported as *Confirmed* until a blind test proves it.
- Every finding cites the DPDP Rules 2025 alongside the Act where a Rule applies.

### Fixed
- Found during laptop verification: a report compared itself with a scan in another mode; download links counted
  as failed pages; Windows paths broke GitHub links; saving a database source's settings erased its consent links; an
  expired GitHub token made public repositories fail as "not found" (the clone is retried without it).

### Removed
- The SQL Server connection preview.

## Criteria report and scanner reliability — 2026-12-19

### Added
- Accuracy benchmark with false-positive fixes, and documentation of scanner accuracy, performance and limitations.
- Database Deep mode samples more rows and spreads its sample; context-aware identifier detection.
- Website link-depth crawl, consent withdrawal and revisit journeys, and Hindi and Kannada fixtures.
- Criteria-first report, evidence for passed checks, and the data register.

### Fixed
- Interrupted Git transfers are recovered, a failing website page no longer stops the scan, and rescans keep their
  mode.
- Findings name the database and column; sample-only outcomes are labelled as such.
- Faster repository classification, with file counts and review progress.

### Removed
- Stale tracked build output; packaging outputs and databases are ignored.

## Assessment model 4.0 — 2026-12-18 (rule pack 1.8.0)

### Added
- Evidence-based website scans, readiness scores with category breakdowns and comparable rescan deltas.
- Role sign-in and role-aware screens; an Engineer role label.
- Quick, Standard and Deep scan modes across all three scanners.
- Rule-pack validation, privacy notices read from PDFs, and a syntax-tree check for personal data in Python logs.
- An overview home page and a single Findings list with filters, evidence, law text and fixes.

### Changed
- Assessment model 4.0 is the single score; missing security headers are advisory.
- Database scans never sample credential columns and cap sampled values at 512 characters.

### Removed
- Scheduled scanning (scans became manual only; opt-in schedules returned in product v2).

## 1.4.0 – 1.9.0 — 2026-12-17 to 2026-12-18

### Added
- 1.4.0: honest and safe results (*Not tested* instead of silent passes).
- 1.5.0: standard open-source detection (Presidio, phonenumbers, Gitleaks).
- 1.6.0: report and scan screen redesign.
- 1.7.0: read-only database scanning.
- 1.8.0: evidence model, organisation profile, SSO and guided evidence.
- 1.9.0: signed evidence packs, monitoring, cases and clocks.
- Database scanning from the web interface with an allowed-hosts page.
- Role-based access control: five roles, data sources with versioned settings, write-only encrypted credentials and
  source-scoped grants.

### Changed
- A clean keyword or pattern scan is no longer treated as proof of compliance.

## 1.0.0 – 1.3.0 — 2026-12-17

### Added
- First release of the specification, the DPDP rule pack and the demo application.
- Notice best-practice checks (rule pack 1.1.0).
- Official Gazette quotes and sources on every obligation; law references linked to the official PDF pages.
- Deployment to Render and Hugging Face Spaces.
- Design system, tabbed report and progress page.
