# 06 · Assessment model 4.0: Compliance Score, coverage, readiness and gate

Implements §§9–10 of *DPDP Guard · Product and engineering specification, edition 1.0*. Code: `src/dpdp_guard/points.py`
(one scoring path for screens, PDF, JSON, SARIF and CLI). Golden tests: `tests/test_assessment_model.py`.

## Metrics

| Metric | Definition |
|---|---|
| **Compliance Score** | 100 × points earned by passed controls ÷ points available over K, the known applicable scored control instances. |
| **Assessment Coverage** | Share of K with a conclusive Passed or Failed outcome, shown as "N of M". |
| **Evidence Readiness** | Separate ledger for applicable manual duties (weights 10, 6, 4). Never changes a source score. |
| **Release Gate** | Fail, Insufficient evidence or Pass for the tested scope, always with its reason. |

Always shown: *"Based on the checks in this assessment. This is not a certification."* Penalty amounts are never used.

## Outcomes and points

| Outcome | Points | Notes |
|---|---|---|
| Passed | Full weight | Every required assertion has current positive proof. |
| Failed | 0 (lost) | A directly observed high-confidence contradiction. |
| Needs Review, Not Tested, Error | 0 (outstanding) | A review never becomes a failure; missing evidence never passes. |
| Dismissed by a reviewer | 0 (outstanding) | Removes the false signal, never creates a pass. |
| Not Applicable, Informational | Outside the denominator | |
| Applicability unknown | Outside the points, visible | Withholds the rating and a perfect score ("Scope pending"). |

Weights: Blocker and Critical 10, Major 6, Minor 3. One control counts once, however many pages, files or clauses it
touches. An escalated severity is reported; the points shown "on pass" use the rule's normal weight.

## Rating and gate

Exact fractions decide thresholds; presentation rounds halves up and caps at 99 below 100.
With resolved scope, at least 80% coverage and a Standard or Deep scan: **Strong** ≥ 90, **Good** ≥ 75,
**Needs improvement** ≥ 60, **High risk** ≥ 40, **Critical attention** below 40. A Critical or Blocker failure caps the
rating at Needs improvement. Otherwise the rating reads **Limited assessment**. The 80% threshold is a pilot policy.

Gate order: confirmed Critical/Blocker failure → Fail; Quick mode → Insufficient evidence; new confirmed Major on a
comparable rescan → Fail; no score, scope pending, coverage below 80%, stale proof or an unassessed mandatory
(`gate_critical`) check → Insufficient evidence; otherwise Pass for the assessed scope ("No baseline for regression
checks" on a first run). CLI exit codes: 1 Fail, 2 insufficient or incomplete, 0 Pass. `--fail-on LEVEL` is a separate,
explicit severity threshold.

No score for a legacy model or rule pack, a partial, failed or cancelled run, an empty denominator or zero conclusive
checks. Historical snapshots are shown as scanned and never regraded.

## Scan modes (spec §5)

| | Quick | Standard (default) | Deep |
|---|---|---|---|
| Website pages / link depth / time | 10 / 2 / 60 s | 50 / 4 / 180 s | 250 / 6 / 900 s |
| Consent tests | Before choice, Reject | All supported and approved | All supported and approved |
| Repository files / time | 500 priority files / 90 s | 10,000 / 300 s | 100,000 / 1,200 s |
| Database values per column / total cells / time | metadata only / 0 / 60 s | 100 / 25,000 / 300 s | 1,000 / 250,000 / 1,800 s |
| Rating and gate | Limited assessment; never Pass | Eligible | Eligible |

Installation caps always win. Deep needs explicit confirmation and is reserved for the organisation's own sources.
When a file cap or time limit cuts a repository read short, "not found in the codebase" rules become Not Tested.

## Retained from the simple-scoring contract

- Two scan types, chosen by "Is this your organisation's website?": public checks (visible only to whoever ran them and
  Admins, never counted in the overview) and organisation scans.
- Paperwork stays a checklist next to Evidence Readiness and never changes the Compliance Score.
- `auth.can_view_scan()` is the only visibility rule; a scan you may not see answers 404.

## Worked examples (all in `tests/test_assessment_model.py`)

| Case | Result |
|---|---|
| 17 passed worth 84, 7 inventory | 100, coverage 17/17, Strong, gate Pass |
| 5 passed, 8 review, 4 untested, equal weights | 29 provisional, coverage 29%, Insufficient evidence |
| 3 passed at 6, 1 failed at 10, 1 review at 6, 1 untested at 3 | 18/37 → 49, coverage 4/6, gate Fail; 10 lost, 9 outstanding |
| 90 passed, 10 Critical failed | 90, rating capped at Needs improvement, gate Fail |
| 6 known passed, 2 scope facts unresolved | 6/6 known, 99, Limited assessment, Insufficient evidence |
| Attested 10-point duty (half allowed), 6-point duty pending | Evidence Readiness 5/16 → 31 |
| One 6-point check failing on five forms | 6 lost once |
| No applicable or no conclusive checks | No score, no Pass |
