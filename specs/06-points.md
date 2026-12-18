# 06 — Readiness points and the scan UI

Status: implemented on `feat/website-scan-v1` (follows 05-website-v1).

## Why
People did not understand a missing score ("Not graded") and could not see what to do next. A points score like a resume score makes progress visible: every fix, review decision and piece of manual evidence moves the number.

## Requirements
| ID | Requirement |
|---|---|
| PT-01 | Each check is worth points by severity: Critical/Blocker 10, Major 6, Minor 3; each applicable manual duty 4. Score = round(100 × earned / available). Levels: Strong ≥ 80, Fair ≥ 60, else Needs work. |
| PT-02 | Points are earned when: the check passed; a reviewer with `finding.not_issue` marked a failed or review website item **Not an issue** with a reason of at least 10 characters; a manual duty has an accepted document, an attestation, or is proved by the system. |
| PT-03 | Risk accepted earns 0. Not applicable duties leave the total. Evidence counts even while applicability is unanswered. |
| PT-04 | Not tested and error outcomes leave the total and are shown separately with their available points. A failed run has no score. |
| PT-05 | Website decisions are stored per site and rule (`web_decisions`), apply to later scans of that site, can be withdrawn, and every change is audited. No page content is stored with them. |
| PT-06 | The Score tab shows the score ring, sections, "Earn more points" sorted by points gained with inline actions limited to the user's permissions, "Not tested yet", "Points earned", and the change since the last scan. |
| PT-07 | The Manual checks tab groups duties by area with progress, filters and inline attest/upload forms. |
| PT-08 | The scan summary stored with each scan (`scans.summary`) carries the points for the dashboard. |
| PT-09 | Local mode (no SSO, no password, `DPDP_LOCAL_LOGIN` not `0`) shows a role picker; with SSO configured the sign-in page shows "Continue with SSO". |
| PT-10 | The score is not described as compliance, a certificate or a legal opinion. |

## Acceptance
Covered by `tests/test_points.py` (PT-01–PT-05, PT-09) and the existing website and RBAC suites.
