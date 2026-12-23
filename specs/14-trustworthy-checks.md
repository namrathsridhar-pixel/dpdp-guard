# Requirements: checks that can be trusted (scanners)

Date: 22 December 2026. Status: agreed scope, ready to build. Work package A. Do this **before** `13-register-and-policies.md`.

## 1. Why
We attacked our own checks with made-up cases. A wrong **"Passed"** came out of 16 of 17 code checks, 16 of 19 website checks
and 9 of 9 database checks. Seven checks gave a wrong "Failed". The cause is one design choice: **finding a word, or finding
nothing in a limited search, counts as "Passed".** This package removes that.

**The rule for every check, from now on**
| What the scan has | Result |
|---|---|
| Clear evidence of a problem | Failed |
| Positive evidence that the thing itself is right (read, resolved, tested) | Passed |
| A name, a keyword, a file, a route without its behaviour; or a warning sign | Needs Review |
| Something it could not read, follow or reach | Not proven (section 3), never Passed |
| The duty clearly cannot apply | Not Applicable, with the reason. Never because the scanner did not recognise the code |

"Nothing found" may be Passed only for a check whose whole subject was read, and the text then says what was read.

## 2. Who owns which files
The reviewer works on another branch at the same time. **Change only what is yours.**

| Yours | Not yours (the reviewer) |
|---|---|
| `src/dpdp_guard/scanners/**` | `rulepack/obligations.yaml`, `rulepack/rules.yaml`, `rulepack/fixes.yaml`, `rulepack/legal/**` |
| `validators.py`, `protection.py`, `datatypes.py`, `gazetteer.py`, `masking.py` | `points.py`, `criteria.py`, `engine.py`, `assurance.py`, `record.py`, `products.py`, `findings.py`, `plain.yaml` |
| `rulepack/dictionaries/**`, `bench/**` (except `bench/blind.py`), and `accuracy.json` through `--publish` only (section 10) | `app.py`, `report.py`, `storage.py` and all templates (except as `13-register-and-policies.md` allows) |
| New tests, and new fixtures under `tests/fixtures/` | `CHANGELOG.md`, `HANDOFF.md`, `docs/**`. Write notes in a new file `docs/changes/trustworthy-checks.md` |

If a law reference or a sentence on screen is wrong, list it in your report. The reviewer corrects it.

## 3. The contract between the two branches
A scanner result already has `signals`, `skipped`, `executed`, `inapplicable` and `inapplicable_reasons`. Add one key:

```python
result["unproven"] = {
    "CODE-TP-002": "The MoEngage library is installed, but the scan could not follow how it is called."
}
```

- One plain sentence per check: what was seen and what is missing. No values, no personal data.
- A check in `unproven` must **not** be in `executed`. The engine then shows it as not tested today. The reviewer adds a proper
  "Could not confirm" result that shows your sentence.
- A real warning sign stays in `signals`, as now.
- Do not add or rename check IDs in `rules.yaml`. For new checks, use the IDs below; the reviewer adds them to the rule pack.
  Until then keep them in a constant `PENDING_RULES` and drop their signals when the rule is unknown.

| New ID | Check | Law |
|---|---|---|
| WEB-CON-009 | "By visiting or using this site you consent" and similar | s.6(1) |
| WEB-CON-010 | A term that makes people give up a right (complaint, withdrawal, Do Not Disturb) | s.6(2) |
| DB-UID-001 | An Aadhaar Virtual ID is stored | UIDAI rules, not DPDP |

## 4. Branches and stages. Stop after each one, push it and report
| Stage | Content | Branch |
|---|---|---|
| **A1** | Code checks: rows 1, 2, 7, 8, 9 of "What should be fixed first" | `fix/code-checks`, from `origin/fix/partial-scans` |
| **A2** | Website checks: rows 3, 4, 10, 11, 12, 17 | `fix/website-checks`, from A1 |
| **A3** | Database checks: rows 5, 6, 7, 13 and 16 | `fix/database-checks`, from A2 |

Rows 14 and 15 are not here: 14 is in `13-register-and-policies.md`, 15 is the reviewer's.

```bash
git fetch origin
git switch -c fix/code-checks origin/fix/partial-scans
pip install -e ".[dev]"
```

## 5. How to work
1. The attack cases are in `specs/probes/*.py.txt`. Copy them outside the repository, drop `.txt`, and run them from the
   repository folder:
```bash
PYTHONPATH=src DPDP_ALLOW_PRIVATE=1 python -P path/to/code_probes.py
```
2. **Turn every case into a permanent test first**, see it fail, then fix the check.
3. For every fix add at least two look-alikes that must still give the right answer, so the fix is not tuned to one example.
4. Do not weaken a true finding to remove a false one.
5. Known hard cases must end as not proven, not as Passed: calls through `getattr`, dynamic imports, reflection, minified code,
   languages we do not read.

## 6. Details that are easy to get wrong
**Code**
- Work out the vendor from the **import**, not from the text of the call: `import MoEngage from "moengage-web-sdk"`, `as`
  aliases, `require`, `client = sdk`, `self.client = sdk`, `requests as rq`, `from requests import post`, `Session`,
  `axios.create`, `window.gtag`, a payload built some lines earlier, and our own wrapper functions in the same repository.
- Names are compared without regard to upper or lower case.
- A **consent record** is proven only by a stored purpose, a version or notice reference, a time, and a state that can be
  withdrawn. One yes/no field is Needs Review.
- Read settings, not only their names: `encrypt: false`, `access_log off`, 1 or 7 days of logs (Rule 6(1)(e) says one year).
- An Aadhaar-like number in code needs a helpful word nearby. About 1 random 12-digit number in 10 passes the checksum. Skip
  account numbers in cloud ARNs, published test cards, company PANs (4th letter not P) and the organisation's own contacts.
- The error tracker default changed: newer Sentry SDKs use `data_collection` in place of `send_default_pii`. Read the version.
- Before a repository is called "a library" there must be positive signs. When unsure it is a service.

**Website**
- One shared test for denial, waiver and "not yet" wording, used by every notice check. "You cannot withdraw" is a problem, not
  a pass. "Coming soon" is not a notice.
- A route must be a real link, address, form or number that belongs to the organisation.
- Use the cookies the scan already records: a known tracker cookie before any choice, or still sent after Reject.
- Hindi and other Indian languages for tick boxes, radio buttons and refusals; fields outside a `<form>`.
- "Protected by reCAPTCHA" on a normal page is not a bot wall.
- Never disguise the scanner or try to pass a bot check.

**Database**
- A column name such as `..._hash` or `..._token` is a claim: test the values. Base64 is not encryption. A plain hash of a PAN
  or an Aadhaar number is weak.
- Read DECIMAL and NUMERIC columns, and digits in Indian scripts.
- DB-CHD-001 counts children without a "yes". No child data is Not Applicable.
- DB-CON-001: a later new consent ends the finding. Compare purposes without regard to case.
- Dates are found by whole words: `candidate_id` holds no date.
- Cards: for online payments only issuers and networks may keep the number (RBI, 27 November 2026), so advise removing it and
  keeping the last four digits, not encrypting it.
- Every message says how much was read: "100 of 20,000 rows".

## 7. Rules that always apply
- **Never store, log or export a real personal value.** Only types, places, counts and masked hints.
- **Accuracy may not fall.** `accuracy.json` must stay at 100% precision, 0 false Failed, 0 false passes; recall may only rise.
  Never open, edit or tune against its `blind` part.
- A new data type may cause Failed only after at least 50 look-alikes give no false alarm. Until then it is Needs Review.
- No network calls at scan time except to the website being scanned. No cloud AI. No Semgrep registry rules. Licence stays MIT;
  no copyleft or non-commercial code or data. Ask before adding a dependency.
- Never test a found password or key. Never submit a form. Local, made-up fixtures only; scan no real website.
- Simple English on screen. Never "compliant" or "certified". Never penalty amounts.
- Never commit secrets: build fake keys from parts in tests. No model names in code, commits or documents.
- Never commit on `main`, never force-push, never merge. The reviewer merges.

## 8. Checks before you report
```bash
ruff format --check . && ruff check . && mypy
```
```bash
python -m pytest -q --ignore=tests/e2e
```
```bash
python -m pytest -q tests/e2e
```
Also run the accuracy benchmark in all three modes (`scripts/README.md` says how) and give the figures before and after.

## 9. What to send back after each stage
1. Branch name and last commit.
2. One line per attack case: result before, result now, test name.
3. Full output of the commands above, and the accuracy figures.
4. Old checks whose result changed on the demo data, and why.
5. What you could not fix, what is still weak, and each decision you made yourself.

Say plainly what failed. A fault reported now is cheap; a wrong "Passed" is not.


## 10. Decisions on open questions (22 December 2026)
These win over anything above that reads differently.

1. **Keyword, name or bare route = a Needs Review signal.** `unproven` is only for what the scan could not read or follow. Add
   `"weak": true` to that signal's evidence, and one plain sentence in `evidence["reason"]`: what was found and what is missing.
   The reviewer uses it to show a fitting title in place of "No consent model found".
2. **Benchmark.** Add tuning cases freely. Change an existing case only where it expects a pass that section 1 forbids, only to a
   stricter result, and list each one. Never change a case that guards against a false alarm. Publish with `--publish`. Never open,
   run or edit the blind set, and never use `--publish-blind`.
3. **Existing tests** that assert a fault may change, only to a stricter result, each one listed with the reason. A test that guards
   against a false alarm may not be loosened.
4. **Skipped files.** Folders that are clearly third-party (`node_modules`, `.venv`, `site-packages`, `vendor` with `composer.json`
   or `modules.txt`) and build output do not block Passed; name them as "third-party code, not read". `vendor` or `docs` without
   such a sign is the organisation's own. Any skipped file of its own blocks Passed for the checks that needed it.
   Data and text files: search as a stream up to 20 MB each. Source code: parse up to 2 MB each. Name what is over the limit.
   The scan must still stay inside its time limits.
5. **Library or service.** Put the guess, its reasons and `"sure": true/false` in `inventory["repo"]["kind"]`. When not sure, treat it
   as a service and run every check. The reviewer builds the question on screen.
6. **Secrets.** (a) A small built-in detector for passwords in settings and in database URLs: Needs Review, never Failed. Ignore
   empty values, placeholders and references to the environment. Never keep or print the value. (b) Without Gitleaks the check
   cannot pass. (c) A key in `docs/` or `examples/` gives Needs Review. (d) Gitleaks may be downloaded into your container for
   testing, in the version and with the SHA-256 that `Dockerfile` pins. Never test whether a key works.
7. **Row 7:** the code half in A1, the database half in A3.
8. **E-mails, UPI IDs and dates of birth in source:** at least three different personal-looking ones in one file give one Needs Review
   signal with a count, never Failed. Ignore role addresses (support@, noreply@), example domains, package and licence metadata,
   author lines and test data.
9. **PHP, Ruby, C#, Kotlin and other languages we do not parse:** no new dependency. Logging, third-party and hashing checks go to
   `unproven` and name the language and the number of files. If they are a small part of the repository, the same still holds.
10. **Sentry:** confirmed in its own migration guide. From Python SDK 3.0 `send_default_pii` is removed, `data_collection` replaces
    it, and the defaults collect more than before. So: SDK 3 or later without `data_collection` is Needs Review; SDK 2 with
    `send_default_pii=True` is Needs Review; an unknown version is `unproven`. Python only; for other languages check their own
    documentation first. This is part of CODE-TP-002, not a new ID.
11. **Check IDs:** the Aadhaar Virtual ID check is now **DB-UID-001**, so DB-SEC-005 to 007 are not used here. Cloud checks are not
    part of this work package: do not mix that branch into these stages.

## 11. Working side by side (22 December 2026)
Four sessions work at the same time. This wins over the stage order in section 4. **Every branch starts from
`origin/fix/partial-scans`**, not from another session's branch. The reviewer joins them.

| Session | Work | Branch | Only these files |
|---|---|---|---|
| 1 | A1, code checks | `fix/code-checks` | `scanners/repo.py`, `scanners/syntax.py`, `dictionaries/code_patterns.yaml`, `sdks.yaml`, `pii_fields.yaml` |
| 2 | A2, website checks | `fix/website-checks` | `scanners/website.py`, `website_rules.py`, `dictionaries/website.yaml`, `website_v1.yaml` |
| 3 | A3, database checks, then C1 of file 16 | `fix/database-checks`, then `feat/every-column` from it | `scanners/database.py`, `linkage.py`, `sampling.py`, `jsonwalk.py`, `rowlocators.py`, `protection.py`, `datatypes.py` (not `check_own_type`), `gazetteer.py`, `dictionaries/columns.yaml`, `protection.yaml`, `gazetteer.yaml`; for C1 also what file 16 section 3 allows |
| 4 | B0 of file 13 | `fix/register-and-policy-faults` | What file 13 section 2 allows; in `datatypes.py` only `check_own_type` |

- `validators.py` and `masking.py` are shared: **nobody edits them.** Say in your report what you need.
- New tests go in new files. New benchmark cases go in a new file of your own: `bench/cases_code.py`, `cases_website.py` or
  `cases_database.py`. The reviewer connects them.
- **Do not publish `accuracy.json`.** `test_accuracy_benchmark.py` may fail for that reason alone; report the figures.
- **Push after every finished fix**, so nothing is lost if time runs out. Work through the rows in the order of the audit table:
  wrong passes first, then false alarms, then the rest.
- When the time you were given ends: stop, push, and report what is done and what is not. A half-finished fix is left out, never
  pushed as if it were done. Do not skip a test to save time.

---

# Appendix 1. The audit: every case that fooled a check

Paths: `S/` = `src/dpdp_guard/scanners/`, `P/` = `src/dpdp_guard/`, `D/` = `rulepack/dictionaries/`. `#name` is the case in `specs/probes/`. Line numbers may have moved a little.

### Which checks can say "Passed" when the problem is there?

#### Takeaway
A false pass was reproduced for 16 of 17 counted code checks, 16 of 19 counted website checks, 9 of 9 database checks, 2 of 3 register checks and 6 of 15 policy checks. The common cause is one design choice: finding a word, or finding nothing in a limited search, is reported as "Passed" instead of "Needs Review" or "Not Tested".

#### Cited Findings

**Notice checks accept sentences that deny the right**
- One notice in which every sentence denies, waives or concerns something else got a wrong Passed on seven checks at once (WEB-NOT-002, 003, 004, 005, WEB-DPO-001, WEB-GRV-001, WEB-DPR-004) — [web_probes.py#deny]
- WEB-NOT-003 passes "You cannot withdraw your consent once given. Write to info@…" and "To withdraw consent visit our Pune office in person with a notarised form" — [web3.py]; cause S/website_rules.py:219 (no denial test), D/website_v1.yaml:44
- WEB-NOT-005 passes "You agree not to file a complaint with the Data Protection Board of India", a waiver s.6(2) calls invalid (act.txt, s.6(2) illustration) — [web3.py]; cause S/website_rules.py:908, D/website_v1.yaml:73
- WEB-DPO-001 passes "We have not appointed a Data Protection Officer"; WEB-GRV-001 passes "We do not run a grievance process"; WEB-DPR-004 passes "You may not nominate another person" and "Send your award nomination to hr@…" — [web3.py]; cause S/website_rules.py:219, D/website_v1.yaml:75-79
- WEB-NOT-004 credits access to "Vendors may access your data to repair faults" and erasure to "We do not honour requests to delete your personal data" — [web3.py]; the denial list (D/website_v1.yaml:63) covers only some wordings
- WEB-NOT-002 passes "We never ask for your email address to send offers"; "domain name" counts as a person's name and "pan India" as a government ID — [web3.py], [web_probes.py#deny]; cause S/website_rules.py:543, 647
- A "route" is any of the words form, settings, portal, click: "reports in the form of a yearly paper" is a contact route — [web3.py]; cause D/website_v1.yaml:82
- WEB-GRV-001 passes "within 200 days" and passes with no period — [web3.py]; Rule 14(3) has a limit of ninety days

**Privacy notice presence**
- WEB-NOT-001 passes with no notice at all, when a form has only a tick box "I agree to the processing of my personal data", or a link to another company's privacy page — [web_ctrl.py#c_empty], [web2.py#g_form]; without that text the same page is correctly Failed [web_ctrl.py#c_nonotice]. Cause S/website.py:422 and 1284: any 20 characters in a form that contain "privacy" or "personal data" become an inline notice
- WEB-NOT-001 and 013 pass when the "privacy" page sells privacy window film, or says only "Coming soon" — [web_probes.py#film, #soon]; cause S/website.py:1256, S/website_rules.py:477
- WEB-NOT-013 passes on a link to another company's privacy policy — [web2.py#g_form]; cause S/website_rules.py:1738
- WEB-NOT-006 passes a French or German notice when the page says lang="en" — [web_probes.py#french], [web3.py]; the text is read only when no lang is declared, S/website_rules.py:942-977

**Consent on the website**
- "By visiting this website you consent…" is not looked for by any check (Read: no phrase in D/website_v1.yaml). The probe site got WEB-CON-001 Passed and no check named the wording — [web_probes.py#bywalk]
- WEB-CON-001 passes ("0 known optional services") while `_ga` and `_fbp` cookies are set and an analytics hit goes to the site's own address before any choice — [web_probes.py#bywalk]. The scan records the cookie as "known_tracker" but no rule uses it: S/website.py:1239, S/website_rules.py:1041
- WEB-CON-004 passes when Reject only hides the bar and own-address analytics continue; WEB-CON-007 passes the same for withdrawal — [web2.py#b_fakereject, #b_withdraw]; "confirmed" means only that the banner went away, S/website.py:1297 onward
- WEB-CON-006 and WEB-CON-005 pass with an advertising switch ON, because its label "Non-essential cookies" contains "essential" and is read as necessary — [web2.py#b_prefs]; cause S/website.py:391, D/website_v1.yaml:99
- WEB-CON-008 passes when a recorder missing from the list is requested (cdn.quantummetric.com) — [web2.py obs, observation level, no browser]; cause S/website_rules.py:1669-1709
- WEB-CON-003 is Not Applicable for a pre-ticked "I agree to the processing of my personal data", the same in Hindi, a preselected "Yes" radio button, and a pre-ticked box outside a <form> — [web_probes.py#ticks, #radio, #noform]; cause D/website_v1.yaml:102, S/website.py:404, 417
- Fields outside a <form> element are invisible: WEB-NOT-013, WEB-CON-003 and WEB-CON-008 become Not Applicable and WEB-NOT-001 drops from Failed to Needs Review — [web_probes.py#noform]; cause S/website.py:404

**Code: one word is a control**
- CODE-CON-001 passes on a translation key "consent_form_title" (a dental form), a block comment, or an npm package name — [code_probes.py#con1_*]; cause D/code_patterns.yaml:7; S/repo.py:185 strips only `#` and `//` comments and S/repo.py:713 reads .json raw
- CODE-CON-002 passes on a route that exists only in a Python comment, a market-data "unsubscribe", and a route that always answers 501 — [code_probes.py#con2_*]; cause S/repo.py:832, D/code_patterns.yaml:13
- CODE-RET-001 passes on a cache TTL, `DELETE FROM cart_items`, or a log retention setting — [code_probes.py#ret_*]; cause D/code_patterns.yaml:8
- CODE-SEC-005 passes on `encrypt: false`, on bcrypt used only for passwords while Aadhaar is plain, and on an unused import — [code_probes.py#sec5_*]; cause D/code_patterns.yaml:4
- CODE-SEC-006 passes on nginx `access_log off;` — [code_probes.py#sec6_off]; cause D/code_patterns.yaml:5
- CODE-SEC-007 passes when logs are kept 1 day or 7 days; its own label is "Logs are kept for at least one year" — [code_probes.py#sec7_*]; the number is never read, D/code_patterns.yaml:6; Rule 6(1)(e) and 8(3) say one year
- CODE-DPR-001 passes on an admin sales export, 002 on /quiz/correct-answers and /coupons/deactivate, 003 on /reports/complaints-by-product, 004 on /awards/nominations — [code_probes.py#dpr*]; cause D/code_patterns.yaml:14-17
- CODE-CHD-001 passes on a variable is_minor that marks a minor software release — [code_probes.py#chd1_flag]; cause D/code_patterns.yaml:9

**Code: a limited search that finds nothing is a pass**
- CODE-SEC-002 passes for Python `logger.info({"email": user.email})`, `extra={…}`, a whole user object, request.json, `x if y else z`, `a or b`, `logging.getLogger().info(…)`, sys.stdout.write, a renamed variable; and for PHP, Ruby, C#, Kotlin, .vue and .mjs files — [code_probes.py#log_*]; cause S/repo.py:542, 551, 25, D/code_patterns.yaml:2
- CODE-TP-002 passes for `from requests import post`, `import requests as rq`, requests.Session, urllib, axios.create, `window.gtag`, `window.fbq`, clevertap.onUserLogin.push, a payload built one line earlier, a whole user object, user.to_dict(), PHP and .mjs — [code_probes.py#tp_*]; cause S/syntax.py:27, 50; S/repo.py:1145-1147 counts any one parsed file as coverage
- CODE-SEC-004 passes for `md5(pw…)`, a hash updated on the next line, and an algorithm held in a constant — [code_probes.py#h_*]; cause S/repo.py:811, S/syntax.py:255
- CODE-SEC-001 passes with 50 Aadhaar-format numbers in customers.csv; and with numbers in .txt, .html, .ipynb, .sh, .vue, on a line over 1,000 characters, in a file over 1 MB, in Devanagari digits, after "#" or "-", or in folders named vendor or docs; e-mail lists and UPI IDs also pass — [code2.py#fp_*, #vendor_dir, #docs_dir]; cause S/repo.py:25, 51, 68, 80, 775; src/dpdp_guard/validators.py:319, 393
- CODE-SEC-003 passes with a cloud key under examples/ (listed separately, not counted), under a folder named vendor (local scans), and for `DB_PASSWORD = "summer2024"` or a password inside a database URL — [code2.py#sec3_*]; the same key in app/ is Failed

**Code: checks switched off by a wrong guess**
- A KYC app that stores Aadhaar, PAN and e-mail through dictionary keys and SQL text gets Not Applicable on all 12 control checks — [code_probes.py#basekeys]; names inside quotes are dropped, S/repo.py:188, 1019
- FastAPI (variable named api) with a pyproject.toml, NestJS with "main" in package.json, and Laravel in a folder "client-portal" are called "a library or SDK", so consent, erasure and rights checks are Not Applicable — [code2.py#svc_*]; cause S/repo.py:118-175
- A school app using kid_name, dob and grade gets CODE-CHD-001 Not Applicable — [code_probes.py#chd1_dob]; cause S/repo.py:1021 (only the CHILD word list counts, not date of birth)

**Database**
- DB-SEC-001 and 002 pass with readable Aadhaar-format and PAN-format numbers in kyc_token and customer_ref_hash: the name means the column is never read — [db_probes.py#hashname]; "footprint_notes" is skipped because it contains "otp" [#footprint]; cause S/database.py:192, 265-272
- DB-SEC-001 and 002 pass with numbers in a DECIMAL column, a type never read — [db_probes.py#decimal]; cause S/database.py:717
- DB-SEC-001 passes when 10 of 20,000 rows hold a number, after character 4,096, and in Devanagari digits — [db_probes.py#rare, #long, #devanagari]; cause S/database.py:316, 1172 and the 100-row sample (the evidence line does say "sampled")
- DB-SEC-002 passes with base64 text (anyone can reverse it, but it is called "encrypted"), PAN as plain MD5, and plain passwords in password_hash — [db_probes.py#b64, #panmd5, #pwplain]; cause src/dpdp_guard/protection.py:82, D/protection.yaml:22 (only Aadhaar has weak: hashed), S/database.py:983
- DB-SEC-003 passes with names and home addresses in a log table, and with phones and e-mails in a table api_requests when another log table is clean — [db_probes.py#log_name_free, #log_names]
- DB-SEC-004 passes a test copy holding "Asha Verma has diabetes" — [db_probes.py#copy_custom]; cause S/database.py:1184
- DB-RET-001 passes with no date column, because candidate_id and mandate_ref contain "date" and sentiment contains "time" — [db_probes.py#ret_candidate, #ret_words, #ret_dob2]; cause S/database.py:40, 1070
- DB-RET-002 passes 2012 rows when last_login_at is empty (created_at is ignored), when dates are epoch numbers (SQLite only), and when a nightly job rewrites updated_at — [db_probes.py#ret_nulllogin, #ret_epoch, #ret_updated]; cause S/database.py:76, 571-572
- DB-CHD-001 passes pupils aged under 18 when the only consent column is cookie_consent, and when parental_consent is "no" for every pupil — [db_probes.py#chd_cookie, #chd_consent0]; cause S/database.py:41, 830. It also passes a school table without a birth date [#chd_class] and a database with no child data at all, where Not Applicable is right [#chd_none]
- DB-CON-001 passes when the purposes are "marketing" and "Marketing" — [db_probes.py#con_case]; cause S/database.py:494. A withdrawal kept as status "withdrawn", or messages without a purpose column, is Not Tested [#con_status, #con_nopurpose]
- DB-INV-003 passes hiv_result and "has diabetes, on insulin, pregnant", and names in Devanagari — [db_probes.py#health, #devanagari]; the evidence says "Every column with personal data … has a clear type", S/database.py:1182

**Register and policy (functions called directly)**
- REG-002 passes retention "forever", "as long as needed" and "30 days", and purpose "x" — [reg_pol.py]; cause src/dpdp_guard/register.py:164
- REG-003 passes Heap because "Cheap Hosting" contains it, Segment for "customer segments", and Hotjar for "we stopped using Hotjar" — [reg_pol.py]; cause register.py:194
- POL-002 and POL-003 pass when the questions are blank or "Not sure" (contact published; Board and people told without delay) — [reg_pol.py]; only "No" counts, src/dpdp_guard/policy.py:1037, 1054. POL-009 treats the same answer correctly as Needs Review
- POL-004 passes the parental method "none yet" and "child ticks a box" — [reg_pol.py]; policy.py:1072
- POL-005 passes a contract with expiry "31/12/2020" (unreadable date ignored); POL-006 passes notice version "n/a" — [reg_pol.py]; policy.py:1084, 1103
- POL-013 is Not Applicable when children and disability are both "Not sure" — [reg_pol.py]; policy.py:1149. POL-012 passes when Third Schedule status is "Not sure" (the 48-hour question is never asked)

**These passes reach the legal duty**
- The duty itself shows PASS in these probes: C7 (prove consent) from the translation key, S1 from `encrypt: false`, S5 and R4 from one-day logs, P4 from the awards route, K1 from the all-"no" parental consent table — [maps.py]; src/dpdp_guard/engine.py, _summarise

#### Inferences
- Rules marked supporting can pass on words alone; the outcome definition in rulepack/rules.yaml ("Passed: Positive, high-confidence evidence") is not met by these paths.
- Code passes carry the evidence line "Verify it covers every personal-data flow", but the plain heading ("Consent is recorded", "Personal data is deleted when it is no longer needed") does not carry that doubt.

#### Gaps
- Real third-party trackers were not contacted; own-address analytics was imitated with a local path.
- No estimate of how often each false pass happens on real sites or code.

### Which checks can say "Failed" when nothing is wrong?

#### Takeaway
Seven checks gave a wrong Failed; the most serious is CODE-SEC-001 (Critical), because the source-code check has no protection against numbers that pass the Aadhaar checksum by luck.

#### Cited Findings
- CODE-SEC-001 Failed, Critical, for: a cloud account number in an ARN, a transaction number, a company's PAN (4th letter C), a company support line, and the published Stripe test card 4242… — [code2.py#fa_*]
- Measured on 3,000 random numbers each: 10.2% of 12-digit numbers starting 2-9 are reported as an identifier in code; 8.3% of 16-digit numbers starting 4 or 5; 84% of 10-digit numbers starting 6-9 — [maps.py]; the database check has a luck test (S/database.py:232), the code check does not (S/repo.py:813)
- DB-SEC-001 Failed for company PANs in a supplier table (Major), one cloud account number in a two-row settings table (Critical), and the shop's own UPI address (Major) — [db_probes.py#fa_companypan, #fa_small, #fa_upi]; cause S/database.py:258 (one match of one is "at least half"). Personal data is data about an individual (s.2(t))
- DB-SEC-003 Failed, Critical, for a table of yoga events whose text gives the venue's phone — [db_probes.py#fa_events]; the "events" doubt is dropped when the number is inside text
- DB-CON-001 Failed when the person agreed again before the message, and for a purpose another law may require after withdrawal, once the link is confirmed; Needs Review when the link was guessed (re-consent case) — [db_probes.py#con_reconsent, #con_reconsent_cfg], [resist.py#legalhold]; S/database.py:494 never looks for a later consent. s.6(6) excepts processing "required or authorised" by law
- WEB-CON-003 Failed for a pre-ticked "Do not send me marketing e-mails" — [web_probes.py#optout]; cause S/website_rules.py:1175
- REG-001 Failed for a map and machine-learning page: `pan`, `memoryAddress`, `irisDataset`, `mobileNav` were read as PAN, address, biometric and phone — [reg_pol.py]; cause D/pii_fields.yaml, src/dpdp_guard/register.py. A name guess is only "Possible" in the code checks but becomes Failed here
- REG-003 Failed for "Google Analytics (react-ga)" though "Google Analytics" is declared, and for Meta Pixel though "Meta, Facebook" is — [reg_pol.py]; register.py:194
- Needs Review only (weaker): CODE-DPR-001 misses Express `app.get('/me')` because the pattern expects source text but gets "GET /me" [code_probes.py#dpr1_express_me]; CODE-TP-002 calls the app's own `/api/profile` a third party [#tp_own]; WEB-NOT-013 asks for review although the notice is printed in the form [web_probes.py#inlineform]; a complete Hindi notice is sent to review on NOT-002, 004, 005 and DPR-004 [#hindi]
- An ordinary short page that says "Protected by reCAPTCHA" makes the whole website scan fail as "Bot challenge" — [web2.py#g_captcha]; cause S/website.py:894, D/website_v1.yaml:164

#### Inferences
- A repository with many 12-digit references will very probably show a false Critical.

#### Gaps
- Fixed-prefix reference numbers were not measured; the rates are for uniform random digits.

### Is each check mapped to the right clause?

#### Takeaway
All obligation quotes match the Gazette text apart from line-break and header effects, and most references are right. The thirteen points below are wrong, incomplete or go further than the text.

#### Cited Findings
- DB-SEC-003 is mapped to S3, Rule 6(1)(c) (logs that show access). Personal data readable in a log breaks (a), not (c). Reproduced: it marks S3 FAIL, and a clean log table alone marks S3 PASS — [maps.py]; rulepack/rules.yaml:498
- CODE-SEC-003 alone decides S2, Rule 6(1)(b) access control: "no key found" marks access control PASS — [maps.py]; rules.yaml:38
- DB-RET-002 cites Rule 8(1), which covers only the Third Schedule classes; the general duty is s.8(7). It also flags rows 60 days old against a declared 30 days and says to delete them, while Rule 8(3) requires at least one year; REG-002 passes the same 30 days — [resist.py#ret30], [reg_pol.py]; rules.yaml:543, src/dpdp_guard/plain.yaml (DB-RET-002 fix)
- WEB-GRV-001 is linked to P3 (Rule 14(3), ninety days) but never tests the period — [web3.py]; S/website_rules.py:219
- WEB-NOT-003, 004 and 005 pass on an e-mail address; Rule 3(c) asks for "the particular communication link for accessing the website or app, or both" and "other means, if any" — Read, rules.txt Rule 3(c)
- CODE-CHD-002 (Blocker), CODE-CHD-001, DB-CHD-001 and POL-013 never mention the exemptions in s.9(4), Rule 12 and the Fourth Schedule (health, schools, crèches, school transport) — Read; a search of the source finds them only in a sector question and one evidence checklist line
- REG-003 says "people must be told who receives their data". Neither s.5 nor Rule 3 asks for recipients in the notice; s.11(1)(b) gives them on request. The product's own note on WEB-NOT-007 says so — Read, register.py:48
- The register offers "Legal obligation (s.7)" as a basis. s.7(d) covers only a legal obligation to disclose information to the State, and 7(e) judgments and orders — Read, register.py:19
- POL-003 fails on Board and people not told without delay but cites only s.8(6) and Rule 7(2)(b); Rule 7(1) and 7(2)(a) are missing. Rule 7(2)(b) also lets the Board allow longer than 72 hours — Read, policy.py CHECKS
- POL-004 lists two ways to verify a parent; Rule 10(1)(b)(i) has a third, details voluntarily provided by the individual. POL-014 says contracts need "breach notice and erasure"; Rule 6(1)(f) requires only security safeguards. POL-014 omits Rule 15 — Read
- WEB-CON-005 (no way to refuse) cites s.6(4) and Rule 3(c)(i), which are about withdrawal; the fit is "free … unconditional" in s.6(1). WEB-CON-002 cites s.6(3), which is about language and contact details — Read, rules.yaml:337, 368
- WEB-DPR-004 is scored under P5 (Rule 14(1)) but quoted under P4 (s.14) — Read, rules.yaml:418 and plain.yaml
- The R1 quote starts after "unless retention is necessary for compliance with any law", and the C4 quote stops before "unless such processing without her consent is required or authorised": the reader does not see the exceptions — Read, obligations.yaml against act.txt s.8(7), s.6(6)

#### Inferences
- s.5(3) says "the option to access … in English or any language specified in the Eighth Schedule". WEB-NOT-006 passes one language. Whether one is enough is a legal reading; a lawyer should confirm it.
- The cookie checks assume the request handles personal data on the basis of consent. The Act has no cookie rule, and s.7(a) is another possible basis.

#### Gaps
- No legal opinion was available. obligations.yaml itself says the breakdown still needs legal review.

### Which attacks failed, and what was not tested?

#### Takeaway
The direct, common forms are caught well; the failures are in absence claims, negation and coverage.

#### Cited Findings
- Held: CODE-CON-001 with "consent" only in a `#` comment, a string, tests/ or README; CODE-DPR-002 with the route only in a test; CODE-SEC-002 for f-strings, %s, .format, JS templates, pino, masked values and plain text; CODE-TP-002 for direct requests.post and mixpanel.track; CODE-SEC-004 for md5(password) and for a file checksum — [resist.py], [code_probes.py#log_js_pino]
- Held: DB-SEC-001 for Aadhaar three levels deep in JSON, spaced in a sentence and as BIGINT, all in oddly named columns, and for 100 random 12-digit order numbers; DB-SEC-002 for SHA-256 Aadhaar; plain cases of DB-RET-001, DB-RET-002, DB-CHD-001, DB-CON-001, DB-SEC-003 — [resist.py], [db_probes.py#ret_ctrl, #log_ctrl]
- Held: WEB-NOT-001 Failed with no notice; WEB-CON-003 Failed on "I consent to marketing"; WEB-SEC-001 Failed on plain HTTP; "You have no right to access…" is not credited; accept-only banners go to review on WEB-CON-005; a missing withdrawal control goes to review on WEB-CON-007 — [web_ctrl.py], [web2.py], [web3.py]
- Held: POL-008 to 012 and 015 share one path: one "Not sure" gives Needs Review (run for POL-009), one "No" gives Failed (run for POL-015) — [reg_pol.py]
- CODE-CHD-002 cannot pass at all: with child data and no listed library it says Not Tested, though plain.yaml has a "good" text for it — [code_probes.py#chd2_html]
- WEB-CON-002 passes a banner with only "Accept"; its text "A cookie banner asks first" promises more than was tested — [web2.py#b_acceptonly]

#### Inferences
- Dictionary entries with a path (facebook.com/tr, tiktok.com/i18n/pixel, yandex.ru/metrika, pinterest.com/ct) can never match, because the matcher skips keys with "/" (S/website.py:704). Such calls go to review, not to Passed.

#### Gaps
- Not tested: WEB-SEC-001 on real HTTPS and on forms sent by script; banners inside frames or shadow DOM; PDF notices; Error outcomes and time-limited, Deep and changed-files scans; PostgreSQL and MySQL (all database probes used SQLite); database views as the only source; Java and Go code probes; POL-007; the saved-source screens (REG and POL were called as functions); informational checks.

### What should be fixed first?

#### Takeaway
Change what "Passed" means before improving any pattern: a word, or a limited search that found nothing, should give Needs Review or Not Tested. That one change removes most false passes in this audit.

#### Cited Findings
Ordered by seriousness. "Wrong pass" = Passed or Not Applicable while the problem is there. All rows were reproduced unless marked Read.

| # | Checks | Type | Probe | Suggested fix |
|---|---|---|---|---|
| 1 | CODE-CON-001, CON-002, RET-001, SEC-005, SEC-006, SEC-007, DPR-001 to 004, CHD-001 | Wrong pass | code_probes.py | A keyword hit gives Needs Review ("a possible control is at file:line"). Pass only with structure: a consent table with person, purpose, notice version, time and withdrawal time that is written to; a route whose handler does something. Ignore JSON text, package names and block comments. Read values: `off`, `false`, days under 365 |
| 2 | All 12 code control checks | Wrong Not Applicable | #basekeys, #svc_* | Read dictionary keys, SQL and schema text as names. Call it a library only when no route, server start or Dockerfile is found, and ask the user to confirm |
| 3 | WEB-NOT-002 to 005, WEB-DPO-001, WEB-GRV-001, WEB-DPR-004 | Wrong pass | #deny, web3.py | One shared denial and waiver test for all of them (not, never, refuse, waive, agree not to, no longer). Tie the phrase to personal data. A route must be an address, link or number, not the word "form" or "settings" |
| 4 | WEB-NOT-001, 013 | Wrong pass | #c_empty, #g_form, #film, #soon | A notice needs a minimum length and at least a data word and a purpose. A label or link text is not a notice. Count only links to the site's own notice |
| 5 | DB-SEC-001, 002 | Wrong pass | #hashname, #decimal, #b64, #panmd5 | Test the shape of values in token and hash columns. Read DECIMAL. Decode base64 before calling it encrypted. Treat a plain hash of PAN as weak. Report never-read columns as Not Tested |
| 6 | DB-CHD-001 | Wrong pass | #chd_consent0, #chd_cookie, #chd_none | Accept only parent or guardian consent columns and count rows without consent. Not Applicable when there is no child data |
| 7 | CODE-SEC-001, DB-SEC-001 | False alarm, Critical | #fa_*, maps.py | In code, need an Aadhaar word nearby or Needs Review. Skip ARNs, published test cards and company PANs (4th letter not P). In the database, never fail on one match |
| 8 | CODE-SEC-002, TP-002, SEC-004 | Wrong pass | #log_*, #tp_*, #h_* | Give Not Tested for languages not read. Follow imports, renamed variables and dictionary arguments. Whole user or request objects give Needs Review. Ignore letter case |
| 9 | CODE-SEC-001, 003 | Wrong pass | code2.py | Read .csv, .txt, .html, .ipynb. Say which files were skipped, and do not pass while any were. Secrets in docs or examples give Needs Review |
| 10 | WEB-CON-001, 004, 007, 008 | Wrong pass | #bywalk, #b_fakereject, #b_withdraw | Use the tracker cookies already recorded. Recognise analytics paths on the site's own address. A recorder not on the list gives Needs Review |
| 11 | WEB-CON-003, 005, 006 | Wrong pass or Not Applicable, and one false alarm | #ticks, #radio, #noform, #b_prefs, #optout | Recognise "agree to the processing", Hindi, radio buttons and fields outside a form. Treat "non-essential" as optional. Skip "do not" labels |
| 12 | No check exists | Gap | #bywalk | Add a check for "by using this website you consent" (s.6(1): clear affirmative action) |
| 13 | DB-RET-001, 002 | Wrong pass | #ret_* | Match whole words and date types. Use created_at when the activity date is empty. Read epoch dates |
| 14 | DB-CON-001 | False alarm and wrong pass | #con_reconsent, #legalhold, #con_case | Skip when a later consent exists. Ask about other laws before failing. Compare purposes without letter case |
| 15 | POL-002, 003, 004, 005, 006, 012, 013 | Wrong pass or Not Applicable | reg_pol.py | Blank or "Not sure" gives Needs Review everywhere. Offer the Rule 10(1) methods as choices. Reject unreadable dates |
| 16 | REG-001, 002, 003 | Wrong pass and false alarm | reg_pol.py | Match service names as whole words with known aliases. Need a period that can be read and is at least a year, or a reason. A guess from a code name gives Needs Review |
| 17 | DB-SEC-003, CODE-SEC-003 | Wrong clause | maps.py | Remove S3 from DB-SEC-003. Do not let "no key found" pass S2 on its own |
| 18 | DB-RET-002, REG-003, POL-003, 004, 014, WEB-CON-002, 005, WEB-DPR-004, children checks, quotes R1 and C4 | Reference or wording (mostly Read) | See the clause section | Correct the references, add the exceptions, mention s.9(4), Rule 12 and the Fourth Schedule |
| 19 | DB-SEC-003, 004, INV-003 | Wrong pass | #log_name_free, #copy_custom, #health | A clean result on text with no format to test gives Not Tested, or "no known formats found" |
| 20 | WEB-NOT-006, whole-site "Bot challenge", WEB-CON-002 | Wrong pass, failed scan, wording | #french, #g_captcha, #b_acceptonly | Read the language from the text. Do not treat "reCAPTCHA" as a challenge. Say "A cookie banner is shown" |

#### Inferences
- The order puts wrong passes on many duties first, then false Critical alarms, then narrower cases. It is the auditor's judgement.

#### Gaps
- None of the suggested fixes was tried.

---

# Appendix 2. How good tools do it: code

#### Inferences
- **Minimum fix (level 2):** build a per-file import table and resolve every call to its full origin (`package.member`) before matching. Python `ast` and tree-sitter both give enough for this.
- **Next (level 3 and 4):** follow simple assignments, `self.x` attributes, constructor results, constants and re-exports; then summarise each project function as "parameter N reaches sink S" so callers of wrappers are caught.
- **Outcome rule:** if a known SDK is declared or imported but no call can be resolved, or personal data goes into an unknown external call, the result must be "Could not confirm", never "Met". This matters more than any single detection improvement.
- **Second net:** check dependency files (package.json, requirements.txt and so on). An analytics SDK that is installed but not seen in use is itself a "check this" item.
- **Regression tests:** use the table above as test cases, for both Python and JavaScript/TypeScript.


#### Inferences
**Suggested evidence ladder (my proposal, not a published standard)**

| Level | Evidence | Fair result |
|---|---|---|
| 0 | Nothing found | "Not found in the code scanned" (not "Not met", unless scope is complete) |
| 1 | Keyword, comment, file name, unused function | "Weak sign only" |
| 2 | A stored record with person, purpose, notice version, time and state | "Record exists" |
| 3 | Level 2, plus a reachable route that writes it, and a withdrawal route that changes the same record | "Built" |
| 4 | Level 3, plus the state is checked before the analytics or marketing call | "Enforced in code" |
| 5 | A test or live run shows data stops after withdrawal | "Confirmed working" |

**Sound evidence for each control**

| Control | Look for | Does not count |
|---|---|---|
| Consent | Fields for person, purpose, notice version or hash, language, given time, state; a separate row per purpose; history kept | `consent = true`, or a `terms_accepted` flag |
| Withdrawal | A route that changes the same record, writes a time, and is read by senders | A word in a text file |
| Access | Signed-in route returning the person's own data, including who it was shared with | Any `/profile` page |
| Deletion | Route reaching every store holding the person's data, plus processors, backups policy and exceptions | A `deleted_at` flag alone |
| Grievance and nomination | Stored request with status, owner and dates | A contact form or email link |
| Retention | A scheduled job that deletes by age and is actually registered | A constant named `RETENTION_DAYS` |
| Audit log | A write in the same path as each view, change or export of personal data | A general logger import |
| Age gate | A date-of-birth check *plus* a parent-consent path that blocks processing | A "18+" label |

- Exclude tests, comments, sample files, vendored code and dead code from all "exists" checks.


#### Inferences
- **Sentry check should be version-aware:** read the SDK version. For Python 3.x, *absence* of a `data_collection` setting is the finding; for 2.x, `send_default_pii=True` is the finding. `before_send` counts as weak evidence only.
- **Two likely differentiators:** a permitted-region check and an error-tracker default check. No open tool searched had either.
- **IDOR:** report as "Possible: needs review" when a route takes an id, loads a personal-data record, and no owner or tenant filter or permission call is seen. Published precision does not support a firm "Not met".
- **MFA:** often lives in the identity provider, so absence from code proves nothing. Ask for evidence.
- **Region:** DPDP does not by itself fix one storage region as far as this note establishes; make the permitted list a setting and let the legal researcher confirm.

---

# Appendix 3. How good tools do it: websites

#### Inferences
- Priority for a Playwright scanner, by value against effort: (1) requests after refusal including cookieless pings, (2) localStorage/IndexedDB, (3) withdraw and revisit tests, (4) DNS check for cloaked trackers, (5) marked test data typed without submitting, (6) consent-string decoding, (7) replay and fingerprint detection.
- Typing test data into third-party sites has legal and etiquette risk. Limit it to sites the user is authorised to test.
- Dark-pattern measurements (number of clicks to reject against accept, button area, contrast) can be reported as numbers. The conclusion that they are unlawful should go to human review.
- The report should say that a browser scan cannot see data the site's own server forwards to others.


#### Inferences
- Report rule: any tracker seen in any run after refusal is a finding, shown with "seen in N of M runs". "None seen" should read "not observed in M runs".
- Three to five runs per state is a reasonable design choice. Only the five-run figure has a source; three does not.
- Use headed Chromium by default rather than headless. A block page, CAPTCHA, empty page or timeout must give "could not check", never "met".
- Do not evade bot protection. The clean route is owner allowlisting.
- Unknown cookies should be "unclassified, needs review". Category accuracy near 84% is too low for an automatic pass or fail.
- Pre-publish bench: report precision and recall per check on a hand-labelled set, including Indian sites. Published figures cannot be borrowed.
