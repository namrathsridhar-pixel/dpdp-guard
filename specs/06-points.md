# 06 · Assessment model 4.0: Compliance Score, coverage, readiness and gate

> **Status:** Superseded · **Created:** 2026-12-18 · **Last updated:** 2026-12-19  
> Superseded by 08-criteria.md and 12-v5.md: no score is shown since v3. The arithmetic still decides each check's state and the release gate.

Implements §§9–10 of *DPDP Guard · Product and engineering specification, edition 1.0*. Code: `src/dpdp_guard/points.py`
(one scoring path for screens, PDF, JSON, SARIF and CLI). Golden tests: `tests/test_assessment_model.py`.

## Metrics (owner decision 2, 18 Dec 2026)

| Metric | Definition |
|---|---|
| **Compliance Score** | 100 × points earned by passed controls ÷ points of the **conclusive** controls (Passed or Failed). Review and untested controls are not charged. **Withheld below 80% coverage** (shown as *Limited assessment*). |
| **Assessment Coverage** | Reported independently: conclusive controls ÷ known applicable scored controls, shown as "N of M". Passed, failed, review and untested counts are always shown. |
| **Evidence Readiness** | Separate ledger for applicable manual duties (weights 10, 6, 4). Never changes the Compliance Score. Self-attestation is tracked separately and earns **no credit** until a duty-specific attestation policy is validated (decision 8, deferred). |
| **Release Gate** | Fail, Insufficient evidence or Pass for the tested scope, always with its reason. |

Never 100/100 while applicability or any required assessment is unresolved (shown as 99). Always shown: *"Based on the
checks in this assessment. This is not a certification."* Penalty amounts are never used.

## Outcomes and points

| Outcome | In the score | In coverage |
|---|---|---|
| Passed | Earns its weight | Conclusive |
| Failed | 0 of its weight | Conclusive |
| Needs Review, Not Tested, Error | Not charged (outstanding) | Not conclusive |
| Dismissed by a reviewer ("Not an issue") | Not charged, never earned | Not conclusive |
| Verified false positive (evidence + independent approval) | Earns its weight | Conclusive |
| Not Applicable (built-in or an approved, justified decision) | Outside | Outside |
| Informational | Outside | Outside |
| Applicability unknown | Outside, visible | Withholds the rating and 100 ("Scope pending") |

Weights: Blocker and Critical 10, Major 6, Minor 3. One control counts once, however many pages, files or clauses it
touches. An escalated severity is reported; "points on pass" uses the rule's normal weight.

## Review decisions (owner decision 4)

- **Not an issue** (one observation, controlled reason, `finding.not_issue`): removes the false signal and never earns points.
- **False positive with evidence**: a person with `finding.not_issue` names the evidence and explains why the
  observation is wrong; a **different** authorised person approves or rejects. Only an approved resolution counts, as
  a verified pass for that observation.
- **Not Applicable**: a justified decision for one control on one scan; approved by a different authorised person, it
  removes the control from the denominator.
- Every request, approval, rejection and withdrawal is audited atomically. Resolutions are bound to a fingerprint of
  the observation; if the evidence changes they stop counting and are shown as needing revalidation. The stored scan
  snapshot is never rewritten. Requesters cannot approve their own requests; Viewer, Contributor and Admin cannot decide.

## Rating and gate

Exact fractions decide thresholds; presentation rounds halves up and caps at 99 below 100. With resolved scope, at
least 80% coverage and a Standard or Deep scan: **Strong** ≥ 90, **Good** ≥ 75, **Needs improvement** ≥ 60, **High risk**
≥ 40, **Critical attention** below 40. A Critical or Blocker failure caps the rating at Needs improvement. Otherwise the
rating reads **Limited assessment**.

Gate order: confirmed Critical/Blocker failure → Fail (at any coverage); Quick mode → Insufficient evidence (never
release assurance); new confirmed Major on a comparable rescan → Fail; no score, coverage below 80%, scope pending,
stale proof or an unresolved mandatory (`gate_critical`) control → Insufficient evidence; otherwise Pass for the
assessed scope. CLI exit codes: 1 Fail, 2 insufficient or incomplete, 0 Pass.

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
| 5 passed, 8 review, 4 untested, equal weights | Score withheld (coverage 29%), Limited assessment, counts 5/0/8/4, Insufficient evidence |
| 3 passed at 6, 1 failed at 10, 1 review at 6, 1 untested at 3 | 18 earned of 28 decided; coverage 4/6 (67%), score withheld; gate Fail (Critical) |
| 8 passed, 1 failed, 1 untested, weight 6 | 48/54 → 89, coverage 90%, Good, provisional |
| 90 passed, 10 Critical failed | 90, rating capped at Needs improvement, gate Fail |
| 6 known passed, 2 scope facts unresolved | 99, Limited assessment, Insufficient evidence |
| 4 passed and 1 dismissed, weight 6 | 24/24 decided → 99 (never 100 while open), coverage 80% |
| Attested 10-point duty, 6-point duty pending | Evidence Readiness 0/16, 1 attested (tracked, no credit) |
| One 6-point check failing on five forms | 6 lost once |
| No applicable or no conclusive checks | No score, no Pass |

## Scanner-first V1
Use a single full-access local demo persona by default. Never upgrade existing sessions. Retain the
multi-role demo behind DPDP_DEMO_ROLES=1, with unchanged OIDC, Basic and independent-review rules.
Prioritise the three source types, Standard and In-depth. Keep metadata-only database scans.
Use one filterable findings list, scope, coverage and comparable deltas. Hide organisational paperwork
in scan views. Preserve the law links and scoped exclusions. Pin GitHub links to inspected commits.
Keep sampled inventory separate from confirmed issues. A missing sample match cannot verify remediation.
Respect configured table, row and cell limits before fetching values. Use bounded text inspection
and explicit foreign keys as discovery signals only. No new legal verdicts.
