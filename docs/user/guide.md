# User guide

Detailed operation notes, moved from the README. Start with the [README](../../README.md) and the [docs index](../index.md).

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

## Scan types, modes and results

- **Is this your organisation's website?** *No, just check it* (public check: only you and Admins see it, never counted in
  the overview) or *Yes, it's ours* (counts in the overview and adds the paperwork checklist).
- **How thorough?** Quick (screening, within 45 seconds) or **In-depth** (the engine's standard mode, within 2
  minutes, for websites and code). Deep (expanded scope, explicit confirmation, own sources only) stays available
  through the API. When the time limit is reached, the report lists what was not reached and the run is Partial. The form shows what will be read, skipped and kept before anything runs.
- Every scan is started by a person. Scheduled scanning is switched off.

Each report shows **the 10 DPDP areas** in a fixed order. Each one is Met, Not met, Needs review, Partly checked, Not
checked, or Not covered by this scan type, with a one-line reason. Beside them: the **issues to fix** (critical, major,
minor), how many checks **gave a clear result** and how many need a person to review, and the **Release Gate** (Fail,
Insufficient evidence or Pass, with the reason). Reviews and untested checks stay outstanding; a review is never a
failure. No score, grade or points are shown. `DPDP_SHOW_SCORE=1` brings back the earlier score display, described in
[specs/06-points.md](specs/06-points.md). Based on the checks in this assessment. This is not a certification.

Database findings say what was found, where (database and table.column), how much (counts only) and why it did not
pass. The **Personal data found** table lists each type with its location and count. No value from a scanned database
is stored or shown.

**Data register and Policy profile** start empty. Fill them yourself, import a CSV or Excel file, or press **Load demo
data** to try the app with fictional values. It asks first and never replaces what you saved without a second
confirmation. Every save is in the audit log, and the policy keeps earlier versions.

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
