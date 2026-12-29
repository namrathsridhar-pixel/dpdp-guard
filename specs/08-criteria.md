# 08 · Criteria report and data register

> **Status:** Implemented, partly superseded · **Created:** 2026-12-19 · **Last updated:** 2026-12-22  
> Supersedes 06-points.md where they disagree. Superseded by 12-v5.md on how areas are counted (out of the areas a scan
> tests) and on the policy profile (now a questionnaire).

Status: implemented. It supersedes 06-points.md where the two disagree (owner decision 2: the score is no longer hidden).

## 1. Words

| Word | Meaning |
|---|---|
| Criterion | One of 10 areas of the DPDP Act and Rules a reader asks about ("Are we OK on consent?") |
| Check | One automated test (a rule such as WEB-NOT-001, or a data-register check REG-00x) |
| Legal requirement | One obligation in the rule pack (S1, N1 …), linked from checks |
| Finding | Evidence that a check failed or needs review |
| Data register | The organisation's own list of the personal data it holds and why |
| Compliance score | 0–100 from automated checks (06-points.md). On the organisation's own saved sources it includes the data-register and policy checks (§4) |
| Public check | Any scan that is not of one of the organisation's own saved sources: DPDP rules only, no register, policy or documents comparison |

## 2. The 10 criteria (`criteria.py`)

Personal data inventory · Privacy notice · Consent and lawful use · Security safeguards · Breach response ·
Retention and deletion · User rights and grievance · Children's data · Sharing, vendors and transfers · Governance.

A check belongs to a criterion through the theme of its first linked legal requirement (`THEME`), with a few
informational rules placed by hand (`RULE_HOME`). REG-* belongs to the inventory. Every rule in the pack must
map to a criterion (tested).

## 3. Status and verdict

Per criterion, from its scored checks: any failure → **Not met**; else any review → **Needs review**; all passed → **Met**;
some passed and some not run → **Partly checked**; none run → **Not checked**. A criterion with no checks on this scan
shows as "Needs your documents" (organisation scans with document items) or in "Not covered by this scan".

Verdict, shown above the score:
- "Not compliant in N of M areas checked" (red)
- "No failures found. N areas still need a decision or a rescan" (amber)
- "All N areas checked meet the requirements" (green)

It never says "certified" or "compliant" without qualification, and never shows penalty amounts.

## 4. Score

The Compliance score is always shown. When fewer than 80% of checks gave a clear result it carries a
**Provisional** label and the note "only X of Y checks gave a clear result". The rating stays "Limited assessment".

The score and the verdict never contradict each other (owner rule, 20 Dec 2026):

- On an **Our organisation** scan of one of the organisation's own saved sources, the data-register checks
  (REG-001..003) and policy checks (POL-001..007) are scored checks like any rule: their normal severity weights
  (Blocker and Critical 10, Major 6, Minor 3), the same score formula and the same coverage. They update live when
  the register or the policy profile changes, and the stored score at scan time includes them.
- A **Public check** (any other repository or website scan) has DPDP rules only; its score is unchanged.
- Every criterion status comes from scored checks, so a **Not met** area always has at least one failed scored
  check. A failed check means the score is below 100 (a fraction below 100 is never shown as 100), and the grade
  is never A: a failure keeps the grade at B or lower (a Critical or Blocker failure at C). The "How this score
  works" drawer lists the REG and POL checks with their points. Tested in `tests/test_sharing.py`.

## 5. Evidence for passed checks

Every passed check shows why it passed. Website rules show the observation. Repo rules show where the
control was found ("Control found in code at app/consent.py:12 …") or what was scanned ("No logging call passes
personal data in N files"). Pattern-based repo signals stay **Needs review**; only directly proven signals
(confirmed secrets, validated identifiers, tracking SDKs together with child data) are **Failed**. Logging calls
found through the syntax tree stay Needs review, because the value may be masked first (labelled corpus).

## 6. Data register (`register.py`, `/register`)

One row for each use (category and purpose) of personal data per organisation; the same purpose twice is refused: purpose, legal basis, retention, shared with, where collected.
Compliance managers and engineering managers edit it; admins can view it. Values are trimmed to 300 characters and every
change is audited. Organisation scans compare it with what they found (categories and service names only, never values):

| Check | Severity | Fails when |
|---|---|---|
| REG-001 | Major | A category found by a scan is not declared |
| REG-002 | Minor | A declared row lacks a purpose, legal basis or retention |
| REG-003 | Major | A third-party service seen by a scan is not in any "Shared with" |

Only scans of the organisation's own saved sources are compared; public checks never are. Results appear under
"Personal data inventory", count in the Compliance score (§4) and update when the register changes. A New scan whose
address matches a saved source (same repository URL or website host) is linked to that source and runs as an
organisation scan ("Matched to saved source: <name>").
