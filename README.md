---
title: DPDP Guard
emoji: 🛡️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 8000
pinned: false
short_description: DPDP Act 2023 readiness scanner for code and websites
---

# DPDP Guard

DPDP Guard scans **websites, GitHub repositories and databases** and checks what it finds against India's
**Digital Personal Data Protection Act, 2023** and the **DPDP Rules, 2025**. It also checks your declared policy
(data register, processors, retention, contacts, breach plan) against both the law and what the scans find.

> Indicators only. Not legal advice and not a certification of compliance. Mappings are text-verified against the
> bundled Gazette PDFs and still need privacy counsel's review.

## Try the demo (about 5 minutes)
```bash
pip install -e .
python -m playwright install chromium
DPDP_DEMO_SITE=1 DPDP_LOCAL_LOGIN=1 dpdp-guard demo seed --reset
DPDP_DEMO_SITE=1 DPDP_LOCAL_LOGIN=1 python -m uvicorn dpdp_guard.app:app   # http://127.0.0.1:8000
```
Windows PowerShell commands and a walk-through for each persona are in [`docs/user/demo-script.md`](docs/user/demo-script.md).

## What it checks (rule pack 1.10.0: 54 checks, 52 legal requirements)
The full map is in the app under **What we check**; accuracy per check is under **How we test**.

| Source | How | Examples |
|---|---|---|
| Website (28 checks) | A real Chromium browser runs consent journeys in clean sessions: before any choice, Reject, return visit, Accept (approved), withdrawal and preferences. It reads the privacy notice, in HTML or PDF | Trackers before consent; no Reject; pre-ticked boxes; withdrawal as easy as giving consent (Rule 3(c)(i)); notice contents (Rule 3); session recording on form pages; HTTPS |
| Repository (17 checks) | Reads every file in scope (shown as "N of M files"), the Python syntax tree for logging, Gitleaks for secrets. PR mode: `--changed-since origin/main` | Validated Aadhaar/PAN/card in code; personal data in logs; committed secrets; weak hashing; consent, rights, grievance and erasure endpoints; tracking SDKs; fix examples per language |
| Database (9 checks) | Four read-only passes: catalogue, statistics, bounded sample, aggregate counts. Statement and lock timeouts | Readable identifiers; identifiers in log and error tables; **data used after consent is withdrawn**; **rows kept past the declared retention**; identifiers you issue (Rule 14(5)); child data without a parental-consent link |
| Policy (POL-001..007, REG-001..003) | Your data register and policy profile | Undeclared data and processors; processors without contracts; grievance time over 90 days; no 72-hour breach report; children's data without verification |

## How results read
- **Verdict:** Compliant / Not compliant / Needs decision, for the areas checked.
- **Compliance score** 0–100 with a **grade A–E**. A Critical or Blocker failure caps the grade at C, and the reason
  is shown. Below 80% coverage the score is **Provisional**, with the range it can still move within. A 0 is never
  shown bare, and "How this score works" rebuilds the number from the stored scan.
- Ten **criteria** (notice, consent, security, retention, rights …), each with a status, a score and an **applies from** date.
- **Readiness** per product and for the organisation, and the trend across scans.
- Exports: board PDF (one page for the director, then the detail), findings CSV, JSON, SARIF, and a signed evidence pack.
- Words are defined once in the app's **Glossary**.

## Why not just ask an AI model?
It cannot run a browser to see trackers after "Reject"; it cannot read every file and table the same way twice;
it guesses at Aadhaar numbers instead of validating them; values would have to be pasted into a prompt; and it
cannot compare your register with your databases. DPDP Guard does all of this deterministically and on your network,
and publishes its own accuracy on the How we test page: a blind set of 132 cases in six new sectors (measured 20 Dec 2026: 0 false "Failed" results in 66, 0 problems missed in 66) next to the 440-case tuning set.

## Run locally
```bash
pip install -e .
playwright install chromium        # skip if Chromium is already available (set CHROMIUM_PATH)
# install gitleaks: https://github.com/gitleaks/gitleaks/releases
dpdp-guard web                     # http://127.0.0.1:8000
```

CLI:
```bash
dpdp-guard scan --repo https://github.com/org/repo --url https://www.example.in --out dpdp-report
```

Docker:
```bash
docker build -t dpdp-guard .
docker run -p 8000:8000 dpdp-guard
```

## Try it with the demo samples
```bash
dpdp-guard scan --repo demo/sample-app --out dpdp-report      # seeded code violations (see EXPECTED.md)
python -m http.server 8765 -d demo/sample-site &
DPDP_ALLOW_PRIVATE=1 dpdp-guard scan --url http://localhost:8765/ --out dpdp-report-site
python -m http.server 8766 -d demo/sample-site-banner &     # banner whose Reject is ignored
DPDP_ALLOW_PRIVATE=1 dpdp-guard scan --url http://localhost:8766/ --out dpdp-report-banner
```

CI release gate:
```bash
dpdp-guard scan --repo . --mode standard                       # exit 1 Fail, 2 insufficient evidence, 0 Pass; writes report.sarif and summary.md
dpdp-guard scan --repo . --changed-since origin/main           # pull requests: changed files only (docs/user/examples/github-pr-gate.yml)
```

## Scan a database

Use a **read-only** user, ideally on a replica. The scanner reads table and column names, row-count estimates and at most 100 values per column; it keeps only counts and masked examples.

```bash
dpdp-guard scan --db "postgresql://reader:password@db.internal:5432/shop" --no-pdf
```

MySQL/MariaDB (`mysql://...`) and SQLite files (`sqlite:///path/file.db`, command line only) also work. To try it offline:

```bash
python demo/sample-db/make_db.py
```

```bash
dpdp-guard scan --db "sqlite:///demo/sample-db/shop.sqlite" --no-pdf
```

Database policy from the command line (retention per category and the consent-to-processing link for DB-CON-001):
`--policy policy.yaml` with `retention_days: {EMAIL: 1095}` and `consent_links: [{consent_table, subject, withdrawn_at, processing_table, processing_time, purpose}]`.
In the app, retention comes from the data register and links are confirmed on the saved connection.

The web app scans databases only on hosts an administrator lists in `DPDP_DB_ALLOWED_HOSTS` (comma-separated). Limits: `DPDP_DB_MAX_TABLES` (500), `DPDP_DB_TIME_BUDGET` seconds (600), `DPDP_DB_SAMPLE_ROWS` (100).

## Organisation profile, evidence and coverage

- **Organisation** (top bar): twelve questions decide which duties apply. A duty is *Not applicable* only through an answer, and the clause is quoted. Unanswered questions leave duties as *Applicability unknown*.
- **Evidence** (open any duty): upload a document, attest, or accept a risk. A DPO or Org admin accepts a document by ticking every item on its checklist.
- **Proof coverage** counts applicable duties with accepted proof (*Proved (system)* from scans or *Proved (document)*). *Attested* and *Risk accepted* never count as proof. Duties that start later are marked *Upcoming*.
- **CI gate** defaults to `--fail-on CRITICAL` and blocks on **Confirmed** findings (validated values, secret-scanner matches, behaviour seen in the browser). Add `--include-possible` for the old behaviour. An incomplete scan always exits 2.
- From the command line, pass answers with `--profile profile.yaml` (keys as in `rulepack/applicability.yaml`).

## Evidence packs and cases

- **Signed evidence pack:** Export → *Signed evidence pack*. Anyone can check it offline; get the public key separately from `/pack/public-key`:

```bash
dpdp-guard verify dpdp-guard-pack-<scan>.zip --public-key dpdp-guard.pem
```

  The signing key is created on first use next to the database (`signing-key.pem`, readable only by the app) or read from `DPDP_SIGNING_KEY`. Back it up.
- **Needs attention** on the home page (and `/alerts.json`) lists expiring evidence, documents awaiting review, new issues, lost scope and cases about to be due.
- **Cases** track grievances, rights requests, breaches and consent withdrawals with their legal clocks. Tickets go to `DPDP_TICKET_WEBHOOK_URL` only after approval.

## Scan types, modes and the Compliance Score

- **Is this your organisation's website?** *No, just check it* (public check: only you and Admins see it, never counted in
  the overview) or *Yes, it's ours* (counts in the overview and adds the paperwork checklist).
- **How thorough?** Quick (screening, no rating or release decision), **Standard** (default) or Deep (expanded scope,
  explicit confirmation, own sources only). The form shows what will be read, skipped and kept before anything runs.
- Every scan is started by a person. Scheduled scanning is switched off.

Each report shows the **Compliance Score** (points earned by passed checks out of those available), **Assessment
Coverage** (checks with a conclusive pass or fail), the **Release Gate** (Fail, Insufficient evidence or Pass, with the
reason) and, separately, **Evidence Readiness** for paperwork. Reviews and untested checks stay outstanding; a review is
never a failure and a dismissal never earns points. Ratings appear only with at least 80% coverage. See
[specs/06-points.md](specs/06-points.md) for the full model and worked examples. Based on the checks in this
assessment. This is not a certification.

Command line: `dpdp-guard scan --url https://example.in --mode standard --out report` exits 1 when the gate fails,
2 for insufficient evidence or an incomplete scan, and 0 when it passes. `dpdp-guard validate-pack` checks the rule pack.

## Accuracy and performance benchmarks

Synthetic data only. See [docs/dev/scanner-accuracy.md](docs/dev/scanner-accuracy.md), [docs/dev/scanner-performance.md](docs/dev/scanner-performance.md) and [docs/user/scanner-limitations.md](docs/user/scanner-limitations.md).

```bash
python -m bench.accuracy --split all --modes quick,standard,deep
```

```bash
python -m bench.perf db --rows 100000,1000000 --modes quick,standard,deep
```

For the Academy dataset, download `Academy.db` from release v1.0.0 of `dpdp-guard-test-datasets` into a folder outside this repository, then run:

```bash
python -m bench.academy <path>/Academy.db <path>/remediation.sql
```

The original is only read; remediation runs on a temporary copy.

## Sign-in and roles (SSO)

Set these to require sign-in through Keycloak or any OpenID Connect provider (Entra ID, Okta, Google):

| Variable | Example |
|---|---|
| `DPDP_OIDC_ISSUER` | `https://sso.example.in/realms/dpdp` |
| `DPDP_OIDC_CLIENT_ID` / `DPDP_OIDC_CLIENT_SECRET` | from the provider |
| `DPDP_SESSION_SECRET` | 32+ random characters |
| `DPDP_OIDC_ROLES_CLAIM` | `realm_access.roles` (default) |

Your identity provider confirms **who** someone is; DPDP Guard decides **what they may do**. The first person to sign in becomes **Admin**. The Admin invites others under **Users** (top bar) and gives them one or more of five roles: **Admin, Compliance Manager, Engineering Manager, Contributor, Viewer**. Suspensions and role changes apply on the person's next click. Roles set in the provider (`dpdp_admin`, `dpdp_compliance_manager`, `dpdp_engineering_manager`, `dpdp_contributor`, `dpdp_viewer`, or the older names `org_admin`, `dpo`, `engineering_lead`, `security_lead`, `developer`, `website_owner`, `auditor`, `executive`) are used only the first time someone signs in without an invitation. Register websites, repositories and databases under **Sources** so people can scan them with approved settings; saved passwords are encrypted and can never be viewed again (keep the `secret-key` file with your database backup). The full permission matrix is in `specs/04-rbac.md` and `src/dpdp_guard/auth.py`.

Without OIDC, `DPDP_PASSWORD` enables a shared login. With neither configured, bind only to
localhost. Anyone who can reach local mode can select **Full access**. This combines the existing
Admin, Compliance Manager and Engineer grants. Independent review still requires distinct users.
Set `DPDP_DEMO_ROLES=1` to restore the multi-role picker or `DPDP_LOCAL_LOGIN=0` to bypass it.

## Scanner workspace

Select Website, GitHub repo (default branch) or Database. Standard is the default. In-depth requires
confirmation. For database metadata alone choose Schema only. A connection test checks the current
session, not all account permissions. Ad hoc secrets expire after 10 minutes in the local queue
and are consumed once. Reconnect after interruption. Saved sources use the existing credential vault.
Use separate fields or a supported URL without query parameters. Use only connections that satisfy
your environment's transport requirements.

A scan describes the inspected scope only. Sampled values are bounded to 4,096 characters for
recognition. Foreign keys to likely identity tables are inventory hints. Email, vehicle registration
and GSTIN sample indicators are inventory only. Missing sample matches cannot verify erasure.
Open a finding for source references and remediation. Organisation paperwork stays outside these views.

## Project layout (spec-driven)
| Path | Contents |
|---|---|
| `specs/` | Constitution, requirements, design, tasks. These are the source of truth: update them in the same PR as the code |
| `rulepack/` | Versioned DPDP layer: the obligations, the rules, and the detection dictionaries |
| `src/dpdp_guard/` | Scanners, the DPDP engine, the web app and the CLI |
| `demo/` | A sample app and a sample site with deliberately seeded issues |
| `tests/` | Validator tests and acceptance tests |

## Security notes
- Private-repo tokens are used only for `git clone`. They are never stored or shown.
- Clones are deleted after each scan.
- The web app refuses private and internal addresses unless `DPDP_ALLOW_PRIVATE=1` is set (local testing only). Destinations are checked just before each request; also apply an egress policy on scan workers, because DNS can change between the check and the connection.
- Website scans keep only minimum evidence: no page HTML, cookie values, query strings, field values or screenshots.
- Identifier values are masked in every output.
