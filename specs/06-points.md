# 06 · Readiness and release decisions, model 3.0

## Baseline on PR #2, ccf508e

Replayed the checked-in good observation through run_scan, then changed one input at a time. Ran Uvicorn on port 8000, verified the local role picker and scanned a two-page local HTTP fixture in Chromium.

| Input | Observed before this change | Problem |
|---|---|---|
| Clean fixture, blank profile | 17 passed, 7 informational. Website 84/84, manual 0/108, combined 44/100 | 27 undecided duties overwhelm every technical pass. |
| Same fixture, unconfirmed Reject | 41/100, zero failed rules | The queue charges six points for uncertainty. Even a bare completed journey without confirmation earned a pass. |
| Same fixture, HTTP form action | Technical section 78/88, rounded to 89 | A high rating can conceal a Critical failure. |
| Local HTTP form, short notice, no security headers | Combined 13, website section 33, older website indicator 67 | One scan produces three different numbers. Unmatched English phrases created failures. |

Rechecking the same two-page local HTTP fixture with model 3.0 earned 18/31 technical points (58/100). Three checks passed and two failed. Nine needed review, one was untested and one was excluded. The seven inventory rules earned nothing. The cleartext form failed the gate. Evidence readiness requested a profile.

The engine also computed a separate obligation-weighted percentage. A site-wide dismissal could clear other pages and future runs. The PDF missed decisions and the trend could mix scopes.

## Product research

Public vendor documentation checked 18 December 2026. These describe product behaviour. They supply no legal mappings.

| Reference | What informs the design | Limit or trade-off |
|---|---|---|
| [Purview Compliance Manager](https://learn.microsoft.com/en-us/purview/compliance-manager-scoring) | Weight actions by impact and count a shared action once. Microsoft distinguishes preventive, detective and corrective actions. | Use our own documented risk tiers. Blending paperwork with a crawl obscures both. |
| [Microsoft Secure Score](https://learn.microsoft.com/en-us/defender-xdr/microsoft-secure-score-improvement-actions) | Show outstanding points, partial progress and history. Accepted risk earns zero. | Microsoft can award points for third-party or alternate mitigation. Here an assertion alone cannot earn full credit. |
| [SonarQube ratings](https://docs.sonarsource.com/sonarqube-server/2025.1/user-guide/code-metrics/metrics-definition) and [quality gates](https://docs.sonarsource.com/sonarqube-cloud/standards/managing-quality-gates/introduction-to-quality-gates) | A severe vulnerability can determine a security grade. Hotspot review and new-code gates are distinct. | Keep one visible percentage per dimension. Cap the label and block releases independently of arithmetic. |
| [Lighthouse](https://developer.chrome.com/docs/lighthouse/accessibility/scoring) | Impact-weighted binary audits with manual items outside the automated score. | Across several pages, one failing instance loses the rule once. Large sites cannot farm points. |
| [Vanta](https://help.vanta.com/en/articles/11345369-framework-details-page) and [Drata](https://help.drata.com/en/articles/13765790-framework-readiness) | Separate evidence completion from passing controls. Count in-scope controls and show missing approvals. | Show counts alongside weighted scores so a tiny sample is visible. |
| [OneTrust](https://my.onetrust.com/s/article/UUID-49bd8301-a150-6107-7409-de3297816efa), [Cookiebot](https://support.cookiebot.com/hc/en-us/articles/5007079527580-Understanding-the-scan-report), [Securiti](https://securiti.ai/privacy-center/third-party-tracking-consent/) | Identify technologies and categories, show the observed provider and timing. | Inventory alone earns nothing and cannot establish the legal basis. |
| [Resume Worded](https://help.resumeworded.com/article/33-how-is-my-score-calculated) | Weighted checks with specific feedback on each check. | Publish exact raw point recovery. A rescan may change eligibility, so never promise a percentage increase. |

## Contract

1. **Technical checks.** One rule, one weight across all instances. Blocker and Critical 10, Major 6, Minor 3. Confirmed failures earn zero. A fix earns the normal passing weight. For example, WEB-SEC-001 escalates to 10 points at risk for a cleartext form submission. Securing the form earns 6 points and removes the 4-point escalation from the denominator. All required instances must pass with evidence for full credit. Errors, unavailable checks, review, exclusions and inventory are visible outside the denominator. A scanner must record the work it performed. Heuristic code and schema signals require review. A missing keyword or a clean keyword search cannot establish a control.
2. **Evidence readiness.** Count only applicable manual duties, including upcoming ones for planning. Each duty in the pack has a rationale. Direct prevention of serious harm and urgent response earn up to 10, operational controls 6, supporting governance 4. Accepted current documents or system proof earn full credit. A live attestation earns half, visibly distinct from proof. Risk acceptance, expired, rejected and pending documents earn zero. Unknown duties prompt for profile answers. Excluded duties remain traceable. A profile answer cannot hide a direct technical observation.
3. **Two independent denominators.** Round 100 × earned / available to the nearest integer (ties to even). Empty means unscored. Incomplete runs withhold both scores. Strong starts at 80 and Fair at 60. A confirmed Critical or Blocker caps the technical label at Needs work without falsifying the fraction. No combined or cross-target average.
4. **Release gate.** Fail on any active confirmed Critical or Blocker, or a newly observed confirmed Major on a comparable rescan. Otherwise pass for the tested scope. Incomplete or unscored runs have no gate verdict. Reviews never silently block or pass a check. CLI supports a configurable threshold. Changes to profile or documents cannot turn a technical gate green.
5. **Decisions.** Restrict to finding.not_issue. Bind each decision to one scan, rule, page, component and journey. Record an auditable reason and allow withdrawal. Confirmation creates an effective failure. Dismissal removes that observation without giving pass credit. Keep original observations immutable. Ignore old site-wide decisions. The separate privileged repository/database rule exclusion remains explicit and carries no pass credit. Do not persist arbitrary reviewer text in the scoring ledger.
6. **Comparability.** Compare as-scanned technical snapshots with matching model, rule pack, targets, inspected pages, settings, dictionary, checked resource scope and eligible rule IDs. A changed scope, missing baseline metadata or incomplete result shows “Not comparable”. Never label a missing page as fixed. No evidence trend from the current profile applied retroactively.
7. **Worked example.** The clean fixture earns 84/84 technical points (100/100, 17 checks) and has 7 inventory rules. A blank profile shows “Complete profile” for evidence, with 27 pending applicability decisions. An applicable 10-point duty with an attestation and an applicable 6-point duty awaiting a document earn 5/16 (31/100). Neither changes the technical result.

Only the bundled [Act](../rulepack/legal/act.pdf) and [Rules](../rulepack/legal/rules.pdf) inform clause mapping. Section 6(1) says “with a clear affirmative action”. Rule 3(b)(i) requires “an itemised description of such personal data”. A preselected box is observable. Silence in a phrase search requires human interpretation. Weights, gates and severity are product policy subject to review. No score certifies compliance.

## Rollout

Use a branch above PR #2. Retain historical SQLite columns and records for rollback. Suppress stale grades and request a fresh scan when a report predates the model. See the outcome contract and per-rule rationale in the rule pack. Keep individual observations local, redacted and traceable by ID and clause.

## Retained from the simple-scoring contract

### Two kinds of scan

When you paste a link, the app asks one question:

> **Is this your organisation's website?**
> ( ) No, just check it   (default)
> ( ) Yes, it's ours

| | **Just check it** | **It's ours** |
|
### Roles

| Role | Just check any website | Scan our sources | Sees |
|