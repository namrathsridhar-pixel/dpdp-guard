# Demo script: Academy Learning Platform

A fictional public-sector training provider, seeded by `dpdp-guard demo seed`. Everything is synthetic: no real
people, no real company's branding, no real personal data. Each persona's walk-through takes about 10 minutes.

## The client demo, about 20 minutes

One story: we find the problem, show the law beside it, and prove the fix. Every number below was measured with fresh demo
data on 23 Dec 2026.

**The day before:** start with `-Reset` (it deletes the scans and entries in your local app), then walk through once. **Ten
minutes before:** start the app, press Ctrl+F5, close other tabs, keep a printed copy of this page. Do not press **Load
demo: well protected** before the closing step: it also fills the DPDP questionnaire with perfect answers.

| Step | Do | Say | Expect |
|---|---|---|---|
| 1. Opening, 1 min | Stay on **Scans** | "The main duties of the DPDP Act start on 13 May 2027. Most companies do not know where they stand. I will show you how to find out, in 20 minutes, with proof." | |
| 2. Website, 5 min | Paste `http://127.0.0.1:8000/demo-site/before/`, press **Check website** | "We open the site like a first-time visitor. We never fill in a form." Point at "What we will check" while it runs. | 5 gaps to fix, 11 to check, in 10 to 30 seconds |
| | Open **Trackers load before people choose** | "Google and Meta were contacted before the visitor chose anything. On the right are the words of the law, and this button opens that page of the Gazette." | Picture of the banner, Section 6(1) |
| | Open **The right to nominate is not mentioned**, press **Copy wording** | "This right exists only in India, so notices copied from Europe miss it. Here is a sentence to start from; your lawyer approves it." | Section 14(1) |
| 3. Code, 3 min | **History**, type **Code**, open the oldest row | "The same for code. Two months ago this app had a password and ID numbers in its code." | 4 to fix, 11 to check |
| | Open **ID numbers are written in the code**, then go back to **History** | "The exact file and line, so a developer can fix it today. Each row is one scan. In the last one, 8 controls are now found in the code, and we ask a person to confirm them: a tool that calls them 'passed' would be guessing." | 4 to fix and 11 to check, then 2 and 11, then 1 and 1 with 8 to confirm |
| 4. Database, 4 min | **Scans**, **Database**, **Load demo database: with problems**, **Test connection**, **Start scan** | "This is a database with 3.5 lakh made-up rows. We sign in read-only and never keep a value." | 4 to fix, 5 to check |
| | Open the first gap | "40,000 Aadhaar numbers and 30,000 card numbers that anyone with access can read. We show the column and the count, never the number." | `learners.aadhaar_number`, `payments.card_number` |
| 5. Data sources, 2 min | **Data sources** | "You add each website, repository and database once, with an owner. Passwords are sealed and never shown again. From then on it is one click to scan again." | Do not run **Academy database (PostgreSQL)**: it has no password |
| 6. Policies, 3 min | **DPDP questionnaire**, step 2 | "Half of the law cannot be scanned. Nobody can see from outside how fast you answer a complaint, so we ask." | 3 of 13 steps complete |
| | Change 120 days to 30 and **Contact named in every reply** to Yes, **Save and continue** | "The Rules allow 90 days at most. This company said 120. I correct it, and the step turns green." | Step 2 Complete, 4 of 13 |
| | Open step 9, **Breach response** | "They planned 96 hours for the detailed report to the Board. The limit is 72. Better to learn that today than during a breach." | Limit 72 hours |
| 7. DPDP controls, 2 min | **DPDP controls**, search `nominat`, open **Read the law** | "These are the 62 duties we track. 30 can be tested in part by a scan, the other 32 need your answers and documents." | 62 duties |
| 8. Closing, 2 min | **Scans**, **Database**, **Load demo database: without problems**, **Start scan** | "And this is the same kind of company after the fixes. It says honestly what a sample cannot prove." | 5 checks passed, 4 not checked |
| | **History**, **Gaps** | "Every problem, the day we first saw it, and the day a scan confirmed the fix. If the Board asks what you knew and when, this is your answer. Which of your systems shall we look at first?" | |

**Questions you will get**

| Question | Answer |
|---|---|
| Does this make us compliant? | "No tool can promise that. It shows the gaps with proof, and your lawyer confirms." |
| Do you see our data? | "It can run on your own computers. From a database it keeps names of columns and counts, never a value." |
| How do you know it is Aadhaar if it is masked? | "From the column's name. We never unmask. If a column is called encrypted but can be read, we catch that." |
| Can it be wrong? | "In our own tests it raised no false alarm. What it cannot be sure of is marked 'to check', never as a fault." |
| Has a lawyer approved the mapping? | Tell the truth: "The quotes are checked against the Gazette. The mapping is ours, and a legal review is planned." |

**If something goes wrong:** a scan that does not finish: open the last good one from **History**. The green box says "Built-in
database file": carry on, the data is the same. A website of the client: scan it only after they agree, and never as the
first thing you show.

## 1. Set up (Windows PowerShell)

From the project folder, one command updates `main`, installs, seeds the demo and starts the app:

```bash
.\scripts\start-local.ps1 -Reset
```

The reset takes 2 to 5 minutes: it runs real scans through the engine and back-dates them to build history, six of
them in a browser. `-Reset -SkipWebsite` skips the website history and takes under a minute. Then open
http://127.0.0.1:8000. There is one Administrator with full access and no sign-in screen.

To sign in as each role instead, stop the app and start it with `$env:DPDP_SINGLE_USER="0"; $env:DPDP_DEMO_ROLES="1"`.
Products, the Learn pages and Users are hidden; `$env:DPDP_SHOW_PRODUCTS="1"`, `$env:DPDP_SHOW_LEARN="1"` or
`$env:DPDP_SHOW_USERS="1"` shows them.

To link the full Academy PostgreSQL database, start it first, then open the source **Academy database (PostgreSQL)**,
choose Settings and enter the `academy_reader` password (it is sealed and never shown again):

```bash
& "$env:USERPROFILE\pgsql\bin\pg_ctl.exe" -D "$env:USERPROFILE\pgsql\data" -o "-p 55432" start
```

**What the seed creates**

| Item | Contents |
|---|---|
| Organisation | Academy Learning Platform |
| People | Asha Rao (Admin), Priya Menon (Compliance manager / DPO), Ravi Kumar (Engineer), Dev Singh (Contributor), Meera Iyer (Viewer / director), used when sign-in is on |
| Sources | Academy website (before fix), Academy website (after fix), Learner portal API (sample repository), Academy database (reporting copy), Academy database (PostgreSQL, 127.0.0.1:55432) |
| Data register and DPDP questionnaire | **Empty after the seed.** Fill them with **Load demo data** (top-right on either page): a scenario fills both pages and adds its database, or "Fill only this page with the Academy example" loads the Academy values into one page |
| History | 3 scans each of the repository, the SQLite database and both website versions, over the last two months |
| Shared with viewers | The latest Learner portal API, database and after-fix website reports |

**The two scenarios** (Load demo data → choose one; keep "Scan the scenario's database now" ticked):

| | Positive: well-protected organisation | Negative: organisation with gaps |
|---|---|---|
| Database (about 340,000 rows) | Identifiers tokenised or hashed, nothing overdue, nothing after withdrawal | Readable card, Aadhaar, PAN, bank and UPI numbers, phone numbers in logs, scanned IDs, an OTP column, overdue rows, 4,656 messages after withdrawal, a child flag with no parental consent |
| Data register | Every type declared | Aadhaar, card, PAN, bank, UPI and child data held but not declared |
| DPDP questionnaire | Every answer Yes: 13 of 13 steps complete | Honest No answers: notice languages, withdrawal, nomination, encryption, erasure, vendor contracts |
| Result | **Met in the areas checked**: 10 of 10 areas met, no issues, gate Pass | **Not met in 8 of the 10 areas this scan tests**: 15 issues (2 critical, 12 major, 1 minor), gate Fail |

The Academy example (one page at a time): 12 register categories (date of birth and address without retention; issued
and device identifiers left undeclared on purpose); 6 vendors, one without a contract; contacts with a 30-day grievance
time; a breach plan (72 hours); 3 consent purposes, one without a notice version; and questionnaire answers with a few
gaps (no Board-complaint line in the notice, security logs not kept a year, nomination not sure).

## 2. Expected results

The seeded history as the app shows it (rule pack 1.13.0, measured on 22 Dec 2026). Each report counts the areas met out
of the areas that scan tests. With an empty register and questionnaire, the organisation checks need review, so no area
is met; `demo seed --reset --demo-data` loads the Academy values first, which gives the second column.

| Source, latest scan | As seeded (empty register) | Seeded with `--demo-data` | What the app shows |
|---|---|---|---|
| Learner portal API | 0 of 9 areas met · 1 major · gate Insufficient evidence | 4 of 9 met · 3 major, 2 minor · gate Pass | Hard-coded secret and Aadhaar removed; consent, rights, grievance, erasure and masked logging added: every code check passes. The remaining issues are the Academy's register and questionnaire gaps (REG-002, POL-005, POL-006, POL-008, POL-011) |
| Academy database (reporting copy) | 0 of 9 met · 1 major · Insufficient evidence | 4 of 10 met · 4 major, 2 minor · Pass | Card patterns removed; queued recommendations after withdrawal cancelled (DB-CON-001 Failed → Passed). DB-SEC-002 (an `otp` column) and DB-RET-001 (legacy contacts with no dates) stay Needs review on purpose. The **Personal data** tab lists each table and column, never a value |
| Academy website (after fix) | 0 of 9 met · 1 critical, 1 major · Fail | 4 of 9 met · 1 critical, 3 major, 2 minor · Fail | Trackers wait for consent; Reject, withdrawal and preferences work; the notice is complete. The one critical issue is plain HTTP, because the demo runs on your laptop without TLS |
| Academy website (before fix) | 0 of 9 met · 1 critical, 4 major · Fail | 3 of 9 met · 1 critical, 6 major, 2 minor · Fail | Google Analytics and Meta Pixel load before any choice; no Reject button; a pre-ticked recommendations box; the notice lacks rights, withdrawal, Board and grievance wording |

First scans with the demo data: Learner portal API 2 of 9 met (1 critical, 5 major), Academy database 2 of 10 (Quick
mode: Insufficient evidence). Fixing the register and questionnaire in the Compliance head walk-through, then rescanning,
turns those checks Passed.

**Academy PostgreSQL** (full dataset, 8.2 million rows), saved connection with the consent link confirmed:

| Check | Before `remediation.sql` | After |
|---|---|---|
| DB-SEC-001 readable card patterns (Standard) | Failed | Passed |
| DB-SEC-003 identifiers in audit logs | Failed | Passed |
| DB-CON-001 recommendations queued after withdrawal | **Failed: 857 rows** | Passed |
| Rare pattern in `import_errors` (row 999) | Found by In-depth (Deep) only | Passed |
| DB-SEC-002 `otp` column, DB-RET-001 legacy contacts | Needs review | Needs review (residual by design) |
| DB-INV-002 identifiers you issue | `officials.employee_code` listed | Unchanged |

After the remediation rescan, the source page shows **What changed since the last scan**, for example
"DB-CON-001 … Failed → Passed", and the trend chart.

## 3. Walk-throughs by persona

### Viewer (Meera Iyer, read-only), 2 minutes
Sign in as **Viewer** (`DPDP_DEMO_ROLES=1`).
1. **Scans** lists only the reports shared with viewers, under "Shared with you". There are no setup steps and no
   scan buttons.
2. Open one: it says "Shared with viewers (read-only)". There is no Rescan, Export, Share or review control.
3. Sign in as **Compliance manager**, open another report and use **Share with viewers** (or **Stop sharing with
   viewers**) under the title. Sign back in as Viewer to see it appear or disappear. Each change is in the Audit log.

### Director / CXO, 5 minutes
1. **Scans.** The latest scan of each source: areas met out of the areas each scan tests, and the issues to fix.
   **History** lists every scan.
2. **DPDP readiness.** The whole organisation across the 10 areas, with each source's result per area and the days left
   until 13 May 2027.
3. Open **Learner portal API**, latest scan, then its first scan: the critical issues are gone. The board PDF (Export)
   gives the same summary on one page.

### Database in one minute (anyone)
1. **Scans**, **Database**, **Load demo database: with problems**. The server starts and fills by itself, in under 15 seconds the
   first time. Press **Start scan**.
2. Open the first place: the column, what it needs, and Rule 6 beside it. Press **Check this table again**.
3. **New scan**, **Database**, **Load demo database: without problems**, **Start scan**: the same organisation after the fixes, no gaps.

### Compliance head / DPO (Priya Menon), 10 minutes
0. **Load the demo data first.** On **Data register**, press **Load demo data** (top-right) and choose "Fill only this
   page with the Academy example"; do the same on **DPDP questionnaire**. Both start empty, so without this step the steps
   below have nothing to show. Rescan a source afterwards to see its register and questionnaire checks.
1. Open the latest scan of **Academy database (reporting copy)**. Read the **Overview**, then open its first place:
   the column, how sure we are, how to fix it, and the law beside it. On **Fix list**, choose an owner and a date.
2. **All checks** shows the areas met, how many checks gave a clear result and the release gate; **Data map** lists
   every column. Open the criteria cards: **Consent and lawful use** (DB-CON-001), **Retention and deletion**, **Security safeguards**.
3. **Data register.** The issued identifiers and device identifiers were found but not declared: use **Declare**.
   Import `data-register.csv` (download the template) to see a bulk update.
4. **DPDP questionnaire.** The task list shows which steps need attention. In **Vendors and transfers**, HelpDesk Cloud
   has no contract (POL-005 Failed); in **Consent purposes**, the diversity survey has no notice version (POL-006
   Failed); in **Security safeguards**, security logs are not kept a year (POL-011 Failed). Change the answers, press
   **Save and continue**, and see the checks turn Passed. **Check your answers** shows every answer and result; the
   history keeps each earlier version.
5. A report names the areas its kind of scan cannot test, and where they are tested; **DPDP controls** shows each duty
   and the questionnaire step that answers it.
6. **Export** (top right of a report): PDF (board summary first), Findings (CSV, one row per match), JSON, SARIF and
   the evidence pack (zip). The legal note sits under "About these results" at the end of the report.

### CISO / security, 5 minutes
1. **Learner portal API**, first scan: CODE-SEC-001 (Aadhaar in code) is Failed, a critical issue; CODE-SEC-003
   (committed secrets) is Failed when Gitleaks is installed, otherwise Not tested. The latest scan shows them fixed.
2. Database: DB-SEC-001 and DB-SEC-003 in the first standard scan, Passed after remediation.
3. **DPDP questionnaire → Security safeguards** (Rule 6) and **Breach response** (owner, the Board without delay and
   within 72 hours, each person told; Rule 7).

### Engineering manager (Ravi Kumar), 10 minutes
1. **Data sources.** The owner, team and schedule are on each source. The PostgreSQL connection is set to weekly;
   its page explains that scheduled rescans are off for this installation (`$env:DPDP_SCHEDULES="1"` switches them on).
   In **New scan**, a new database with **Owned by our organisation** ticked is added as a source in one step.
2. Open **Academy database (PostgreSQL)**: **Test connection** ("Read-only session verified"), then run Standard.
   DB-CON-001 is Failed with 857 rows because the consent link is confirmed on the connection (see **Consent links**).
3. Apply the fix in pgAdmin or psql (`remediation.sql` from the dataset), run again, and read **What changed**.
4. CI: `dpdp-guard scan --repo . --mode standard` exits 1 on Fail, 2 on insufficient evidence, 0 on Pass.

### Developer (Dev Singh), 5 minutes
1. Open the first **Learner portal API** scan, then a finding: What (the evidence), Where (`app/main.py` line),
   Law (Act and Rule chips), Fix.
2. Mark one Needs review item **Not an issue** with a reason. It is audited, and it is no longer counted in the results.

### Product owner, 5 minutes
1. **Data register**: what personal data the organisation handles, why and for how long; the to-do list shows what
   scans found but nobody declared. **DPDP readiness** shows the organisation-wide picture.
