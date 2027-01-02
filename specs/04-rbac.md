# RBAC — implementation record

## Three roles (1 January 2027)
This part wins over the older parts below.

| Role | What they do |
|---|---|
| **Admin** (`admin`) | Sets it up: people, systems, passwords, allowed servers. Judges no issue and accepts no repair |
| **Privacy officer** (`compliance_manager`, before: Compliance Manager) | Decides: records, issues, requests, breaches. Accepts a repair or a risk |
| **Team member** (`team_member`, new) | Repairs. Sees the systems that an Admin shared and the single issues given to them. May run quick checks |

- **Older roles** Engineer, Contributor and Viewer stay for the people who have them and are offered to nobody new. The table of rights before
  this change is in `tests/integration/test_three_roles.py`: nobody gets more by the update.
- **A right over a system holds only for a system that the person may see** (`auth.can_source`). Before, a Contributor could start a scan of a
  system that was not shared with them.
- **Same person** is asked by the ID (`issues.same_person`). An older entry has only a name: then the same name counts as the same person.
  With one single person the work goes on, and the page says "Not checked by a second person".
- **Last day** of a person: after it the access ends at the next click. Never for oneself, and never for the last Admin.
- **Sign-in of the company** (`signin.py`): Microsoft with one fixed organisation, Google with named domains, others over OpenID Connect. The
  server does not start with a setting that lets strangers in. Known by the ID of the service, never by an address. The first Admin enters
  the setup code from the log.
- **Audit log** (`auditlog.py`): numbered, sealed, one save with the change.
- Not built yet: sign-in with e-mail and password, and a page to set up the sign-in of the company. Today that is done in the settings of the
  server.

> **Status:** Implemented · **Created:** 2026-12-18 · **Last updated:** 2026-12-20  
> Implementation record.  
> Since v3 an installation without sign-in has one Administrator with full access (12-v5.md §6); the roles below apply with SSO.

Source: *DPDP Guard — Role-Based Access Control (RBAC), Product requirements MVP v1.1, 18 December 2026*.
Decisions agreed 18 Dec 2026: (1) five roles replace the eight persona roles, old names map automatically;
(2) database credentials will be stored encrypted and write-only in phase 2 (BR-12);
(3) every record carries `org_id` now, multi-organisation UI in phase 5.

## Phases
| Phase | Scope | AC | Status |
|---|---|---|---|
| 1 | Five roles, one policy (`auth.can`), members, grants with scope, invitations, last-Admin and self-change guards, immediate revocation, `org_id` on every table | 01, 02, 04, 12, 14 (sessions), 18 | ☑ |
| 2 | Data sources with settings versions, encrypted write-only DB credentials, source-scoped grants, Run / Rescan / Retry with parent run, duplicate guard, usage limits, all-or-nothing multi-target check, revalidation when a queued or scheduled scan starts | 03, 05, 07, 08, 09, 13, 14 (queued jobs), 19 | ☑ |
| 3 | Issues and assignments, states Open → … → Resolved / Reopened, technical verification, compliance closure, exclusion vs exception with expiry, independent review for every approval | 06, 10, 11, 17 | ☐ |
| 4 | Role dashboards (merged for multi-role), report release to Viewers, export permissions per report type | 16, 20 | ◐ release to Viewers built (below) |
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

## Phase 2 additions
| Permission | Admin | Compliance Mgr | Engineering Mgr | Contributor | Viewer |
|---|---|---|---|---|---|
| See all data sources | ✓ | ✓ | ✓ | granted only | — |
| Register, edit, disable sources; free-form scans of new targets | ✓ | — | ✓ | — | — |
| Set or rotate saved credentials (write-only) | ✓ | — | — | — | — |
| Give a member a role on one source | ✓ | — | — | — | — |
| Run / Rescan / Retry a source | ✓ | ✓ | ✓ | granted | — |

- **Sources** (`/sources`): website, repository or database, with settings versions (`source_versions`). Every run records source, settings version, run kind (run, rescan, retry, scheduled), parent run, initiator and timestamps (BR-25).
- **Credentials**: encrypted with Fernet (`vault.py`), key in `DPDP_SECRET_KEY` or `secret-key` (mode 600) next to the database. Decrypted only inside the scan worker; never shown, logged or exported. Back up the key with the database.
- **Run checks**, in order, before any job is created: every selected source authorised and enabled (all-or-nothing, AC-08), database password present, duplicate guard (a running scan for the same source is reused), organisation limit `DPDP_MAX_SCANS_PER_DAY` (0 = none). The worker checks the initiator's authority again when the job starts; scheduled runs use the schedule owner's current authority.
- Contributors and Compliance Managers see a list of their runnable sources instead of the free-form form (BR-23). Database scans with a typed password cannot be rescanned (nothing is kept); register the database as a source instead.
- Scheduled database scans now work, because the credential is saved.

## Phase 4, part: release to Viewers (owner decision, 20 Dec 2026)
| Permission | Admin | Compliance Mgr | Engineering Mgr | Contributor | Viewer |
|---|---|---|---|---|---|
| Share a finished organisation report with viewers (`scan.share`) | ✓ | ✓ | — | — | — |
| See a report shared with viewers, read-only | ✓ | ✓ | ✓ | as before | ✓ |

- Off by default on every report; `POST /scan/{id}/share` turns it on or off and writes `scan.shared` or
  `scan.unshared` to the audit log. Only finished organisation scans: a public check stays visible only to whoever
  ran it. `auth.is_shared` and `auth.can_view_scan` are the one check, so pages, exports and the home table agree.
- A Viewer still has no permissions: no Rescan, Export, Share, review or resolution control, and each such request
  answers 403. Unshared reports answer 404.
- Tests: `tests/test_sharing.py`, `tests/test_demo_seed.py`.

## Not yet (phase 1)
- Invitation e-mails are not sent; the Admin tells the person to sign in.
- Basic and Open modes have one shared identity, so independent review cannot be enforced there.
- Assignment-scoped grants are stored but not evaluated until phase 3. Scan results and reports are not yet filtered per source for Contributors (phase 4 dashboards).
- Queries are not yet filtered by `org_id` (single organisation per install until phase 5).

## Migration and rollback
- Migration is automatic on start: new tables (`orgs`, `users`, `grants`, `invitations`) and an `org_id` column (default `default`) on existing tables. Existing scans, evidence and audit records stay readable.
- Existing OIDC users keep access: their provider roles are mapped on first sign-in after the upgrade.
- Rollback: v1.9 ignores the new tables and column; restore the previous build. Back up `dpdp-guard.db` first.

## Tests
`tests/test_rbac.py`: AC-01, AC-02, AC-04, AC-12, AC-14, AC-18 and the legacy mapping.
`tests/test_rbac2.py`: AC-03, AC-05, AC-07, AC-08, AC-09, AC-13, AC-14 (queued jobs), AC-19 (credential handling).

## Finding decisions in model 3.0

Only `finding.not_issue` can confirm, dismiss or withdraw an individual observation. The server matches the organisation, scan, rule and instance against the stored report. Structured reasons prevent reviewer notes from introducing personal data into the scoring ledger. Every change is audited. Site-wide website suppression endpoints are disabled. Only `evidence.review` can accept a document and the server checks the exact checklist item IDs.

Local demo default (V1): only Full access can sign in locally. It uses the existing single-user grants.
DPDP_DEMO_ROLES=1 restores the limited role simulation. Sessions must be reselected on mode changes.
