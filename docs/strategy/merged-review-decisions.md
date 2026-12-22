# Merged review: the external AI review compared with our own analysis

Input: `DPDP-Guard-Review-and-Roadmap.md` (external AI review of v1.3, 17 Dec 2026), plus our own docs in `docs/strategy/`. Status: **adopted as the working plan** unless a decision below says otherwise.

## 1. Verification of the review's key claims (run locally on v1.3)

| Claim | Our check | Result |
|---|---|---|
| T1: an empty folder scores 100/100 LOW | `dpdp-guard scan --repo <empty dir>` | **Confirmed.** "100/100 (low risk): 3 of 3 automatically checked obligations pass", exit 0 |
| T2: a failed scan exits 0 | `scan --repo <missing> --fail-on CRITICAL` | **Confirmed.** "Repository scan failed…", exit 0 |
| T8: wrong page links | `cite()` against the PDF text | **Confirmed.** Rule 11 links to p.27 but is on p.28. s.10(2) links to p.8 but is on p.9. Rule 14(3) links to p.29; the rule starts there but sub-rule (3) is on p.30 |
| T6: a formatted mobile number in a log line is not masked in HTML/JSON/SARIF | Not re-run | Plausible from `repo.py:177–189` and `masking.py`; add a regression test |
| T10: the built wheel has no rule pack | Not re-run | Plausible (`pyproject.toml` has no package data); add a wheel smoke test |
| PIICatcher archived on 26 Jan 2026 | Their link | Accept: do not depend on it |

The review's findings are therefore credible. **The score problem is worse than our own analysis said:** an empty scan scores 100.

## 2. Adopt, adapt or reject

| # | Their recommendation | Decision | Note |
|---|---|---|---|
| 1 | Explicit run states. Exit 0 = complete and clean, 1 = finding, 2 = incomplete | **Adopt** | First fix |
| 2 | Minimise evidence before storage; one redaction allowlist for every output; screenshots off by default (changed 22 Dec 2026: masked pictures of public pages are on, kept outside the report; `DPDP_PAGE_PICTURES=0` turns them off) | **Adopt** | Security, part of the release gate |
| 3 | Egress and host allowlist for every request and redirect; reject symlinks that leave the scan root; scoped access | **Adopt** | Merges with our SSO plan (`ai-model-and-sso.md`) |
| 4 | Reproducible releases (rule pack inside the wheel, pinned tools, safe Action inputs) | **Adopt** | |
| 5 | Replace the risk grade with evidence counts | **Adopt** | Replaces our "Coverage + Health". Coverage = due applicable items with accepted proof ÷ all due applicable items. **No 0–100 risk score.** Penalty tier is used only to order the urgent queue, not as a weight (Schedule amounts are ceilings, not probabilities) |
| 6 | Keep suppressed, unresolved and fixed separate; a "fix" needs a successful comparable retest; commit-specific links | **Adopt** | |
| 7 | Version the legal mapping; exact clause spans; correct page links; Act commencement shown as "authority pending" | **Adopt** | Our register says Act duties follow Rule dates; fix that |
| 8 | Recalibrate all 41 rules: most become Info / "investigate", only confirmed findings block CI | **Adapt** | Add a **confidence** field: *Confirmed / Possible / Needs review*. Keep severity for priority. Only *Confirmed* findings at or above the threshold block CI. Their downgrades in Appendix B are applied as defaults, reviewed rule by rule |
| 9 | Replace manual tick boxes with persisted evidence requests (owner, scope, evidence, review, expiry), with a path that works without AI | **Adopt** | Matches our guided-onboarding plan |
| 10 | Correct claims and wording; disclaimer in every export, SARIF included | **Adopt** | Use their suggested wording |
| 11 | Assess per **actor, activity and event**; keep the 52 IDs as groups; add child keys (e.g. `D1.publication`) | **Adopt** | Changes our earlier suggestion of company-level first. The data model is per activity from the start; onboarding starts with one default activity |
| 12 | New register keys: SCOPE, GROUND, EXEMPT, STATE/RESEARCH, CHILD-EXCEPTION, CM, ORDERS, ACTOR | **Adopt** | A superset of our list (Rule 23 → ORDERS; s.6(5) → GROUND/CM) |
| 13 | Statuses: Proved (system), Proved (document), Attested, Failing, Not applicable, **Needs evidence** (default) | **Adopt** | Plus Upcoming, Applicability unknown and Date unverified, shown outside the due counts |
| 14 | Database: customer agent, metadata first, opt-in sampling of ≤100 values per approved column, no raw values leave, small counts suppressed, no AI-generated SQL, never auto-delete, "a sample miss proves nothing" | **Adopt** | Replaces our draft database design |
| 15 | AI contract: prompt files; passage ID, exact quote and offsets; "unknown" if unsupported; ignore instructions embedded in documents; human acceptance; log template hashes | **Adopt** | Same as our guardrails, more precise |
| 16 | Replay: freeze inputs, versions, scope and decisions; signed manifest; offline verifier | **Adopt** | Phase 5 |
| 17 | Positioning now: "DPDP-linked technical findings for developers". Pilot promise: "Trace a finding from the data use to the law, see what proof is missing, verify the fix on the next run" | **Adopt** | Remove the exclusivity claims in our brief A.2–A.5 |
| 18 | Competitor corrections: ComplyDP also does repo and store discovery with a local agent (not questionnaire-only); Vanta has custom frameworks; DPDP Compass is unconfirmed | **Adopt** | Correct our market notes |
| 19 | Reuse: keep the CLI, Playwright, validators, IDs and SARIF; pilot Presidio (MIT, has IN_AADHAAR/IN_PAN); study only PIICatcher (archived) and Privado Core (LGPL) | **Adopt** | |
| 20 | Pilot benchmark: synthetic shop, missing processor safeguard clause, withdrawn marketing purpose; same inputs for every tool | **Adopt** | Our proof of value before pricing |
| — | Not covered by them: onboarding questions, organisation policy as data, three rule layers, SSO and persona roles, "law is the floor" | **Keep ours** | `onboarding-and-org-policy.md`, `ai-model-and-sso.md`, `applicability-and-configuration.md` |
| — | Their recommended first buyer: Indian mid-market software teams with a privacy lead and CI; customer-hosted pilot first | **Recommend** | Product owner to confirm (decision 1) |

## 3. Merged roadmap (replaces Stage 4 of `specs/03-tasks.md`)

1. **Make results honest and safe.** Run states and exit codes. Evidence minimisation and redaction. Egress allowlist. Reproducible release. *Done when* the empty scan withholds a result, a failed scan exits 2, and no fixture value appears in any output.
2. **Correct the law and evidence model.** Per-activity requirement instances under the 52 IDs. New keys. Statuses with Needs evidence as the default. Evidence counts instead of the score. Versioned mapping with exact spans. Confidence per finding. Evidence requests for the 27 manual items. Corrected wording. *Done when* all 52 IDs resolve, the 27 have requests, and each of the 41 rules has positive, negative and incomplete fixtures.
3. **Onboarding, organisation policy and SSO.** The five-stage onboarding (applicability and policy values). Law-is-the-floor checks. Keycloak SSO with the persona roles. Audit log. *Done when* a new organisation can sign in with SSO, finish Stage 1–3, and see applicable versus not-applicable duties with reasons.
4. **Read-only database discovery.** Customer agent. PostgreSQL metadata, then sampling, then MySQL. Link one field from form to code to column to purpose. *Done when* the agent respects scope and budgets, nothing is written or exported raw, and precision and recall are published on fixtures.
5. **Guided evidence and documents (optional AI).** Start with G2/S6 contract review and N8 notices, then all 27. Use the prompt files and quote checks. *Done when* every manual ID has a path that works without AI, and bad quotes or injected instructions cannot earn credit.
6. **Verifiable packs and monitoring.** Signed manifest and verifier. Scheduled scans. Expiry and drift alerts.
7. **Cases and clocks.** Rights requests. 90-day grievance clock. Breach notices (immediate, then the 72-hour report). Processor stop receipts. Integrate with ticketing.
8. **Pilot, pricing and hosting.** Run the benchmark. Customer-hosted pilot first. Clear the product name.

Counsel review of the mapping runs in parallel; it is needed before any "approved" claim.

## 4. Decisions for the product owner (merged list)

| # | Question | Recommended |
|---|---|---|
| 1 | First buyer | Indian mid-market software teams with a privacy lead and CI |
| 2 | Deployment first | Customer-hosted pilot with a local agent |
| 3 | Scoring | Evidence counts and coverage only; no 0–100 risk score |
| 4 | What blocks CI | Incomplete required scans and *Confirmed* high-impact findings |
| 5 | Database | PostgreSQL then MySQL; metadata by default; sampling opt-in |
| 6 | AI | **Decided: no AI model.** Everything runs on rules, validators, templates and human review. Revisit only after the pilot |
| 7 | Cases | Own the clocks and evidence; integrate ticketing and delivery |
| 8 | Sign-off | Counsel reviews the method; customer owners sign the facts |
| 9 | Identity | Keycloak SSO, persona roles (8, including Security lead and Auditor) |
| 10 | Name | Shortlist and clear a new name before launch |
