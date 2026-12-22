# DPDP Guard — Requirements

> **Status:** Implemented · **Created:** 2026-12-17 · **Last updated:** 2026-12-18  
> v1 scope. Extended by 09-product-v2-brief.md.  
> Results are shown as areas met and issues to fix, not a score, since v3 (12-v5.md).

## 1. Problem
Users ask: *"Is my software DPDP compliant, and what do I need to fix?"*

Organisations processing personal data in India must meet the DPDP Act 2023 and DPDP Rules 2025. Most obligations apply from **13 May 2027**. Today they cannot quickly see where their **code and website** stand against these obligations, where the problems are, or what to fix first. Assessment is manual, slow and goes stale.

**Product position:**
- Software cannot certify compliance: about half of the obligations are **process obligations** (contracts, breach procedures, DPO appointment) that leave no trace in code or websites.
- DPDP Guard automatically checks the obligations that leave technical evidence, shows proof for each finding, and lists the rest as a manual checklist.
- It reports **technical checks, evidence readiness and a release gate**, never "compliant".

**Two references are compared:**
- **A. The law:** the official gazette PDFs of the DPDP Act 2023 (No. 22 of 2023) and DPDP Rules 2025 (G.S.R. 846(E), 13 Nov 2025), stored in `rulepack/legal/` and served by the app. They are broken into an obligation register (`rulepack/obligations.yaml`). Each obligation has its clause, the official quote and its source.
  - The register has 52 obligations. This is our own breakdown, not an official count. Quotes and clause numbers are verified against the gazette (`docs/legal/RECONCILIATION.md`); the breakdown itself still needs counsel's review.
- **B. The organisation:** what the user gives us to scan, i.e. its code and/or website.

**Mapping chain:**
```
law clause → obligation (obligations.yaml) → check/rule (rules.yaml) → detector keywords/patterns (dictionaries/*.yaml) → evidence (file:line or URL)
```
- Changing wording, severity, mappings, keywords, trackers or field names is a YAML edit.
- Only a new kind of detection needs code.

## 2. Personas
| Persona | Needs |
|---|---|
| **DPO / Privacy lead** | Overall readiness, evidence for management/auditors, progress to the deadline |
| **Engineering lead** | Prioritised fixes mapped to code, including security safeguards (s.8(5)); stop new issues in CI |
| **Developer** | Exact file/line and how to fix |
| **Website / marketing owner** | Whether trackers and the consent banner behave lawfully |

## 3. Goals and non-goals
**Goals:**
- Show DPDP readiness for a repo and/or website in minutes.
- Give evidence-backed, prioritised fixes with DPDP clause references.
- Track progress between scans and block regressions in CI.

**Non-goals:**
- Legal advice or certification of compliance.
- Automatically fixing code or websites.

**Not in v1 (planned later):**
- Database scanning.
- AI-assisted reading of privacy policies (quotes the sentence relied on).
- Uploading policy documents to check process obligations.
- Per-organisation config file.
- Accept-path tracker test.
- Third-party/foreign host list.
- Privacy link next to each form.
- Logged-in pages.
- Mobile apps.
- Indian languages beyond Hindi.

## 4. User stories and acceptance criteria

### Epic 1 — Run a scan
**US-1.1 Scan a repository.** As an engineering lead, I want to scan my GitHub repo by URL.
- An `https://` repo URL is shallow-cloned, scanned and deleted afterwards. A non-https URL is rejected.
- A private repo works with a token. The token is never stored, logged or shown, and appears as `***` in errors.
- A repo over the size limit (default 500 MB) stops with a clear message.

**US-1.2 Scan a website.** As a DPO, I want to scan my public website.
- The site is loaded in a real browser without interaction.
- Up to 10 same-site pages are crawled, privacy/cookie/contact/grievance pages first.
- Pages come from links on the landing page **and from `sitemap.xml`**, so a privacy page that is not linked from the home page is still found.
- Private/internal addresses are refused.
- If the site can't be loaded, the error is shown and website obligations are *Not evaluated* (never *Fail*).

**US-1.3 Choose what to scan.** The user picks **Website**, **GitHub repository** or **Both**.
- Only the fields for that choice are shown: website URL; repo URL and optional token; or all three.
- The chosen fields are required.
- A code-hosting link (GitHub, GitLab, Bitbucket) in the website field is rejected with a message pointing to the repository option.
- The repository field accepts only `https://github.com/<owner>/<repo>`; anything else is rejected with a message pointing to the website option.
- Both checks run in the browser and again on the server.
- With *Both*, one report covers both and each finding is labelled Code or Website.

**US-1.4 Progress.**
- Only the steps for the chosen targets are shown:
  - repository: downloading → reading code files → checking for secrets;
  - website: crawling → testing the consent banner;
  - then applying DPDP rules.
- The current step and the elapsed time update live, and the report opens automatically when done.
- Failures show the reason.

### Epic 2 — Understand readiness
**US-2.1 Technical checks and evidence readiness**

Use [model 3.0](06-points.md) for both ledgers. Only conclusive technical outcomes and applicable manual duties count in their respective totals. Show missing scope and coverage separately. A Critical or Blocker failure caps the technical rating and fails the release gate.

**US-2.2 Executive summary.** 3–5 plain sentences:
- score and pass rate;
- blocker/critical count;
- top 3 fixes;
- process obligations needing manual evidence;
- days until 13 May 2027.

**US-2.3 Obligation status.**
- All 52 obligations from `rulepack/obligations.yaml` are shown by theme with ID, clause, check type and effective date.
- Clauses are shown in words ("Act Section 8(5)", "Rules, Rule 6(1)(a)") and link to the official gazette PDF at that page.
- Each has one status:
  - Pass when the evaluated checks passed. Only complete direct proof counts as system evidence.
  - Fail: any linked check failed;
  - Not evaluated: the target wasn't scanned or the condition doesn't apply;
  - Manual evidence (process obligation).
- Status is shown in words ("Pass", "Fail", "Not checked", "Manual evidence"), never by colour alone.

**US-2.4 Obligation detail.** Each obligation ID opens a detail view showing:
- the official quote, its source and links to the gazette PDF page;
- every linked check with its own status (Pass / Fail / Not evaluated);
- the findings and evidence behind any failure.

This makes the chain law → check → evidence visible.

**US-2.5 Report layout for each persona.** The report opens with the two ledgers and the release gate.
- **Overview** (DPO): summary, top fixes, status by area, change since the last scan;
- **Issues** (developer): one card per problem with fix, law and locations;
- **Obligations** (DPO / legal): all duties by area;
- **Website** (website owner) and **Code** (engineering lead): observations and inventory, shown only if that target was scanned;
- **Process checklist** (DPO).
The selected tab is kept in the URL so it can be shared.

### Epic 3 — Know what to fix
**US-3.1 Findings with evidence.**
- Findings are grouped by rule: one card per problem showing severity, title, number of places, remediation, DPDP clause and linked obligations.
- Each place shows where to change it and what was found. The location is clickable: the file and line on GitHub for code, the page URL for websites. Whole-codebase findings say so instead of showing a path.
- Identifiers are masked; secrets are never shown.

**US-3.2 Fix first.** Up to 5 failing rules, ranked by severity then occurrences.

**US-3.3 Filter.** Findings can be filtered by severity and target, and searched.

**US-3.4 Suppress.**
- A finding can be marked "not an issue" with a reason.
- Website decisions are scoped to one observation in one scan. Explicit repository and database exclusions remain available and cannot earn credit.

### Epic 4 — Code checks (rules in `rulepack/rules.yaml`)
**US-4.1 Personal-data inventory.**
- Identifiers are classified into categories: Aadhaar, PAN, passport, voter ID, licence, bank, card, UPI, health, biometric, credential, phone, email, name, address, location, DOB, child/guardian, gender, device ID.
- Each category shows occurrences, examples and files.
- Words in strings and comments, and UI/config names, are ignored.

**US-4.2 Security (s.8(5), Rule 6).**
- CODE-SEC-001: real Aadhaar (Verhoeff), PAN, card (Luhn) or mobile number in source.
- CODE-SEC-002: personal data in logs, including multi-line statements.
- CODE-SEC-003: secrets (Gitleaks).
- CODE-SEC-004: MD5/SHA-1 on passwords or personal data.
- CODE-SEC-005: sensitive data with no encryption/masking code.
- CODE-SEC-006: no audit logging.
- CODE-SEC-007: no log retention.

**US-4.3 Consent, rights, retention, children.**
- **If personal data exists:**
  - CODE-CON-001: no consent records.
  - CODE-RET-001: no deletion logic. The fix must keep data and logs for at least one year first (Rule 8(3), Rule 6(1)(e)).
- **If HTTP routes exist,** a missing endpoint for each of these raises a finding:
  - CODE-CON-002: consent withdrawal.
  - CODE-DPR-001: data access.
  - CODE-DPR-002: correction/erasure.
  - CODE-DPR-003: grievance.
  - CODE-DPR-004: nomination.
- **If child/guardian data exists:**
  - CODE-CHD-001: no age gate or parental consent.
  - CODE-CHD-002: tracking/ads SDK present.
- **Always:** CODE-TP-001 lists third-party analytics/ads/AI SDKs (info).
- If a rule's condition doesn't apply, the rule is *Not evaluated*.

### Epic 5 — Website checks
**US-5.1 Consent and trackers.**
- WEB-CON-001: trackers before any consent choice.
- WEB-CON-002: trackers/cookies but no banner. Banners rendered inside an iframe (some consent platforms) count as banners, and their Reject button is used for WEB-CON-004.
- WEB-CON-003: pre-ticked consent box.
- WEB-CON-004: trackers still load after clicking the banner's Reject.
- WEB-CON-005: no reject option.
- WEB-CON-006: no preference option.

**US-5.2 Privacy notice (s.5, Rule 3).**
- WEB-NOT-001: no notice found. The notice content checks are then *Not evaluated*.
- **Otherwise the notice is checked for:**
  - WEB-NOT-002: data and purpose.
  - WEB-NOT-003: withdrawal of consent.
  - WEB-NOT-004: rights.
  - WEB-NOT-005: complaint to the Data Protection Board.
  - WEB-NOT-006: language.
  - WEB-DPO-001: DPO/contact (also checked on contact pages).
  - WEB-GRV-001: grievance, including the published response period of at most 90 days (Rule 14(3)); also checked on contact pages.
  - WEB-DPR-004: nomination.
- **Informational inventory**
  - WEB-NOT-007: sharing.
  - WEB-NOT-008: retention period.
  - WEB-NOT-009: security.
  - WEB-NOT-010: cross-border.
  - WEB-NOT-011: children.
  - WEB-NOT-012: Indian-language version (s.5(3) allows English *or* an Eighth Schedule language, so this is advisory).

**US-5.3 Transport.**
- WEB-SEC-001: no HTTPS.
- WEB-SEC-002: missing HSTS/CSP/X-Content-Type-Options/X-Frame-Options.

**US-5.4 Observations.** Show:
- pages crawled;
- notice URL;
- banner buttons and reject-test result;
- trackers and cookies;
- forms collecting personal data;
- Indian languages;
- headers;
- redacted observation metadata without screenshots.

### Epic 6 — Reports
**US-6.1** Download PDF (every tab printed in full), JSON (no screenshot) and SARIF 2.1.0.

**US-6.2** A **process obligations** checklist lists every obligation that can't be checked from code or a website, with its clause, so the organisation can collect evidence.

**US-6.3** Every report shows the disclaimer ("indicators, not legal advice"), the rule-pack version and the legal-review status (draft → text-verified → approved by counsel).

### Epic 7 — Progress and CI
**US-7.1** Scan history persists across restarts and shows date, target, technical result and confirmed findings.

**US-7.2** Rescans compare matching model, pack, scope, settings and eligible rules. Otherwise show Not comparable.

**US-7.3** `dpdp-guard scan [--fail-on <SEVERITY>]` exit codes:
- 2 if the scan is incomplete: a requested target failed, or had no files or pages to scan. No score or risk is given, and the report says why;
- 1 for a confirmed finding at or above the CLI threshold (default Critical), with explicit opt-in for possible findings.
- 0 otherwise;
- always writes the reports.

**US-7.5** Evidence never contains a personal-data value. Validated identifiers keep only the last 4 characters. Any other run of 8 or more digits in a snippet is masked the same way, except ISO dates. This applies to HTML, PDF, JSON and SARIF.

**US-7.4** A GitHub Action runs the scan and uploads SARIF and the report.

### Epic 8 — Operation
**US-8.1** If `DPDP_PASSWORD` is set, every page except `/healthz` requires it.

**US-8.2** Scans are rate-limited per client per hour (default 20) and run concurrently up to a limit (default 2).

## 5. Non-functional requirements
- **Performance:** a 50k-LOC repo plus a 10-page site reports in < 3 min.
- **Privacy:**
  - no telemetry;
  - code deleted after the scan;
  - identifiers masked in all outputs;
  - tokens never persisted.
- **Traceability:**
  - every rule cites a DPDP clause and obligation IDs;
  - the legal mapping and detection keywords live in the versioned rule pack (YAML), not in code.
- **Quality:** every rule has passing and failing test cases.
- **Accessibility:**
  - keyboard operable;
  - visible focus;
  - no colour-only status;
  - responsive to 390 px.
- **Licensing:** only permissive or weak-copyleft dependencies, run unmodified.

## 6. Constraints
- Software cannot determine full compliance. Process obligations stay manual.
- The law text is verified against the gazette, but the breakdown into obligations, severities and checks is our own until reviewed by counsel.
- Cross-border (s.16) and Significant Data Fiduciary rules depend on future government notifications.
- Detection is static and heuristic. It cannot see runtime data flows, databases or logged-in pages.
- Notice checks cover English and a starter set of Hindi phrases only.
- The scanner needs git and a headless browser, so it must be hosted in a container.
- AGPL, Elastic License and non-commercial components can't be used.
