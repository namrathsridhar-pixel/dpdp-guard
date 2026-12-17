# DPDP Guard — Product Requirements (v1)

| | |
|---|---|
| Status | DRAFT for sign-off |
| Owner | Product (TBD) |
| Reviewers | Engineering lead, Design lead, Legal/Privacy counsel |
| Last updated | 17 Dec 2026 |
| Related | `00-constitution.md` (principles) · `02-design.md` (how) · `03-tasks.md` (plan) · `rulepack/obligations.yaml` (legal register) |

---

## 1. Problem statement

### 1.1 The user's question
> *"Is my software DPDP compliant — and if not, what exactly do I need to fix?"*

Teams building software for Indian users must comply with the **Digital Personal Data Protection Act, 2023** and the **DPDP Rules, 2025**. Most obligations apply from **13 May 2027**. Penalties are up to **₹250 crore** per breach of security safeguards and **₹200 crore** for children's-data and breach-notification failures.

### 1.2 Why this is hard today
1. **The law is written for lawyers, not engineers.** Nobody translates "reasonable security safeguards" (s.8(5)) or "withdrawal as easy as giving consent" (s.6(4)) into concrete checks on code and websites.
2. **Assessment is manual, slow and expensive.**
   - Gap assessments are done by consultants with questionnaires.
   - They take weeks and go stale with the next release.
3. **Evidence is scattered.** Personal data lives in code, logs, third-party SDKs and website trackers. Nobody has one view of where it is and how it is handled.
4. **Existing tools are partial.**
   - Website checkers give pass/fail without evidence. In our test, one competitor returned "0/100, all Fail" for a site it could not read.
   - Generic privacy code scanners have no DPDP mapping.
   - Enterprise data-discovery suites are costly and not built for developers.

### 1.3 Problem statement
> Indian organisations that process personal data **cannot quickly and objectively see where their software stands against the DPDP Act and Rules**: which obligations are met, which are not, where in the code or website the problem is, and what to fix first. As a result, compliance is assessed late, manually and inconsistently, and teams risk heavy penalties and loss of trust as the May 2027 deadline approaches.

### 1.4 What "compliant" can and cannot mean for a tool
**Constraint:** a tool **cannot certify** DPDP compliance. Roughly half of the obligations are organisational, for example processor contracts, breach procedures, and Significant Data Fiduciary duties. These cannot be observed in code or on a website.

**Product position:** DPDP Guard answers the user's question as fully as software honestly can:
- **Automatically checks** the obligations that leave technical evidence in code and websites, with proof.
- **Lists the rest** as a guided evidence checklist.
- **Never claims** "you are compliant". It reports a **readiness score**, a **risk level** and **what to fix**.

---

## 2. Target users and personas

| # | Persona | Role and context | Goals | Pain points | Primary use |
|---|---|---|---|---|---|
| P1 | **Priya, Data Protection Officer / Privacy lead** | Mid-size fintech or edtech. Owns DPDP readiness and reports to the board. Not technical. | Know overall readiness; get evidence for auditors and the board; track progress to May 2027 | Depends on engineering to answer "where is personal data?"; consultants are slow and costly | Dashboard, PDF report, manual checklist |
| P2 | **Arjun, Engineering Manager / Tech Lead** | Owns 3–10 services. Asked by the DPO to "make us DPDP compliant". | A concrete, prioritised fix list mapped to code; stop new issues being merged | Legal language is not actionable; no time for manual audits | Findings with file:line, "Fix these first", CI quality gate |
| P3 | **Neha, Developer** | Writes the APIs and front-end. | Know immediately if a change leaks personal data or breaks consent | Finds out late, in audits | Findings in pull requests (SARIF), CLI |
| P4 | **Vikram, CISO / Security lead** | Owns security controls and incident response. | Show "reasonable security safeguards" (s.8(5), Rule 6); find secrets and data leaks | Security tools do not speak DPDP | Security findings, secrets, logs, encryption signals |
| P5 | **Meera, Privacy consultant / auditor** *(secondary)* | Runs DPDP gap assessments for clients. | Faster, repeatable first-pass assessment with evidence | Manual crawling and code review per client | Website and repo scans, exportable report |
| P6 | **Product / Marketing owner** *(secondary)* | Owns the website, consent banner and analytics tags. | Confirm the banner and trackers behave lawfully | Cannot tell what fires before or after consent | Website scan: trackers and banner behaviour |

**Primary buyer:** P1 (DPO) or P4 (CISO). **Primary daily user:** P2 and P3. *Assumption A1 (to validate with pilots).*

---

## 3. Goals, non-goals and success metrics

### 3.1 Business goals
| ID | Goal |
|---|---|
| BG-1 | Establish DPDP Guard as the developer-first DPDP readiness tool for Indian organisations before May 2027. |
| BG-2 | Run 3–5 design-partner pilots by end of Q1 2027. |
| BG-3 | Be credible to legal and audit stakeholders: every finding is traceable to a clause and the mapping is reviewed by counsel. |

### 3.2 User goals
| ID | Goal | Persona |
|---|---|---|
| UG-1 | See in minutes where my software stands against DPDP. | P1, P2 |
| UG-2 | Know exactly what to fix first, where, and how. | P2, P3 |
| UG-3 | Have evidence I can show to management or auditors. | P1, P5 |
| UG-4 | Track progress over time and prevent regressions. | P1, P2 |
| UG-5 | Know which obligations need non-technical evidence. | P1 |

### 3.3 Non-goals (v1)
- Certifying or guaranteeing compliance, or giving legal advice.
- Fixing issues automatically.
- Scanning databases, data lakes, file shares, SaaS apps or mobile app binaries.
- Managing consent, data principal requests or breach workflows. That is consent-manager / privacy-ops software.
- Monitoring production traffic or runtime behaviour.

### 3.4 Success metrics (v1 pilots)
| Metric | Target |
|---|---|
| Time from URL to first report | < 3 min for a 50k-LOC repo plus a 10-page site |
| Findings judged "valid" by pilot users (precision) | ≥ 80 % |
| Pilot users who act on at least one "Fix first" item within 2 weeks | ≥ 60 % |
| DPOs who say the PDF is usable as audit evidence | ≥ 4 of 5 pilots |
| Repeat scans per pilot per month (progress tracking) | ≥ 2 |
| Raw personal data or secrets appearing in any output | 0 |

---

## 4. Scope (v1)

| In scope | Out of scope (later) |
|---|---|
| Source code in GitHub (public, or private with token) and local folders | Other git hosts (GitLab, Bitbucket) via web UI; databases |
| Public websites, up to 10 pages per scan | Authenticated pages, mobile apps |
| 52-obligation DPDP register; automated checks where technical evidence exists | Organisational evidence collection, workflow, sign-off |
| Dashboard, PDF, JSON, SARIF; CLI; GitHub Action | Multi-tenant SaaS, SSO, role-based access |
| Scan history, comparison, suppression | Team collaboration, comments, assignments |

---

## 5. User stories and acceptance criteria

Format: *As a ⟨persona⟩, I want ⟨capability⟩ so that ⟨benefit⟩.* Acceptance criteria use **Given / When / Then**. Priority uses MoSCoW: **M**ust / **S**hould / **C**ould. Stories marked ✅ are implemented in v1.

### Epic E1 — Start a scan
**US-1.1 (M) ✅ Scan a code repository**
*As Arjun (P2), I want to paste my GitHub repository URL and start a scan, so that I don't need to install anything to get a first assessment.*
- **Given** a public `https://github.com/org/repo` URL, **when** I click *Run DPDP scan*, **then** the repo is cloned (default branch, shallow), scanned and deleted afterwards, and I am taken to a progress page.
- **Given** a URL that is not `https://`, **when** I submit, **then** I see a clear error and no scan runs.
- **Given** a repo larger than the configured limit (default 500 MB), **then** the scan stops with a message naming the limit.

**US-1.2 (M) ✅ Scan a private repository safely**
*As Arjun (P2), I want to scan a private repo with an access token, so that I can assess internal code without exposing it.*
- **Given** a private repo URL and a valid token, **then** the clone succeeds.
- The token is **never** stored, logged, shown in errors or included in reports. Any error text has the token replaced by `***`.
- **Given** an invalid token, **then** I see "clone failed" without the token.

**US-1.3 (M) ✅ Scan a public website**
*As Priya (P1), I want to enter my website URL, so that I can see how the site handles consent, notices and trackers.*
- **Given** a public URL, **then** the site is loaded in a real browser without clicking anything, and up to 10 same-site pages are crawled. Privacy, cookie, contact, grievance, terms and sign-up pages are visited first.
- **Given** a URL resolving to a private/internal address, **then** the scan is refused (unless an administrator enables local testing).
- **Given** an unreachable site, **then** the report shows the error and website obligations are *Not evaluated*, never *Fail*.

**US-1.4 (M) ✅ Scan code and website together**
- **Given** both URLs, **then** one report covers both and each finding is labelled *Code* or *Website*.
- **Given** neither URL, **then** the form shows a validation error.

**US-1.5 (S) ✅ See scan progress**
- **Given** a running scan, **then** I see the current step (cloning → crawling → applying DPDP rules) update live without reloading. The update is announced to screen readers.
- **Given** the scan fails, **then** I see the reason and a *Try again* action.

### Epic E2 — Understand my DPDP readiness
**US-2.1 (M) ✅ Readiness score and risk level**
*As Priya (P1), I want one score and risk level, so that I can report status to leadership.*
- The score (0–100) counts only obligations that were automatically evaluated, weighted by severity.
- Risk level: **Low** (≥ 80, no blocker), **Moderate** (60–79), **High** (40–59 or any blocker), **Critical** (< 40).
- **Given** nothing could be evaluated, **then** the score shows "–" and risk shows *Unknown*.

**US-2.2 (M) ✅ Executive summary**
- The report opens with 3–5 plain-language sentences:
  - score and pass rate;
  - the number of blocker/critical issues and their penalty tier;
  - the top 3 fixes;
  - how many manual obligations remain;
  - days until obligations apply.

**US-2.3 (M) ✅ Obligation-wise status**
*As Priya (P1), I want to see each DPDP obligation's status, so that I know what is covered and what is not.*
- All 52 obligations are shown, grouped by theme. Each has an ID, summary, Act/Rule reference, check type and effective date.
- Each obligation has one status:
  - **Pass**: all linked checks evaluated and passed;
  - **Fail**: at least one linked check failed;
  - **Not evaluated**: the relevant target was not scanned;
  - **Manual**: cannot be checked by software.
- Status is shown by text or symbol (✓ ✗), not only by colour. The meaning of each obligation ID is printed in the report, not only shown on hover.

**US-2.4 (M) ✅ Deadline awareness**
- The report shows the days remaining until most obligations apply (13 May 2027), calculated from the scan date.
- Obligations with a different effective date (e.g. consent managers, 13 Nov 2026) show that date.

### Epic E3 — Know what to fix
**US-3.1 (M) ✅ Findings with evidence**
*As Neha (P3), I want each finding to show where and why, so that I can fix it without guessing.*
- Each finding shows:
  - severity, title and rule ID;
  - the linked obligations and DPDP clause;
  - evidence: file and line, or page URL, with a code/text snippet;
  - the rationale and a remediation.
- Personal identifiers in snippets are **masked** (e.g. `XXXXXXXX1010`). Secrets are never shown.

**US-3.2 (M) ✅ Fix these first**
- The report lists up to 5 failing rules ranked by severity, then by number of occurrences. Each shows the fix and the obligations it closes.

**US-3.3 (S) ✅ Filter and search findings**
- I can filter by severity and by target (Code / Website) and search the text. The filters work by keyboard.

**US-3.4 (S) ✅ Dismiss false positives**
*As Arjun (P2), I want to mark a finding as "not an issue" with a reason, so that noise does not hide real problems.*
- **Given** I mark a finding with a reason, **then** the same finding (same rule, target and location) in later scans of that target is moved to a *Suppressed* list. It is excluded from the score and keeps the reason.

### Epic E4 — What is checked in code
Each check below is one rule in `rulepack/rules.yaml`.

**US-4.1 (M) ✅ Personal-data inventory**
*As Priya (P1), I want a list of the personal-data types my code handles, so that I can answer "what do we collect?"*
- Identifiers are classified into categories:
  - Aadhaar, PAN, passport, voter ID, driving licence, bank, card, UPI;
  - health, biometric, credentials;
  - phone, email, name, address, location, date of birth, child/guardian, gender, device ID.
- Each category shows its occurrences, example identifiers and files. Sensitive and child categories are flagged.
- Words in string literals and comments do not count. UI/config names (e.g. `MOBILE_BREAKPOINT`) are ignored.

**US-4.2 (M) ✅ Security safeguard checks (s.8(5), Rule 6)**
Each condition below produces a finding with the severity shown:

| Condition | Severity | Rule |
|---|---|---|
| Real Aadhaar (Verhoeff-valid), PAN, card (Luhn-valid) or Indian mobile number hard-coded in source | Critical | CODE-SEC-001 |
| Personal data in a log statement, including statements spanning several lines | Critical | CODE-SEC-002 |
| Committed secrets (detected by Gitleaks) | Blocker | CODE-SEC-003 |
| MD5/SHA-1 used on passwords or personal data | Critical | CODE-SEC-004 |
| Sensitive data present with no encryption/masking code anywhere | Major | CODE-SEC-005 |
| No audit logging | Minor | CODE-SEC-006 |
| No log-retention configuration | Minor | CODE-SEC-007 |

**US-4.3 (M) ✅ Consent, rights, retention and children**
- **Given** personal data is present, **then** a finding is raised when there is:
  - no consent records (CODE-CON-001);
  - no deletion/retention logic (CODE-RET-001).
- **Given** the repo exposes HTTP routes, **then** a finding is raised when there is no endpoint for:
  - consent withdrawal (CODE-CON-002);
  - data access (CODE-DPR-001);
  - correction/erasure (CODE-DPR-002);
  - grievance (CODE-DPR-003);
  - nomination (CODE-DPR-004).
- **Given** child/guardian data is present, **then**:
  - no age-gate or parental-consent logic → **Critical** (CODE-CHD-001);
  - any tracking/ads SDK → **Blocker** (CODE-CHD-002).
- Third-party analytics, ads and AI SDKs are listed as processors (CODE-TP-001, informational).
- **Given** a condition does not apply (no personal data, no routes, no child data), **then** the rule is *Not evaluated*, not *Pass*.

### Epic E5 — What is checked on websites
**US-5.1 (M) ✅ Consent and trackers**
*As the product/marketing owner (P6), I want to know what trackers fire before and after consent, so that our banner and tags behave lawfully.*

| Condition | Severity | Rule |
|---|---|---|
| Known tracker loaded before any consent choice | Critical | WEB-CON-001 |
| Trackers or non-essential cookies present but no consent banner | Major | WEB-CON-002 |
| Pre-ticked consent/marketing checkbox on any crawled page | Major | WEB-CON-003 |
| Trackers still load after clicking *Reject* (fresh browser, banner's reject button clicked, page reloaded) | Critical | WEB-CON-004 |
| Banner has no reject / necessary-only option | Major | WEB-CON-005 |
| Banner has no preferences / manage option | Minor | WEB-CON-006 |

**US-5.2 (M) ✅ Privacy notice (s.5, Rule 3)**
- **Given** no privacy notice is found among the crawled pages, **then** WEB-NOT-001 (Major) is raised and the notice-content checks are *Not evaluated*.
- **Given** a notice is found, **then** it is checked (English and Hindi phrases) for:
  - personal data and purpose (WEB-NOT-002);
  - how to withdraw consent (WEB-NOT-003);
  - rights (WEB-NOT-004);
  - complaint to the Data Protection Board (WEB-NOT-005);
  - language (WEB-NOT-006);
  - DPO/contact (WEB-DPO-001), also searched on contact pages;
  - grievance (WEB-GRV-001), also searched on contact pages;
  - nomination (WEB-DPR-004).
- Transparency best-practice disclosures are reported as **Minor** and **excluded from the score**, because s.5 / Rule 3 do not expressly require them:
  - sharing with third parties (WEB-NOT-007);
  - retention period (WEB-NOT-008);
  - security safeguards (WEB-NOT-009);
  - cross-border transfer (WEB-NOT-010);
  - children (WEB-NOT-011);
  - Indian-language version (WEB-NOT-012).

**US-5.3 (M) ✅ Transport security**
- The site not being served over HTTPS raises WEB-SEC-001 (Critical).
- Missing HSTS, CSP, X-Content-Type-Options or X-Frame-Options raises WEB-SEC-002 (Minor).

**US-5.4 (S) ✅ Website observations**
- The report shows:
  - pages crawled;
  - privacy notice URL;
  - banner buttons;
  - the reject-test result;
  - trackers;
  - cookies (tracking / third-party);
  - forms collecting personal data;
  - Indian languages found;
  - security headers;
  - a screenshot.

### Epic E6 — Evidence and reporting
**US-6.1 (M) ✅ Download a PDF report**
*As Priya (P1), I want a PDF I can share with leadership and auditors.*
- The PDF contains everything on the dashboard, with expandable sections opened. It also includes the obligation register, the manual checklist, the rule-pack version, the legal-review status and the disclaimer.

**US-6.2 (M) ✅ Manual attestation checklist**
- Every obligation that cannot be checked automatically (27 in v1) is listed with its clause, so the DPO can collect evidence.

**US-6.3 (S) ✅ Machine-readable exports**
- JSON contains the full results, without the screenshot.
- SARIF 2.1.0 is valid for GitHub code scanning, with one rule per DPDP check and a DPDP reference in each result.

**US-6.4 (M) ✅ Honest positioning on every report**
- Every report states that it gives indicators, not legal advice or certification.
- It shows the mapping status: "draft — pending legal review" until counsel approves the rule pack.

### Epic E7 — Track progress over time
**US-7.1 (S) ✅ Scan history**
- The home page lists past scans with date, target, score, risk and status. History survives a server restart.

**US-7.2 (S) ✅ Compare with the previous scan**
- **Given** an earlier completed scan of the same targets, **then** the report shows the score change, the fixed findings and the new findings.

### Epic E8 — Prevent regressions in CI
**US-8.1 (S) ✅ Quality gate**
*As Arjun (P2), I want the build to fail when critical DPDP issues are introduced, so that problems are caught before release.*
- `dpdp-guard scan --repo . --fail-on CRITICAL` exits with code 1 when any unsuppressed finding is at or above the chosen severity, and with 0 otherwise. Reports (including SARIF) are always written.

**US-8.2 (S) ✅ GitHub Action**
- A reusable action runs the scan, uploads SARIF to code scanning and uploads the report as an artifact.

### Epic E9 — Operate the tool
**US-9.1 (S) ✅ Restrict access**
- **Given** an administrator sets a password, **then** every page except the health check requires it.

**US-9.2 (S) ✅ Fair use**
- Scans per client are limited per hour (default 20). Concurrent scans are limited (default 2). Additional scans queue.

---

## 6. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-1 | Performance | Repo ≤ 50k LOC plus 10-page website: report in < 3 min on 2 vCPU / 4 GB. |
| NFR-2 | Privacy of the tool itself | No telemetry. Code is deleted after the scan. Identifiers are masked in every output. Tokens are never persisted. |
| NFR-3 | Security | No scanning of private/internal addresses by default. Optional authentication. Rate limiting. Repo size and file limits. |
| NFR-4 | Accuracy | Precision ≥ 80 % on the pilot benchmark set. Every rule has passing and failing test fixtures. |
| NFR-5 | Traceability | Every rule cites a DPDP clause and maps to obligation IDs. Every report states its rule-pack version. |
| NFR-6 | Accessibility | Keyboard-operable. Visible focus. Status not conveyed by colour alone. Progress announced to screen readers. |
| NFR-7 | Usability | Responsive down to 390 px width. A first-time user completes a scan without help. |
| NFR-8 | Portability | Single Docker image. Runs on Windows, macOS and Linux via Python 3.11+. |
| NFR-9 | Maintainability | Legal mapping and detection dictionaries live in a versioned rule pack (YAML), changeable without code changes. |
| NFR-10 | Licensing | Only permissive or weak-copyleft dependencies, run unmodified (`THIRD_PARTY_NOTICES.md`). |

---

## 7. Constraints

| ID | Constraint | Impact |
|---|---|---|
| C-1 | **Legal:** software cannot determine full compliance; 27 of 52 obligations are organisational. | Product reports readiness and indicators plus a checklist, never "compliant". |
| C-2 | **Legal:** the obligation mapping is not yet reviewed by counsel; some Rule numbers and effective dates need gazette verification. | "Draft" status shown on every report; legal sign-off required before commercial launch. |
| C-3 | **Regulatory uncertainty:** cross-border restrictions (s.16) and Significant Data Fiduciary criteria depend on future government notifications. | Cross-border checks are informational; rule pack must be updatable quickly. |
| C-4 | **Technical:** detection is static and heuristic (names, patterns, page text); it cannot see runtime data flows, databases or logged-in pages. | Findings carry evidence; suppression for false positives; deeper analysis is v2. |
| C-5 | **Technical:** websites vary widely (consent platforms, single-page apps, bot protection). | Some sites cannot be fully analysed; such checks show *Not evaluated* with the reason. |
| C-6 | **Licensing:** components under AGPL, Elastic License 2.0 or non-commercial licences cannot be used in a hosted product. | Bearer, TruffleHog and DuckDuckGo Tracker Radar are excluded; we maintain our own tracker list. |
| C-7 | **Hosting:** the scanner needs git and a headless browser, so it cannot run on edge functions alone. | Container hosting required (e.g. Cloudflare Containers, a VM). |
| C-8 | **Language:** v1 understands English and a starter set of Hindi phrases only. | Notices in other Indian languages may be under-detected. |
| C-9 | **Time:** v1 built for a same-day showcase. | Pilot validation and benchmarks follow the showcase. |

---

## 8. Assumptions and dependencies

**Assumptions** (to validate in pilots)

| ID | Assumption |
|---|---|
| A1 | DPOs/CISOs buy; engineering teams use. |
| A2 | Users accept indicators plus a checklist as more useful than a binary "compliant" verdict. |
| A3 | Most target organisations host code on GitHub and have a public website. |
| A4 | The penalty-weighted severity model matches how users prioritise. |

**Dependencies**

| ID | Dependency |
|---|---|
| D1 | Gitleaks (secret detection). |
| D2 | Playwright / Chromium (website scanning, PDF). |
| D3 | GitHub for cloning. |
| D4 | Privacy counsel for rule-pack review. |
| D5 | Official gazette texts of the Act and Rules. |

---

## 9. Risks

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Users read the score as legal certification | M | H | Wording, disclaimer and "draft mapping" label on every report; no "compliant" language |
| R2 | False positives erode trust | H | M | Evidence on each finding; suppression; benchmark-driven tuning |
| R3 | Mapping errors (wrong clause or date) | M | H | Legal review gate; versioned rule pack; changelog |
| R4 | Competitors with funding move faster | M | M | Differentiate on code + website + evidence + CI |
| R5 | Rules amended or new notifications issued | M | M | Rule pack updatable without code changes; watch-list process |

---

## 10. Open questions

| # | Question | Owner |
|---|---|---|
| Q1 | Licence model: open-core vs commercial SaaS vs on-prem? | Product |
| Q2 | Who is the legal reviewer, and what is the sign-off SLA? | Product + Legal |
| Q3 | Is Oracle/MSSQL/database scanning needed for the first pilots (banks, government)? | Product |
| Q4 | Which persona pays: DPO, CISO or engineering? Pricing hypothesis? | Product |
| Q5 | Should the score exclude obligations not yet in force on the scan date? | Product + Legal |

---

## 11. Traceability

The ID in the code comments is the legacy requirement number (FR-x) that the code cites.

| Story | Code-comment ID | Rule IDs |
|---|---|---|
| US-1.1 – 1.4 | FR-1, FR-2.1, FR-3.1, FR-12.1, FR-13.2 | — |
| US-1.5 | FR-16.2 | — |
| US-2.1 – 2.4 | FR-4, FR-11.1 – 11.4 | — |
| US-3.1 – 3.4 | FR-5.3, FR-11.3, FR-11.7, FR-16.1 | — |
| US-4.1 – 4.3 | FR-2 | CODE-* |
| US-5.1 – 5.4 | FR-3, FR-12 | WEB-* |
| US-6.1 – 6.4 | FR-5, FR-11.8, FR-15.1 | — |
| US-7.1 – 7.2 | FR-11.5, FR-11.6 | — |
| US-8.1 – 8.2 | FR-15.2, FR-15.3 | — |
| US-9.1 – 9.2 | FR-14 | — |

Release history (what shipped when) is kept in `03-tasks.md`, not in this document.
