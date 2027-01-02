# How DPDP Guard works

What DPDP Guard checks, how, and how it decides: every stage of a website, code and database scan, where the rules come
from, how a finding is mapped to the law, and how a report is classified. Rule pack 1.19.0 · DPDP Act 2023 (Act No. 22
of 2023) · DPDP Rules 2025 (G.S.R. 846(E), 13 November 2025).

| | |
|---|---|
| **62** | duties of a Data Fiduciary, taken from the Act and Rules, each with the official quote |
| **78** | automated checks: 35 website, 28 code, 15 database |
| **21** | organisation checks from your records: REG-001 to 006 (data register and notices), POL-001 to 015 (policies, vendors and notices) |
| **10** | DPDP areas every result rolls up into |

## 1. The idea

DPDP Guard looks at three places where personal data lives (your **website**, your **code** and your **databases**),
compares what it observes with the duties the Act and Rules place on a Data Fiduciary, and compares your organisation's
own records (data register, vendors, notices and policies) with the law and with what the scans find.

1. **You start a scan:** a website address, code repository or database connection, and a mode.
2. **Safety gate:** public addresses only for websites; database hosts must be allowed, and the session is proven
   read-only before anything is read.
3. **Observe:** the scanner reads within its time limit and records *signals*: places, types and counts, never values.
4. **Judge:** each check in the rule pack turns signals into Passed, Failed, Needs review or Not checked.
5. **Report:** areas met, issues by severity, where, the law, the fix; exports and a signed evidence pack.

Three promises hold at every stage: values are never stored, logged or exported (only names, places and counts, with
masked hints at most); anything not checked is shown as Not checked, never counted as passed; and results are technical
indicators mapped to the law, not legal advice and not a certification.

## 2. Where the rules come from

| Layer | What it is | Source |
|---|---|---|
| Duties (62) | Each duty of a Data Fiduciary as one testable sentence, for example "Give a notice at or before requesting consent" | Act sections and Rules, each with the official quote and page |
| Automated checks (78) | Each tests one or more duties in one place (website, code or database), with a severity and a fix | The rule pack |
| Organisation checks (21) | REG-001 to 006 compare the data register and the notices with the scans; POL-001 to 015 check what your policies, vendors and notices say | Your records, the Act and Rules |
| 10 DPDP areas | Personal data inventory · Privacy notice · Consent and lawful use · Security safeguards · Breach response · Retention and deletion · User rights and grievance · Children's data · Sharing, vendors and transfers · Governance | Grouping used by compliance teams |

Section references and quotes are verified against the Gazette texts. How the law is split into duties and checks is
DPDP Guard's own reading and still needs review by a DPDP lawyer. Every duty, its section and how it is checked is on
the **DPDP controls** page.

## 3. How a finding is mapped to the law

Signal → check → duty → law → area. For example: "Google Analytics loaded before any cookie choice on /" →
`WEB-CON-001` → C1 Consent before processing → s.6(1) → Consent and lawful use. Or: "`payments.card_number`: 25 of
100 sampled values are valid card numbers" → `DB-SEC-001` → S1 Reasonable security safeguards → s.8(5), Rule 6(1)(a) →
Security safeguards. Every check carries its severity (critical, major, minor or information), its legal references,
why it matters and the fix; the report shows all four next to the evidence.

## 4. Website scan

You give the address. **Quick** takes about 30 seconds. **In-depth** reads up to 50 pages, four side by side, usually in 1
to 2 minutes and at most 5; the scan stops at its limit and marks what it did not reach as Not checked.

| Stage | What happens | Checks it feeds |
|---|---|---|
| Safety gate | Public addresses only; private and internal addresses are refused | — |
| First visit, no choice | A real browser with a fresh profile records every request and cookie before anyone clicks | WEB-CON-001, WEB-CON-002 |
| Reject, and revisit | Clicks Reject (or "Allow necessary only", and finishes a second panel if one opens) in a separate session: is there a reject option, do optional services still load, is the choice remembered on return? | WEB-CON-005, WEB-CON-004 |
| Accept, preferences, withdraw | Accept and withdrawal only with your approval; are optional purposes preselected; is withdrawing as easy as consenting? | WEB-CON-006, WEB-CON-007 |
| Crawl pages | Follows links within the mode's depth; finds forms and the types of fields they ask for (never what is typed), pre-ticked boxes and session-recording scripts | WEB-INV-001, WEB-CON-003, WEB-CON-008 |
| Privacy notice | Reads the notice (HTML or PDF) for what Rule 3 and the Act require: data and purpose, withdrawal, rights, complaint to the Board, grievance and contact, language | WEB-NOT-001 to 014, WEB-DPO-001, WEB-GRV-001, WEB-DPR-004 |
| Security basics | HTTPS on the landing page and personal-data forms; security headers | WEB-SEC-001, WEB-SEC-002 |

Kept: service and cookie names, page links, field types, counts, and a few masked pictures of the public pages a finding is
about. Never kept: cookie values, typed values, query strings, page text. A website alone tests 4 areas: privacy notice, consent, security, user rights and grievance.

## 5. Code repository scan

You give a GitHub link (and a read-only token if private) or a local folder. **Quick** about 30 seconds, **In-depth** up
to 2 minutes.

| Stage | What happens | Checks it feeds |
|---|---|---|
| Download | Latest version only; skips libraries, build output, minified and very large files | — |
| Committed secrets | Gitleaks looks for passwords, keys and tokens; the secret itself is never kept | CODE-SEC-003 |
| Pick and read files | A fast search picks files likely to handle personal data; they are read with syntax trees (Python, JavaScript/TypeScript, Java, Go) | — |
| Personal data in code | Valid identifiers in source (Aadhaar checksum, card Luhn, PAN, phone), personal data written to logs, weak hashing, data flowing to third parties | CODE-SEC-001, 002, 004, 005, CODE-TP-002, CODE-INV-001 |
| Libraries | Analytics, advertising and AI SDKs (blocker if combined with children's data) | CODE-TP-001, CODE-CHD-002 |
| Controls present | Consent records, withdrawal, access and export, delete account, grievance, nomination, retention jobs, audit logging, an age gate | CODE-CON-001/002, CODE-DPR-001 to 004, CODE-RET-001, CODE-SEC-006/007, CODE-CHD-001 |
| Asked, never passed or failed | A page with personal data and no login check, a record opened by its number, exports without a log, a message sent before consent is saved, private details in messages, queues without encryption, regions outside India, error reports from the browser, data that needs extra care | CODE-SEC-008 to 012, CODE-CON-003, CODE-XB-001, CODE-TP-003, CODE-INV-002 |

Each finding links to the exact file and line. A "control present" check finds a code pattern: a lead, not proof that
it works.

## 6. Database scan

You give the type (PostgreSQL, MySQL/MariaDB, SQL Server, Oracle or MongoDB), host, port, database (for Oracle the
service name), a **read-only** user and password, and optionally the **consent link** (which table records withdrawals). An Admin allows the host once. **Schema only**
(names and types, under a minute), **Standard** (samples values, the most personal tables first, stops at 5 minutes), **In-depth**
(samples more, stops at 30 minutes; organisation sources only).

| Stage | What happens | Checks it feeds |
|---|---|---|
| Gate and connect | Host must be allowed; the session is proven read-only before anything is read | — |
| Catalogue | Every table, column and type; primary and foreign keys | — |
| Classify by name | About 290 column names (English, Hindi and short forms) across 22 data types, plus the data types you added; links between tables are followed to the person, up to 3 steps. Password, OTP and key columns are never read | DB-INV-001, DB-INV-002, DB-SEC-002 |
| Sample and validate | Up to 100 random values per column (1,000 in In-depth) are checked in memory with Microsoft Presidio and Google's phone-number library: checksums (Aadhaar, card), strict formats (PAN, passport, voter ID, UPI, IFSC, driving licence, ABHA, IMEI, IP, MAC, IBAN, GPS) and the column name as context. JSON is read field by field; names and addresses in text are compared with a small offline list. Masked, hashed and encrypted values do not count as readable | DB-SEC-001, DB-SEC-003, DB-SEC-004, DB-INV-003 |
| Search every row | The database looks through all rows for Aadhaar, PAN, card, UPI and ABHA numbers, and for passport, voter ID, licence and bank numbers that a word names, when they are too rare for a sample. It returns only the matching rows. A find is a Fix only when luck is ruled out |
| Count | How many rows of a flagged column match in the whole table; rows used after the person withdrew consent; rows older than your declared retention; child data without a parental-consent record. Only a number leaves the database | DB-CON-001, DB-RET-002, DB-CHD-001 |
| Table rules | Personal-data tables without a date to apply retention to; identifiers in log or audit tables; identifying combinations | DB-RET-001, DB-SEC-003 |

The **Data map** tab and the PDF show each table and column with the type found, how it was found and with what confidence,
the rows, the protection it needs against what was seen, and the issue it raises. A box says what was looked at and what
was not. Aadhaar and card numbers must never be readable; PAN, passport, voter ID, driving licence, bank, UPI and ABHA
numbers must be protected; phone numbers, emails and dates of birth fail only in logs, analytics or test copies. Everything
else is listed or needs review.

An **In-depth** scan of an organisation source also keeps the primary keys of up to 100 **rows to fix** per flagged column,
encrypted for 30 days, for the Compliance and Engineering Managers. Schema only, Standard and external checks never do.

**Files** go the same way. Each sheet, CSV, JSON file and log becomes one table of a copy in memory, and the stages above read
that copy, so the same data gives the same answer in a file and in a database. What could not be opened or is not read yet is
counted and named, and then no check passes that has not found something.

## 7. Your organisation's records

**Organisation source or external check.** A scan of an organisation source (saved, or added with **Owned by our
organisation** in New scan) is compared with your records and counts in DPDP readiness. An **External check** of anyone
else's site or code uses DPDP Act and Rules only.

**Data register** (your record of processing): REG-001 data found but not declared; REG-002 declared without a purpose,
legal basis or retention; REG-003 a service receives data but is not declared; REG-004 and REG-005 the notice on your
website names another reply time or another contact than your records; REG-006 your list of
vendors does not fit your data register or what a scan saw.

**Not covered:** the duties of a Consent Manager (Rule 4, First Schedule). The profile says so when you are one.

**Policies** hold what you do that no scan can see. Each topic asks for facts: a date, a name, a number or a document. The
vendors and the notices have their own pages, and no fact is asked twice.

| Where | Checks |
|---|---|
| Profile | Decides which duties apply (kind of company, children, Consent Manager) |
| Policies: Requests and complaints | POL-001 complaints within 90 days; POL-002 contact named and published; POL-010 access, correction, erasure, nomination |
| Policies: Consent | POL-009 clear, limited, provable, as easy to withdraw as to give; POL-006 each purpose tied to a notice version |
| Policies: Security | POL-011 the Rule 6 safeguards. Under **More details**: how strictly each type of data must be stored, stricter than the default, never looser |
| Policies: Breach | POL-003 an owner, the Board without delay and within 72 hours, each person told |
| Policies: Deleting | POL-012 erasure on time by you and your vendors, logs kept one year |
| Policies: Children and guardians, only when the profile says so | POL-004 verifiable parental consent; POL-013 no tracking or targeted ads, guardians verified |
| Policies: Significant Data Fiduciary, only when the profile says so | POL-007 status declared; POL-015 the additional duties |
| Notices | POL-008 every item of s.5 and Rule 3, read from the text of each version |
| Vendors | POL-005 signed contracts; POL-014 safeguards in contracts, transfers checked |

An honest **No** fails that check; **Not sure** or no answer needs review.

Questions with a grey mark (**Good practice**, **Another law**, **Healthcare**) go beyond the letter of the DPDP Act. They give
advice, can stay empty, and never change a DPDP result. For health services, the exemption for clinics (Rule 12, Fourth
Schedule) turns a missing parent's consent into "please look", never into a pass: its limits need a lawyer.

**Requests and breaches** keeps each complaint, request, breach, near miss, letter of the Board and request of the Government with its steps and its clock. "Set by law": 90
days at most for a complaint (Rule 14(3)) and 72 hours for the detailed report on a breach (Rule 7(2)(b)). Everything else is
"Your target". It is a record: nothing is sent from there.

## 8. How the report is classified

| Level | Rule |
|---|---|
| Each check | **Passed** ran and found no problem (a lead, not proof) · **Failed** clear evidence of a problem · **Needs review** a person must decide · **Not checked** could not run, never counted as passed |
| Overview, Fix list | The same results as places (`places.py`, words in `places.yaml` and `plain.yaml`): Fix for Failed, Check for Needs review; checks you switched off are listed as left out by you |
| Each area | Takes the worst result of its checks: Not met, Needs review, Met, or Not checked |
| Each scan | Counted out of the areas that scan tests, for example "Not met in 2 of the 4 areas this scan tests"; the other areas are named, with where they are tested |
| Headline | Issues to fix by severity, and how many checks gave a clear result |
| Release gate | Fail on a confirmed critical or blocker issue; Insufficient evidence when too little gave a clear result |
| DPDP readiness | All organisation sources together with your register and policies, out of the 10 areas |

## 9. How accuracy is measured

A benchmark runs before every detection change. It has 843 different made-up cases (website, code, database), not real clients.

| Standard scan | |
|---|---|
| Wrongly reported as a problem | 0 false alarms |
| Found | 163 of 172 planted problems found |
| Missed | 9 missed. Each was shown as "Needs review", none as passed |

Measured on 2 January 2027 with rule pack 1.19.0. In-depth gives the same numbers. Quick reads no values, so it finds 102 of 172.
Real systems are more varied than made-up cases, so expect more misses there. A separate blind set is measured once and never
tuned against. New data types stay inventory-only until the benchmark proves them. See
[scanner accuracy](../dev/scanner-accuracy.md) and [scanner limitations](scanner-limitations.md).
