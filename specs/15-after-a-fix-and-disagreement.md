# Requirements: after a fix, and when someone disagrees

Date: 22 December 2026. Status: agreed scope, ready to build. Work package D. Build it **after** `14-trustworthy-checks.md` and
`13-register-and-policies.md`. The rules, set-up, checks and report format of `14-trustworthy-checks.md` (sections 5, 7, 8
and 9) apply here too.

## 1. Why
- **After a fix** nobody is told. The Summary never says "fixed", and "Fixed" was wrong in 14 of 32 test situations: a renamed
  column, a lost permission or a moved file counted as fixed. The same unchanged database scanned 12 times gave "3 fixed, 2 came
  back".
- **When someone disagrees**, "Not an issue" is forgotten at the next scan, while "Exclude from future scans" takes one click,
  has no end date and no undo, and also hides new problems.

**The aim:** a person sees at once what they solved, and no click can make a legal gap disappear.

## 2. Stages. Stop after each one, push it and report
| Stage | Content | Branch |
|---|---|---|
| **D0** | Stop the danger: remove "Exclude from future scans", end old exclusions and list them for a fresh answer; correct what exports say about set-aside findings | `fix/no-silent-exclusions`, from the last branch of package B |
| **D1** | "Fixed" that is true, and the result after a rescan (Appendix 1) | `feat/fix-confirmed`, from D0 |
| **D2** | "I don't agree, or it's handled" (Appendix 2) | `feat/disagree`, from D1 |

Before you start D0, ask the reviewer whether the result states are ready on their branch, and which branch to start from.

## 3. Who owns which files
| Yours | Not yours (the reviewer) |
|---|---|
| `src/dpdp_guard/record.py`, `templates/history.html`, new modules and templates | `points.py`, `criteria.py`, `engine.py`, `assurance.py`, `products.py`, `rulepack/**` except dictionaries |
| In `app.py`: the routes for history, decision, resolution, exclude and suppress, and one line to include a new router | Everything else in `app.py` |
| In `storage.py`: new tables, and the functions for the scan record, reviews, resolutions and suppressions | Everything else in `storage.py` |
| In `_summary.html`, `finding.html`, `report.html`: only the include of your new partials | Everything else in those templates; `readiness.html` |
| What a scanner returns about **which places it read** (names only) | |

Give the reviewer the data that readiness needs, as functions in your own module:
`best_known(source_id) -> {rule_id: {state, scan_id, at, places}}` and `set_aside(org_id) -> [...]`.

## 4. Must be true at the end
**After a rescan**
1. The first thing on the Summary is one line whose numbers add up: "3 of 5 fixed. 1 still open. 1 could not be confirmed. 1 new."
2. One calculation feeds the Summary, All checks, History, the source page and the downloads. They can never disagree.
3. "Fixed" needs every known place read again, still there and clean, at the same depth, not from a random sample, with the same
   version of the check, and the check on a tested list of checks that may confirm a fix.
4. Otherwise: "Not seen this time" or "Could not confirm", with the reason.
5. Part fixes are shown by place: "3 of 5 places fixed".
6. A fixed finding keeps its page, with before and after, both dates and both scans.
7. "Check this fix" tests one finding again. It may close that finding and never makes an area Met.
8. A key removed from code also asks: "Was the old key switched off?"
9. Old History entries that said "fixed" without this proof are reworded, not deleted.

**When someone disagrees**
10. One button with five choices: The scan is wrong; It is real, we will fix it later; Does not apply to us; Already fixed, check
    again; The scan did not run properly.
11. No choice can produce Passed or Met. "Fix later" stays Not met.
12. A decision covers chosen places only, carries over to the next scan, ends on a date, and reopens when the content, the check,
    the severity or the end date changes. A new place is always a new finding.
13. A second person agrees. A company of one may decide alone; it is marked "Decided by one person" and ends sooner.
14. Every report says how many findings were set aside by people, and how many of them are critical.
15. Nothing leaves the computer by itself. A masked file may be made, shown in full, and shared by the person.
16. Wording for "fix later": "This records your plan. It does not make this lawful. The duty still applies, and this stays Not met
    until it is fixed." Never "accepted", "approved" or "waived".

**Limits to use until the owner decides otherwise** (keep them in one place): wrong scan, 12 months, or 90 days when one person
decided; fix later, 90 days, or 30 if critical; does not apply, 12 months. The Act sets none of these; say so on screen.

## 5. Faults the reviewer fixes, not you
`points.py`: dismissing "no privacy notice" also hides eight other failures. `engine.py`: an approved wrong finding shows as Passed.

## 6. Tests that must exist
- All 32 rescan situations and all dispute cases (Appendix 1 and 2) as permanent tests.
- One unchanged database scanned 12 times: never "fixed", never "came back".
- A database login that lost a table, a renamed column, a folder that moved, a page that answers 403: never "Fixed".
- Two new leaks after a decision on an old one: both show.
- No personal value, and no hash of one, in any table, log or download.


---

# Appendix 1. After a fix: what was tested, and the design

### 1. What does the product say today after a fix and a rescan?

#### Takeaway
The place people look first, the Summary, never says that anything was fixed: not in any of 74 recorded steps. History does say "Fixed", but it said so wrongly in 14 of the 32 scenarios below, where the problem was still there or nothing could be known, and part-fixes (3 of 5) are invisible in it. Four screens describe the same rescan differently.

#### Cited Findings

**The owner's exact case: everything really fixed (saved database, same result for code and website)** [probe: db.py#allfixed, code.py#allfixed, web.py#allfixed]

| Screen | What it says after a real fix | Is it clear? |
|---|---|---|
| Summary | "1 gap to fix in your data register". The two solved issues are simply absent. | No. Nothing says solved. |
| All checks | Database: "Compared with the previous scan · no new or fixed observations · 8 unverified". Website: "Not comparable · scan scope, version or completion changed" | No. It denies the fix. |
| Page of the fixed issue | Sends the person to the Summary without a word | No |
| History, Scans | "2 fixed: Personal ID or payment numbers can be read…; Personal data can be read in log tables" | Yes, if they go there |
| History, Gaps | "Fixed 22 Dec 2026 · First seen 19 Dec 2026 · took 3 days" | Yes |
| Source page | "Better … DB-SEC-001 Personal identifiers stored readable in the database: Failed → Passed" | Partly; code names |
| DPDP readiness | "Security safeguards" moves from Not met to Needs review. No word on why. | No |
| CSV | Status "Fixed", with the scan that confirmed it | Yes, but no evidence of what was re-read |
| Home alerts | "8 earlier issues were not re-checked: rescan to confirm", although they were just re-checked | No. It contradicts History. |

**All scenarios.** H = History (Gaps). "10 s" = can a person see the truth on the screen they land on within 10 seconds. This is my judgement from the page content and screenshots, not a test with users.

| # | Scenario | Truth | Database says (H) | Code says (H) | Website says (H) | Verdict | 10 s |
|---|---|---|---|---|---|---|---|
| 1 | All fixed | Fixed | Fixed | Fixed | Fixed | Right in H only | No |
| 2 | 3 of 5 places fixed | Part fixed | Open; "No change since the scan before" | same | same; All checks says "3 fixed" at the same time | Progress hidden | No |
| 3 | Old places fixed, one new place | 5 fixed, 1 new | Open, "First seen 19 Dec", no change | same | same | New problem hidden behind old date | No |
| 4 | Moved: line, file, page address | Not fixed | n/a | Open (right) | Open (right) | Right; All checks says "Not comparable" for the website | Yes |
| 5 | Column renamed to `ref_token` or `customer_ref` | Not fixed | **Fixed (wrong)** | n/a | n/a | False fix | Misled |
| 6 | Tables no longer visible to the login | Not fixed | **Fixed (wrong)** | n/a | n/a | False fix | Misled |
| 7 | Saved source now points elsewhere | Not fixed | **Fixed (wrong)** | not run | not run | False fix | Misled |
| 8 | Tables empty this time | Unknown | "Open, not checked since" | n/a | n/a | Right | No |
| 9 | Folder renamed to `docs`, `vendor` or `tests` | Not fixed | n/a | **3 issues Fixed (wrong), for each folder** | n/a | False fix | Misled |
| 10 | Weak hash moved into a `.vue` file | Not fixed | n/a | **Fixed (wrong)** | n/a | False fix | Misled |
| 11 | Same leak written another way (`extra={"email":…}`; "md5" held in a constant) | Not fixed | n/a | **2 Fixed (wrong)** | n/a | False fix | Misled |
| 12 | Branch or folder now nearly empty (8 files, then 1) | Unknown | n/a | **3 Fixed (wrong)**; Summary "All 5 checks passed" | n/a | False fix | Misled |
| 13 | Bad page still live, only its link removed | Not fixed | n/a | n/a | **Fixed (wrong)** | False fix | Misled |
| 14 | Bad page excluded in the source settings | Not fixed | n/a | n/a | **Fixed (wrong)** | False fix | Misled |
| 15 | Page limit lowered, bad page not read | Not fixed | n/a | n/a | **Fixed (wrong)** | False fix | Misled |
| 16 | Privacy page says only "Coming soon" | Not fixed | n/a | n/a | **Fixed (wrong)** | False fix | Misled |
| 17 | Ticked box kept, label reworded | Not fixed | n/a | n/a | Ticked box "No longer applies"; missing notice **Fixed (wrong)** | False fix | Misled |
| 18 | `<form>` replaced by `<div>` | Not fixed | n/a | n/a | "No longer applies" (wrong) | Hidden | Misled |
| 19 | Bad pages answer 403 | Not fixed | n/a | n/a | Old code: "No longer applies" (wrong). New uncommitted code: "Open, not checked since" (right) | Being corrected | No |
| 20 | Only the bad page answers 503 | Not fixed | n/a | n/a | "Open, not checked since" (right) | Right | No |
| 21 | Whole site down | Unknown | n/a | n/a | "Open, not checked since" (right), but readiness improves, see below | Mixed | Partly |
| 22 | Check switched off | Not fixed | Right | Right | Right | H right; source page lists it under "Better" | No |
| 23 | Lighter scan, nothing fixed | Not fixed | Right | Right | not run | H right | No |
| 24 | Lighter scan, really fixed | Fixed | "Open, not checked since" (right: Schema only reads no values) | "Open, not checked since", though every file was read and passed | same as code | Real fix missed for code and website | No |
| 25 | Time limit, file limit, scan stopped | mixed | Stopped: right | File limit: right for checks that could not run, but the place count fell from 5 to 1 without a reason | Time limit: right | Mostly right | No |
| 26 | Came back after a real fix | Came back | "came back after a fix" (right) | right | right | H and Summary right; the History scan row says only "1 new" | Yes |
| 27 | Forms offline for a day, then back; nobody fixed anything | Same issue | n/a | n/a | **"Came back after a fix" (wrong)** | False history | Misled |
| 28 | Marked "not an issue", then rescan | Decision stands | Kept (rule exclusion) | Kept | **Issue is open again**; the decision belongs to one scan | Differs by type | No |
| 29 | Our checks were updated, really fixed | Fixed | "Passed after the check changed", for ever, even after another clean scan on the new version | not run | not run | Honest, but a dead end | No |
| 30 | Sampled column: 2,667 of 8,000 notes, then 4 | Part fixed | **Fixed (wrong)** | n/a | n/a | False fix | Misled |
| 31 | Same data scanned 12 times, nothing changed | Open | **"3 fixed, 2 came back"** | n/a | n/a | Random result | Misled |
| 32 | External check, address typed another way | Fixed | n/a | Renamed folder: old issue stays open for ever | `/` at the end is fine. Another host name or a page address starts a new history: "First scan of this source" | Real fix missed | No |

- Saved source and external check behaved the same in the steps run both ways, apart from: retyped addresses (32), random sampling (30, 31) and one artefact of my test order (an exclusion made on the saved source also applied to the external check of the same folder). Scenarios 14 and 15 exist only for saved sources — [probe: out/*.json]
- Scenario 31 in detail: 62 of 8,000 notes held a number. Twelve scans gave open, pass, pass, pass, open, pass, pass, pass, pass, open, open, pass. The CSV would tell an auditor that this was fixed three times — [probe: flap.py]; cause: rows are picked at random, `scanners/sampling.py:57` and `:65`
- **A scan that read nothing improves DPDP readiness.** With the site down, "Privacy notice", "Consent and lawful use" and "Security safeguards" all went from Not met to Needs review. A Schema only scan of an unchanged database did the same to "Security safeguards" — [probe: ready.py]; cause `app.py:2777` takes the latest finished scan, whatever it read
- The source page puts "Failed → Not tested" under "Better": after a check was switched off, tables were empty, or a scan was stopped — [probe: db.py#off, #empty, #stopped]; cause `diff.py:72`
- The database is never allowed to show "fixed" in All checks, so every real database fix there reads "unverified" and raises the "not re-checked" alert — `engine.py:355`, `app.py:2069-2078`
- Web addresses: `http` and `https`, with and without `www`, and a page path each give a separate history for external checks; so do `.git`, a final slash and capital letters in repository links — [probe: unit.py]; `record.py:128-133`. A saved source is matched correctly for all of these (`app.py:831-869`), but not for a `staging.` address
- An issue also counts as "Fixed" when the scanner program changed but the rule pack number did not, and when 500 files were read before and 1 now — [probe: unit.py], record logic only
- Branch and commit are not kept in the record, so a change of branch cannot be noticed later — `record.py:61-77`. Read, not run: the web app needs GitHub for this
- The record keeps only a count and the first three places — `record.py:57-58`. That alone makes "3 of 5" impossible to show

**What the weak "Passed" results mean for "Fixed"**
- Today "Fixed" is only "it failed before, and now it passed" (`record.py:173-174`). So every false pass is also a possible false "Fixed". The earlier audit reproduced a false pass for 16 of 17 counted code checks, 16 of 19 website checks and 9 of 9 database checks — [own_checks_audit.md, first section]
- It is worse than for a first scan, because the person has just changed exactly the thing the check looks at. Scenarios 5, 10, 11, 16 and 17 are small edits that hide the pattern and leave the problem.

#### Inferences
- The product has two separate comparison engines (`engine.compare` per place, `record.gaps` per check) plus a third text comparison (`diff.py`). They answer the same question with different rules. One engine must replace all three; new wording alone will not cure the confusion.
- The careful part of the record works: switched-off checks, lighter scans, stopped scans and time limits never produced a false "Fixed". The missing safeguard is about **places**: nobody asks "did this scan read the same place again?"

#### Gaps
- Real loss of permission on a PostgreSQL or MySQL server was not tested (imitated by removing tables). Read: an unreadable table adds an error, `scanners/database.py:823`; a table that is invisible to the login adds nothing.
- Real https and www addresses, real branches and GitHub sources were tested only as address logic.
- No user test was run. The 10-second column needs five people and a stopwatch.
- The PDF and the evidence pack were not compared.

### 3. Which design should we adopt?

#### Takeaway
Answer first, at the top of every rescan: "3 of 5 fixed. 1 still open. 1 could not be confirmed. 1 new." Say "Fixed" only when the same places were read again and shown clean. One calculation feeds every screen.

#### Cited Findings
The rules below are my recommendation. They rest on the defects in section 1 and the products in section 2.

**3.1 Six results, exact words**

| Result | Exact words | Counts as |
|---|---|---|
| Fixed | "Fixed. We looked at the same {5 pages} again on 22 Dec and the problem is gone." | Closed |
| Still open | "Still open." or "Still open: 3 of 5 places fixed, 2 left." | Open |
| Not seen this time | "Not seen this time. We cannot say it is fixed, because {reason}." | Open, amber |
| Could not confirm | "Could not confirm. We could not look at {place}, because {reason}." | Open, as before |
| Came back | "Came back. It was fixed on 19 Dec and is here again." | Open, red |
| New | "New since the last scan." | Open |

A person's decision is separate: "Marked as not an issue by {name}, {date}" and "Confirmed by {name} by hand, {date}". It never uses the word "Fixed" alone.

Reasons, one short phrase each: "the page did not open" · "the page is no longer linked" · "the page is gone" · "the column is gone or has a new name" · "the login cannot see this table" · "this check was switched off" · "this was a lighter scan" · "the scan ran out of time" · "we read only a sample" · "our check was improved since" · "this check looks for signs and cannot prove it" · "the source now points somewhere else".

**3.2 When each result may appear**

"Fixed" needs **all** of these:
1. Same target: same source, address or database, and same branch. A changed target starts a new record and says so.
2. The scan finished, and this check was on and ran.
3. **Every** place ever seen for this open issue was read again. If one was not, the issue is not "Fixed".
4. In each place, the thing itself is still there and now clean: the same form with an unticked box, the same column with masked values, the same file read and the line gone.
5. At least the same depth **for these places**. What counts is what was read, not the name of the scan mode. This also rescues scenario 24.
6. Not a sample: a database column needs a full count, not 100 random rows.
7. Same version of the check and of the scanner, or proof that is positive on its own (for example "60 of 60 values are masked").
8. The same problem did not turn up in a new place that looks like the old one. Then it is "Still open, moved to {place}".
9. The check is on the "may confirm" list (3.3).

Otherwise:
- **Not seen this time**: the place was read and nothing was found, but rule 4, 6, 7 or 9 fails; or the page, file, table or column is gone.
- **Could not confirm**: the place was not read (rule 1, 2, 3 or 5 fails).
- **Came back**: only after a real "Fixed". Never after "Not seen this time", "Could not confirm" or "does not apply" (scenario 27).
- "Does not apply" never closes an open issue by itself. The person can say "we removed this form", which is recorded with their name.

**3.3 Which checks may say "Fixed"**
- A. May confirm, because the same thing can be looked at again: pre-ticked box, page or form without a secure connection, readable identifiers in a database column (after a full count), personal data in a log table (after a full count).
- B. Half: a password or key in code. Say "Removed from the code. Has the old key been switched off? [Yes, on {date}]". It closes after the answer.
- C. Signs only: everything that passes because a word was found (notice wording, consent routes, deletion routes) or because a limited search found nothing (personal data in logs, weak hash, third parties). Best result: "Not seen this time", or "We now find this. Please read it once." with [Confirm].
- A check moves to A only when a test set passes: bad version, properly fixed version, and at least three "hidden, not fixed" versions like those in section 1.

**3.4 Right after a rescan (made-up content)**
```
Acme Loans database                                   Scan finished · 22 Dec 2026
+--------------------------------------------------------------------------------+
|  ✓ 3 of 5 issues fixed                                                         |
|  1 still open · 1 could not be confirmed · 1 new                               |
|  Compared with your scan of 19 Dec 2026. Same database, same depth.            |
+--------------------------------------------------------------------------------+
What needs you now (3)
 ! Aadhaar numbers can be read              STILL OPEN  ###..  3 of 5 columns fixed
     Left: agents.id_no, members.id_no                              [Check this fix]
 ! Phone numbers in a log table             NEW
     sms_log.message                                                          [Open]
 ? Card numbers can be read                 COULD NOT CONFIRM
     The login cannot see the table old_payments.                   [Check this fix]
Fixed since 19 Dec (3)                                      [Download proof of fixes]
 ✓ PAN numbers can be read                  2 of 2 columns checked again         ›
 ✓ E-mails in a log table                   1 of 1 column checked again          ›
 ✓ Personal data in a test copy             1 of 1 table checked again           ›
```
- The numbers must add up: 3 fixed + 1 open + 1 not confirmed = 5 from last time. New ones stand apart. Open now: 3.
- Fixed items stay listed until the next scan, then live in History.
- Nothing fixed: "None of the 5 earlier issues is fixed yet." All fixed: "All 5 earlier issues are fixed. Nothing new was found." Never "You are compliant".
- Not comparable: "This scan looked at something else, so we did not compare it", with the reason. Never the bare words "Not comparable".
- The New scan box warns before a pointless rescan: "This lighter scan cannot confirm 4 of your 5 open issues. [Use the same depth]".

**3.5 The page of a fixed issue** (it keeps its address for good; today it disappears)
```
‹ Acme Loans database
✓ FIXED   Aadhaar numbers can be read in plain text
Found 5 Dec 2026 · Fix confirmed 22 Dec 2026 · 5 of 5 columns checked again

 Place                 Before (5 Dec)            Now (22 Dec)
 kyc.id_no             60 of 60 readable         0 of 60 readable, all masked   ✓
 loans.id_no           60 of 60 readable         0 of 60 readable, all masked   ✓
 ... 3 more

How we know: we counted every row in the same 5 columns, with the same check (1.13.0).
What this does not show: old backups and exported files.
Story:  5 Dec found (5) → 19 Dec 3 of 5 fixed → 22 Dec fixed
[Check again]  [Download proof]  [This is not right]
```
Website: "Before: box already ticked · Now: same box, not ticked", with the two masked pictures if they are still kept. Code: file, line and commit before and after, and "this line is gone", never the line's content if it held a value.

**3.6 "Check this fix"**
- Re-tests one issue: only its known places, plus a short search for the same thing next door (same table under a new column name; whole repository for the same pattern; same site for the same form).
- Website: opens only the listed pages. Code: gets the newest version and runs one check. Database: counts in the listed columns, read-only, with a time limit.
- Shows "Checking 5 places… 3 of 5" and then one of the six results. It writes its own record entry, marked "check of one issue".
- It can close that one issue. It never marks an area Met and never touches other issues.
- External database checks keep no password, and today a rescan is refused (`app.py`, `rerun`, 409). Ask to connect again on the same page.
- Permission, daily limits and the audit log stay as for a scan.

**3.7 Where it flows**
- **Readiness**: use the best known result per issue, not the latest scan. An issue stays Not met until it is "Fixed" or decided. A failed, lighter or stopped scan changes nothing except a line "Last try on 22 Dec could not read this source". Show "Security: Not met, 2 left, 3 fixed since 19 Dec", by source.
- **"This section now passes"**: say it only when every issue of the section is Fixed and a full scan looked at the whole section: "Security: all 4 issues fixed on 22 Dec. Nothing else found in what we checked."
- **History**: the same six words. A row reads "3 fixed · 1 still open (3 of 5 places) · 1 could not confirm · 1 new". One line per issue with its story; a returned issue continues its old line.
- **Message**: one, when the scan ends: "Acme Loans: 3 of 5 fixed, 2 need you, 1 new". A "Came back" message goes to the source owner at once. No "not re-checked" alert after a scan that did re-check.

**3.8 What an auditor can download**: "Proof of fixes" (PDF and CSV). Per issue: name, law, source, places with before and now (types and counts), dates, both scan numbers, who ran them, what was read (pages, files, rows counted), version of check and scanner, branch and commit, result and reason, any person's decision with name and note, and a fingerprint of the file so that changes can be noticed. It must list "Not seen" and "Could not confirm" too. First line: "This shows that the listed problems were not found again in the listed places. It is not a certificate."

**3.9 Data needed** (never a personal value)
- Per scan: target identity (host, database name or repository, branch, commit), settings version, checker and scanner version, and the list of places read.
- Per check and scan: **all** places (up to 500, then "and more" and no "Fixed"), each with a place key, a state (seen, clean, not read), a reason, a type and a count.
- Place keys. Website: page path + form name or position + field name. Code: file + function name + check + type, plus a line hash after every literal value is removed, so moved lines still match. Database: schema, table, column, plus column position and type to recognise a rename.
- Never store or hash an identifier. A hash of a 12-digit number can be guessed. File, table and page names can themselves hold personal data, so keep the existing cleaning of paths.
- Results stay write-once. The stories are worked out from them, as today.

**3.10 Phone**
```
✓ 3 of 5 fixed
1 still open · 1 not confirmed · 1 new
[ See what is left ]
----------------------------
STILL OPEN
Aadhaar numbers can be read
3 of 5 columns fixed
[ Check this fix ]
----------------------------
Fixed since 19 Dec (3)   ▾
```
The result comes before the scan details and the buttons. Before and after are stacked, not side by side. Every state has a word and a sign, never only a colour.

**3.11 Smallest sound first version, in this order**
1. Store all places and what was read (start now: the past cannot be rebuilt in full, though stored reports give part of it).
2. Tighten the closing rule: rules 1 to 7 and 9. Until a check is on list A, its best result is "Not seen this time". By reasoning this stops every false "Fixed" in section 1; it has not been built or tested.
3. One calculation. Remove the line in All checks, the "Better / Worse" text and the "not re-checked" alert, or feed them from it.
4. The result block on the Summary, and the page of a fixed issue instead of the silent jump.
5. Readiness: best known result, not latest scan.
6. The 32 scenarios above as automatic tests, all three types. Release only if no "Fixed" appears without proof.

Later: "Check this fix" (database first, since a full count is simple); proof of fixes; messages; recognition of renamed columns and moved code; joining external checks of one site; decisions that carry over for websites.

**3.12 Defects found, most serious first**

| # | Severity | Defect | Where | Probe |
|---|---|---|---|---|
| 1 | Critical | "Fixed" without reading the same places again: removed access, changed target, unlinked or excluded page, lower page limit, skipped folder, near-empty branch | `record.py:145-147, 173-174` | db#access, #retarget; web#unlinked, #exclude, #limit; code#hidden, #emptyrepo |
| 2 | Critical | "Fixed" from a random sample; unchanged data shows "3 fixed, 2 came back" | `record.py:173`; `scanners/sampling.py:57, 65` | flap.py, db#rare2 |
| 3 | Critical | A failed or lighter scan lifts readiness from Not met to Needs review | `app.py:2777` | ready.py |
| 4 | Critical | Hiding a problem counts as fixing it, because weak passes close issues: renamed column, rewritten log line, `.vue`, "Coming soon" page | `record.py:173`; `scanners/database.py:192-199, 272-280`; `scanners/repo.py:51, 80`; more in own_checks_audit.md | db#rename2, #rename3; code#rewrite, #ext; web#soon, #reword |
| 5 | High | The Summary never says anything was fixed | `templates/_summary.html` (only open items get a history line) | all |
| 6 | High | The page of a fixed issue jumps to the Summary without a word | `app.py:1427-1428` | all |
| 7 | High | Part progress and new places under an old issue are invisible; only 3 places are kept | `record.py:57-58, 186-205` | #partial, #swap |
| 8 | High | Screens contradict each other; database fixes never count in All checks, and a false alert follows | `engine.py:355`; `templates/_score.html:16-18`; `app.py:2069-2078` | db#allfixed |
| 9 | High | "Came back after a fix" although it was never fixed | `record.py:174-176` | web2.py#gone_back |
| 10 | High | "No longer applies" closes an issue whose problem is still there | `record.py:173-174`; `scanners/website.py:404` | web#noform, #reword |
| 11 | High | A removed key is "Fixed", with no question whether it was switched off | `record.py:174`; `scanners/repo.py:449` | code#allfixed |
| 12 | Medium | "Better" lists checks that did not run | `diff.py:72` | #off, #empty |
| 13 | Medium | A change of the scanner program is not noticed | `record.py:74, 174` | unit.py |
| 14 | Medium | After our checks change, a real fix can never become "Fixed" | `record.py:174` | db#rulepack_ |
| 15 | Medium | Website decisions are lost at the next scan; code and database decisions stay | `app.py:1521-1550` against `:1714-1728` | web#alarm |
| 16 | Medium | External checks: http, https, www, `.git` and letter case split the history | `record.py:128-133` | unit.py, web#address |
| 17 | Low | A lighter scan that did read and pass is called "not checked since" | `record.py:177-178` | code#quick |
| 18 | Low | The History scan row says "new" for an issue that came back, and "No change" for a scan that failed | `record.py:197-198`; `templates/history.html:43` | #back, web#down |

#### Inferences
- The strict rule will turn many of today's "Fixed" into "Not seen this time". That will feel like less success. It is the honest answer for a compliance tool, and list A can grow check by check.
- Old "Fixed" entries should be shown as "Not seen in the scan of {date}" unless the stored report proves more. Tell the owner before this appears.

#### Gaps
- Full counts on very large tables may be slow. The time limit was not measured; on time-out the result is "Could not confirm".
- Whether the four checks on list A pass the "hidden, not fixed" test set is not proven for all of them. Two known holes: a ticked box outside a form, and renamed columns.
- Which wording people understand best needs a short test: show the result block to five people and ask "What is solved?"

---

# Appendix 2. When someone disagrees: what was tested, and the design

Line numbers may have moved a little. Items marked for a lawyer are not yours to decide.

### 1. What happens today when someone marks a finding?

#### Takeaway
Nothing is sent to anyone. The product has four separate, unequal ways to set a finding aside. The careful ones are forgotten at the next scan. The careless one ("Exclude from future scans") lasts for ever, hides new problems too, and has no undo.

#### Cited Findings

**The four ways, side by side**

| | "Not an issue" | "Resolve as a false positive" | "This check does not apply here" | "Exclude from future scans" |
|---|---|---|---|---|
| Covers | One place, this scan | One place, this scan | One whole check, this scan | One whole check, every place now and later, on that address |
| Person gives | One of 4 fixed reasons | 20+ characters and the *name* of some evidence | 20+ characters | 5+ characters |
| Proof opened or attached | No | No, only a title or ID | No; no law clause asked | No |
| Second person | No | Yes | Yes | **No** |
| Result shown | "Excluded", counted as not tested | **Passed** | Not applicable | "Excluded", counted as not tested |
| Next scan | Forgotten | Forgotten | Forgotten | **Still applies** |
| Ends by itself | With the scan | With the scan | With the scan | **Never** |
| Undo | Yes | Yes | Route exists; no button seen on the page once approved | **No route** |
| Works on websites | Yes | Yes | Yes | No |

Source: app.py 1521-1736, engine.py 148-165 and 434-559, storage.py 403-415 and 1084-1201. [READ] and [RUN: a.py, b.py, c.py, e.py]. High.

There is a fifth: "Accept the risk", on a legal duty rather than a finding — app.py 3144-3158. [READ] High.

**Reasons offered**
- Only four: "Synthetic test data", "Incorrect detector match", "Verified equivalent control", "Outside this processing activity" — points.py 33-38. [READ] High
- **There is no "scanner did not run properly" reason, and no "already fixed" reason.** [READ] High
- A "Needs review" item also has "Yes, it's a problem", which turns it into a failure — `_score.html` 43. [READ] High

**Who may do it**
- Compliance Manager and Engineer may dismiss and exclude. Only the Compliance Manager may accept a risk. Admin alone, Contributor and Viewer get a refusal — auth.py 60-65; [RUN: e.py] High
- Requester and approver must differ — storage.py 1160. [RUN] High
- **One-person mode is a dead end.** The page offers "Request independent review", but approving your own request gives "An independent reviewer must decide" (403). So the careful route can never finish on the owner's own computer — [RUN: a.py]. High

**What changes on screen and in files**

| Place | After "Not an issue" on the only leaked-key finding [RUN: a.py] |
|---|---|
| Stored scan | Unchanged. Decisions sit beside it. Good. |
| Release result | "Fail" becomes "Insufficient evidence" |
| Score, if shown | 62 becomes 81 |
| Security area | "Not met" becomes "Needs review" (not "Met") |
| Readiness | Same; no mention that a person set something aside |
| History | "Decided: not an issue"; no name or reason |
| Report page and PDF | Reason listed under "Reviewed observations", "by a reviewer", no name |
| JSON | The decision and reason are included; the finding is removed from `findings` |
| SARIF | **The finding vanishes, with no suppression record** |
| CSV | Says **"Not tested"**; no reason or decision |
| Audit log | Records person, check, place code and reason |

**What a rescan does**
- Same code, same finding: the "not an issue" and approved false-positive decisions are both gone, and the gap is open again — [RUN: a.py]. High. The same for databases (d.py) and websites (b.py).
- An approved decision is tied to a fingerprint of what was seen (`basis`), but only within one scan, so this good idea rarely gets used — engine.py 434-438. [READ] High
- The exclusion key is only check + address. No date, place, content or check version — app.py 1726. [READ] High. So nothing can end it: not a changed finding, a new place or a new rule pack. (I did not run a rule-pack change.)

**Can one click hide a real critical gap? Yes.**
1. *Leaked cloud keys.* I excluded the check with the reason "xxxxx". I then added **two new live-looking keys in new files**. The next scan showed zero key failures, and History said "Decided: not an issue". The headline fell to "1 gap to fix", with no alert. The reasons are in a closed list lower down — [RUN: a.py]. High
2. *New Aadhaar table.* Excluding "readable identifiers" as "test data" also hid a **new payroll table with 40 valid Aadhaar-format numbers** — [RUN: d.py]. High
3. *No privacy notice.* Marking only "no privacy notice" as "Verified equivalent control" cut failures from **11 to 2**. Eight other notice, officer, rights and grievance failures vanished with it, because they depend on that one check. Privacy notice and Rights moved from "Not met" to "Needs review" — [RUN: b.py]; points.py 182-205. High
4. *External to own.* An exclusion made on an external check of an address also silenced the company's own saved source at that address — [RUN: c.py]. High

**Does the product team ever receive it?**
- No. I found no code that sends decisions out. [READ] High
- The only channel is a GitHub issue form ("False positive"), described in CONTRIBUTING.md 96. It asks for a small made-up example and never real data. I found no link to it in the product — form. [READ] High

**Defects, by seriousness**

| # | Level | Defect | Where |
|---|---|---|---|
| 1 | **Critical** | "Exclude from future scans" hides all present and future places: one click, 5 characters, no second person, no end date, no undo | app.py 1714-1728; engine.py 151; storage.py 403-415 |
| 2 | **Critical** | Dismissing "no privacy notice" removes eight other failures | points.py 182-205; engine.py 494-495 |
| 3 | **High** | An approved false positive shows as **"Passed on this scan"** and turned the linked duty to PASS. A disproved alarm is not proof of compliance. (In my run the area stayed "Needs review" because other checks were open. "Met" is possible in principle; I did not reproduce it.) | engine.py 490-493, 527-537; [RUN: c.py] |
| 4 | **High** | "Does not apply" needs no legal clause. I got it approved on a leaked key with "we think it is not for us". Security duties survive even s.17(1). The check then said "Not applicable" while the duty behind it still said FAIL | app.py 1586-1590; engine.py 550-559; [RUN: e.py] |
| 5 | **High** | An exclusion crosses from an external check to the organisation's own source. `suppressions()` also ignores the organisation column | storage.py 411-415; app.py 483; [RUN: c.py] |
| 6 | **High** | Exports hide or misstate it. SARIF drops it. CSV says "Not tested". After an exclusion the CSV says **"Gitleaks did not return a usable result", which is false** | report.py 673-693; vocab.py 18; engine.py 104-106; [RUN: a.py] |
| 7 | Medium | Careful decisions are lost at every rescan. This pushes people to the dangerous "exclude" | storage.py 1186-1201; [RUN] |
| 8 | Medium | One-person mode offers a review nobody can complete | storage.py 1160; `_score.html` 45-49; [RUN] |
| 9 | Medium | "Accept the risk" took effect at once with no second person, accepted an end date in 2099 **and one in 2020**, and any name typed as "risk owner" | app.py 3144-3158; [RUN: b.py] |
| 10 | Medium | That form promises the risk "is listed in every report until it expires". My note showed on the duty page only, not in the report, PDF or readiness. (My test had no profile answers; I did not test a complete profile.) | `obligation.html` 89; [RUN: e.py] |
| 11 | Medium | The local role picker counts a change of role as a different person | app.py 1552-1553. [READ], not run |
| 12 | Low | Exclusion changes nothing until the next scan, and the page does not say so. Opening a dismissed finding returns to the report with no message | app.py 1427-1428; [RUN] |
| 13 | Low | One person appears under three names in the audit log ("admin", "demo:admin", "Administrator"). A request's written reason is not in the log | app.py 1546, 1552; storage.py 1145; [RUN] |
| 14 | Low | Reason boxes accept a person's name and phone number, which then go to the permanent audit log | app.py 1571-1575, 1723-1727; [RUN: c.py] |

#### Inferences
- What is sound and should be kept: the scan record is never rewritten; "not an issue" never becomes a pass; place-level decisions; the fingerprint idea; the second-person rule; the audit entry saved together with the decision.
- The wrong thing is easy and the right thing is hard: the only choice that "sticks" is the unsafe one.

#### Gaps
- Not tested: SSO sign-in, a real rule-pack upgrade, very large scans, data-register and policy gaps (these offer no dispute route).
- The main session may have changed some behaviour after my runs.

### 3. Which legal exemptions can support "it does not apply to us"?

#### Takeaway
Exemptions are narrow, and no clause is a blanket pass. The form must ask which clause and show what still applies. Security survives most of them.

#### Cited Findings
All [READ], High, from the Gazette texts: `(local file) (264-319, 535-600) and `rules.txt` (1245-1252, 1635-1725).

| Clause | What it removes | What still applies |
|---|---|---|
| s.17(1)(a)-(f): legal claims; courts and regulators; offences; people outside India under a foreign contract; approved mergers; loan defaulters | Chapter II, Chapter III and s.16 | **s.8(1) responsibility and s.8(5) security** |
| s.17(2)(a): notified State bodies | The Act, for that processing | – |
| s.17(2)(b): research, archiving, statistics | The Act, for that processing | Only if no decision is made about a specific person, **and** the prescribed standards are followed |
| s.17(3): notified classes, including start-ups | s.5, s.8(3), s.8(7), s.10, s.11 | Everything else. A notification is needed; being a start-up is not enough |
| s.17(4): the State | s.8(7), s.12(3), and sometimes s.12(2) | Everything else |
| s.17(5): notified for a fixed period | The provisions named | The rest, and all of it when the period ends |
| Rule 12 and Fourth Schedule: clinics, schools, crèches, transport; listed purposes | **Only s.9(1) and 9(3)** (parental consent; tracking and targeted ads) | s.9(2) harm to a child, and all other duties; each row has its own condition |
| **s.7 is not an exemption** | It is another lawful ground instead of consent | Security, deletion, rights where they apply, and so on |

#### Inferences
- [JUDGEMENT] A leaked key or readable Aadhaar column can almost never be "does not apply" under s.17(1), because s.8(5) stays. The form should refuse that pairing and say why.
- [JUDGEMENT] There are also plain factual reasons: "this is not personal data", "not our system", "we do not do this activity". Those need facts, not a clause.
- s.7 should lead to a *change of ground* in the data register, not to a dismissal.

#### Gaps
- I did not check which s.17 notifications exist today. The product should ask for the notification number and never assume one.
- No lawyer has reviewed this mapping.

### 4. The one recommended design

#### Takeaway
Replace all of today's buttons with one: **"I don't agree, or it's handled"**. It opens five clear choices. None can produce "Met". Every choice stays visible, has an end date where it needs one, and returns by itself when facts change.

#### Cited Findings
- The result states follow the readiness proposal: Not met, Not proven yet, Met, Does not apply — readiness_design.md, section D. That proposal already keeps an accepted risk at "Not met". [READ] High
- Everything below is [JUDGEMENT], built on parts 1 to 3.

#### Inferences

#### 1. Four rules that never bend
1. **Only a check or accepted proof can make something Met. A click cannot.**
2. **A decision covers the places you chose, never "this check everywhere, for ever".** A new place is a new finding.
3. **Nothing disappears.** It moves to a counted, visible list: "Set aside by people".
4. **The scan record never changes.** The decision sits beside it with both views: what the scan saw and what you say.

#### 2. The five choices

| | (a) "The scan is wrong" | (b) "It's right. We will fix it later" | (c) "This duty does not apply to us" | (d) "Already fixed. Check again" | (e) "The scan did not run properly" |
|---|---|---|---|---|---|
| **Person fills in** | What did it get wrong? (test or sample data / not this kind of data / the scan missed something that exists / other) plus one or two sentences | Why not now, what protects people meanwhile, who will fix it, by when | Factual reason **or** legal clause from a list, plus how each condition is met | Optional note | What went wrong: page blocked, sign-in needed, wrong branch or database, stopped early, other |
| **Proof** | Required: file, link to the correct page, or a note of what was checked and when | Plan and the protection in place now | Document; notification number for s.17(3) or (5) | None. The new scan is the proof | None. The new scan is the proof |
| **Who agrees: team** | A second person | A senior person who is not the fixer | A second person, ideally legal | Nobody | Nobody |
| **Who agrees: one-person company** | You alone. It says "Not checked by a second person". **Critical stays Not met** until an outside adviser's signed note is attached | You alone, marked as such | You alone: shows Not proven yet, never "Does not apply", until an outside note is attached | – | – |
| **Lasts at most** | 12 months; 90 days if one person decided | 90 days; **30 for critical**. Renewal needs a new reason. The second renewal is flagged | 12 months, or the notification's end date if sooner | Until the next scan | Until the next scan |
| **Finding shows** | "You say the scan is wrong", then "Agreed: scan was wrong" | "Not fixed. Plan until 20 Jan 2027" | "You say this does not apply", then "Does not apply: s.17(1)(d)" | "Waiting for a new check" | "Waiting for a new scan" |
| **Readiness** | Not met until agreed. Then this finding stops counting and the area is judged on its other proof. One-person, not critical: Not proven yet | **Stays Not met** | Does not apply only when agreed; otherwise Not proven yet | Stays Not met | Stays Not met if a problem was seen. Not proven yet if the finding was "we could not find…" and the scan was incomplete |
| **History** | Gap stays, with decision, names, dates | Same | Same | "Fixed" only after the scan passes | Both scans kept |

Pending requests change nothing. If the approver says no, the finding returns to "To fix" with their reason.

A different protection that meets the same aim (today's "Verified equivalent control") belongs in (b) with proof, unless a document for that duty is accepted. It is not a scanner mistake.

#### 3. Exact wording

**Button:** "I don't agree, or it's handled"

**Heading:** "What do you want to tell us about this finding?"
- "The scan is wrong. This problem does not exist."
- "The problem is real. We will fix it later."
- "This duty does not apply to us."
- "We already fixed it. Check again."
- "The scan did not run properly. Scan again."

**Under every choice:** "Your answer stays on this computer. It is not sent to us."
(On a shared company server: "Your answer stays in your organisation's DPDP Guard.")

**(a) after saving, team:** "Sent to [name] to check. Until they agree, this still counts as Not met."
**(a) alone:** "Saved. No second person has checked this. It will come back on 22 Mar 2027."

**(b), always visible, not a tooltip:** "This records your plan. It does not make this lawful. The duty still applies, and this stays Not met until it is fixed."
- Say "Plan until", "Not fixed yet", "Known gap".
- **Never say** "accepted", "risk accepted", "approved", "waived", "exempt", "resolved" or "closed" for (b). The approver's button is **"I have seen this plan"**, not "Approve".

**(c):** "Choose the exact reason. Some duties, such as keeping data secure, still apply under most exemptions." Then: "Still applies to you: s.8(1), s.8(5)."
If the clause does not fit: "Section 17(1) does not remove the duty to keep data secure (s.8(5)). Choose another answer."
If s.7 is chosen: "Section 7 is another reason for using data without consent. It does not remove your other duties. Record it in the data register."

**(d):** "We will check the same place again. It shows Fixed only if the new scan passes."
**(e):** "We will scan again. This finding stays until the new scan finishes."

**When something returns:** "This finding is back. Your answer from 3 Nov 2026 no longer fits because the file changed." Other endings: "…because its time ran out", "…because we improved this check", "…because the new scan found it in a new place".

**On every report and PDF:** "3 findings were set aside by people, 1 of them critical. The scan still saw them. See the list."

#### 4. Text wireframe (made-up company)

```
 A password or key is saved in the code            CRITICAL   NOT MET
 src/cfg.py, line 2   ·   Section 8(5), Rule 6
 Why it matters: anyone who can read the code can open the account.
 [ How to fix ]            [ I don't agree, or it's handled  v ]
 ---------------------------------------------------------------
 What do you want to tell us about this finding?
 (o) The scan is wrong. This problem does not exist.
 ( ) The problem is real. We will fix it later.
 ( ) This duty does not apply to us.
 ( ) We already fixed it. Check again.
 ( ) The scan did not run properly. Scan again.

 What did the scan get wrong?   [ It is sample data            v ]
 How do you know?               [ Copied from the supplier's     ]
                                [ manual. We tried it: no access ]
 Proof                          [ Attach file ]  or  [ Note ]
 Places   [x] src/cfg.py line 2      [ ] src/old.py line 9
          New places are always shown as new findings.

 ! Do not type personal details here.
 Your answer stays on this computer. It is not sent to us.
                                       [ Cancel ]  [ Save my answer ]
```

```
 SET ASIDE BY PEOPLE                      3 of 14 findings, 1 critical
 ---------------------------------------------------------------
 Scan is wrong     Password in code · src/cfg.py      CRITICAL
   Scan saw: a key pattern.  A. Rao says: sample key from a manual.
   Waiting for M. Iyer to check.               Still counts: Not met
 Fix later         No deletion date · orders table
   Plan until 20 Jan 2027 · S. Khan fixes it   Still counts: Not met
 Does not apply    Consent notice · export service
   s.17(1)(d), agreed by M. Iyer, until 1 Dec 2027
   Still applies: s.8(1), s.8(5)
 [ Undo ] on each line               [ Save a report about a wrong check ]
```

#### 5. State diagram

```
                       +--------------------+
     scan sees it ---> |      TO FIX        | <-----------------------------+
                       |      Not met       |                               |
                       +--------------------+                               |
      |            |             |              |            |              |
   (a) wrong   (c) not us   (b) fix later   (d) fixed   (e) bad scan        |
      v            v             v              v            v              |
 +-----------------------+  +-----------+   +---------------------+         |
 | ASKED                 |  | PLAN      |   | WAITING FOR A SCAN  |         |
 | nothing changes yet   |  | UNTIL ... |   | nothing changes yet |         |
 +-----------------------+  | Not met   |   +---------------------+         |
   | agreed    | refused    +-----------+      | passes  | still there      |
   v           +--------------> | date over ----|---------+----------------->+
 +-----------------------+      | or worse      v                           |
 | SET ASIDE             |      +-------->  +--------+  seen again          |
 | visible, dated,       |  scan passes     | FIXED  | -------------------->+
 | never "Met"           |                  +--------+   "came back"        |
 +-----------------------+                                                  |
   | date over / content changed / check changed / undone                   |
   +----------------------------------------------------------------------->+
```
Alone: "Asked" becomes "Set aside, not checked by a second person". Critical findings still count as Not met.

#### 6. What a rescan does, and when a finding reopens by itself

| What the next scan finds | What happens |
|---|---|
| Same check, same place, same kind of thing | Decision carries over, with its original date |
| Only line numbers moved | Carries over |
| Content or data type changed in that place | **Reopens**: "Please look again" |
| New file, page, table or column | **New finding.** Old decision does not cover it |
| The file moved | Reopens, with a one-click "Same thing, moved", confirmed by a person |
| The check itself changed | If the finding is gone: "We improved this check." If it remains: reopens |
| Severity or number of places rises | Reopens |
| Not seen, and the scan was complete and equally deep | (b), (d): Fixed. (a), (c): decision filed as "no longer needed" |
| Scan incomplete, shallower or check switched off | Nothing changes: "Not checked this time" |
| End date reached | Reopens on that day, without a scan. Reminder 14 days before |
| Profile answer or legal notification behind (c) changes | Reopens |

Carry-over applies inside one saved source only. It never moves between external checks and the company's own sources, or to another source.

**One finding never clears another.** If the notice exists but the scan missed it, the person gives its address. The product scans that page, and every notice check then gets its own real result.

#### 7. So that many dismissals are noticed
- A count in the report heading, PDF, readiness and every export. Critical ones are named.
- No bulk action for critical findings. For others, list each place before saving.
- Amber notice when any critical is set aside, or more than 5 findings or 10% of a source's findings are. (Starting figures; adjust after use.)
- Notice when the same text is pasted three times, one person decided everything, or a plan is renewed twice.
- Compliance lead gets a short list each month: new, ending soon, reopened.
- If the same check is disputed three times, say: "This check may be wrong. Save a report for us?"
- To skip a folder such as tests, use scan settings. Those files are reported as **"Not checked"**, not "not an issue".

#### 8. How false findings improve the scanner, without data leaving
1. The answer is saved on the customer's computer only.
2. An optional button: **"Save a report about a wrong check"**. It makes a small file. It sends nothing.
3. The screen shows the *whole* file first: "This is everything in the file. Read it before you share it."
4. **Included:** check ID, check version, product version, source type, chosen reason, and a masked shape, such as "Python file; 12 digits beside the word 'order'; checksum failed".
5. **Left out:** values, file names, web addresses, table and column names, code, company, people, free text and proof files. The person may add a made-up example.
6. The person shares it themselves. A warning is needed: "Our issue page on GitHub is **public**." A private address should be offered too (the owner must provide one).
7. The product team reproduces it with made-up data, adds a test, fixes the check, and names it in the release notes. The next scan then says: "We improved this check. Your answer is no longer needed."

No automatic counts at first. If ever added: off by default, with a clear choice.

#### 9. Data needed (no personal values)

| Record | Fields |
|---|---|
| **Decision** | id, organisation, source, check ID, kind (a-e), reason code, written reason, state, asked by and when, decided by and when, "second person: yes/no", end date, renewed from, reopened why and when |
| **Place** (one or more) | file path, page path, or table and column; data type; fingerprint; first and last scan seen |
| **Basis** | check version, rule-pack version, scan depth, severity when decided |
| **Legal** (c only) | clause, each condition answered, notification number and end date, duties still applying |
| **Plan** (b only) | fixer, date, protection meanwhile |
| **Proof** | title, file and checksum, date checked. Stored locally |
| **Events** | Add-only list: asked, agreed, refused, renewed, reopened, undone |

- Build the fingerprint from place, check and data type. **Never store a hash of an Aadhaar, phone or card number**: such short numbers can be guessed back from a hash.
- Screen the text boxes with the product's own detectors, and refuse personal data.
- Undo adds an event. It never deletes.
- Exports: JSON carries the full decision. SARIF **keeps the result** and adds `suppressions` with status accepted, underReview or rejected. CSV gains "Set aside", "Reason", "Decided by", "Until". For (b), do not write a SARIF suppression, because the gap is still open; put the plan in the result's properties.

#### 10. Smallest sound first version
1. **Remove "Exclude from future scans" first.** Stop applying old exclusions at the next scan and list them: "These 2 old exclusions ended. Please answer again." Do not convert them silently.
2. Stop one dismissal clearing other findings (defect 2). Stop "Passed" after a false positive (defect 3).
3. One button with five choices; places listed; reason and proof; end dates.
4. Decisions tied to the source and carried across scans, with these reopen triggers: content, new place, check version, date.
5. One-person and two-person rules, with honest labels.
6. "Set aside by people" list and count in the report, PDF, readiness, History, JSON, CSV and SARIF.
7. Clause list for (c), with "what still applies", and refusal when the clause does not fit.
8. Tests: a new key or new table after a dismissal must show; no path of clicks may reach Met; every export names the decision.

**Later:** the wrong-check report file; monthly list and reminders; adviser sign-off by file; "same thing, moved"; dispute of register and policy gaps; repeated-dismissal notices; optional VEX-style export.

#### 11. Short answer for the owner
"Today your click stays on your computer. Nobody receives it. 'Not an issue' lasts only for that scan. 'Exclude' lasts for ever and also hides new problems, which is unsafe. The normal process is: say *why* it is wrong, attach proof, have a second person agree, set an end date, keep it visible, and bring it back when something changes. A real gap stays Not met, even with a plan."

#### Gaps
- **Owner decisions:** (1) Should a critical finding stay Not met when a one-person company disputes it with proof? I advise yes; it matches the PCI rule that the customer cannot edit the result, but it will annoy someone who is right. (2) The 30-day, 90-day and 12-month limits. The 90 and 30 have product precedents; none is set by the DPDP Act. (3) A private address for wrong-check reports.
- Not tested with users. Show the wireframe to three to five compliance people and ask: "What happens after you click Save?"
- A lawyer should check the clause list and the sentence "It does not make this lawful".
- Nothing was implemented. The repository was not changed.
