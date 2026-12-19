# 08 · Criteria report and data register

Status: implemented. It supersedes 06-points.md where the two disagree (owner decision 2: the score is no longer hidden).

## 1. Words

| Word | Meaning |
|---|---|
| Criterion | One of 10 areas of the DPDP Act and Rules a reader asks about ("Are we OK on consent?") |
| Check | One automated test (a rule such as WEB-NOT-001, or a data-register check REG-00x) |
| Legal requirement | One obligation in the rule pack (S1, N1 …), linked from checks |
| Finding | Evidence that a check failed or needs review |
| Data register | The organisation's own list of the personal data it holds and why |
| Compliance score | 0–100 from automated checks (06-points.md). Register checks do not change it |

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

## 5. Evidence for passed checks

Every passed check shows why it passed. Website rules show the observation. Repo rules show where the
control was found ("Control found in code at app/consent.py:12 …") or what was scanned ("No logging call passes
personal data in N files"). Pattern-based repo signals stay **Needs review**; only directly proven signals
(confirmed secrets, validated identifiers, tracking SDKs together with child data) are **Failed**. Logging calls
found through the syntax tree stay Needs review, because the value may be masked first (labelled corpus).

## 6. Data register (`register.py`, `/register`)

One row per category of personal data per organisation: purpose, legal basis, retention, shared with, where collected.
Compliance managers and engineering managers edit it; admins can view it. Values are trimmed to 300 characters and every
change is audited. Organisation scans compare it with what they found (categories and service names only, never values):

| Check | Severity | Fails when |
|---|---|---|
| REG-001 | Major | A category found by a scan is not declared |
| REG-002 | Minor | A declared row lacks a purpose, legal basis or retention |
| REG-003 | Major | A third-party service seen by a scan is not in any "Shared with" |

Public scans are never compared. Results appear under "Personal data inventory" and update when the register changes.
