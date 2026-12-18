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

DPDP Guard scans a **GitHub repository** and/or a **live website** and maps what it finds to India's
**Digital Personal Data Protection Act, 2023** and **DPDP Rules, 2025**. It shows the result as a dashboard and
lets you download it as a PDF or JSON report.

> Indicators only. Not legal advice and not a certification of compliance. The obligation mapping is a draft pending legal review.

## What it checks
- **Obligation register:** 52 atomic Data Fiduciary obligations (`rulepack/obligations.yaml`).
  - 25 are checked automatically (code or website).
  - 27 are listed as a manual attestation checklist.
- **Code:**
  - Personal-data inventory
  - Real Aadhaar/PAN/card/mobile values (Verhoeff/Luhn validated)
  - Personal data in logs
  - Secrets (Gitleaks)
  - Weak hashing
  - Tracking/AI SDKs
  - Rights and consent-withdrawal endpoints
  - Retention, audit logging, log retention
  - Child data without age gate
- **Website:**
  - Trackers and cookies before consent
  - Consent banner and pre-ticked boxes
  - Privacy notice contents: data and purpose, withdrawal, rights, DPO, Data Protection Board
  - HTTPS and security headers
  - Forms collecting personal data

## Highlights
- **Product:**
  - Risk band, executive summary and "Fix these first"
  - Countdown to the 13 May 2027 deadline
  - Scan history and re-scan comparison
  - Review a single observation per scan. Only authorised reviewers can confirm, dismiss or withdraw it.
  - Legal-review status shown on every report
- **Website (V1, `specs/05-website-v1.md`):**
  - 24 rules, each with an outcome per page, form and journey: Passed, Failed, Needs Review, Not Tested, Error, Not Applicable or Informational. Every result shows what was expected, what was observed and the evidence
  - Inspects 10 pages by default (1 to 25, the start page included). It reports pages discovered, attempted, inspected, failed, omitted, excluded and blocked
  - Before-choice, Reject and Preferences journeys, each in its own clean browser session. The Accept journey runs only when approved
  - Each form's fields are compared with its notice and the linked privacy notice
  - Website, repository and database scans use the same versioned readiness model. Only complete scans receive scores.
  - Public HTTPS only: private, local, metadata and IPv6-internal destinations are refused, redirects stay on approved hosts, and query strings are never stored
- **Developer workflow:**
  - SARIF export
  - `--fail-on` quality gate
  - GitHub Action (`docs/examples/github-workflow.yml`)
- **Platform:**
  - SQLite storage (`DPDP_DB`) and worker pool (`DPDP_WORKERS`)
  - Optional password (`DPDP_PASSWORD`) and rate limit (`DPDP_RATE_PER_HOUR`)
  - Repo size limit (`DPDP_MAX_REPO_MB`); website page limit and timeouts (`DPDP_MAX_PAGES`, `DPDP_WEB_PAGE_CAP`, `DPDP_WEB_PAGE_TIMEOUT`, `DPDP_WEB_TIME_BUDGET`)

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

CI quality gate:
```bash
dpdp-guard scan --repo . --fail-on CRITICAL      # exit 1 on BLOCKER/CRITICAL findings, 2 if the scan is incomplete; writes report.sarif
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

The web app scans databases only on hosts an administrator lists in `DPDP_DB_ALLOWED_HOSTS` (comma-separated). Limits: `DPDP_DB_MAX_TABLES` (500), `DPDP_DB_TIME_BUDGET` seconds (600), `DPDP_DB_SAMPLE_ROWS` (100).

## Organisation profile, evidence and coverage

- **Organisation** (top bar): twelve questions decide which duties apply. A duty is *Not applicable* only through an answer, and the clause is quoted. Unanswered questions leave duties as *Applicability unknown*.
- **Evidence** (open any duty): upload a document, attest, or accept a risk. A DPO or Org admin accepts a document by ticking every item on its checklist.
- **Proof coverage** counts applicable duties with accepted proof (*Proved (system)* from scans or *Proved (document)*). *Attested* and *Risk accepted* never count as proof. Duties that start later are marked *Upcoming*.
- **CI gate** defaults to `--fail-on CRITICAL` and blocks on **Confirmed** findings (validated values, secret-scanner matches, behaviour seen in the browser). Add `--include-possible` for the old behaviour. An incomplete scan always exits 2.
- From the command line, pass answers with `--profile profile.yaml` (keys as in `rulepack/applicability.yaml`).

## Evidence packs, schedules and cases

- **Signed evidence pack:** Export → *Signed evidence pack*. Anyone can check it offline; get the public key separately from `/pack/public-key`:

```bash
dpdp-guard verify dpdp-guard-pack-<scan>.zip --public-key dpdp-guard.pem
```

  The signing key is created on first use next to the database (`signing-key.pem`, readable only by the app) or read from `DPDP_SIGNING_KEY`. Back it up.
- **Repeat a scan** daily, weekly or monthly from the report header. Set `DPDP_SCHEDULER=0` to turn the scheduler off.
- **Needs attention** on the home page (and `/alerts.json`) lists expiring evidence, documents awaiting review, new issues, lost scope and cases about to be due.
- **Cases** track grievances, rights requests, breaches and consent withdrawals with their legal clocks. Tickets go to `DPDP_TICKET_WEBHOOK_URL` only after approval.

## Scan types and scores

When you scan a website you choose **"Is this your organisation's website?"**

- **No, just check it** (default): any website. You get a **Compliance score** only. Only you see the result, and it never counts in the organisation's dashboard. Every role except Viewer can do this.
- **Yes, it's ours**: also shows the **Paperwork checklist** and counts in the dashboard. Admin and Engineering Manager can add new targets; others run registered sources.

**The score.** Each check is worth points by how serious it is: Critical 10, Major 6, Minor 3. Score = points earned ÷ points possible.

| Result | Points |
|---|---|
| Passed | Earned |
| To fix | 0 |
| To review | 0 until a Compliance Manager or Engineering Manager decides; "Not an issue" (with a reason, audited) earns the points |
| Not checked | Left out, but always shown. If more than a quarter could not run there is no score |
| Not applicable | Left out |

100 means nothing left to fix or review. Any open Critical issue keeps the label at **Needs work**. Good is 80+, Fair 60–79. A separate **Release check** fails while a Critical issue is open. The **Paperwork checklist** ("8 of 27 done") covers records no scan can see and never changes the score. Full rules: `specs/06-points.md`. The score is not legal advice or a certificate of compliance.

## Reading a report

Model 3.0 gives two independent results. A clean website can earn **100/100 Technical checks** while **Evidence readiness** asks you to complete the organisation profile.

| Result | What changes it |
|---|---|
| Technical checks | A conclusive pass earns the rule weight once. Blocker and Critical carry 10 points, Major 6 and Minor 3. A confirmed failure earns zero. Critical or Blocker failures cap the rating at Needs work. |
| Evidence readiness | Each applicable manual duty carries 10, 6 or 4 points according to its documented risk. A current attestation earns half and accepted proof earns full credit. Risk acceptance earns zero. Unknown or excluded duties cost nothing. |
| Release gate | Any confirmed Critical or Blocker fails the gate. A new confirmed Major also fails on a comparable dashboard rescan. Partial, failed or unscored runs have no gate verdict. |

Each result shows earned and available points. Select a check to see its observations, clause, impact and remediation. Review items, errors, inventory and untested checks stay outside the denominator. A reviewer can dismiss a single observation for this scan, without earning pass points. The next scan tests it again.

Only like-for-like scans show a technical score change. The comparison uses the original scan results. The current report includes subsequent decisions and current evidence. JSON schema `dpdp-guard-report/2.0` exposes `readiness.technical`, `readiness.evidence`, `readiness.gate`, `readiness.checks` and `readiness.manual`. The top-level `score` mirrors the technical value. The old website-only field is retired. Rescan historical reports to use the new model.

See [the scoring design, examples and vendor references](specs/06-points.md), [rule severity and outcomes](rulepack/rules.yaml) and [manual evidence weights](rulepack/obligations.yaml). These indicators support review and cannot establish legal compliance.

## Sign-in and roles (SSO)

Set these to require sign-in through Keycloak or any OpenID Connect provider (Entra ID, Okta, Google):

| Variable | Example |
|---|---|
| `DPDP_OIDC_ISSUER` | `https://sso.example.in/realms/dpdp` |
| `DPDP_OIDC_CLIENT_ID` / `DPDP_OIDC_CLIENT_SECRET` | from the provider |
| `DPDP_SESSION_SECRET` | 32+ random characters |
| `DPDP_OIDC_ROLES_CLAIM` | `realm_access.roles` (default) |

Your identity provider confirms **who** someone is; DPDP Guard decides **what they may do**. The first person to sign in becomes **Admin**. The Admin invites others under **Users** (top bar) and gives them one or more of five roles: **Admin, Compliance Manager, Engineering Manager, Contributor, Viewer**. Suspensions and role changes apply on the person's next click. Roles set in the provider (`dpdp_admin`, `dpdp_compliance_manager`, `dpdp_engineering_manager`, `dpdp_contributor`, `dpdp_viewer`, or the older names `org_admin`, `dpo`, `engineering_lead`, `security_lead`, `developer`, `website_owner`, `auditor`, `executive`) are used only the first time someone signs in without an invitation. Register websites, repositories and databases under **Sources** so people can scan them with approved settings; saved passwords are encrypted and can never be viewed again (keep the `secret-key` file with your database backup). The full permission matrix is in `specs/04-rbac.md` and `src/dpdp_guard/auth.py`.

Without these variables the app uses `DPDP_PASSWORD` (one shared login). If that is unset too, it runs in **local mode**: the sign-in page asks you to pick a role (Admin, Compliance Manager, Engineering Manager, Contributor or Viewer) so you can see exactly what each person would see. Local mode has no real sign-in and is for trying the product on your own machine only; set `DPDP_LOCAL_LOGIN=0` to skip the role picker (one user holding Admin, Compliance Manager and Engineering Manager). Every sign-in, scan, answer, exclusion, role change and evidence decision is in the **Audit log**.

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
