# DPDP Guard v1.0 (Demo) — Requirements

Status: APPROVED FOR BUILD · Scope: demo release · Next: v1.1 (see `03-tasks.md` backlog)

## 1. Problem
Indian Data Fiduciaries must meet the DPDP Act 2023 and DPDP Rules 2025 (most obligations in force from 13 May 2027). No open-source tool checks code or websites against DPDP. Open-source detection tools exist (secret scanners, browsers, PII recognisers) but none map their findings to DPDP clauses.

## 2. v1.0 goal
A web app where a user pastes a **GitHub repository URL** (public, or private with a token) and/or a **public website URL**, clicks **Scan**, and gets:
- a **dashboard**: DPDP readiness score, obligation-wise status, findings with evidence and fixes, personal-data inventory, trackers, manual checklist;
- **downloadable reports**: PDF and JSON.

## 3. Principles (from constitution)
Indicators, not verdicts · every rule cites a DPDP clause · no raw personal data in outputs · reuse open-source detectors, build only the DPDP layer.

## 4. Functional requirements

### FR-1 Input
- FR-1.1 Accept a GitHub HTTPS repo URL; optional personal access token for private repos. Token is used only for the clone, never stored or shown.
- FR-1.2 Accept a website URL (http/https).
- FR-1.3 At least one input is required; both may be given in one scan.

### FR-2 Repository scan
- FR-2.1 Shallow-clone the default branch into a temp dir; delete it after the scan.
- FR-2.2 Detect personal-data identifiers in source using the field dictionary (`rulepack/dictionaries/pii_fields.yaml`) → personal-data inventory.
- FR-2.3 Detect hard-coded real identifiers (Aadhaar with Verhoeff checksum, PAN, Indian mobile, card with Luhn) in source.
- FR-2.4 Detect personal data in log statements.
- FR-2.5 Detect secrets using **Gitleaks** (open source, MIT).
- FR-2.6 Detect weak hashing (MD5/SHA-1) used for passwords/PII.
- FR-2.7 Detect third-party analytics/ads/AI SDKs in dependency manifests.
- FR-2.8 Detect presence/absence of: data-principal-rights endpoints (access, erasure/correction, grievance, consent withdrawal), consent handling, retention/deletion logic, audit logging, age-gate/parental consent where child data exists, masking/encryption utilities.

### FR-3 Website scan
- FR-3.1 Load the site in headless Chromium (**Playwright**, Apache 2.0) **without interacting**, record network requests and cookies.
- FR-3.2 Flag known trackers loaded before consent (curated tracker list).
- FR-3.3 Detect a consent banner; flag pre-ticked consent checkboxes.
- FR-3.4 Find and open the privacy notice; check for required elements (personal data & purpose, withdrawal of consent, rights, grievance/DPO contact, complaint to the Data Protection Board).
- FR-3.4a (rule pack 1.1) Also check transparency best-practice disclosures: sharing with third parties/processors, retention period, security safeguards, cross-border transfer, children's data. These are reported as MINOR findings, not linked to an obligation and excluded from the score, because s.5 / Rule 3 do not expressly require them.
- FR-3.5 Check HTTPS and security headers.
- FR-3.6 List forms collecting personal data (inventory).

### FR-4 DPDP layer
- FR-4.1 An **obligation register** (`rulepack/obligations.yaml`) of 52 atomic obligations, each with Act/Rule reference and check type (code / website / manual). v1.0 automates 25; 27 are manual.
- FR-4.2 A **rule catalogue** (`rulepack/rules.yaml`): each rule has ID, title, severity, obligation IDs, DPDP reference, rationale, remediation.
- FR-4.3 Each obligation gets a status: PASS, FAIL, NOT_EVALUATED (check type not scanned), MANUAL.
- FR-4.4 Readiness score = severity-weighted share of evaluated obligations passed. Shown with the disclaimer.
- FR-4.5 Severity follows the DPDP penalty schedule: security safeguards → BLOCKER/CRITICAL; breach & children → CRITICAL; others → MAJOR/MINOR/INFO.

### FR-5 Output
- FR-5.1 Dashboard page per scan.
- FR-5.2 Download as PDF and JSON.
- FR-5.3 Any detected identifier value is masked (e.g. `XXXX-XXXX-1234`); secrets are never printed.
- FR-5.4 Report shows rule-pack version and scan timestamp.

### FR-6 CLI
- FR-6.1 `dpdp-guard scan --repo URL --url URL --out DIR` produces the same JSON/HTML/PDF.

## 5. Non-functional
- NFR-1 Scan of a ≤ 50k LOC repo + one website completes in < 2 min.
- NFR-2 Runs in one Docker image (Python 3.12, Chromium, Gitleaks).
- NFR-3 Only permissive / weak-copyleft open-source dependencies (see `THIRD_PARTY_NOTICES.md`).

## 6. Out of scope for v1.0
Database scanning · user accounts / scan history · CI/PR quality gate · deep inter-procedural data flow (Semgrep/Opengrep taint) · Presidio NLP · multi-page crawling · non-English notices · Cloudflare deployment.

## 7. Acceptance criteria
- AC-1 Scanning `demo/sample-app` reports every seeded violation (see `demo/sample-app/EXPECTED.md`).
- AC-2 Scanning `demo/sample-site` flags trackers before consent, missing notice elements and pre-ticked consent.
- AC-3 PDF and JSON downloads work from the dashboard.
- AC-4 No unmasked identifier or secret value appears in any output.
- AC-5 Unit tests for validators (Verhoeff, Luhn, PAN) pass.

---

# v1.1 — Hardening release (review findings)

Source: PM / design / architecture review of v1.0 (overall ≈ 6.5/10). Goal: close every gap that can be closed in software.

## Product
- FR-11.1 **Risk band** from score and severities: LOW (≥ 80, no BLOCKER), MODERATE (60–79), HIGH (40–59 or any BLOCKER), CRITICAL (< 40).
- FR-11.2 **Executive summary** in plain language at the top of dashboard and PDF (generated deterministically from results).
- FR-11.3 **Top 5 fixes**: failing rules ranked by severity × occurrences, each with the fix and the obligations it closes.
- FR-11.4 **Effective-date countdown**: each obligation carries `effective` (default 2027-05-13; consent managers 2026-11-13); report shows days remaining.
- FR-11.5 **Scan history** persisted (SQLite); list of past scans on the home page.
- FR-11.6 **Re-scan comparison**: versus the previous scan of the same targets — score delta, fixed findings, new findings.
- FR-11.7 **Suppress false positives**: mark a finding as "not an issue" with a reason; suppressed findings are excluded from score in later scans of the same target and listed separately.
- FR-11.8 **Mapping status** shown in every report: rule-pack version and "draft — pending legal review" until `legal_review.status: approved` in the rule pack.

## Website depth
- FR-12.1 **Multi-page crawl**: up to `DPDP_MAX_PAGES` (default 10) same-site pages, prioritising privacy, cookie, contact, grievance, terms, sign-up/login pages.
- FR-12.2 **Consent interaction**: in a fresh browser, click the banner's reject/necessary-only button, reload, and flag trackers still loading (WEB-CON-004, CRITICAL).
- FR-12.3 Flag a banner with **no reject option** (WEB-CON-005, MAJOR) and **no preference centre** (WEB-CON-006, MINOR).
- FR-12.4 Flag a notice with **no Indian-language version** (WEB-NOT-012, MINOR best practice).
- FR-12.5 DPO / grievance phrases are searched across privacy, contact and grievance pages.
- FR-12.6 Forms and pre-ticked boxes checked on every crawled page.

## Code accuracy
- FR-13.1 Log statements spanning several lines are analysed as one statement.
- FR-13.2 Repository limits: max size `DPDP_MAX_REPO_MB` (default 500), max files 20 000, clone timeout 180 s.

## Platform
- FR-14.1 Scans run in a bounded worker pool (`DPDP_WORKERS`, default 2); jobs survive page reloads; jobs interrupted by restart are marked failed.
- FR-14.2 Optional access control: when `DPDP_PASSWORD` is set, all pages except `/healthz` need HTTP Basic auth.
- FR-14.3 Rate limit: `DPDP_RATE_PER_HOUR` scans per client IP (default 20).

## Developer workflow
- FR-15.1 **SARIF 2.1.0** export (dashboard download + CLI).
- FR-15.2 CLI **quality gate**: `--fail-on BLOCKER|CRITICAL|MAJOR|MINOR` → exit code 1 when an unsuppressed finding at or above that level exists.
- FR-15.3 **GitHub Action** (`action.yml`) to run the scan in CI and upload SARIF.

## Design
- FR-16.1 Findings filter (severity, target) and text search.
- FR-16.2 Step-by-step scan progress with live status (`aria-live`).
- FR-16.3 Obligation legend printed in the report (no hover-only meaning).
- FR-16.4 Responsive layout (≤ 800 px single column); visible keyboard focus; colour is never the only signal (labels on pills).

## Not solvable in software (tracked)
- Legal review of the mapping and gazette clause text (`docs/legal/README.md`).
- Customer validation with 3–5 pilots.
- Presidio / Opengrep integration and precision-recall benchmark (v1.2).

## Acceptance (v1.1)
- AC-11 Sample site: crawl finds privacy page; reject-click flow runs; WEB-CON-005/006 behave per banner.
- AC-12 Second scan of same target shows comparison; suppressing a finding removes it from the next scan's score.
- AC-13 `dpdp-guard scan --fail-on CRITICAL` exits 1 on `demo/sample-app`, writes valid SARIF.
- AC-14 With `DPDP_PASSWORD` set, `/` returns 401 without credentials.
