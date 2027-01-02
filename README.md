---
title: DPDP Guard
emoji: 🛡️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 8000
pinned: false
short_description: DPDP Act readiness scanner for websites, code and databases
---

# DPDP Guard

[![CI](https://github.com/namrathsridhar-pixel/dpdp-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/namrathsridhar-pixel/dpdp-guard/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%E2%80%933.13-blue.svg)](pyproject.toml)

DPDP Guard scans **websites, code repositories (GitHub, GitLab), databases and files** and checks what it finds against India's
**Digital Personal Data Protection Act, 2023** and the **DPDP Rules, 2025**. A real browser tests the consent banner,
the code is read structurally (never run), and databases are sampled read-only. Every result carries masked evidence,
the Act section and Rules clause with the Gazette text, and a fix. Your policies cover the duties a scan
cannot see, and your data register is compared with what the scans find. Everything runs on your own network.

> **Not legal advice and not a certification.** DPDP Guard reports technical indicators mapped to the Act and Rules.
> Mappings are text-verified against the bundled Gazette PDFs and still need review by privacy counsel.

![A database scan report: the verdict, issues to fix by severity, and the DPDP areas with the law and the fix](docs/assets/report.png)

## Features

- **Website:** consent journeys in clean Chromium sessions (before any choice, Reject, return visit, Accept,
  withdrawal, preferences), trackers and cookies, privacy notice analysis (HTML and PDF, Indian languages), forms.
- **Repository:** validated Aadhaar, PAN, card and phone values; personal data in logs; committed secrets (Gitleaks);
  weak hashing; consent, rights, grievance and erasure endpoints; data flows (field → log, third party, storage) for
  Python, JavaScript/TypeScript, Java, Go, PHP and C#; PR mode for changed files only.
- **Database:** read-only passes (catalogue, statistics, bounded sample, aggregate counts) on PostgreSQL,
  MySQL/MariaDB, SQL Server, Oracle and MongoDB; Indian identifiers recognised by checksum and format (Microsoft Presidio and Google's phone library,
  no AI model); a **Personal data** tab per table and column; data used after consent is withdrawn; rows kept past the
  declared retention period; children's data without parental consent. Counts only, never values.
- **Files:** a folder that the owner allows on the server, or uploaded files. Excel, CSV, JSON, text, log, PDF and Word files get the
  checks of a database, and a privacy notice in a PDF or Word file the checks of a notice; all others are counted and named as not read. Nothing is changed, and an upload is never written to
  a disk.
- **Live scans:** a progress page shows each stage, what is happening and the issues found so far.
- **Results:** the 10 DPDP areas, each Met, Not met, Needs review or Not checked, counted out of the areas that scan
  can test ("2 of the 4 areas this scan tests"); the issues to fix by severity; board PDF, findings CSV, JSON, SARIF and
  a signed evidence pack; a CI release gate. No score is shown.
- **Organisation source or external check:** tick **Owned by our organisation** in New scan (website, code or
  database) to add the target to Data sources. Organisation sources are compared with your data register and
  policies and count in **DPDP readiness**, the organisation-wide view of all 10 areas. Anything else is an **External
  check** on DPDP Act and Rules only, visible to whoever ran it.
- **Policies:** what you do that no scan can see, in five topics: requests and complaints, consent, security, breach, deleting.
  Three more topics (children and guardians, Significant Data Fiduciary, benefits of the State) open only when your profile
  says that they apply. Each asks for a fact: a date, a name or a document. With the scans, all 62 duties in the rule pack
  are asked or checked.
- **Data register, vendors and notices:** one entry for each thing you do with personal data (what, why, whose, why it is
  allowed, how long, who else gets it), one list of vendors, and each version of your privacy notice, read point by point.
- **DPDP controls:** every duty of a Data Fiduciary, with the Gazette text and how DPDP Guard checks it.
- **Demo scenarios:** a positive and a negative organisation (register, policies and a 340,000-row database) load
  from **Load demo data** on the Data register or Policies, and can be scanned straight away.
- **Accuracy you can check:** 843 different made-up cases, not real clients. In the Standard scan: 0 false alarms,
  163 of 172 planted problems found, 9 missed (each of them was shown as "Needs review", none as passed). Measured on
  2 January 2027 with rule pack 1.19.0. See [scanner accuracy](docs/dev/scanner-accuracy.md).

## Quick start

Python 3.11–3.13. Optional: [Gitleaks](https://github.com/gitleaks/gitleaks) on the `PATH` for secret scanning.

**Windows (PowerShell)**: one command updates, installs and starts the app with fresh demo data
(`-SkipWebsite` makes the reset take under a minute):

```bash
.\scripts\start-local.ps1 -Reset -SkipWebsite
```

**Linux or macOS**

```bash
python -m pip install -e .
```
```bash
python -m playwright install chromium
```
```bash
scripts/demo.sh --reset
```

Then open http://127.0.0.1:8000. The demo seeds a fictional online school with its systems, its records, requests of people and
some weeks of scans. For a large database with problems, open **Connect a system**, **Database** and press **Load demo database**.
The school keeps its records. The walk-through is in [docs/user/demo-script.md](docs/user/demo-script.md). Command-line scans:

```bash
dpdp-guard scan --repo . --url https://www.example.in --out dpdp-report
```

## Configuration

All settings are environment variables. None is required for a local trial.

| Variable | Default | What it does |
|---|---|---|
| `DPDP_DB` | `data/dpdp-guard.db` | The app's own SQLite store (history, register, policy). Never a scanned database |
| `DPDP_SECRET_KEY` | generated file next to `DPDP_DB` | Key that seals saved credentials (write-only) |
| `DPDP_SIGNING_KEY` | generated file next to `DPDP_DB` | Key that signs evidence packs |
| `DPDP_SINGLE_USER` | `1` | With no SSO or password: one Administrator with full access and no sign-in screen (`0` brings back local sign-in) |
| `DPDP_LOCAL_LOGIN` | `1` | Local sign-in screen when single-user mode is off and no SSO or password is set |
| `DPDP_ALLOWED_HOSTS` | (empty) | Without a sign-in the app answers only under an IP address, `localhost` or an internal name. List your own names here, separated by commas, if you open it as `https://dpdp.yourcompany.com` |
| `DPDP_READ_ALONE` | `1` | Code is read in a process of its own, with a time limit for each file, so that no file can hold up a scan (`0` switches it off) |
| `DPDP_DEMO_ROLES` | off | With local sign-in, offer each role instead of one "Full access" persona |
| `DPDP_PASSWORD` | unset | One shared password (HTTP Basic) for a small deployment |
| `DPDP_OIDC_ISSUER`, `DPDP_OIDC_CLIENT_ID`, `DPDP_OIDC_CLIENT_SECRET` | unset | Single sign-on (OIDC). Turns local sign-in off |
| `DPDP_OIDC_NAME` | `your organisation's SSO` | Label on the sign-in button |
| `DPDP_OIDC_ROLES_CLAIM` | by service | Where the service writes roles: `roles` for Microsoft, none for Google, else `realm_access.roles` |
| `DPDP_OIDC_DOMAIN` | unset | Google only, and needed there: the domain of your organisation. Several with commas |
| `DPDP_SCAN_MEMORY_MB`, `DPDP_SCAN_DISK_MB` | `4000`, `2000` | The most one scan may use. A scan that needs more is ended, and says so |
| `DPDP_SCAN_PROCESS` | `1` | Each scan runs in a process of its own. `0` runs it inside the app |
| `DPDP_PUBLIC_URL` | unset | The https address that people open. Needed behind a proxy |
| `DPDP_SESSION_SECRET` | random per start | Session cookie signing secret (set it in production) |
| `DPDP_SESSION_HTTPS_ONLY` | `1` | Send the session cookie over HTTPS only |
| `DPDP_DEMO_DATABASES` | on, off with a company sign-in | The two made-up databases on the Database tab. `0` hides them, `1` shows them always |
| `DPDP_DB_ALLOWED_HOSTS` | unset | Database hosts the web app may reach (comma-separated) |
| `DPDP_CODE_ALLOWED_HOSTS` | unset | Your own GitHub or GitLab servers (comma-separated). github.com and gitlab.com are always allowed |
| `DPDP_GITHUB_CLIENT_ID`, `DPDP_GITHUB_APP_SLUG`, `DPDP_GITLAB_CLIENT_ID` | unset | Sign in with GitHub or GitLab, see the [guide](docs/user/hosting.md#sign-in-with-github-or-gitlab). Unset: access tokens only |
| `DPDP_DB_MAX_TABLES` / `DPDP_DB_TIME_BUDGET` / `DPDP_DB_SAMPLE_ROWS` | `500` / `1800` s / `100` | Database scan limits (installation caps; modes cannot exceed them) |
| `DPDP_FILE_FOLDERS` | unset | Folders that the web app may scan: full paths, separated by `:` (on Windows by `;`). Unset: files can only be uploaded |
| `DPDP_MAX_UPLOAD_MB` | `100` | Largest upload of files for one scan, at most `400`. It stays in memory until the scan ends |
| `DPDP_MAX_PAGES` / `DPDP_WEB_PAGE_CAP` | `10` / dictionary | Website pages by default / at most |
| `DPDP_WEB_PAGE_TIMEOUT` / `DPDP_WEB_TIME_BUDGET` / `DPDP_WEB_OBSERVE_MS` | dictionary | Website timing limits |
| `DPDP_CHROMIUM_ARGS` | unset | Extra Chromium flags, separated by `\|\|` |
| `DPDP_MAX_REPO_MB` | `500` | Largest repository download |
| `DPDP_WORKERS` / `DPDP_RATE_PER_HOUR` / `DPDP_MAX_SCANS_PER_DAY` | `2` / `20` / `0` (no limit) | Scan concurrency and limits |
| `DPDP_REPO_WORKERS` | `0` (up to 4 cores) | Processes that read repository files (`1` switches parallel reading off) |
| `DPDP_SCHEDULES` | `0` | `1` runs daily or weekly rescans of saved sources |
| `DPDP_TICKET_WEBHOOK_URL` | unset | HTTPS webhook for breach-case tickets |
| `DPDP_SHOW_SCORE` / `DPDP_SHOW_PRODUCTS` / `DPDP_SHOW_LEARN` | `0` | Bring back the earlier score display, the Products page, or the learning pages |
| `DPDP_SHOW_USERS` | `1` with SSO, else `0` | The Users and access page |
| `DPDP_RULEPACK` | bundled | Path to an alternative rule pack |
| `DPDP_ROW_LOCATORS` | `1` | Primary keys of rows to fix (In-depth scans of an organisation's database only, never an external check), encrypted for 30 days. `0` turns it off and deletes what was kept |
| `DPDP_PAGE_PICTURES` | `1` | Masked pictures of public pages beside website findings, for the latest 3 scans of a website. `0` turns them off and deletes what was kept |
| `DPDP_SCAN_DB_URL` | unset | CLI only: database to scan when `--db` is not given |
| `DPDP_DEMO_SITE` / `DPDP_DEMO_PORT` | off / `8000` | Demo mode: serve the demo website and allow only that path on the app's own port |
| `DPDP_DEMO_PG_HOME` | found by itself | Demo mode only: folder of an installed PostgreSQL, used by "Load demo" on the Database tab to run its own private server |
| `DPDP_DEMO_PG_PASSWORD` | unset | Demo seed only: password for the Academy PostgreSQL saved connection (sealed, never printed) |
| `DPDP_ALLOW_PRIVATE` | off | **Tests only.** Lets the website scanner reach private addresses |

## Architecture

```mermaid
flowchart LR
  U[Person or CI] --> W[FastAPI app / CLI]
  W --> J[Scan jobs]
  J --> WS[Website scanner<br/>Playwright + Chromium]
  J --> RS[Repository scanner<br/>syntax trees, Gitleaks]
  J --> DS[Database scanner<br/>read-only, four passes]
  WS --> E[Rule engine<br/>rule pack: rules, obligations, citations]
  RS --> E
  DS --> E
  P[(Data register<br/>vendors, notices, policies)] --> E
  E --> S[10 areas, issues, release gate]
  S --> RD[DPDP readiness<br/>all organisation sources]
  S --> R[Reports: web, PDF, CSV, JSON, SARIF, evidence pack]
  S --> DB[(App store: SQLite)]
```

Only masked evidence leaves a scanner: never personal values, cookie values, credentials, query strings or page HTML.

## Documentation

- [Docs index](docs/index.md): user guide, demo script, scanner limits, developer docs, strategy and legal notes
- [Rule pack](docs/dev/rule-pack.md): how rules, obligations and citations work, and how to add a rule
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Code of conduct](CODE_OF_CONDUCT.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Licence and disclaimer

MIT, see [LICENSE](LICENSE). DPDP Guard reports technical indicators mapped to the DPDP Act, 2023 and DPDP Rules,
2025. It is not legal advice and it does not certify compliance. Penalty amounts are never shown.
