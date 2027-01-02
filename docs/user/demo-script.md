# Demo script: Vidya Online Academy

A made-up online school for adults, seeded by `dpdp-guard demo seed`. Everything is synthetic: no real
people, no real company's branding, no real personal data. Each persona's walk-through takes about 10 minutes.

## The client demo, about 20 minutes

One story: we find the problem, show the law beside it, give it to a person, and prove the repair. Every number below was
measured on 2 January 2027, with Gitleaks installed and with the steps in this order. The test `tests/e2e/test_demo_path.py` walks
the same path on a computer and on a phone.

**The day before:** start with `-Reset` (it deletes the scans and entries in your local app), and sign in as three people in
three browser windows: **Asha** (Admin), **Priya** (Privacy officer) and **Ravi** (Team member). Walk through once, then start with
`-Reset` again. **Ten minutes before:** Asha: **Connect a system**, **Database**, **Load demo database: with problems**. Do not scan it yet.
The records of the school stay as they are.

| Step | Do | Say | Expect |
|---|---|---|---|
| 1. Start, 1 min | Priya: the first page | "The main duties of the DPDP Act start on 13 May 2027. I will show you in 20 minutes where a company stands, with proof." | Two ways: **Quick check** and **Vidya Online Academy** |
| 2. Quick check, 4 min | **Website**, `http://127.0.0.1:8000/demo-site/before/`, start | "We open the site like a first-time visitor. We never send a form." | 3 to fix, 11 need review, in about 10 seconds |
| | Open **Trackers load before people choose** | "Google and Meta were contacted before the visitor chose anything. Here are the words of the law." | Section 6 |
| 3. Home, 1 min | Priya: **Vidya Online Academy** | "Five steps, and always one next thing to do." | "Next: A page or form does not use a secure connection", 40 open issues, 5 with an owner. **Due soon**: two requests of learners, and a contract that ends in 20 days |
| 4. Set up, 1 min | Tick and untick **Children under 18** | "Ten facts about the company decide which duties apply. Look at the number on the right." | 48 duties, 51 with the tick, before anything is saved |
| 5. Record, 3 min | **Data register** | "What you do with personal data, why, and for how long. Most companies have this nowhere." | 6 activities. **Issue certificates** has no period. Under the list: a type of data that a scan saw and nobody wrote down |
| | **Vendors** | "Who else gets the data, and is there a contract?" | 6 vendors: **Sahayo Helpdesk** has no contract. Above them Google Analytics and Meta Pixel, seen on the website and not in the list |
| 6. Scan, 2 min | Priya: **Scan**, open **Academy demo database (with problems)**, read **The scan is compared with**. Ravi: the same page, **Scan now** | "This is a database with 3.5 lakh made-up rows. We sign in to read only, and never keep a value." | 7 to fix, 7 need review, in about 20 seconds |
| 7. Fix, 2 min | Priya: **Fix** | "One list. Each problem counts once, with the law, the effort and an owner." | 65 open issues: 25 to fix, 40 need review. Ravi and Dev own 5 of them, and one date is red: it is 2 days late |
| | Open **40,000 full Aadhaar numbers** | "The table and the count, never a number. What should be there, and why." | `learners.aadhaar_number`, Rule 6 |
| 8. Owner, 1 min | Priya: choose **Ravi Kumar** and a date, **Assign** | "Now it has a name on it." | |
| 9. Repair, 1 min | Ravi: the same issue, **Repair it in the demo database**, **Mark as repaired** | "In a real company your team repairs it. We never change a database." | "Only a new scan can say that it is fixed" |
| 10. Check again, 1 min | Ravi: **Scan ... again** | "Nobody can close it by a click. The scan looks again." | About 20 seconds, then "A scan did not find it any more" |
| 11. Accept, 1 min | Priya: **Accept the repair** | "Whoever repaired it may not accept it. That is what an auditor asks for." | The issue leaves the list: 64 open |
| 12. Prove, 2 min | Priya: **Prove**, **Breach response**, the duty of Rule 7(2)(b), open **Breach response plan v2**, tick what it holds, **Accept** | "Nila handed this in. I read it and accept it. Nobody accepts their own document." | 2 of 48 duties with proof before, 3 after |
| | **Evidence pack**, **Download** | "If the Board asks what you knew and when, this is your answer. Which of your systems shall we look at first?" | A ZIP file |

**For a team that writes code, 3 minutes more.** The last scan of the **Learner app** saw version 2 of its code. Version 3 is there now.

| Do | Say | Expect |
|---|---|---|
| Priya: open **Learner app** | "Two pieces of code, one product. The app calls the Learner API." | 4 need review: a phone number in a log, nothing that deletes old data, and two questions |
| Ravi: **Scan again** | "The team repaired two of them. The scan says so, not the team." | About 5 seconds, then 2 need review |
| Priya: open **Learner API has a record of consent. Does it cover this code too?** and press **Yes, Learner API answers for Learner app** | "The record is in the other repository. Only a person can say that it counts for both." | The question leaves the list |

**The repair button** exists only for the made-up database of this app. **Load demo database: with problems** brings every problem
back.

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

The reset takes 2 to 5 minutes: it runs 14 real scans through the engine and back-dates them to build history, six of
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

**What the seed creates.** Every day is counted from today, so the demo looks fresh on every day.

| Item | Contents |
|---|---|
| Organisation | Vidya Online Academy: an online school for adults, with customers and employees and no children |
| People | Asha Rao (Admin), Priya Menon (Privacy officer), Ravi Kumar (Team member, all systems), Nila Das (second Privacy officer: hands in the documents that Priya accepts), Dev Singh (Team member, only the code of the learner app and of the Learner API), Meera Iyer (older role Viewer: reads shared reports), used when sign-in is on |
| Systems | Learner app and Learner API (code, one product **Learner portal** with the website), Academy website (before fix), Academy website (after fix), Academy database (reporting copy), Academy database (PostgreSQL, 127.0.0.1:55432) |
| Data register | 6 activities, each with its systems: enrol learners, take course payments, send course updates, answer questions, issue certificates, pay staff. **Issue certificates** has no period, on purpose |
| Vendors | 6, all names invented. **Dakvani Mail**: the contract ends in 20 days. **Sahayo Helpdesk**: no contract, on purpose |
| Notices | One notice in two versions. Version 2 is the text of the repaired website, with the link of its page. The app opened the page and saw English and Hindi |
| Policies | Facts in 5 topics. Open on purpose: people cannot name another person yet, logs are kept for 6 months, no way to delete in the Learner app |
| Requests and breaches | Two requests of learners, due in 6 and in 24 days, and one closed breach exercise |
| Owners | Ravi has 3 open issues of the database: one is 2 days late, one is due in 4 days. Dev has 2 of the learner app. Ravi repaired one more, **50 rows contain card numbers**: the next scan did not find it, and it waits for Priya under **Closed** |
| Documents | Two that Nila handed in and Priya accepted: the security measures with the last training, and the delivery record of the notice. The breach plan waits for Priya |
| History | 14 scans over the last two months: 3 of the learner app, 2 of the Learner API, 3 of the database and 3 of each website |
| Shared with viewers | The latest reports of the code, of the database and of the repaired website |

**What the scans of the seed find**

| System | Planted | The last scan |
|---|---|---|
| Learner app, version 1 | An Aadhaar-like number, an access key, a phone number in a log, no record of consent, no deletion | 2 to fix, 5 need review. Consent is a question, because the Learner API has a record |
| Learner app, version 2 (the last scan) | The phone number in a log, no deletion | 0 to fix, 4 need review |
| Learner app, version 3 (there now, not scanned yet) | Nothing | 0 to fix, 2 need review: the two questions about the Learner API |
| Academy website (before fix) | A ticked box, trackers before the choice, a weak notice | 3 to fix, 12 need review |
| Academy website (after fix) | Nothing | 1 to fix: the demo runs without https |
| Academy database (reporting copy) | Rows that are too old, a column with codes | 0 to fix, 3 need review |

**The two scenarios** (Load demo data, on the Data register or Policies). A scenario **replaces** the data register and the policies of the
school, and adds its own database. Use them to show a whole organisation that is good or bad. **Remove demo data** brings
your own entries back, and `-Reset` brings the school back.

| | Positive: well-protected organisation | Negative: organisation with gaps |
|---|---|---|
| Database (about 340,000 rows) | Identifiers tokenised or hashed, nothing overdue, nothing after withdrawal | Readable card, Aadhaar, PAN, bank and UPI numbers, phone numbers in logs, scanned IDs, an OTP column, overdue rows, 4,656 messages after withdrawal, a child flag with no parental consent |
| Data register | 7 activities, all complete, 4 vendors with contracts, a notice that people who agreed earlier got | 6 activities. Aadhaar, card, PAN, bank, UPI and child data are held, and no activity names them. One activity has no notice |
| Policies | All five with their facts | Not yet: use stops when consent is taken back, people name another person, data is deleted, somebody leads a breach. A complaint is answered after 120 days. One vendor has no contract, and one contract asks for no safeguards |
| Left open | One question: whether the notice is a text of its own in plain words. No page of the app asks it yet | The language of the notice, and where people take consent back. The scan shows that numbers are not encrypted |
| Open issues after the scan | 1 needs review | 43: 23 to fix, 20 need review |
| Scan of the database | 0 to fix, 0 need review, 3 checks passed, 4 not checked, in about 20 seconds | 7 to fix, 6 need review, in about 15 seconds |

A scenario fills the same pages as the school: activities, vendors, a notice and the facts of the policies. An app that still holds
a scenario from before 3 January 2027 keeps it, and **Remove demo data** takes it away as before.

**Or fill only this page with the Academy example** loads the records of the school into one page and keeps what you wrote.

## 2. What each role sees

Start with `$env:DPDP_SINGLE_USER="0"; $env:DPDP_DEMO_ROLES="1"` to choose one of the three roles at sign-in. After `demo seed` each role
is a real person, so an issue that Ravi repaired is accepted by Priya, and nobody accepts their own work.

| Role | Look at |
|---|---|
| Privacy officer (Priya) | Home, the profile, the records, requests and breaches, and accepting a repair |
| Team member (Ravi) | The shared systems, the issues under **Mine**, one issue with the line of code or the column, downloads for code tools |
| Admin (Asha) | People, the audit log, connecting a system |

**Developer's view:** `dpdp-guard scan --repo . --out report` writes the same result as files, and `--fail-on` stops a build.
