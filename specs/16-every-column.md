# Requirements: find personal data without a fixed list ("account for every column")

Date: 22 December 2026. Status: agreed scope, ready to build. Work package C. Build it **after** `14-trustworthy-checks.md` and
**before** `13-register-and-policies.md`. Sections 5, 7, 8 and 9 of file 14 (how to work, rules, checks, report) apply here too.

## 1. Why
Today the database scan knows 22 types. A column that fits none of them is **silently dropped**: in a customer table, `caste`,
`religion` and `monthly_salary` never appear in the report. A longer list does not solve this. Section 2(t) of the Act has no
list: personal data is "any data about an individual who is identifiable by or in relation to such data".

**The change: turn the question around.** Do not ask "is this column on our list?". Ask "is this table about a person?". If yes,
**every column in it is personal data unless there is a proven technical reason why not.** The list is then used only to *name* a
type and choose its protection.

Measured on 18 held-out made-up schemas (131 personal columns):

| | Personal columns listed | Silently missed |
|---|---|---|
| Today | 19% | 106 |
| A list with 284 more names | 27% | 95 |
| This design | 91% | 5, all from one rule that is corrected below |

These are made-up schemas, so real databases will probably score lower. Never publish these figures.

## 2. Stages. Stop after each one, push it and report
| Stage | Content | Branch |
|---|---|---|
| **C1** | Every column gets a state and a reason. Person tables, links that exist today, strict technical exclusions, one question per unclear table, answers kept and reused, totals that add up | `feat/every-column`, from the last stage of file 14 |
| **C2** | Links found by matching values; suggestions for similar columns | `feat/every-column-links`, from C1 |
| **C3** | The same states for code and web forms | `feat/every-field`, from C2 |

A local language model is **not** part of this work. It gave no gain in the tests.

## 3. Who owns which files
As in file 14, and also yours: the *Personal data* tab (`personal_data_view` in `report.py` and its part of `report.html`), one new
table and its functions in `storage.py` for the answers, and new routes in a new `APIRouter` module. Everything else stays with the
reviewer.

**Contracts**
1. `report["inventory"]["database"]["columns"]`: every column of every table: `{table, column, state, reason, type, link}`. Names
   only, never a value.
2. `inventory["database"]["unknown"]`: the subset that needs a person: `{table, column, about_people}`. File 13 reads it. The same
   for `inventory["repo"]["unknown"]` and `inventory["website"]["unknown"]` in C3.
3. An open question makes `DB-INV-003` Needs Review. It never makes any check Failed.

## 4. Must be true at the end
1. **No column disappears.** Listed as personal + not personal with a reason + not checked = all columns, in every report.
2. Five states with exactly these words: **Proven · Likely · About a person, type not known · Not personal · Not checked**.
3. **A table's name may never silence it.** `error_logs`, `kyc_queue` and `config` tables that look like things go into one bulk
   question per database, not into "not personal". (This was the cause of all 5 misses.)
4. A technical exclusion needs the name **and** the values to agree, and shows its reason.
5. A question is asked per table, never per column. One bulk list per database for tables that look like things.
6. An answer is reused at the next scan and asked again when the column's type, shape or link changes. A similar column is only
   *suggested*, never cleared by itself.
7. The report never says "no personal data found" while something is unanswered or unread.
8. **Never a definite Failed** from: a column without a known type, a link found by name or by matching values, a learned answer or
   an open question. Only a proven value in a proven unprotected place may fail, as today.
9. Nothing stored holds a value, or a set of words taken from values.
10. The screen no longer says "We look for 22 types". Suggested: "We look for known types of personal data, and show you
    everything we don't recognise." (Text in `index.html` is the reviewer's: propose it in your report.)

## 5. Tests that must exist
- `specs/probes/unlisted/schemas.txt` holds 54 labelled made-up schemas; `build.py.txt` builds them and `score.py.txt` scores a
  method. Use the schemas in `heldout.json` **once**, at the end of each stage, and report the figures whatever they are.
- Main measure: **silent misses = 0** in tables that can be read. Always give it together with the share listed, precision and
  questions per 100 columns, because asking about everything would also score 0.
- Permanent tests: the 5 misses, `product_attr` (linked to customers through small numbers by mistake), `students.batch`,
  `is_deleted`, a `device` table, `suppliers.contact_mobile` (only that column is personal), `edited_by` (never followed).
- PostgreSQL as well as SQLite. A database of 500 tables stays inside the scan's time limit.
- Column names in Devanagari.

## 6. For a lawyer, not for you to decide
Whether order lines, row numbers and record dates linked to a person count as personal data. We follow the wording of s.2(t). Keep
this in one place so it can change.


---

# Appendix 1. The design in detail

### 3. What should be built?

#### Takeaway
Build one mechanism, "account for every column": find the tables about people, follow the links, treat every column there as personal unless there is a proven technical reason, and ask one question per table when unsure. Keep the type list only for naming and protection.

#### Cited Findings
- Law: "any data about an individual who is identifiable by or in relation to such data", s.2(t) — `rulepack/legal/act.pdf`
- The product already has most parts: name classifier, links of up to three steps, statistics that hold no value, JSON reading — `src/dpdp_guard/scanners/linkage.py`, `datatypes.py`, `database.py`. A column is dropped at the line `if not cat_n and not vh and not related and not extra and not possible: continue` in `scan_database` — `src/dpdp_guard/scanners/database.py`

#### Inferences

**Steps**
1. List every table and column. The count must add up in every report.
2. Find anchor tables: a person word in the table name; a name, phone, e-mail or ID column; values that fit those formats; a JSON field that names a person.
3. Separate "about a person" from "mentions a person" (`suppliers.contact_mobile`, `clubs.president`, `deployed_by`): list only that column, not the whole supplier table.
4. Follow links outward from person tables, up to three steps: declared keys, then names, then matching values. Never through "edited by" columns, and never backwards into products or wards.
5. In those tables every column is personal by default. Exclude only with a written reason.
6. Any other table: ask, singly or in the bulk list.

**States**

| State | When | Example |
|---|---|---|
| Proven | Values pass a format or checksum | PAN, e-mail |
| Likely | Name or a known word set names the type | `religion`, values OBC/SC/ST |
| About a person, type not known | In or linked to a person table | `midday_meal`, `FLD_05` |
| Not personal, with reason | A technical exclusion, or a person said so | "hash of the row", "cleared by ..., date" |
| Not checked | Not read, no rights, over a limit, or question unanswered | - |

Show "points at a person's record" as a note, not a sixth state. An unplaced table stays "Not checked: needs your answer".

**Technical exclusions: name AND values must agree**
- Row hash: 32/40/64 hex characters, and a hash-like name.
- Sync or version: exact names such as `row_version`, `etl_batch_id`. Drop bare `batch`, `partition`, `version`, `is_deleted` from my prototype.
- Write times: show them as "record dates of this person", not personal by themselves; confirm once for the whole database.
- Key to a non-person table stays listed: which scheme or product a person has says something about them.

**Starting thresholds (from the prototype; retest on real data)**
- Format: 70% of distinct sampled values. Person-like names: 70%, at least 20 distinct.
- Link by values: at least 5 distinct values, 95% found in a unique column of the other table. For numbers up to 5 digits also require the names to agree, and call the link "possible".
- Links up to 3 steps. Fewer than 20 rows: never conclude "not personal" from values.

**Naming a type**: format first, then name list, then known word sets, then the person's earlier answer. If none fits, leave it unnamed. An unnamed column still counts, is still in the register and still needs a purpose.

**Learning from answers, on the user's own computer**
- Store: table and column names, data type, value shape in words, linked table, the answer, reason, who, when. Never a value, and never a word set taken from values.
- Same column at the next scan: reuse the answer silently. Ask again if its type, shape or link changes.
- Similar column (same last words, type, shape and kind of table): **suggest**, with a tick to apply to all. Never auto-clear a different column as "not personal".
- Measured limit: only 2 of 118 unnamed held-out columns had exactly a name already seen in the other schemas, and 29 shared the last word **[M]**. Learning helps rescans and one organisation's own habits, not new customers.

**Keeping review small**
- One card per table: "FLD_T001 looks like it is about people. 8 columns. Agree?" with exceptions ticked.
- One bulk list per database: "These 21 tables look like things, not people. Confirm all, or open any."
- Order by harm: health, caste, religion, money, children, location; then row count; then number of links.
- Unnamed columns need no answer to be counted. Naming them is optional work.

**Local model**: not in the first version. Later, optional and off, it may suggest a type or order the queue. It must never clear a column or cause a failure. Before adding one, test a multilingual model on real schemas where Hugging Face can be reached.

**Code and web forms**
- Code: a class or model holding a user ID, e-mail or person name is an anchor; its other fields are "about a person". Same as Bearer's third step.
- Forms: a form asking for a name, phone or e-mail is about a person, so every other visible field is personal. Leave out security tokens, buttons and search boxes. Compare unnamed fields with the privacy notice. Not measured here.

**What can still be missed, and how the report should say it**
- Person tables with no name, no format and no link that a reviewer wrongly clears; personal facts in free text, files, images and encoded data; tables the login cannot read; rare values outside the sample; wrong technical exclusions; links across databases.
- Report line: "412 columns: 180 listed as personal (95 type not known), 150 not personal with a reason, 82 not checked in 9 tables waiting for your answer." (example numbers). Never write "no personal data found" while anything is unanswered or unread.

**Must never be a definite "Failed"**
- "About a person, type not known"; any link found by name or matching values; a type from a name, a word set, a model or a learned answer; an unanswered question; a table set aside; a combination of fields. Only a proven value format plus a proven unprotected place may fail, as today. An unreviewed column blocks a clean "Passed", nothing more.

**Smallest sound first version**
1. Give every column a state and a reason; stop dropping columns.
2. Person tables, existing links, default "about a person", strict exclusions.
3. Table question and bulk list; answers kept and reused at rescan.
4. Report totals that add up.

Then: 5. links by matching values (biggest measured gain in listing; read-only, capped rows, time limit). 6. Suggestions for similar columns. 7. The same states for code and forms. 8. Model trial.
Version 1 without value matching already hides nothing; it only asks more (held-out 11 single questions instead of 6).

**Tests**
- Main measure: silent misses = 0 in readable tables, meaning no personal-labelled column may be "Not personal" or absent. Report it beside listed %, precision and questions per 100 columns, because asking about everything would also give 0.
- Keep the 5 held-out errors, `product_attr`, `students.batch` and the `device` table as permanent tests.
- Add: totals add up; no value in stored data; a small-number link never proves anything; an answer is reused and reopened on change; no new state can reach "Failed".
- Labels by a second person on at least 10 real schemas, kept apart from development.

#### Gaps
- Whether officers accept about 40% unnamed columns has not been tested with users.
- Treating every person-linked column as personal follows the wording of s.2(t); how the Board or courts will read order lines, row numbers or record dates is unknown. A lawyer should confirm.

---

# Appendix 2. What was measured

### 2. Does the inverted logic work when measured?

#### Takeaway
Yes, clearly. On held-out schemas today's product listed 19% of personal columns; the inverted logic listed 91%, with 96% of its listings right. Five columns were still silently missed, all from one bad rule: trusting a table's name ("queue", "logs") to say it is not about people. That rule must become a visible question.

#### Cited Findings
**Set-up [M]** — probes `schemas.txt`, `build.py`, `labels.sha256`
- 54 made-up schemas, 154 tables, 815 columns; English, Hindi/Hinglish, abbreviations, camelCase, FLD_07 style, attribute-value tables, JSON, wide tables, no-key databases, and 9 non-person schemas. About 25-160 rows per table.
- Labels: 379 personal, 311 not personal, 77 keys pointing at a person, 48 truly ambiguous (for example `created_at` on a customer). Keys and ambiguous columns are left out of recall and precision.
- Labels and the held-out third (18 schemas, 54 tables, 281 columns, 131 personal) were fixed and hashed before any method was written. Two generator lines were corrected after that (labels unchanged). Methods were tuned on the other 36, frozen, then scored once.
- "Listed" = named as personal. "Shown" = listed, or inside a table the tool asks about. "Silent" = personal and neither.

**Held-out result, scored once [M]** — probes `heldout_result.txt`

| Method | Personal columns listed | Shown | Silent misses | Precision of listings | Person tables listed / shown (of 29) | Table questions per 100 columns | Extra time, 18 small databases |
|---|---|---|---|---|---|---|---|
| a. Product today | 19.1% (25/131) | 19.1% | **106** | 86% | 59% / 59% | 0 | (full scan: 5.3 s for all 54) |
| b. a + 284 more names | 27.5% (36/131) | 27.5% | **95** | 75% | 62% / 62% | 0 | - |
| c. Inverted | 90.8% (119/131) | 96.2% (126/131) | **5** | 96% | 90% / 93% | 2.1 | 0.3 s |
| d. c + value statistics | 90.8% | 96.2% | **5** | 96% | 90% / 93% | 2.1 | 0.1 s |
| e. d + small local model | 90.8% | 96.2% | **5** | 96% | 90% / 93% | 2.1 | 0.1 s + model load |

- 95% ranges, resampling whole schemas: listed a 14-24, b 22-32, c/d/e 77-100; shown c/d/e 87-100; precision a 73-97, b 61-89, c/d/e 89-100. Simple column range for silent misses in d: 5/131 = 3.8% (1.6-8.6).
- Development set (36 schemas, 248 personal; tuned on, so flattering): listed a 20.6%, b 31.0%, c 83.9%, d 92.7%; silent a 197, b 171, c 2, d 0. The first untuned version of d had 15 silent misses.
- About 42 of 100 columns become "about a person, type not known" in d, but they sit in few tables: 118 columns in 27 tables held-out, 219 in 46 on development.

**Per kind, held-out, personal columns listed: a → d [M]** (one or two schemas per kind, so indications only)

| Kind | a | d | | Kind | a | d |
|---|---|---|---|---|---|---|
| Health | 20 | 100 | | Legacy names | 12 | 100 |
| HR | 9 | 100 | | Attribute-value | 25 | 100 (precision 57) |
| Lending | 17 | 100 | | JSON | 33 | 100 |
| School | 14 | 100 | | Wide | 25 | 100 |
| Retail | 20 | 100 | | No keys | 18 | 100 |
| Telecom | 12 | 100 | | Mixed | 11 | **42** (shown 79) |
| Government | 36 | 100 | | Non-person | 100 (1 column) | **0 of 1** |

**What carries the result (d, parts switched off) [M]** — `after.py`, run after the single scoring

| Switched off | Listed, development | Listed, held-out | Table questions held-out |
|---|---|---|---|
| nothing | 92.7% | 90.8% | 6 |
| key links found by matching values | 85.5% | 75.6% | 11 |
| all links | 72.2% | 66.4% | 16 |
| direct value formats | 91.1% | 85.5% | 8 |

Declared keys alone or name-based links alone could each be removed with no change, because value matching found the same links.

**Worst errors, not hidden [M]**
1. `kyc_queue` (face match score, liveness, document kind, decision) and `error_logs.message` (e-mails inside text): silent. The last word of the table name was on my list of things. Correct rule: a name never silences a table.
2. `product_attr` was linked to customers, because both use entity numbers 1-60: 3 false listings. Small counters match by accident.
3. `jobs.owner` (a team) read as a person; `SLA_HRS` listed as personal.
4. "Technical" names that are not: `students.batch`, `students.partition` and `is_deleted` were wrongly excluded in a trap test (`traps.py`). A silent miss not in the main figures; found after scoring.
5. Tables with no anchor at all (a `device` table with step count and heart rate; `plan` with an IVF cycle) were set aside by name. Six-row tables and tables joined only by small numbers become questions.

**Corrected rule f: thing-named tables are asked about, in one bulk question [M]** — *designed after seeing the held-out errors, so not a clean held-out result*
- Silent misses 0/131 held-out (upper 95% limit 2.8%) and 0/248 on development. This is largely true **by design**: everything unplaced is shown. The honest claim is "nothing hidden", not "everything recognised"; the reviewer must still answer correctly.
- Cost, held-out: 6 single questions plus 21 tables in bulk lists, over 18 databases. Development: 23 plus 31, over 36.
- All 154 tables in one database, no declared keys: listed 86%, precision 98%, 0 silent, 4.5 s extra on this machine.

**Outside check [M]** — `external.py`: 60 real tables labelled by other people ([trl-lab benchmark, MIT](https://github.com/trl-lab/sensitive-data-detection)); 1,322 columns, 233 labelled sensitive, at most 5 values each
- Product's **name list alone** (not the full product) found 151/233 = 65% (58-71). Rule f listed 183/233 = 79% (73-83), asked about the other 50, silently missed 0 (upper limit 1.6%).
- It also listed 895 columns not labelled sensitive. That is not a precision figure: those labels are narrower than s.2(t), and most of these columns sit in tables about people. It does show how many columns the law's wide definition brings in.
- The files hold real people's details, so the copy was deleted after counting; no value was printed or kept.

**The small local model did not help [M]** — `model.py`, `modelheld.py`, `zero.py`

| Model, trained on the 100 development tables | Telling person tables from others, held-out AUC (0.5 = coin toss) | Person tables it would wrongly dismiss at the "safe" cut |
|---|---|---|
| Letter patterns | 0.67 (0.52-0.81) | 3 of 29 |
| spaCy English word vectors (443 MB memory in the test process, 0.03 ms per table) | 0.57 (0.40-0.73) | 2 of 29 |
| Same vectors, no training (development) | 0.46 | - |

In e the model changed no result. Hugging Face is blocked here (403), so model2vec could be installed but had no weights, and **no transformer or local LLM was tested**. No conclusion is possible about those.

#### Inferences
- The hypothesis holds. A longer list adds about 8 points of recall and loses precision; it does not solve the problem.
- Links between tables matter more than cleverer reading of names. Value matching is the most useful single addition.
- Precision is high because "about a person" is a broad and true statement. Naming the type remains as weak as the list.

#### Gaps
- One author (an AI) wrote the schemas, labels, word lists and methods, and knew the held-out schemas when writing the word lists. Expect lower recall on real databases. A second person should label real schemas before any figure is published.
- Speed on millions of rows, views, several schemas, PostgreSQL/MySQL and native-script (Devanagari) names were not tested.
- The product was run at one moment while others were changing the repository. It also has checks beyond listing that are not scored here.
