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
