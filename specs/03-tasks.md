# DPDP Guard — Build Plan (step by step)

> **Status:** Implemented · **Created:** 2026-12-17 · **Last updated:** 2026-12-18  
> Build plan for v1 (steps 1-22), completed.  
> Written before v3: where it mentions a score, grade or the Overview page, see 12-v5.md for what is shown today.

This is the plan written **before** building. Follow the steps in order. Do not start a step until the one before it is closed.

Each step has four parts:
- **Ask first:** questions to settle with the product owner, or the facts to confirm, before any work starts.
- **Do:** the work, in order.
- **Done when:** the check that closes the step.
- **Status:** ☐ not started · ◐ in progress · ☑ done.

Every build step ends the same way: tests pass, the affected screen is checked on desktop and at 390 px, the specs are updated, commit and push.

---

## Stage 1 — Decide what we are building

### Step 1. Problem and users
- **Ask first:**
  - Who uses it? (DPO, engineering lead, developer, website owner.)
  - What decision does each of them make from the result?
  - What happens if a result is wrong? Does it need a legal disclaimer?
- **Do:** write the problem statement, personas and non-goals in `01-requirements.md` §1–2.
- **Done when:** every persona has one sentence saying what they need from a report.
- **Status:** ☑

### Step 2. Source of truth (the law)
- **Ask first:**
  - Which texts count as official? (Act 2023, Rules 2025 G.S.R. 846(E).)
  - Which commencement dates apply?
  - Who signs off our reading of the law?
- **Do:** store both PDFs in `rulepack/legal/`. Record the dates. Break the law into numbered duties, each with a quote and a section reference (`obligations.yaml`).
- **Done when:** every duty has a gazette quote, and the counsel review is scheduled.
- **Status:** ◐ (duties are checked against the text; counsel review still open; runs in parallel with Steps 14–21)

### Step 3. What can a tool check, and what cannot it?
- **Ask first:**
  - For each duty: can code show it, can the website show it, or is it paperwork only?
  - What is out of scope for now? (Databases, logged-in pages, AI reading of policies.)
- **Do:** mark every duty `auto` or `manual`. List the gaps.
- **Done when:** each of the 52 duties is either linked to a rule or marked manual.
- **Status:** ☑

### Step 4. Inputs and outputs
- **Ask first:**
  - Website, GitHub repo, or both?
  - Private repos: how is the token handled?
  - Which formats? (Dashboard, PDF, JSON, SARIF.)
  - Is a score wanted, and how should risk be described?
- **Do:** write the user stories (US-x.y) with acceptance criteria.
- **Done when:** every story has testable acceptance criteria.
- **Status:** ☑

### Step 5. Technology and licences
- **Ask first:**
  - Must everything be free for commercial use? (Rejected tools: AGPL, Elastic, non-commercial licences.)
  - Where will it run, and on what budget?
- **Do:** choose the stack (FastAPI, Playwright, Gitleaks, SQLite). Record the decisions in `02-design.md`.
- **Done when:** every dependency's licence is listed and allowed.
- **Status:** ☑

---

## Stage 2 — Build the core

### Step 6. Rule pack
- **Ask first:** Which severity scale should we use? Who can edit rules without touching code?
- **Do:** write `rules.yaml`, where each rule has an id, severity, linked duties, a reason and a fix. Put the keyword lists in `dictionaries/*.yaml`.
- **Done when:** a mapping check confirms that every automatic duty has at least one rule.
- **Status:** ☑

### Step 7. Code scanner
- **Ask first:**
  - Which file types and folders should be scanned or skipped?
  - What are the size limits?
  - How should personal data found in code be masked?
- **Do:** clone the repo, then run three checks: personal data by field name, personal data by value (Aadhaar, PAN, card numbers and mobile numbers, each validated), and secrets with Gitleaks.
- **Done when:** the demo app produces the expected findings and no false positives on the clean sample.
- **Status:** ☑

### Step 8. Website scanner
- **Ask first:**
  - How many pages should it visit, and which ones?
  - Should it test both the accept and reject choices on a consent banner?
  - Which languages should it recognise?
- **Do:** crawl the site (start page, links and sitemap, ranked by priority words). Check the consent banner, trackers that load before consent, the privacy notice and the grievance contact.
- **Done when:** both demo sites give the expected pass and fail results.
- **Status:** ☑

### Step 9. Engine: status, score and risk
- **Ask first:** How should "not checked" count towards the score? Should a single blocker force High risk?
- **Do:** evaluate each rule, roll the results up to duties, then calculate the weighted score and the risk band.
- **Done when:** unit tests cover every status path.
- **Status:** ☑

### Step 10. Report and UI
- **Ask first:** Which tab does each persona open first? How should legal references be shown?
- **Do:** build the dashboard with the Overview, Issues, Obligations, Website, Code and Checklist tabs. Add the duty detail page with the quote, clickable law links and code links, plus PDF, JSON and SARIF exports.
- **Done when:** all four personas can find their answer, and the report has no overflow at 390 px.
- **Status:** ☑

### Step 11. History, security and operations
- **Ask first:** Should there be a password? How long should scans be kept? What rate limits do we need?
- **Do:** add SQLite history, comparison with the previous scan, "not an issue" marks, basic auth, a rate limit, a private-network block and wrong-link checks.
- **Done when:** the security tests pass and tokens are never stored or logged.
- **Status:** ☑

### Step 12. CLI and CI
- **Ask first:** Which CI systems do we support first? What exit codes should the CLI use?
- **Do:** add the CLI with `--fail-on`, a GitHub Action and SARIF upload.
- **Done when:** the Action fails a pull request that contains a blocker.
- **Status:** ☑

---

## Stage 3 — Release

### Step 13. Hosting
- **Ask first:** Free (Hugging Face) or paid (Render, about $7/month)? Who owns the account? Should it have a password?
- **Do:** deploy, set the secrets, and run one scan of each type.
- **Done when:** the public link works and Gitleaks runs.
- **Status:** ◐ (Hugging Face is blocked by an account quota; the laptop tunnel works for now)

---

## Stage 4 — Next round (merged plan; see `docs/strategy/merged-review-decisions.md`)

### Step 14. Make results honest and safe
- **Ask first:** Which scans and tools must succeed by default in CI? Who may export results?
- **Do:**
  1. Run states, with exit codes 0 = complete and clean, 1 = finding, 2 = incomplete.
  2. An empty or failed scan withholds the result.
  3. One redaction allowlist for HTML, JSON, SARIF, PDF, logs and the database; screenshots off.
  4. Host allowlist on every request and redirect; reject symlinks outside the scan root.
  5. Rule pack inside the wheel; pinned tools; safe Action inputs.
  6. Fix the page links: Rule 11 → p.28, s.10(2) → p.9, Rule 14(3) → p.30.
- **Done when:** an empty folder returns no score, a missing target exits 2, no fixture value appears in any output, and a clean wheel install works.
- **Status:** ☑ v1.4.0
  - Run states and exit codes 0/1/2; an empty or failed scan gives no score, with a red notice.
  - Masking safety net for every output.
  - Request guard on all browser traffic; TLS verified; site comparison fixed for `co.in`; symlinks skipped; a Gitleaks failure is no longer a pass.
  - Rule pack bundled in the wheel; Gitleaks checksum verified; Action inputs quoted; artifacts kept 7 days.
  - Page links fixed (Rule 11 → 28, s.10(2) → 9, Rule 14(3) → 30).
  - Tests: `tests/test_v14.py` (7 new; 24 in total pass).
  - Not done yet: one allowlist for logs and the database, and screenshots off by default. Both move to Step 15 with the evidence model.

### Step 14b. Use standard open source in place of home-made parts
- **Ask first:** Approve Presidio with pattern recognisers only (no name or address detection in v1); phonenumbers; tldextract.
- **Do:**
  1. Replace `validators.py` detection with Presidio Analyzer (IN_AADHAAR, IN_PAN, IN_GSTIN, IN_PASSPORT, IN_VOTER, IN_VEHICLE_REGISTRATION, credit card, email) and phonenumbers.
  2. Mask with the same detector.
  3. Replace the suffix list with tldextract.
  4. Update `THIRD_PARTY_NOTICES.md`.
- **Done when:** existing tests pass, new Indian IDs are detected, and false positives on the demo do not increase. See `docs/strategy/open-source-stack.md`.
- **Status:** ☑ v1.5.0
  - `validators.py` now uses Presidio (blank tokenizer, no model) plus phonenumbers. The categories and thresholds are in `code_patterns.yaml` under `identifiers:`.
  - Masking uses the same detector.
  - tldextract runs offline for site checks.
  - Demo findings unchanged; no new false positives on our own code. The new IDs (passport, voter ID) are detected only with context words.
  - 25 tests pass.

### Step 14c. Report and scan screens redesign (from the UI brief)
- **Ask first:** Approve the external UI brief and copy file, including rule-level exclusion.
- **Do:**
  1. Keep all screen wording in `src/dpdp_guard/ui_copy.json` (step text, rule titles and review hints, manual-review questions, duty labels). JSON, SARIF and stored findings keep the engine wording.
  2. Progress page: "Step N of M", per-step headings, elapsed time, a reconnect notice, and ticks only for steps the server confirms (`step_log`).
  3. Issues tab: one row per rule, INFO matches moved to Scan evidence, search over title / rule ID / file / page, severity and source filters, an empty-filter state, and a detail dialog with Previous / Next.
  4. Exclude matching findings for this organisation, with a required reason, from the dialog. Each exclusion is listed with its scope and reason.
  5. Manual review: read-only questions with suggested evidence, When to review / What to check, an area filter and "Show more questions". The checkboxes are removed.
  6. Duty wording: Match found / No match in checks run / Not checked / Manual review. The score is withheld when a scan is incomplete, including on Recent scans. No universal countdown.
  7. Compact header with one Export menu, a Scan details disclosure, a scope statement and the brief's colour tokens. On phones: a section selector, a filters toggle and a full-screen dialog.
  8. Old links still work: `#findings`, `#process`, `#website` and `#code`.
- **Done when:** 6 issue rows are visible at 1366×768, the first result is visible at 390×844, there is no horizontal overflow at 320, 390, 768 or 1366, and print, PDF, JSON and SARIF still work.
- **Status:** ☑ v1.6.0. 30 tests pass. Measured: first issue row at y=412 at 1366×768 (6 rows visible), y=431 at 390, y=556 at 320. Overflow 0 px at every width tested.

### Step 15. Correct the law and evidence model
- **Ask first:** Who owns legal review? Which actors are supported at launch?
- **Do:**
  1. Requirement instances per actor, activity and event, grouped under the 52 IDs.
  2. New keys: SCOPE, GROUND, EXEMPT, STATE/RESEARCH, CHILD-EXCEPTION, CM, ORDERS, ACTOR.
  3. Statuses: Proved (system/document), Attested, Failing, Not applicable, Needs evidence (default), plus Upcoming, Applicability unknown and Date unverified.
  4. Evidence counts and coverage instead of the risk score.
  5. A confidence field (Confirmed / Possible / Needs review) on the 41 rules.
  6. Evidence requests for the 27 manual items.
  7. Act dates shown as "authority pending"; exact clause spans.
  8. New disclaimer wording in every export.
- **Done when:** all 52 IDs resolve, the 27 manual items have requests, and each rule has positive, negative and incomplete fixtures.
- **Status:** ◐ v1.8.0
  - Built: `assurance.py` with the statuses Failing, Needs evidence, Applicability unknown, Attested, Risk accepted, Proved (system), Proved (document), Not applicable, plus the Upcoming flag. Coverage (accepted proof ÷ applicable duties, and due-now) replaces the score on every screen; `score`/`risk` stay in JSON as deprecated fields.
  - Confidence (Confirmed / Possible) on all 47 rules; the CI gate blocks only on Confirmed findings (`--include-possible` restores the old gate).
  - Profile and scan contradictions are flagged (for example "no children" while child data is found).
  - Not yet: per-actor and per-activity instances, the new keys (SCOPE, GROUND, CM, ORDERS, ACTOR), "Date unverified", positive/negative/incomplete fixtures for every rule.

### Step 16. Onboarding, organisation policy and SSO
- **Ask first:** Approve the 5-stage questions, "law is the floor", Keycloak, and the persona roles.
- **Do:**
  1. Onboarding (applicability and policy values, pre-filled from scans).
  2. Organisation policy file with law limits.
  3. Template-based organisation rules.
  4. Keycloak OIDC/SAML login, role checks and audit log.
- **Done when:** a new organisation signs in with SSO, completes Stages 1–3, and sees applicable and not-applicable duties with their reasons.
- **Status:** ◐ v1.8.0
  - Built: organisation profile page (12 questions from `rulepack/applicability.yaml`; answers are data, every change audited); applicability triggers (scope, research, SDF, children, guardian, Third Schedule erasure, Consent Manager, processors, transfers) with the clause quoted.
  - SSO: OpenID Connect via Authlib (Keycloak recommended), 8 roles from the token, a permission matrix in `auth.py`, permission checks on every write, and an audit log page. Basic and open modes remain for small and local installs.
  - Not yet: organisation policy layers (stricter-than-law rules), multiple organisations / business units, per-activity exemptions, tested against a live Keycloak (unit-tested with sample claims only).

### Step 17. Read-only database discovery (built for lakhs to crores of rows)
- **Ask first:** Which pilot database? Are opt-in sampling and aggregate queries permitted? What scan window, concurrency and budgets? Is a read replica available?
- **Do:** follow `docs/strategy/database-scan-performance.md`.
  1. Four passes: metadata, then statistics, then sample (`TABLESAMPLE` / primary-key range), then aggregates on confirmed columns.
  2. Protections: read-only, statement and lock timeouts, concurrency of 2, load guard, budgets, stop button.
  3. Streaming, worker pools, early stop and incremental re-scans.
  4. SQLAlchemy reflection; PostgreSQL first, then MySQL.
  5. Store only counts and masked examples, written in bulk.
- **Done when:** the benchmark meets the targets: 500 tables in under 10 minutes, under 5 seconds per 1-crore-row table, under 5% extra CPU on the source, no blocked writers, under 500 MB of memory, and a re-scan with no changes in under 1 minute. Also: no writes and no raw values leave the agent, and precision and recall are published.
- **Status:** ◐ v1.7.0. First version built; defaults chosen because the pilot questions are still open (PostgreSQL and MySQL/MariaDB, sampling on, 100 values per column, concurrency 2).
  - Built: `scanners/database.py` (passes 1–3 plus per-table aggregation), read-only session, 5 s statement and 1 s lock timeouts, table budget (500) and time budget (10 min), stop button, masked examples only, password never echoed. CLI `--db`; web form only for hosts in `DPDP_DB_ALLOWED_HOSTS`, never local files.
  - Six rules (`DB-SEC-001/002/003`, `DB-RET-001`, `DB-CHD-001`, `DB-INV-001`). Rule pack 1.4.0.
  - Benchmark on PostgreSQL 16 (one machine, synthetic data): 502 tables including a 1-crore-row table in 34 s; that table sampled in 0.001 s; peak memory 135 MB; writes refused.
  - Not yet: incremental re-scan, load guard (pause when the source is busy), CPU-on-source measurement, a no-blocked-writers check, published precision/recall, MySQL benchmark.

### Step 18. Guided evidence and documents (no AI model)
- **Ask first:** Which document types and reviewers come first?
- **Do:**
  1. Evidence request forms for all 27 manual items, starting with G2/S6 (contracts) and N8 (old-user notices).
  2. Checklists per document. For example, the contract checklist asks "Does it contain a security clause? Paste the clause"; the reviewer confirms.
  3. Notice and policy coverage checks by phrase lists, like the website notice check.
  4. Fixed templates for drafts (notice, retention schedule, breach plan, processor clauses) with fields filled from onboarding and scan facts.
  5. Explanations written once per rule and per persona in the rule pack.
- **Done when:** every manual ID has a form, a checklist and a reviewer step, and every draft is generated from templates without any model.
- **Status:** ◐ v1.8.0 (no AI model)
  - Built: evidence per duty (document upload with type sniffing and SHA-256, attestation, risk acceptance with owner and expiry); reviewer checklists for 11 document types in `rulepack/evidence_checklists.yaml`; accepting a document requires every item ticked; a reviewer can reject with a note.
  - Not yet: document templates, phrase-list coverage checks on uploaded notices and policies.

### Step 19. Verifiable packs and monitoring
- **Do:** signed manifest and offline verifier, scheduled scans, comparison of comparable scans, and expiry and drift alerts.
- **Done when:** a reviewer can trace a finding to its clause and detect a changed file, and lost scope never counts as a fix.
- **Status:** ◐ v1.9.0
  - Built: signed evidence pack (`pack.py`: manifest of SHA-256 hashes signed with Ed25519; report, assessment, profile, audit log and accepted documents) and an offline verifier (`dpdp-guard verify pack.zip --public-key key.pem`) that names any changed, missing or extra file. Public key at `/pack/public-key`.
  - Comparisons: a finding counts as fixed only if the same target was scanned completely and the same rule ran; otherwise it is "not re-checked", and exclusions are listed separately.
  - Scheduled re-scans (daily, weekly, monthly) for public repositories and websites; database scans are not scheduled from the web because the connection string is never stored.
  - "Needs attention" list and `/alerts.json`: expired and expiring evidence and risk acceptances, documents awaiting review, a stale profile, new issues, lost scope, incomplete scans, cases due within 24 hours.
  - Not yet: e-mail or chat delivery of alerts, key rotation and a published key directory.

### Step 20. Cases and clocks
- **Do:**
  1. Rights requests and the 90-day grievance clock.
  2. Breach: the initial notices, then the 72-hour report.
  3. Processor stop receipts.
  4. Ticketing integration; every outgoing action needs approval.
- **Status:** ◐ v1.9.0
  - Built: case types as data (`rulepack/cases.yaml`): grievance and rights requests (90 days at most, s.13 and Rule 14), breach (72-hour detailed report from the moment of awareness, Rule 7(2)(b); "without delay" notices; optional CERT-In 6 hours), and consent withdrawal with per-processor stop receipts (7-day policy target, labelled as policy). Law and policy deadlines are labelled differently.
  - Rule 7 notice contents are checklists that must be confirmed before the step is marked done.
  - Outgoing tickets go to one https webhook (Jira, ServiceNow and others) only after approval by someone other than the requester (with SSO).
  - Not yet: native Jira/ServiceNow connectors, rights-request intake form for the public, notice templates.

### Step 21. Pilot, pricing, hosting and name
- **Do:**
  1. Run the benchmark: synthetic shop, missing processor safeguard clause, withdrawn marketing purpose.
  2. Customer-hosted pilot.
  3. Test the pricing tiers.
  4. Clear a new product name.
- **Status:** ◐ Item 1 built (`tests/test_benchmark.py`): synthetic shop (code + database), a processor contract missing the safeguards clause (cannot be accepted, stays unproved), and a withdrawn marketing purpose (case stays open and is flagged until every processor confirms). Items 2–4 are business decisions for the owner: pilot customer and hosting, pricing tiers, product name.

## Step 22 · A clean scan is not proof (production review, part A)
- **Why:** An external review of v1.3 showed one comment (`# consent`) or one word ("correct") could turn duties from Fail to Pass. Re-run on v1.9: the empty folder and missing-profile cases were already fixed, but `# consent` still moved C7 to "Proved (system)".
- **Do:**
  1. "Proved (system)" only when every linked check ran and each is marked `proof: true` (it observes behaviour directly: HTTPS, trackers before consent, trackers after Reject). Otherwise a clean scan leaves the duty at Needs evidence, labelled "scan found no issue (not proof)".
  2. Re-map detectors per the review: CODE-SEC-002 → S1; WEB-SEC-001 → S1; WEB-SEC-002 → hardening only; WEB-NOT-001 → N1; WEB-NOT-003 → N3; WEB-NOT-004 → N4; WEB-CON-002 and WEB-CON-005 → C1; WEB-DPR-004 → P5.
  3. Remove weak rights keywords ("correct", "access your").
  4. Keep the review's experiments as release tests (`tests/test_proof.py`).
- **Status:** ☑ Rule pack 1.5.0. Today no duty can reach "Proved (system)" from scans alone, because every duty also links keyword or pattern checks. That is intended: proof comes from documents, cases or future behavioural tests.
- **Not yet:** the 16-case withdrawal simulation becomes a release test in part C, once the withdrawal journey exists.

Counsel review of the mapping runs in parallel; it is required before any "approved" claim.

---

## Later (each needs its own Step 1–4 before it is planned)
- ~~Database scanning.~~ Built in Step 17.
- AI reading of privacy policies.
- ~~Uploading policy documents as evidence.~~ Built in Step 18.
- Logged-in pages.
- GitHub login.
- Cross-border transfers (X1).
- Presidio and Opengrep.
- GitLab support and SonarQube export.
