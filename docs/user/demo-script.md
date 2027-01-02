# Demo script: Academy Learning Platform

A fictional public-sector training provider, seeded by `dpdp-guard demo seed`. Everything is synthetic: no real
people, no real company's branding, no real personal data. Each persona's walk-through takes about 10 minutes.

## The client demo, about 20 minutes

One story: we find the problem, show the law beside it, give it to a person, and prove the repair. Every number below was
measured on 1 January 2027. The test `tests/e2e/test_demo_path.py` walks the same path on a computer and on a phone.

**The day before:** start with `-Reset` (it deletes the scans and entries in your local app), and sign in as two people in two
browser windows: **Priya** (compliance manager) and **Ravi** (engineer). Walk through once. **Ten minutes before:** load the demo
again, so that the problems are back: **Data register**, **Load demo data**, the organisation with gaps, without the scan.

| Step | Do | Say | Expect |
|---|---|---|---|
| 1. Start, 1 min | Priya: the first page | "The main duties of the DPDP Act start on 13 May 2027. I will show you in 20 minutes where a company stands, with proof." | Two ways: **Quick check** and **My organisation** |
| 2. Quick check, 4 min | **Website**, `http://127.0.0.1:8000/demo-site/before/`, start | "We open the site like a first-time visitor. We never send a form." | 3 to fix, 11 to review, in about 10 seconds |
| | Open **Trackers load before people choose** | "Google and Meta were contacted before the visitor chose anything. Here are the words of the law." | Section 6 |
| 3. Home, 1 min | **My organisation** | "Five steps, and always one next thing to do." | Vidya Online Academy, "Next: Scan Learner records" |
| 4. Set up, 2 min | Tick and untick **Children under 18** | "Ten facts about the company decide which duties apply. Look at the number on the right." | The number of duties changes before anything is saved |
| 5. Record, 2 min | **Data register** | "What you hold, why, and for how long. Most companies have this nowhere." | |
| 6. Scan, 3 min | **Scan**, open **Learner records**, read **The scan is compared with**, **Scan now** | "This is a database with 3.5 lakh made-up rows. We sign in to read only, and never keep a value." | About 20 seconds |
| 7. Fix, 2 min | **Fix** | "One list. Each problem counts once, with the law, the effort and an owner." | 40 open issues: 27 to fix, 13 need review |
| | Open **40,000 full Aadhaar numbers** | "The table and the count, never a number. What should be there, and why." | `learners.aadhaar_number`, Rule 6 |
| 8. Owner, 1 min | Priya: choose **Ravi** and a date, **Assign** | "Now it has a name on it." | |
| 9. Repair, 1 min | Ravi: the same issue, **Repair it in the demo database**, **Mark as repaired** | "In a real company your team repairs it. We never change a database." | "Only a new scan can say that it is fixed" |
| 10. Check again, 1 min | Ravi: **Scan ... again** | "Nobody can close it by a click. The scan looks again." | "A scan did not find it any more" |
| 11. Accept, 1 min | Priya: **Accept the repair** | "Whoever repaired it may not accept it. That is what an auditor asks for." | The issue leaves the list |
| 12. Prove, 1 min | **Prove**, **Evidence pack**, **Download** | "If the Board asks what you knew and when, this is your answer. Which of your systems shall we look at first?" | A ZIP file |

**The repair button** exists only for the made-up database of this app. Loading the demo again brings every problem back.

**Questions you will get**

| Question | Answer |
|---|---|
| Does this make us compliant? | "No tool can promise that. It shows the gaps with proof, and your lawyer confirms." |
| Do you see our data? | "It can run on your own computers. From a database it keeps names of columns and counts, never a value." |
| How do you know it is Aadhaar if it is masked? | "From the column's name. We never unmask. If a column is called encrypted but can be read, we catch that." |
| Can it be wrong? | "In our own tests it raised no false alarm. What it cannot be sure of is marked 'to check', never as a fault." |
| Has a lawyer approved the mapping? | Tell the truth: "The quotes are checked against the Gazette. The mapping is ours, and a legal review is planned." |

**If something goes wrong:** a scan that does not finish: open the last good one on the page of that system. The green box says "Built-in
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
| People | Asha Rao (Admin), Priya Menon (Privacy officer), Ravi Kumar (Team member, all systems), Dev Singh (Team member, only the learner portal code), Meera Iyer (older role Viewer: reads shared reports), used when sign-in is on |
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

## 2. What each role sees

Start with `$env:DPDP_SINGLE_USER="0"; $env:DPDP_DEMO_ROLES="1"` to choose one of the three roles at sign-in. After `demo seed` each role
is a real person, so an issue that Ravi repaired is accepted by Priya, and nobody accepts their own work.

| Role | Look at |
|---|---|
| Privacy officer (Priya) | Home, the profile, the records, requests and breaches, and accepting a repair |
| Team member (Ravi) | The shared systems, the issues under **Mine**, one issue with the line of code or the column, downloads for code tools |
| Admin (Asha) | People, the audit log, connecting a system |

**Developer's view:** `dpdp-guard scan --repo . --out report` writes the same result as files, and `--fail-on` stops a build.
