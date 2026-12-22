# Requirements: data register by activity, and the organisation's own policies

Date: 22 December 2026. Status: agreed scope, ready to build. Work package B. Build it **after** `14-trustworthy-checks.md`
(work package A). A reviewer works on the law texts, the result states and the other screens at the same time.

## 1. Read this first

DPDP Guard scans websites, code and databases for signs of gaps under India's DPDP Act 2023 and DPDP Rules 2025. An
organisation also *declares* what it holds (**Data register**) and how it works (**Policy profile**). Every scan of its own
sources is compared with those two. Today both can give a wrong "Passed" and the register can lose data.

**The aim in one line:** nobody loses what they typed, a blank or a bare "Yes" is never shown as proof, and an organisation
can declare its own activities, data types and policies without ever weakening the law.

Read `HANDOFF.md`, `docs/user/guide.md` and `specs/` first. The Gazette texts are in `rulepack/legal/`.

### Set-up
```bash
git fetch origin
git switch -c fix/register-and-policy-faults origin/fix/database-checks
pip install -e ".[dev]"
```

### Three stages. Stop after each one, push it and report
| Stage | Content | Branch |
|---|---|---|
| **B0** | Fix today's faults (section 3). No redesign | `fix/register-and-policy-faults`, from the last branch of package A |
| **B1** | Data register by activity (section 4) | `feat/register-by-activity`, from B0 |
| **B2** | Our own policies (section 5) | `feat/own-policies`, from B1 |

B0 matters most and can be merged alone. Never merge into `main` and never force-push: the reviewer does the merging.

## 2. Who owns which files

**Change only what is yours.** If you need something else, write it in your report; do not edit it.

| Yours | Not yours (the reviewer) |
|---|---|
| `src/dpdp_guard/register.py`, `policy.py`, `claims.py`, and everything listed as yours in `14-trustworthy-checks.md` | `rulepack/obligations.yaml`, `rules.yaml`, `fixes.yaml`, `rulepack/legal/**` |
| Templates `register.html`, `policy.html`, and new ones; new modules, for example `activities.py`, `own_policies.py`, `routes_register.py` | `points.py`, `criteria.py`, `engine.py`, `assurance.py`, `findings.py`, `plain.yaml`, `record.py`, `products.py` |
| In `storage.py`: only new tables, and the `register_*`, `custom_type_*`, `policy_*` functions | Everything else in `storage.py` |
| In `app.py`: only the `/register*` and `/policy*` routes, `org_checks`, and one line to include your router | Everything else in `app.py`; `report.py`; `readiness.html`, `controls.html`, `history.html`, `_summary.html`, `report.html`, `index.html` |
| New test files. Existing tests only where they assert a fault listed here; say which and why | `CHANGELOG.md`, `HANDOFF.md`, `docs/**`: put your notes in a new file `docs/changes/register-and-policies.md` |

Put new routes in a new `APIRouter` module so `app.py` changes by one line.

### Contracts with the reviewer (do not change without agreement)
1. **`policy.checks(profile)` and `register.compare(...)` keep their names, arguments and item shape** (`points.control`).
2. **"Stated, not proven".** `points.py` has no such state yet. When a check rests only on a "Yes", return outcome
   `"Needs Review"`, add `item["stated"] = True`, and put `"Stated, not proven"` first in its evidence. The reviewer turns
   this into its own state. Never return `"Passed"` for a bare "Yes".
3. **Retention.** `policy.database_policy()` keeps returning `retention_days` as today. From B1, also return
   `retention_rules`: a list of `{source_id, table, types, days, start_event, date_column, activity_id, status}`. Make
   `DB-RET-002` in `scanners/database.py` use it, table by table.
4. **Unknown columns.** A later work package will add `report["inventory"]["database"]["unknown"]`: a list of
   `{table, column, about_people: bool}` (names only). Read it when present and work without it. Same for
   `inventory["repo"]["unknown"]` and `inventory["website"]["unknown"]`.
5. **New duty IDs** that the reviewer is adding to `rulepack/obligations.yaml`. Use these IDs in your questions, and keep them in
   one constant `PENDING_DUTIES` so tests pass before the merge:

| ID | Duty | Source |
|---|---|---|
| C8 | No part of a consent asks people to give up a right | s.6(2) |
| L2 | Stop when a person who gave data voluntarily says so | s.7(a) |
| R5 | Erase the data and logs after the one-year minimum | Rule 8(3) |
| X2 | Meet Government requirements on access by foreign States | Rule 15 |
| X3 | Follow stricter transfer or storage rules in other laws | s.16(2) |
| G5 | Answer lawful Government information requests | s.36, Rule 23 |

## 3. Stage B0: fix today's faults

Each line needs a test that fails before your change.

**Policy profile (`policy.py`)**
| # | Fault | Must become |
|---|---|---|
| 1 | POL-002 passes when "contact published" or "named in every reply" is blank or "Not sure". POL-003 the same for "tell the Board" and "tell each person" | Any blank or "Not sure" that applies gives Needs Review |
| 2 | POL-001 accepts 0 days | 1 to 90. Outside that range is refused on save, naming Rule 14(3) |
| 3 | POL-013 and POL-014 say Not Applicable when nothing was answered. POL-005 and POL-006 disappear when their lists are empty | Not Applicable only after an explicit answer. Ask "Do you use any vendors?" |
| 4 | A vendor with no country is stored as India | "Country not given", Needs Review |
| 5 | POL-004 accepts any text, such as "none yet" or "asdf" | Choose a method from Rule 10(1), all three routes, plus an optional note |
| 6 | POL-005 reads only one date form, so a contract that ended on "31/12/2020" passes. POL-006 accepts notice version "n/a" | Read common date forms; unreadable gives Needs Review. Refuse placeholders (`n/a`, `tbd`, `none`, `-`, `x`) |
| 7 | POL-012 passes when the Third Schedule answer is "Not sure" | Needs Review |
| 8 | A bare "Yes" gives Passed | Contract 2 above |

**Data register (`register.py`, routes, storage)**
| # | Fault | Must become |
|---|---|---|
| 9 | Adding a type that is already declared silently overwrites its entry | Never overwrite without a clear choice. Until B1: show the existing entry and ask to edit it |
| 10 | Importing a file with missing columns blanks the stored basis, period and recipients | An empty or missing cell means "no change". Show a preview (new, changed, unchanged, not readable) before saving |
| 11 | A file over 200 rows is cut without a message | Read all rows up to a stated limit; above it, refuse the file and say so |
| 12 | "Legitimate interests" is imported as s.7 and "Without consent" as Consent | Not converted. Ask for a DPDP basis |
| 13 | "tbd" and "as long as needed" pass REG-002. "1 year or 8 years" is read as 365 days and "30 days after 3 years" as 30 | A period is one number and one unit. Anything else is Needs Review with the original words kept |
| 14 | Services match by part of a word: "Meta" matches "metadata", "Heap" matches "Cheap Hosting"; "Google Analytics (react-ga)" is not matched to "Google Analytics" | Match whole names and known aliases |
| 15 | PAN declared makes a form asking for "government ID" pass | Needs Review: "Which IDs?" |
| 16 | Changing an own data type means removing it, which also deletes its register entry | Edit in place, keeping its ID and its entry |
| 17 | Saving with another organisation's row ID takes that row | Check the organisation on every read, save and delete; refuse with 404 |
| 18 | Old values are not kept | Keep every earlier version of an entry: old and new value, person, time |
| 19 | Help text says "Legal obligation (s.7)" covers keeping data because a law says so | s.7(d) covers only disclosure to the State. Keeping data because a law requires it is the exception in s.8(7) |
| 20 | REG-003 says people "must be told who receives their data" | s.11(1)(b): a person can ask for the names |
| 21 | `audit()` entries for register changes are filed under one organisation | Tell the reviewer if `audit()` itself must change |

**Wording rule from now on:** the DPDP Act does not require a register. A register gap alone is never shown as breaking the
law. Say "This record helps you show ...".

## 4. Stage B1: data register by activity

The full design is in Appendix 1. In short: one card per **activity** (one purpose, one legal basis, one role), linked to data
types, places, recipients and retention periods.

**Must have**
- The eight tables of E1, history and archive for all of them, nothing hard-deleted.
- Activity card in five short steps: Why, Whose and what data, Where, Who receives it, How long.
- **Add your own data type inside the card.** Column names and pattern are optional; without them show "Scans cannot look for
  this".
- Places a scan cannot see: paper, phone, call centre. Shown as "Declared, not scannable", never as passed.
- Inbox "Found by scans", grouped by table or form: Add to an activity, New activity, Not personal (with a reason), Ask someone.
- The matching rules of E3. "Declared" means declared *for this place*.
- Owner, status (Draft, In review, Approved, Archived), review date, approver. One person may do both; mark it
  "Approved by the same person".
- Existing rows move over as drafts marked "Imported, please confirm" (E7). Take a backup first. Old reports never change.
- Today's table stays as the view "By data type".
- REG-001 to 006 and REG-010 (E5). REG-007, 008, 009 and 011 are later.

**Later, not now:** notice matching, data-flow picture, drafts for s.11 answers.

## 5. Stage B2: our own policies

The full design is in Appendix 2. The question review is in Appendix 3.

**Must have**
- Two tabs on Policy profile: **What the law asks** and **Our own policies**.
- An own policy has: one plain sentence, a link to a clause ("helps meet", "goes further than", "related only") or "Internal
  only", a way to check it, owner, approver, start date, review date (12 months at most), versions, status.
- Four ways to check (C3), plus "We cannot check this automatically".
- **The law always wins** (C5). Law results are worked out first and never read own policies. A value weaker than a clear legal
  limit is refused, with the clause. A disputed limit needs a named reviewer's decision.
- Result words exactly as in C2.
- In reports a separate block: "Your own policies. These are not legal requirements." Numbers start with OWN-. Provide the
  data and a template partial `_own_policies.html`; the reviewer places it in the report.
- "Try it" on the last scan before a policy becomes active.
- The missing legal questions marked "All" or needed by everyone in A3, and the split of the vendor contract question per
  vendor (safeguards, breach notice, erasure, end date).
- Moving present answers as in C9. A bare "Yes" becomes "Stated, not proven". Never copy one "Yes" to several new questions.

**Never build:** customer scripts, SQL, formulas or patterns inside a policy; an AI that decides compliance; a score.

## 6. Rules that always apply
- **Never store, log or export a real personal value.** Only types, places, counts and masked hints.
- Plain, simple English, short sentences. No jargon on screen. Look like the existing screens; work at 390 px wide without
  sideways scrolling; keyboard and screen-reader labels; never colour alone.
- Never write "compliant" or "certified". Never show penalty amounts. Never show a score.
- An external check (someone else's website or code) never uses the register or the policies.
- No network calls at scan time, no cloud AI. Licence stays MIT; add no copyleft dependency. Ask before adding any dependency.
- Test data is made up. No real company or person in code, tests, commits or documents.
- Never commit secrets. No model names in code, commits or documents. Do not commit on `main`.
- Accuracy file `accuracy.json`: never edit or tune against its `blind` part.
- Every query carries the organisation ID.

## 7. Checks before you report
```bash
ruff format --check . && ruff check . && mypy
```
```bash
python -m pytest -q --ignore=tests/e2e
```
```bash
python -m pytest -q tests/e2e
```

All must pass, with no test skipped or loosened to get there. Also prove these (they are release blockers):
1. A blank or "Not sure" answer never gives Passed or Not Applicable.
2. Adding, failing, excepting or deleting an own policy leaves every law result exactly the same.
3. One type with two purposes, two periods and two tables: each table uses its own period.
4. A declared type found in an undeclared place never passes.
5. A partial import loses nothing. A file over the limit gives a clear message.
6. A user of organisation A cannot read, save or link an item of organisation B.
7. An old report opened after a change shows what it showed before.
8. Every found item is counted once: declared + not declared + needs review + unknown + excluded = found.
9. No made-up personal value typed in a test appears in any table, log or export.

## 8. What to send back after each stage
1. Branch name and last commit.
2. A table of this file's items: done, not done, changed, each with its test name.
3. Full output of the three commands above.
4. Screenshots at desktop and phone width of each changed screen, with made-up data.
5. Anything unclear, anything you needed from the reviewer's files, and every decision you made yourself.

Be exact: say what failed or was not tested. A fault reported now is cheap; a wrong "Passed" is not.

## 9. For a lawyer, not for you to decide
Periods under one year and Rule 8(3); "legal obligation" data not disclosed to the State; paper never digitised; whether English
alone is enough under s.5(3); the wording of Rule 14(3). Build so that these can change in one place.


---

# Appendix 1. Register design

Marks: **[LAWYER]** means a lawyer must decide; build it so it can change.

### E1. The data model
Rule for users: **one activity = one purpose + one legal basis + one role.** If any of the three differs, make another activity.

| Table | Required (*) and optional fields | Filled by |
|---|---|---|
| **1 Activity** | name*, purpose in plain words*, our role* (Fiduciary, Fiduciary with others, Processor for…), basis clause* (s.6; s.7(a) to (i)), people*, children or persons with a guardian* (yes, no, not known), owner*, status*, next review*, business unit, goods or service enabled, notice version (*if consent), where consent is recorded, consequential decision?, exemption clause and reason | Person; scan suggests purpose from the notice |
| **2 Activity data** (one line per type in an activity) | activity*, data type*, why needed, how obtained (from the person, another source, created by us), retention rule* | Person; scan suggests types |
| **3 Data type** | name*, parent group, sensitive?*, description, column names, pattern, "scans can recognise it" yes or no; permanent ID, version, archived? | Built-in, or added by a person |
| **4 Place** | name*, kind* (database, website, code, vendor service, test copy, backup, paper, phone, shared folder), linked scan source, country*, scannable?*, if paper: digitised?, last confirmed | Scan sources create these; people add the rest |
| **5 Use of a place** (links activity data to a place) | activity data*, place*, table or form scope, date column for retention, retention override and reason | Scan proposes; person confirms |
| **6 Recipient link** | activity*, vendor or organisation*, role* (Processor, another Fiduciary, State body), types shared*, country | Scan proposes; the vendor list supplies contract, country and aliases |
| **7 Retention rule** | number and unit* **or** a written criterion*, start event* (collected, last contact, account closed, purpose completed, consent withdrawn), law relied on, action (erase, anonymise), confirmed by and when | Person |
| **8 Scan decision** | place, table or column, decision* (assigned, not personal, ignored), reason*, person, date, expires | Person |

- **History** applies to all eight: every approved change creates a numbered register version that cannot be edited. Each scan stores the version it used. Nothing is hard-deleted; types and activities are archived.
- "Record group" (for example "Lab report") is a data type with child types. A period can be set on the group, and a child may override it.
- For Processor activities, the client's instructions decide purpose and period. Ask for the client's name, contract and return-or-erase instruction instead of a legal basis.

### E2. The user flow
1. **Start.** Scan first, or pick starter activities ("Run accounts", "Deliver orders", "Send offers", "Pay staff", "Treat patients"). Starters hold questions, not legal answers.
2. **Inbox: "Found by scans".** Group by *table or form*, not by type: "`orders` in Shop database: name, email, phone, address, 2 unknown columns. What is it used for?" Buttons: **Add to an activity · New activity · Not personal data (reason) · Ask someone.** One answer covers the table; single columns can be split off.
3. **Activity card**, five short steps: Why · Whose and what data · Where · Who receives it · How long.
4. **Custom type inside step 2.** Type "Loan reference" and choose "Create new type". Ask name, sensitive or not, and *optionally* column names or a pattern. It is added to this purpose at once. Without a recogniser, show "Scans cannot look for this".
5. **What scans cannot see.** Add a place such as "Clinic paper forms" or "Call centre". The owner confirms it each year. It shows as **"Declared, not scannable"**, never as passed.
6. **Submit and approve.** Draft → In review → Approved → Archived. The owner may draft. A Compliance Manager approves. If one person does both, record "approved by the same person".
7. **Views:** by activity, data type (today's table), place, recipient. All read the same data.

**Review triggers:** yearly by default (good practice, not law), plus events: a new type or place found, a new vendor, a changed notice, a changed period. Ask only about what changed.

**Permissions:** let a named owner edit only their own activities. Engineers may answer "where" and "what column"; only the Compliance Manager confirms basis, period and exemption.

### E3. How a scan is matched
For each found column, form field or code field with type T in place P, table X, use the first rule that applies:

| # | Situation | Result |
|---|---|---|
| 1 | A current human decision says "not personal", and the column has not changed | Excluded, reason shown and counted |
| 2 | Type not recognised, but the table is about people | **Unknown: needs a decision** |
| 3 | An approved activity has T in P, with X in scope | **Declared** (list every matching activity) |
| 4 | T is declared in P, but X is not linked | **Needs review:** "Is this table for the same purpose?" |
| 5 | T is declared only in other places | **Needs review:** "Declared for Shop, also found in Analytics" |
| 6 | T is only in a draft | **Needs review:** "Waiting for approval" |
| 7 | T is in no activity, and proven by values or explicit form wording | **Not declared** |
| 8 | T is in no activity, but only guessed from a name | **Needs review:** confirm the type first |

- **A match shows that data is declared, not that it is used only for that purpose.** Reports must say so.
- Compare exact types. "Government ID" on a form asks which IDs; PAN does not cover Aadhaar. A declared *group* covers its child types only if the person chose the whole group.
- A decision reopens if the column's type, table name or detected content changes, or on its expiry date.
- **Same type, several purposes:** list all of them. If a table serves two, ask the person to link both.
- **Services:** match by vendor ID, known domain or alias as a whole word, never by part of a word. A service seen on a page is not proof that it received personal data; say "loaded on the page" unless the data flow was seen.
- **Declared but never found:** 
  - scanned completely and absent: "Not found; still collected?" (information);
  - source not scanned, or scan partial: "Not checked";
  - place not scannable: "Confirmed by owner on (date)".
  Never delete the entry automatically and never call it a failure.

**Which period applies**
1. Use the periods of the activities linked to *that table*, for the types in it. Never use a period from an unrelated activity.
2. If several linked activities share the same rows, test against the **longest** period, because one purpose still needs the row. Also say: "stop using it for Marketing after 1 year; the row may stay for Orders."
3. If the same activity has different periods in different places, ask for a reason: the purpose ends everywhere at once (s.8(7)), unless a law or backup cycle explains it.
4. If any linked period is only a criterion, or no date column fits the start event: **Not checked**, with the reason. Empty dates are counted and shown.
5. If the date column is a stand-in (created date used for last contact): **Needs review**, never "Not met".
6. If the period is under one year: raise the Rule 8(3) question. Do not advise deletion of rows younger than one year.

### E4. Worked examples
1. **Email with two purposes.** "Deliver orders" uses email for 3 years after the last order. "Send offers" uses email for 1 year after last contact, by consent, notice v4. The scan finds `orders.email` and `newsletter.email`. Each table is linked to its own activity. Rows of 18 months in `newsletter` are over; the same age in `orders` is fine. Today, both would be tested against 3 years.
2. **Email appears in a new place.** `analytics_export.email` is found. Today: pass. New: "Email is declared for Orders and Offers, not for Analytics. Add it, or remove it."
3. **A custom type.** The organisation adds "Therapy plan" under "Treat patients", marks it sensitive, picks a period to be confirmed by legal, and gives column names. It is declared and searched for from the next scan. If found in a test copy, that place needs a decision.
4. **An unknown column.** `patients.ref_x9` matches nothing. It becomes "Unknown, in a table about people". The engineer answers "ward code, not personal" with a reason. It returns to the inbox if its content changes.
5. **Paper.** "Clinic intake forms, scanned to a shared folder monthly." Two places: paper (confirmed yearly) and shared folder (scannable later). The digitised copy is within the Act.
6. **A tax law keeps an invoice.** Purpose ends at delivery. The rule says "erase after (period), law relied on: (name, section)", confirmed by legal. The basis of the sale stays as it was; the law is recorded as the s.8(7) reason, not as a s.7 ground.

### E5. Checks
**Main rule: the absence of a register entry is not a breach of the DPDP Act.** Outcome names for REG checks should be *Complete · Gap · Needs review · Not checked*. Show clauses as "This record helps you show…". A register gap alone must not produce the legal result "Not met"; a legal check (for example, the notice does not name the data) can.

| Check | Gap when | Needs review when | Clause it may support | Law or good practice |
|---|---|---|---|---|
| **REG-001** Every type found is declared | Situation 7 in E3 | Situations 6, 8 in E3 | s.5(1) and Rule 3(b) if by consent; s.4 | Declaring: good practice. Having a purpose and notice: law |
| **REG-002** Each activity is complete | Required field empty, or only "tbd" or "x" | Vague purpose; basis clause not chosen | s.4, s.6, s.7, s.8(7) | Good practice; the facts are needed for law |
| **REG-003** Recipients are declared | Data seen going to an undeclared service | Service only loaded; alias unsure | s.8(2) for **processors** only; s.11(1)(b) for identities on request | Contract: law. List: good practice |
| **REG-004** (new) Declared for this place | – | Situations 4, 5 in E3 | s.8(4), s.8(7) | Good practice |
| **REG-005** (new) Unknown columns decided | Older than an agreed number of days | Any open | s.2(t), s.8(4) | Good practice |
| **REG-006** (new) Retention is usable | No period and no criterion | Under one year; conflict without reason; legal hold without a law named | s.8(7), Rule 8(3); Rule 8(1) **only** for Third Schedule classes | Mixed; **[LAWYER]** on under one year |
| **REG-007** (new, later) Notice matches the activity | – | Declared type or purpose not found in the linked notice | s.5(1), Rule 3(b), s.6(10) | Law, but the text match needs a person |
| **REG-008** (new, later) Children | – | "Not known", or yes without verification or exemption condition | s.9, Rules 10-12, Fourth Schedule | Law; the scan only prompts |
| **REG-009** (new, later) Accuracy duty answered | – | Decision or disclosure "yes" with no method | s.8(3) | Law; the evidence is a document |
| **REG-010** (new) Review is current | – | Review overdue, or place not confirmed | None; s.8(4) at most | **Good practice only** |
| **REG-011** (new) Declared but not found | – | Information only | None | **Good practice only** |
| **DB-RET-002** (changed) | "Not met" only with an approved period of at least one year, a confirmed date column that fits the start event, and no legal hold | Everything uncertain | s.8(7); Rule 8(1) only for Third Schedule classes | Law |

- Until 13 May 2027 show these as readiness items.
- Stop saying "people must be told who receives their data" in REG-003; s.11(1)(b) gives identities on request.

### E6. Import and export
- **Import:** accept today's file, plus a workbook with sheets Activities, Data, Places, Recipients and Retention. Also accept one flat sheet, one line per activity and type.
- **Preview before saving:** new, changed, unchanged, unreadable. An empty cell means "no change". Unknown types offer "create", "match to…" or "skip". GDPR bases such as contract or legitimate interests are **not converted**; ask for a DPDP clause. State any row limit.
- **Export:** the same workbook (so it can be re-imported), a printable register with version and approver, a retention table, a recipient list, and wording to help answer an s.11 request. Add a machine-readable format using Fideslang or DPV labels later. Protect cells that start with `=`, `+`, `-` or `@`.

### E7. Moving the existing rows
1. Take a backup and keep the old table readable as "version 1".
2. Each old row becomes one draft activity: purpose → name and purpose; the type → one data line. **Suggest** merging rows with the same purpose, basis and period; do not merge automatically.
3. "Consent" → s.6. "Employment" → s.7(i), confirm that the people are employees. "Legitimate use" → **clause not chosen**. "Legal obligation" → **needs review** (s.7(d), s.7(e), or an s.8(7) retention reason).
4. Read a period only if it has one clear number and unit. Keep the original words. Start event = "not stated" unless the words say it.
5. Match "shared with" to vendors by exact name or alias; list the rest. "Where collected" → suggested places.
6. Mark all "Imported, confirm". Do not show it as approved. During the change, show both old and new results once, so nobody is surprised that former passes now need review.
7. Keep a small function that still returns old-style rows, so existing reports and checks work while screens change. Old reports keep their stored results.

### E8. Order of work

| Step | Content |
|---|---|
| **0. Fix now, no redesign** | Import blanking and silent 200-row cut; "without consent" and "legitimate interests" mapping; edit a custom type without deleting its line; check the organisation on save; record old values; whole-word vendor matching; correct "Legal obligation" help text and REG-003 wording; "as long as needed" must not count as a period |
| **1. Smallest sound version** | All eight tables, activity cards, table-level inbox, inline custom types (recogniser optional), places including paper and phone, structured retention, owner, status, approval, versions, migration, today's table as a view. REG-001 to 006 and 010; DB-RET-002 by table |
| **2. Next** | Notice link and REG-007; children, accuracy and exemption prompts (REG-008, 009); REG-011; owner reminders; business units; full workbook import and export; processor activities |
| **3. Later** | Data-flow picture; s.11 answer draft; erasure task list per vendor and backup; import from vendor registers and an API; Fideslang or DPV export |

- Even step 1 must have fields for role, children, exemption and notice version. Adding the checks later is easy; collecting the facts again is not.
- **What not to do:** a free-form form builder for everything; auto-filled legal bases; auto-approval of matches; a "complete" badge while unknown columns are open. Allow a few organisation-defined text, date or choice fields on an activity, but no check may depend on them.

### E9. How to test it before release
- One type, two purposes, two periods, two tables → each table tested against its own period.
- Declared type in an undeclared place → never passes.
- Custom type without a pattern → can be declared, shown as not scannable.
- Unknown column in a table about people → always in the inbox and in the totals.
- Partial import → no field lost. 201 rows → clear message.
- Old scan opened after a register change → still shows the version it used.
- User of organisation A saves with an ID from organisation B → refused.
- Every found item is counted once: declared + not declared + review + unknown + excluded = found.

---

# Appendix 2. Own-policies design

D-numbers are faults in today's product; section 3 lists the ones you fix.

### C1. The parts

| Part | What it holds | Who can change it |
|---|---|---|
| **Requirement** | Clause, quoted text, start date, who it applies to, limits, version. Three kinds: DPDP law / other law / guidance | Only our reviewed rule pack |
| **Facts** | Sector, users, children, vendors, notices, systems. Asked once | Customer |
| **Policy item** | A promise by the organisation. `origin`: built-in question or own policy | Customer |
| **Link** | Policy item to a clause: "helps meet", "goes further than" or "related only". No link = internal only | Customer proposes, approver confirms |
| **Check** | How it is tested (C3) | Customer picks from our list |
| **Result** | One per scan or review: state, reason, scope, item version, rule version, time | System only, never edited |
| **Evidence** | File or statement, owner, date it covers, expiry, reviewer, hash. Can link to many items | Customer |
| **Exception** | Reason, approver, end date. **Own policies only** | Approver |
| **History** | Every version, with old value, new value, person, time, reason | Append only |

Fields on a policy item: ID (OWN-001), title, statement in plain words, reason, origin, scope (sources, tables, data types, purposes, groups of people), links, check and settings, severity, owner, approver, start date, next review date, status, version, attached document.

Status of the item: **Draft → In review → Active → Replaced or Retired**. This is separate from its result.

### C2. Result words

| Own policy result | Meaning |
|---|---|
| **Followed** | An automatic test passed on the stated scope, or a reviewer accepted current evidence |
| **Partly followed** | Some of the scope passed. Shown with the numbers, for example "3 of 5 systems". Never counts as Followed |
| **Not followed** | A test found a clear breach, or the owner answered No |
| **Stated, not proven** | Someone said Yes; nothing supports it |
| **Needs review** | Warning sign, or review date or evidence has passed |
| **Not checked** | No scan covers it, or the check could not run (reason shown) |
| **Does not apply** | Reason and approver recorded |

For **law**, keep the current Met / Not met wording, and use "Stated, not proven" instead of Met when there is only a Yes.

### C3. Four ways to check, offered in this order
1. **A test we already have.** Pick from a list in plain words. The result is reused, so one problem is one finding.
2. **A simple rule.** Fill in the blanks. Four forms in version 1:
   - *Keep* [table or purpose] *no longer than* [number] [unit] *after* [date column]
   - [Data type] *must not appear in* [chosen source, table or log area]
   - [Data type] *must be stored at least* [protection level]
   - [Vendor or service] *must not be used in* / *only these are allowed in* [source]
3. **A document.** File, items a reviewer confirms, expiry date.
4. **A named person's statement.** Expires within 12 months at most. Always "Stated, not proven".

Always offer "**We cannot check this automatically**". It saves the policy as Not checked. Never hide it.

### C4. Safety rules
- Rules are stored as named fields from fixed lists and checked against a strict form on save **and** on each run. No scripts, SQL, formulas, web addresses or patterns in a policy.
- To look for something new, first add an own data type, then use it in the rule. Later, move those patterns to a linear-time engine such as RE2; the present check for slow patterns is a filter, not a guarantee.
- Tables and columns are chosen from the last scan, not typed into a query. Read-only access, row and time limits as today. If the table disappears: Not checked, never Followed.
- Limits: 100 own policies, 5 scope entries each, "all must be true" only. No nested logic.
- Show policy text safely in web pages, PDF and spreadsheets (block spreadsheet formulas). Uploads keep today's type and size limits.
- Every query includes the organisation ID. The `audit` and `add_evidence` functions now write or default to one organisation; fix this first.

### C5. The law always wins
1. Law results are calculated **first and alone**. That code cannot read own policies. No own policy, exception or approval can change a law result.
2. Each value question has limits in the locked library: lowest, highest, direction, clause, start date, and **clear or disputed**.

| Example | Limit | What the user sees |
|---|---|---|
| Grievance reply 120 days | At most 90, Rule 14(3) | Refused: "The law allows up to 90 days. Choose 1 to 90." |
| Grievance reply 15 days | Stricter | Saved. Missing 15 days = own policy not followed. Missing 90 = legal gap |
| Detailed Board report 96 hours | At most 72, Rule 7(2)(b), unless the Board allows longer on written request | Refused; Board permission recorded on that breach case |
| Security logs 180 days | At least one year, Rule 6(1)(e), unless another law requires otherwise | Refused, or law and reviewer named |
| CVs deleted after 6 months | One-year minimum, Rule 8(3), **disputed** | Cannot become Active until a named reviewer records a decision |

3. Free text cannot be compared with the law by software. Show: "**Not compared with the law. Your reviewer must check it.**" Do not let an AI decide.
4. If the law pack changes, check every linked item again. Any conflict goes to Needs review and the owner is told.
5. A link never proves the clause. The report says "helps meet s.8(7)", not "s.8(7) met".
6. **Keep the inputs apart.** Own periods and stricter protection levels must not feed the legal checks (D10). A 200-day-old CV with a 6-month policy is an own-policy breach; the legal check still asks its own question.

### C6. The user's steps
1. *Policy profile* has two tabs: **What the law asks** and **Our own policies**.
2. **Add our own policy.** Start from an example, a blank form, or an uploaded document. An upload is attached as the source. It does not create rules or pass anything.
3. **Say it in one sentence.** "Delete CVs of rejected applicants 6 months after the decision."
4. **Is this linked to a law?** Choose a clause and how it relates, or "Internal only". Show the clause text.
5. **How should we check it?** The four choices in C3. Show plainly what each can and cannot prove.
6. **Try it** on the last scan: "Would flag 42 of 1,180 rows in `applicants`." Nothing is counted yet.
7. **Owner, approver, start date, review date** (12 months suggested, longest 12).
8. **Send for approval.** The approver sees the differences. Approver and author must differ. A one-person company may approve its own, marked "Self-approved".
9. **Active.** Later edits create a new version; the old one stays in force until approval. Old reports keep the version they used.
10. **Retire**, with a reason. Never delete once it has been active.

Roles: the existing Compliance Manager role approves; Engineer and Compliance Manager draft; owners supply evidence.

### C7. The three examples

| | CVs after 6 months | No health details in SMS | Staff use MFA |
|---|---|---|---|
| Link | "Goes further than" s.8(7); warned about Rule 8(3) | "Helps meet" s.8(5) and s.8(4) | "Helps meet" Rule 6(1)(b). MFA is not named in the Rules |
| Best check now | Simple rule on the applicants table and decision date | Document: approved SMS templates, plus a sample checked by a person. A database rule works only if sent messages are stored and readable | Document: identity-system export, monthly or quarterly |
| Must not claim | That files, email and vendor copies were checked | That "no health details are sent". Scans do not read live SMS | That everyone uses it, from a policy PDF alone |
| Safer wording to suggest | "Remove from daily use at 6 months; keep in restricted storage to 1 year; then erase", if the reviewer agrees | "Templates have no health fields; free text is blocked" | "All staff accounts; named exceptions with end dates" |
| Later | File-store and HR connectors | Template scan in code | Identity-provider connector |

### C8. In reports
- Two blocks, never mixed: **Legal gaps** first, then "**Your own policies. These are not legal requirements.**" Different ID (OWN-), label and icon, not colour alone.
- Two counts: "Law: 3 not met" and "Own policies: 1 not followed, 2 not proven". No blended score, and own policies never change the legal headline or verdict.
- One problem breaking both appears once under law, with "also breaks your policy OWN-004".

| Law | Own policy | Show |
|---|---|---|
| Not met | Followed | Legal gap stays. Note: "Your policy may be weaker or narrower than the law" |
| Met or no gap found | Not followed | Own-policy breach only |
| Not met | Not followed | One legal gap, with a cross-reference |
| Not checked | Followed | Law stays Not checked |

- Each own-policy line shows statement, owner, version, how checked, scope, date, evidence expiry and any exception.
- Exceptions show as "Not followed, exception until [date]". They end by themselves. For a law duty, only today's "Risk accepted" exists, and it does not make the duty met.
- Exports: CSV and JSON with an `origin` field. Public checks of other people's websites must never include own policies.

### C9. Moving the present answers
1. Back up. Add new tables beside the old; do not alter old ones.
2. Copy each stored answer to a policy item, version 1, origin "built-in question", with the original person and date. Copy the history too.
3. Yes with no proof becomes **Stated, not proven**. No stays No. Not sure stays Not sure. Blank stays blank. Fill nothing in.
4. Merged questions: keep the old answer on view, and mark each new part "**Please confirm**". Never copy one Yes to several duties.
5. Blank vendor countries: the old "India" may be a real answer or a default. Ask once to confirm.
6. Retention text: convert only simple periods; send the rest to the owner.
7. Where the two questionnaires disagree, show both and ask. Never choose silently.
8. Old reports stay unchanged. Run old and new side by side on test data, list every changed result, then switch over. Tell customers why some items changed from Passed to Stated.

### C10. What to build, and when

| Stage | Build | Why |
|---|---|---|
| **0. Fix first** | D1-D5, D9, D10, D12, organisation ID on evidence and audit | False passes today; new features would copy them |
| **1. Smallest sound version** | Policy item record with versions; Our own policies tab; links; the 4 check types with 4 rule forms; try-it; owner, approver, review date; clear limits; evidence link; separate report block; migration; CSV and JSON **export** | Everything that is painful to add later (identity, versions, origin, separation) is present on day one |
| **2. Next** | Per-notice, per-vendor, per-purpose and per-system questions; sector branches; A3 questions; exceptions; reminders; CSV **import** as drafts with error preview; starter examples | Needs the stage 1 record. High value |
| **3. Later** | MFA, HR and file-store connectors; own questionnaires for vendors; staff acknowledgement; more rule forms; RE2; group companies, where a child may be stricter than its parent; OSCAL export | Useful for larger customers; the model already allows it |
| **Not planned** | Customer scripts or SQL; editing law text; AI deciding compliance; one combined score | Unsafe or misleading |

If stage 1 must shrink, drop the fourth rule form and JSON export. Do **not** drop versions, the law guard, separate reporting or "Stated, not proven".

### C11. Tests that must pass before release
- Adding, failing, excepting or deleting any own policy leaves every law result exactly the same.
- A blank or Not sure answer never gives Passed or Not applicable.
- A value weaker than a clear limit cannot become Active by the page, the import or the API. A disputed one needs a named decision.
- Expired evidence, a missing table or a failed scan never shows Followed.
- An old report opened after a policy change shows the old version.
- One organisation cannot see or link another's items.
- The words "legal", "DPDP" or a clause number never head an own-policy breach.

---

# Appendix 3. Questions to add, split or show only to some organisations

### A3. Legal duties with no question (text [READ], High; "missing" is my comparison)

| Add | Source | Who sees it | Ask for |
|---|---|---|---|
| Consent terms do not ask people to give up rights (for example, to complain to the Board) | s.6(2) | All using consent | Yes / No + sample text |
| Stop when a person who gave data voluntarily objects | s.7(a), Illustration II | Uses s.7(a) | How, and within how many days |
| Erase data and logs **after** the one-year minimum | Rule 8(3), second half | All | Date or job name; exceptions with the law |
| Government orders on foreign-State access are watched for | Rule 15 | Data goes abroad | Owner, last checked date |
| Stricter sector transfer or storage laws | s.16(2) | Regulated sectors | Which law, where data is stored |
| Who answers a Government information request, and handles any "do not disclose" condition | s.36, Rule 23 | All | Named role + procedure |
| Who tracks Board directions and undertakings | s.27, s.28, s.32 | Only when one exists | List with due dates |
| State benefits and services: tell the person, limits, accuracy | s.7(b), Rule 5, Second Schedule | State bodies | Full branch |
| Consent Manager's own 13 obligations | First Schedule Part B | Registered Consent Managers | Separate module, later |
| Exemption used, and for which activity | s.17, Fourth Schedule | Anyone claiming one | Activity, clause, reason, approver |

### A4. Question-by-question review
Suggested answers: **Yes / Partly / No / Not sure / Does not apply (reason needed)**. "Partly" is never a pass. "Owner" and "review date" go on every line, so they are not repeated here.

| Question today | Problem | Change to |
|---|---|---|
| **Organisation** | | |
| Whose data | Fine as facts. "Customers" and "Employees" only; no job applicants, patients, students, visitors, vendors' staff | Add these. Make each a group used in later questions |
| What you do (free text) | Cannot drive any branch | Fixed sector list plus text. Allow more than one |
| Third Schedule class | D7 | Ask user count and sector |
| Consent Manager used | Facts only | If Yes: name, registration number, tested date. s.6(7) is worded as the person's option; whether a company must connect is **[LAWYER]** |
| *Not asked:* role | Fiduciary, processor, or both decides who must act | Ask per activity |
| *Not asked:* in India, or offering to people in India | s.3 scope. Asked only in the other questionnaire | Merge |
| **Contacts** | | |
| Contact or DPO (one text field) | Mixes an ordinary contact with a legal DPO | Name or role, "is this a DPO?", phone or postal route |
| Grievance reply days | Rule 14(3) also points to **publishing** the period and having measures to meet it **[LAWYER on wording]** | Days (1-90) + published link + how it is tracked |
| Contact published; in every reply | Two different duties, both D1; both fine as separate questions | Link; sample reply |
| **Notice** | | |
| Whole step answered once | A company has several notices (app, website, HR, clinic) | Repeat per notice: name, version, link, date, languages, channels |
| Standalone, plain language | Merges Rule 3(a) and 3(b) | Split |
| Itemised data and purposes | Leaves out "specific description of the goods or services" (Rule 3(b)(ii)) | Add third part |
| Withdraw / rights / Board | Rule 3(c) needs "the particular communication link" | Ask for each link |
| Languages | "English **or** any" can be read as English alone is enough. s.5(3) gives the **person** the option **[LAWYER]** | List of languages offered |
| Notice to earlier users | "sent, or is it being sent?" lets Yes mean unfinished | Does not apply / Not started / Under way / Done; date; people reached out of total |
| **Consent** | | |
| Clear action | s.6(1) has more: free, specific, informed, unconditional | Add "Is service refused if optional consent is refused?" and "One choice per purpose?" |
| Only needed data | Asked once for all purposes | Ask per purpose |
| Clear request with contact | Merges plain language, language choice and contact; language choice is **not** asked | Split into 3 |
| As easy to withdraw | A judgement | Steps to give, steps to withdraw, link |
| Stop after withdrawal (you **and** vendors) | Two parties, "reasonable time" undefined | Split; days for each; list lawful exceptions |
| Only for a legitimate use | One Yes covers every activity | Per activity: exact s.7 clause (a)-(i), reason |
| Records | Yes only | Which system; does it hold notice version, language, time, purpose, withdrawal |
| **Purposes list** | Holds purpose, notice version, optional. No basis, data types, recipients, retention, owner | Add them, link to the data register |
| **Rights** | | |
| Request route published | Yes only. Rule 14(1)(b) also covers the identifiers a person must give | Link; identifiers needed |
| Access summary | Merges the data summary with who received it. s.11(1)(b) wants **identities and a description of what was shared** | Split; reply-time target |
| Correct, complete, update, erase | Four actions, one Yes. Erasure has lawful limits | Split erasure from correction |
| Nomination | Rule 14(4) allows one **or more** nominees | How; proof needed |
| Identity check | Good as text | Method list + text; "do not collect extra ID" is good practice |
| *Not asked:* volume and lateness | Good practice | Requests received, late, date tested |
| **Security** | | |
| Encryption, masking or tokens | One Yes for all systems, at rest, in transit and backups | Per system; scans test part |
| Access control | | Last access-review date; MFA for admins (good practice) |
| Logs, monitoring and review | Three things | Split: logged, alerting, last review date |
| Backups | | Last restore-test date |
| Logs one year | Rule 6(1)(e) says logs **and personal data** | Number of days; system |
| Written measures, followed and reviewed | Merges S7 (security) and G4 (whole Act), and staff training | Split into 3; document; last training date |
| Accuracy | Two triggers (decision, sharing). Sits under "security" | Move to its own step; ask per decision |
| **Breach** | | |
| Owner, hours, plan, tested | Plan and test date are recorded but **not judged** | Judge both; owner backup |
| Tell the Board; tell each person | Contents not asked: 5 items to people (Rule 7(1)), 6 to the Board (Rule 7(2)(b)) | Template upload with an item checklist |
| *Not asked:* vendor tells you, breach register, CERT-In or sector clocks | Vendor notice sits inside the contract question | Add; show each clock separately |
| **Retention** | | |
| Erase when done | Merges withdrawal and purpose end | Split; automatic or manual; last run date |
| Vendors erase | Yes only | Per vendor; proof date |
| 48-hour warning | Right condition, wrong source (D7) | Calculated condition |
| Processing logs one year | Rule 8(3) also names personal data and traffic data, then erasure. Scope is disputed **[LAWYER]** | Period; "and then erased?" |
| *Not asked:* legal holds and laws requiring longer retention | s.8(7) exception | Law, period, data |
| **Children** | | |
| Processes children: Yes / No / Not sure | How do you know? Rule 10 does not say how to find out | Age-check method; where used |
| Parent verification (free text passes with any words) | [RUN]: "asdf" passes POL-004 | Pick a Rule 10 method; evidence |
| No tracking; no harm | "Yes" to a negative is easy to misread. No date for the harm review | "Do you track...?" with exemptions; review date and document |
| Guardian | Fine | Also ask how consent is recorded; not only the appointment check |
| *Not asked:* Fourth Schedule exemption | Clinic, school, creche, school transport. s.9(2) still applies | Class, purpose, limits |
| **Vendors** | | |
| One Yes for "safeguards, breach notice and erasure" in **all** contracts (S6, G2, G1) | Worst merge in the questionnaire. A single weak contract is hidden | Per vendor: signed date, end date, safeguards, breach-notice hours, erasure, sub-vendors, contract file |
| Service, country, data types | Free text | Data types from the register; hosting **and** access countries |
| Transfers checked | One Yes covers X1, which is three duties | Country list / foreign-State orders / sector law; last checked date |
| *Not asked:* sharing with other companies that are not vendors | Needed for s.11(1)(b) and s.8(3) | Separate "Shared with" list |
| **SDF** | | |
| DPO in India | s.10(2)(a) has 4 tests | Based in India; represents you; answers to the board; grievance contact |
| DPIA every 12 months | Rule 13(1) needs a DPIA **and an audit** | Two dates, two documents |
| Findings reported | Yes only | Date sent, document |
| Auditor | | Name, independence, appointment date |
| Algorithms; localisation | Fine. Localisation depends on a Government list; none found | "No list published yet" as an answer; traffic data too |


### A5. Questions to show only for some organisations (legal conditions [READ] in Act and Rules; sector rules come from our law notes with the confidence stated there)

| Show when | Questions |
|---|---|
| E-commerce or social media with 2 crore+ users in India; online gaming with 50 lakh+ | Three-year erasure, 48-hour warning, excluded uses |
| Clinic, hospital, health professional | Fourth Schedule limits; medical record periods **[LAWYER]** |
| School, creche, school transport | Tracking allowed only for education or safety |
| Banking, lending, payments | Card-number storage; data location; loan-app permissions |
| Uses Aadhaar | Is it a UIDAI "requesting entity"? Then vault and reference key |
| Insurance, securities, telecom | Regulator clock, log period, storage location |
| State body | s.7(b), Rule 5, Second Schedule, s.17(4) |
| Outsourcer for foreign clients | s.17(1)(d), per activity |
| Employer | s.7(i) uses, separately from customers |
| Notified SDF, startup class, registered Consent Manager | Own branch, with notification reference |
