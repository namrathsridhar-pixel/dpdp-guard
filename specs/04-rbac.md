# RBAC — implementation record

Source: *DPDP Guard — Role-Based Access Control (RBAC), Product requirements MVP v1.1, 18 December 2026*.
Decisions agreed 18 Dec 2026: (1) five roles replace the eight persona roles, old names map automatically;
(2) database credentials will be stored encrypted and write-only in phase 2 (BR-12);
(3) every record carries `org_id` now, multi-organisation UI in phase 5.

## Phases
| Phase | Scope | AC | Status |
|---|---|---|---|
| 1 | Five roles, one policy (`auth.can`), members, grants with scope, invitations, last-Admin and self-change guards, immediate revocation, `org_id` on every table | 01, 02, 04, 12, 14 (sessions), 18 | ☑ |
| 2 | Data sources with settings versions, encrypted write-only DB credentials, source-scoped grants, Run / Rescan / Retry with parent run, duplicate guard, usage limits, all-or-nothing multi-target check, revalidation when a queued or scheduled scan starts | 03, 05, 07, 08, 09, 13, 14 (queued jobs), 19 | ☐ |
| 3 | Issues and assignments, states Open → … → Resolved / Reopened, technical verification, compliance closure, exclusion vs exception with expiry, independent review for every approval | 06, 10, 11, 17 | ☐ |
| 4 | Role dashboards (merged for multi-role), report release to Viewers, export permissions per report type | 16, 20 | ☐ |
| 5 | Several organisations, isolation through URLs, filters and downloads | 15 | ☐ |

## Role mapping from v1.9
org_admin → Admin · dpo → Compliance Manager · engineering_lead, security_lead → Engineering Manager ·
developer, website_owner → Contributor · auditor, executive → Viewer.
Consequences: executives can no longer accept risk; auditors can no longer download the signed pack (external auditor accounts are deferred by the spec).

## Phase 1 permission policy (features that exist today)
| Permission | Admin | Compliance Mgr | Engineering Mgr | Contributor | Viewer |
|---|---|---|---|---|---|
| Run scans (website, repo, database) | ✓ | ✓ | ✓ | ✓ | — |
| Schedule scans | ✓ | — | ✓ | — | — |
| Allowed database hosts | ✓ | — | ✓ | — | — |
| Applicability profile | — | ✓ | — | — | — |
| Exclude / not-an-issue | — | ✓ | ✓ | — | — |
| Submit evidence | — | ✓ | ✓ | ✓ | — |
| Attest | — | ✓ | ✓ | — | — |
| Review evidence, accept risk, manage cases | — | ✓ | — | — | — |
| PDF report | ✓ | ✓ | ✓ | — | — |
| JSON / SARIF | — | — | ✓ | — | — |
| Signed evidence pack | ✓ | ✓ | — | — | — |
| Audit log | ✓ | ✓ | — | — | — |
| Users and access | ✓ | — | — | — | — |

Contributor actions limited to *assigned* work arrive with assignments in phase 3; until then a Contributor cannot exclude findings.

## How sign-in works (OIDC)
1. The provider verifies the person. The session stores only the member id.
2. Every request re-reads the member and active grants; suspended or removed members are signed out (BR-13, BR-14).
3. New identities: first person in an empty organisation → Admin (BR-01); else a pending, unexpired invitation for the e-mail; else roles from the provider token (legacy names mapped); else refused.
4. Business rules enforced in `storage.py` under one lock: last active Admin cannot be removed, suspended or demoted (BR-03); nobody changes their own roles or status (BR-07).

## Not yet (phase 1)
- Invitation e-mails are not sent; the Admin tells the person to sign in.
- Basic and Open modes have one shared identity, so independent review cannot be enforced there.
- Grant scopes `source` and `assignment` are stored but not evaluated until phases 2 and 3.
- Queries are not yet filtered by `org_id` (single organisation per install until phase 5).

## Migration and rollback
- Migration is automatic on start: new tables (`orgs`, `users`, `grants`, `invitations`) and an `org_id` column (default `default`) on existing tables. Existing scans, evidence and audit records stay readable.
- Existing OIDC users keep access: their provider roles are mapped on first sign-in after the upgrade.
- Rollback: v1.9 ignores the new tables and column; restore the previous build. Back up `dpdp-guard.db` first.

## Tests
`tests/test_rbac.py`: AC-01, AC-02, AC-04, AC-12, AC-14, AC-18 and the legacy mapping.
