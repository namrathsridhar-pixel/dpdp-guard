# 09 · DPDP Guard v2: product brief for the next build

> **Status:** Implemented · **Created:** 2026-12-20 · **Last updated:** 2026-12-20  
> Built and merged into main (cac29f5), including laptop verification; SQL Server and MongoDB scanners not built.  
> Parts were hidden in v3 (the score, grades, the Products page and the Learn pages); what the product shows today is in 12-v5.md.

Audience: the AI engineer taking over this repository. Read this whole file before writing code.
Owner: the repository owner (Tarento). The owner works on Windows PowerShell.

---

## 0. How to work

1. **Research first, then plan, then build.** Do sections 2 and 3 before you change code. Write what you find to
   `specs/10-research.md` and your plan to `specs/11-plan.md`. Then build in small commits, keeping the tests green.
2. **Keep what is strong** (section 4). This is a refactor and upgrade, not a rewrite.
3. **No proofs of concept.** Every screen, label and number must look and behave like a shipped product. Nothing may
   be half-built, read "TODO" or "coming soon", or show placeholder data, lorem ipsum or empty states with no guidance.
4. **Accuracy beats coverage.** We tell organisations whether they comply. A false "Passed" is worse than a "Needs
   review". Every check needs evidence, a DPDP Act **and** DPDP Rules 2025 reference where one applies, and a labelled
   test.
5. **Before you finish:** run the full test suite, run end-to-end checks on all three scan types in a real browser,
   take screenshots, update `HANDOFF.md`, and commit with the attribution trailers in the repository's history.
   Do not push to `main` without the owner's approval.

---

## 1. Current state (Dec 2026)

- **Branches:** `main` holds everything up to the merge of PRs #4–#8. Branch `feat/criteria-report` is ahead of
  `main` and holds:
  - the criteria-first report;
  - evidence for passed checks;
  - the Provisional score;
  - the data register;
  - register reconciliation of values found in databases;
  - Rules 2025 citations (rule pack 1.8.1).

  **Start from `feat/criteria-report`.** Merge it into `main` once the owner approves.
- **Stack:** FastAPI, Jinja2, SQLite (app store), Playwright/Chromium, Presidio (blank spaCy pipeline), phonenumbers,
  Gitleaks, SQLAlchemy (PostgreSQL, MySQL, SQLite). All permissive open-source licences. **Never use Semgrep
  registry rules** (their licence restricts commercial SaaS use).
- **Rule pack** (`rulepack/`): 47 rules (24 website, 17 repo, 6 database) and 52 obligations, each obligation with a
  verbatim quote and its Gazette source. Act and Rules PDFs are in `rulepack/legal/`, with a page map.
- **Specs:**
  - `specs/06-points.md`: scoring model 4.0;
  - `specs/07-repo-scan.md`;
  - `specs/08-criteria.md`: the 10 criteria, verdict, Provisional score, data register.
- **Test dataset:** `github.com/namrathsridhar-pixel/dpdp-guard-test-datasets` ("Academy": 120k fictional officials,
  34 tables, 8.2M rows, planted cases plus a remediation script). Expected results (deep mode) all pass, **except
  one: use of data after consent is withdrawn (857 rows) has no rule yet.**
- **Tests:** 327 passing, including a labelled accuracy benchmark (precision ≥ 0.95, recall ≥ 0.90).

---

## 2. Market research (do this first, with web search)

Study the leading tools and write down, for each one: what it detects, how it scores, how it shows evidence, what
its UX does well, and its pricing model.

- **India / DPDP-specific:** Privy (IDfy), Concur, Tsaaro, Leegality consent, Digio, Protecto, Arrka, Securiti's
  DPDP module, OneTrust DPDP templates, and any DPDP-native startups you find. Include government guidance (MeitY
  FAQs, the Data Protection Board).
- **Privacy and data discovery:** OneTrust, Securiti, BigID, Transcend, Osano, TrustArc, DataGrail, Ketch, Collibra
  Privacy, Microsoft Purview, Google Cloud DLP, AWS Macie.
- **Website and cookie scanning:** Cookiebot, CookieYes, Usercentrics, Osano, Blacklight (The Markup), webXray.
- **Code scanning:** SonarQube (quality gates, ratings, the "clean as you code" new-code focus), Snyk, GitGuardian,
  Semgrep, Bearer (privacy SAST), Privado (privacy code scanning and data flows), HoundDog.ai.

**Output:** a feature matrix (ours against theirs), the top 15 gaps, and the 5 things we can do that **none** of them
does for DPDP.

---

## 3. Why us and not "just ask an LLM"

The product must answer this objection with evidence. Build and **show** what an LLM chat cannot do:

1. **Observe real behaviour.** A real browser runs consent journeys (before any choice, reject, accept, preferences)
   and records which trackers fire and which cookies are set. An LLM reading HTML cannot see this.
2. **See everything, deterministically.** Every file in a repo, every table in a database, with the same result on
   every run. Each finding has a fingerprint, so it can be tracked across scans.
3. **Validate, not guess.** Aadhaar Verhoeff checksum, PAN structure, Luhn for cards, Indian phone rules, and masked
   evidence.
4. **Keep data private.** Values never leave the customer's network; only masked evidence is stored. No prompts carry
   personal data.
5. **Cite the law exactly.** Every result links to the exact section, Rule and page in the Gazette PDF. Version the
   rule pack (e.g. 1.8.1) and sign it.
6. **Reconcile.** Compare what the organisation declares (register, policies, privacy notice) with what is actually in
   its code, site and databases. No LLM has both sides.
7. **Show history and accountability.** Trends, regressions, who reviewed what and when, an audit trail, and a
   CI/CD release gate.
8. **Measure accuracy publicly.** The labelled corpus and precision and recall per rule, shown on a "How we test"
   page.

An LLM may be used **only** for optional explanations or drafting notice text. It must never decide a result, and
never receive raw personal data.

Put this argument on the landing or overview page as a short, confident comparison.

---

## 4. Keep these (they are strong)

- The rule pack with verbatim quotes and Gazette sources; the obligation pages; links to the exact PDF page.
- Evidence-only findings: masked values; no cookie values, query strings, credentials or raw HTML stored.
- Confidence levels (Confirmed means Failed, Possible means Needs review), the review workflow (Confirmed / Not an
  issue / Accepted risk with expiry), and fingerprints.
- The consent journeys in the website scan; the syntax-tree log checks in the repo scan; the four safe passes in the
  database scan (catalogue, statistics, bounded sample, aggregate) with a read-only session and timeouts.
- Roles, SSO (OIDC), audit log, vault-sealed database passwords, the database host allow-list.
- Modes (quick, standard, deep), the release gate, the accuracy benchmark, the 10 criteria, the data register.

---

## 5. Who will judge the product, and what they expect

| Persona | Must be able to do in under 2 minutes |
|---|---|
| Compliance head / DPO | See "are we compliant, where not, how bad, what to fix first". Export a board-ready PDF. See the trend since last quarter. See which gaps only documents can close. |
| CISO / security | See secrets, readable identifiers and security safeguards (Rule 6). Breach readiness (Rule 7). |
| Engineering manager / architect | See failing checks by repo, owner and severity. Gate a release in CI. Get exact file and line. Suppress false positives with a reason. |
| Developer | See one finding: what, where (a link to the line), why (law), how to fix (a code example). Re-run on a PR. |
| Product manager / owner | Per product: what personal data it handles, why, where it flows, what is declared vs found, and its readiness date before 13 May 2027. |
| Director / CXO | One page: verdict, score, trend, top 3 risks, the deadline countdown. No jargon. |

Every screen must say who it is for and answer that person's question first.

---

## 6. Scoring and labels: fix these

Problems seen by the owner:
- "0 out of 100" after a scan looks broken.
- The page has too much text.
- The labels are inconsistent.

Requirements:

1. **Never show a bare 0.** If the score is capped by a Critical or Blocker result, show the cap and the reason, e.g.
   "Capped at 40: a critical security failure". If coverage is below 80%, show "Provisional" with the range or the
   reason. Research how SonarQube (A–E ratings), OneTrust and Securiti present maturity, and choose one model that a
   director understands at a glance.
2. **One vocabulary everywhere**, defined in a glossary page and kept consistent across UI, PDF, API and docs:

   | Term | Values |
   |---|---|
   | Verdict | Compliant / Not compliant / Needs decision |
   | Criterion status | Met / Not met / Needs review / Partly checked / Not checked |
   | Check result | Passed / Failed / Needs review / Not tested / Not applicable |
   | Severity | Blocker / Critical / Major / Minor |
   | Confidence | Confirmed / Likely / Possible |

   Remove leftovers such as "Gap", "To fix", "pts" unless they are clearly explained.
3. **Show how the score is built**, in a "How this score works" drawer: weights, caps, coverage. It must be
   reproducible from the stored snapshot.
4. **Score each criterion as well** (e.g. Security 62, Notice 90), plus the overall score, plus a trend across scans.
5. **Organisation view:** combine website, repo and database scans for one product into one readiness view per
   product, plus one for the organisation.
6. **Show the effective date** for each obligation (most apply from 13 May 2027; consent managers from 13 Nov
   2026). Show "applies from" and a countdown.

---

## 7. Rule engine: make it best-in-class (all three sources)

General:
- **Cite both sources.** Every rule carries an Act section and, where it exists, a Rules 2025 clause. Add a test
  that fails if a rule could cite a Rule but does not.
- **Fill coverage gaps.** Map every obligation in `obligations.yaml` to "checked by website / repo / database /
  documents / not automatable". Show that map in the product ("What we check" page).
- **Measure accuracy.** Grow the labelled corpus to at least 300 cases across sectors. Report precision and recall per
  rule. Target precision ≥ 0.97 for any rule that can produce "Failed".

**Website:**
- **Scope:** multi-page crawl, consent journeys, tracker classification (maintain a tracker database; research
  Disconnect and DuckDuckGo Tracker Radar), cookie categories, notice analysis, Eighth Schedule languages,
  forms and the personal data they collect, a children's flow, and grievance / DPO / rights pages.
- **New checks:**
  - consent withdrawal as easy as giving consent (Rule 3(c)(i));
  - notice shown before or at collection;
  - itemised data and purpose (Rule 3(b));
  - a consent-manager mention where relevant;
  - data sent to third parties from forms (network observation, no values stored).

**Repository:**
- Scan **every** file in scope (within mode limits) and show "N of M files scanned" honestly.
- Detect: personal-data fields, logging of personal data, secrets, hard-coded identifiers, weak cryptography,
  missing encryption, consent and withdrawal flows, retention and erasure jobs, rights endpoints, grievance,
  third-party SDKs and **data flows** (which personal field reaches which sink: log, third-party API, storage).
  Research Privado and Bearer for data-flow ideas, using our own code.
- Reduce "Needs review" by proving more: use syntax trees for Python, JS/TS, Java and Go. A finding becomes "Confirmed"
  only when the labelled corpus shows ≥ 0.97 precision for that signal.
- Link each finding to GitHub at file and line (already done). Add "Fix example" snippets per language.
- PR mode: scan only changed files, comment on the PR, block merge on a gate (like SonarQube's new-code gate).

**Database:**
- Keep the safe four-pass design. Add MongoDB and SQL Server; research BigQuery and Snowflake.
- **New checks:**
  - **use after consent is withdrawn:** join consent records with queues or processing tables, configurable per
    connection (this is the missed Academy case);
  - **retention breach:** rows older than the declared retention period;
  - **identifier columns** such as `employee_code` and enrolment IDs (Rule 14(5) names them);
  - error and diagnostic tables treated as logs;
  - child data without a parental-consent link.
- Show per table: rows, personal categories, sensitive yes/no, encrypted yes/no, retention column, declared yes/no.

---

## 8. Database one-time setup and saved connections

- **Saved connections** (as "Data sources", already partly built): a technical user adds a connection once: host,
  port, database, read-only user, password (sealed in the vault, write-only, never shown again). A "Test connection"
  button gives a clear message.
- **Re-scan in one click or on a schedule** (daily or weekly), with history and a diff since the last scan ("3 new
  columns holding phone numbers").
- **Guided setup:** a copy-paste SQL snippet that creates a read-only scanner role for PostgreSQL, MySQL and SQL
  Server, a host allow-list step, and a network checklist.
- **Assign an owner** (person and team) to each connection, repo and website, so findings route to them.

---

## 9. Organisation policy and declarations (reconciliation)

Goal: the organisation states its policy once; every scan checks reality against **both** that policy **and** the
DPDP Act and Rules.

- **Policy profile per organisation and per product**, editable, with history:
  - data register (exists): category, purpose, legal basis, retention, shared with, where collected;
  - processors and vendors, with contract status and country (for transfers, Rule 15);
  - retention schedule per category;
  - consent purposes and notice versions;
  - DPO and grievance contacts, and the response time (≤ 90 days, Rule 14(3));
  - breach response plan: owner, 72-hour Board report (Rule 7);
  - children's data: yes or no, and the verification method (Rule 10);
  - Significant Data Fiduciary status (Rule 13).
- **Three kinds of checks:**
  1. **Act and Rules only:** fail regardless of policy (e.g. readable card numbers).
  2. **Declared vs found:** undeclared data, undeclared processors, a retention period exceeded, data used after
     consent is withdrawn.
  3. **Policy vs law:** an invalid legal basis, no retention, a grievance time over 90 days.
- **Make filling it fast:**
  - import from CSV or Excel (a record of processing);
  - pre-fill from scans ("we found these; confirm the purpose");
  - suggest purposes from the website's privacy notice;
  - one-click "Declare" from a finding.
- **Documents:** upload evidence (breach plan, processor contracts, DPIA) against obligations that scans cannot prove.
  Track expiry and a reviewer.

---

## 10. Demo organisation: pre-filled, realistic, ready on first run

The owner wants a demo that feels real, not like a proof of concept. Build a **seed command**
(`dpdp-guard demo seed`) that creates one complete fictional organisation. Never use real people's data or a real
company's branding.

- **Organisation:** e.g. "Academy Learning Platform" (public-sector training), matching the Academy dataset.
- **Products and sources:**
  - the Academy PostgreSQL database (from the test-dataset repo; a SQLite fallback);
  - a sample repository (create a realistic demo app repo or use `demo/sample-app`);
  - a demo website served locally with realistic pages: notice, consent banner, forms, trackers. Include one
    "before fix" and one "after fix" version.
- **Pre-filled policy:**
  - a data register with about 12 categories (some complete, some missing retention, one undeclared on purpose);
  - 6 processors;
  - a retention schedule;
  - DPO and grievance contacts;
  - a breach plan document;
  - consent purposes;
  - users in each role.
- **Scan history:** three past scans per source, showing improvement over time, so trends and diffs show something.
- **Documented demo script** (`docs/demo-script.md`): a 10-minute walk-through for each persona, with the expected
  results.

---

## 11. UX: make it feel like a top product

Owner feedback: scanning is boring, the first page isn't intuitive, results are cluttered and too wordy. Fix all of it.

- **First run / home:**
  - a clear start ("Scan a website / Connect a repo / Connect a database");
  - the organisation's readiness at a glance;
  - the deadline countdown;
  - "what changed since last scan";
  - a guided onboarding checklist.
- **Live scan experience:**
  - stages with real progress (pages visited, journeys run, files scanned, tables sampled);
  - live counters ("142 files · 3 issues so far");
  - streaming findings as they appear;
  - an estimated time left;
  - the ability to leave the page and get notified.
- **Report:**
  - The verdict and score in one band; the top 3 actions next; criteria cards below.
  - Progressive disclosure: one-line summaries, with detail only on click.
  - Plain words, no table paths in headings (show `officials.full_name` as a monospace chip).
  - Every finding card shows: What / Where (link) / Law (Act and Rule chips) / Fix (with a "Declare" or "Mark
    reviewed" action).
- **Design system:**
  - one consistent component set (cards, chips, status pills, tables, empty states, skeleton loaders);
  - an accessible palette (WCAG AA);
  - dark mode optional;
  - responsive down to a tablet.

  Run a design review against SonarQube, Vanta, Drata and OneTrust screens.
- **Exports:**
  - a board PDF (one page for the director, then detail);
  - CSV and JSON;
  - an evidence pack (zip) for auditors.
- **Performance:** pages under 1 second; reports with 1,000 findings remain fast (paginate or virtualise).

---

## 12. Non-negotiable rules (unchanged)

- Never store or log personal values, cookie values, credentials, query strings, raw HTML or raw network bodies.
- Database passwords and tokens are write-only; never echo them.
- Never claim certification or "100% compliant"; never show penalty amounts.
- Tests use local fixtures only. `DPDP_ALLOW_PRIVATE=1` is for tests only.
- No model identifiers in code, commits or PRs. Keep the commit attribution trailers used in this repo.
- Do not push to `main`, deploy or open PRs without the owner's approval.

---

## 13. Acceptance criteria

1. A fresh clone plus `dpdp-guard demo seed` plus starting the app gives a complete, realistic demo for all six
   personas, with no empty or broken screens.
2. All three scan types run end to end in the UI on the demo sources. Results match `docs/demo-script.md`, including
   the Academy "use after withdrawal" case.
3. No screen shows a bare 0 score, an unexplained label or placeholder text.
4. Accuracy benchmark: ≥ 300 labelled cases; precision ≥ 0.97 for Failed results, recall ≥ 0.90; per-rule report
   published in the app.
5. Every rule cites the Act, and a Rule where one applies; the "What we check" coverage map is complete.
6. Full test suite green; new tests for every new check, the policy profile, saved connections, schedules and the seed.
7. `specs/10-research.md`, `specs/11-plan.md`, an updated `HANDOFF.md` and README, screenshots of every main screen.

---

## 14. Final verification on the owner's own Windows machine (required for "done")

Passing tests in a container is not enough. The owner's laptop already has VS Code, Windows Terminal, Python, Git,
the repository and the portable PostgreSQL holding the Academy database. Before you report "done", verify the real
product there, the way a customer would use it.

**How:** run on the owner's machine, through Claude Code in the owner's terminal or VS Code, or a connected
computer-use or Remote Control session. If you cannot reach the machine, stop and say exactly which step the owner
must run. Never claim a step passed that you did not see pass.

**Steps (all in the real UI, in a real browser, on Windows):**

1. Pull your branch.
2. Install it: `python -m pip install -e .`
3. Start the app:
   `$env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; python -m uvicorn dpdp_guard.app:app`.
   It must start with no errors.
4. Run `dpdp-guard demo seed`. Open http://127.0.0.1:8000. Check the home page, the demo organisation, the policy
   profile and the scan history.
5. **Website:** scan the local demo site (before and after the fix) **and** one real public website of your choice
   (e.g. a large Indian e-commerce or government site). Watch the live progress. Read the full report.
6. **Repository:** scan the demo repo **and** one real public GitHub repository with personal-data handling. Check
   that file and line links open the correct line on GitHub.
7. **Database:**
   - start PostgreSQL (`C:\Users\Namrath HS\pgsql\bin\pg_ctl.exe -D ..\data -o "-p 55432" start`);
   - add a **saved connection** to `127.0.0.1:55432/academy` as `academy_reader`;
   - test the connection, scan in standard and deep mode;
   - apply `remediation.sql` and rescan; check that the diff and the trend appear.
8. **Data register and policy:** declare items, import a CSV, use one-click "Declare" from a finding, then confirm the
   report updates.
9. **Exports:** download the board PDF, CSV and the evidence pack; open each one.
10. **Roles:** sign in as each role and confirm what each can see and do.
11. Take screenshots of every main screen. Write a pass/fail table against section 13 to `docs/verification.md`.
    Fix every failure and re-run the affected steps until all pass.

**Definition of done:** every acceptance criterion in section 13 passes **and** every step above passes on the
owner's Windows machine, with screenshots. Anything short of that is reported as not done, listing what remains.
