# DPDP Guard — Build Plan (step by step)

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
- **Status:** ◐ (duties are checked against the text; counsel review is still open; see Step 17)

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

## Stage 4 — Next round (decide each "Ask first" before building)

### Step 14. Make results explainable
- **Ask first:** Does every "Not checked" need a visible reason? Should the report list the pages and folders that were scanned?
- **Do:** record a reason for each skipped rule. Move the scan scope into `scan_scope.yaml`. Show the scope in the report.
- **Done when:** a reviewer can tell from the report alone what was and was not checked, and why.
- **Status:** ☐

### Step 15. Let users choose what to scan
- **Ask first:**
  - Should users list pages to always check or skip, and folders to include or exclude?
  - Should the crawler follow links one level deeper?
  - Should these choices be in the UI, the CLI, or both?
- **Do:** add the fields, validation and crawler changes. Show the choices in the report.
- **Done when:** a page or folder the user listed is scanned, and one they excluded is not.
- **Status:** ☐

### Step 16. Accuracy
- **Ask first:**
  - Which Indian languages come first, and who provides the wording?
  - Should we check the language of the consent request (s.6(3))?
  - Should rule titles be neutral?
  - Should field names in JSON and XML files be read?
- **Do:** add language phrases and tests, the new language rule, the title changes and wider personal-data detection.
- **Done when:** a notice written only in Tamil passes, and the new tests pass.
- **Status:** ☐

### Step 17. Presenting and sign-off
- **Ask first:**
  - Is a 3-page management PDF needed?
  - Should there be one link box instead of two?
  - Who is the legal reviewer, and by when?
- **Do:** build the summary PDF and the single link box. Run the counsel review and record the approval.
- **Done when:** the report shows "mapping approved by counsel".
- **Status:** ☐

---

## Later (each needs its own Step 1–4 before it is planned)
- Database scanning.
- AI reading of privacy policies.
- Uploading policy documents as evidence.
- Logged-in pages.
- GitHub login.
- Cross-border transfers (X1).
- Presidio and Opengrep.
- GitLab support and SonarQube export.
