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

[![CI](https://github.com/namrathsridhar-pixel/dpdp-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/namrathsridhar-pixel/dpdp-guard/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![Python 3.11–3.13](https://img.shields.io/badge/python-3.11%E2%80%933.13-blue.svg)](pyproject.toml)

DPDP Guard scans **websites, GitHub repositories and databases** and checks what it finds against India's
**Digital Personal Data Protection Act, 2023** and the **DPDP Rules, 2025**. A real browser tests the consent banner,
the code is read structurally (never run), and databases are sampled read-only. Every result carries masked evidence,
the Act section and Rules clause with the Gazette text, and a fix. It also compares what your organisation declares
(data register and policy profile) with what the scans find. Everything runs on your own network.

> **Not legal advice and not a certification.** DPDP Guard reports technical indicators mapped to the Act and Rules.
> Mappings are text-verified against the bundled Gazette PDFs and still need review by privacy counsel.

![DPDP Guard overview: readiness, what changed, top risks and sources](docs/assets/overview.png)

## Features

- **Website:** consent journeys in clean Chromium sessions (before any choice, Reject, return visit, Accept,
  withdrawal, preferences), trackers and cookies, privacy notice analysis (HTML and PDF, Indian languages), forms.
- **Repository:** validated Aadhaar, PAN, card and phone values; personal data in logs; committed secrets (Gitleaks);
  weak hashing; consent, rights, grievance and erasure endpoints; data flows (field → log, third party, storage) for
  Python, JavaScript/TypeScript, Java and Go; PR mode for changed files only.
- **Database:** four read-only passes (catalogue, statistics, bounded sample, aggregate counts) on PostgreSQL and
  MySQL/MariaDB; data used after consent is withdrawn; rows kept past the declared retention period.
- **Results:** the 10 DPDP areas in a fixed order, each Met, Not met, Needs review, Partly checked, Not checked or Not
  covered by this scan type, with a reason; the issues to fix by severity; how many checks gave a clear result; trend
  and "what changed"; board PDF, findings CSV, JSON, SARIF and a signed evidence pack; a CI release gate. No score is
  shown (`DPDP_SHOW_SCORE=1` brings the old score display back). Database findings carry counts only, never values.
- **Time limits:** Quick finishes within 45 seconds and In-depth within 2 minutes, for websites and code.
- **Your sources or anyone's:** scans of your saved sources are compared with your data register and policy profile;
  any other site or repository is a Public check on DPDP rules only. Finished reports can be shared with Viewers.
- **Accuracy you can check:** per-rule results on a labelled tuning set and a blind set, on the **How we test** page.

## Quick start

Python 3.11–3.13. Optional: [Gitleaks](https://github.com/gitleaks/gitleaks) on the `PATH` for secret scanning.

**Windows (PowerShell)**

```bash
python -m pip install -e .
```
```bash
python -m playwright install chromium
```
```bash
.\scripts\demo.ps1 -Reset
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

Then open http://127.0.0.1:8000. The demo seeds a fictional organisation with sources and scan history. The Data
register and Policy profile start empty: press **Load demo data** on each page to fill them. The walk-through per
persona is in [docs/user/demo-script.md](docs/user/demo-script.md). Command-line scans:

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
| `DPDP_LOCAL_LOGIN` | `1` | Local sign-in screen when no SSO or password is set |
| `DPDP_DEMO_ROLES` | off | With local sign-in, offer each role instead of one "Full access" persona |
| `DPDP_PASSWORD` | unset | One shared password (HTTP Basic) for a small deployment |
| `DPDP_OIDC_ISSUER`, `DPDP_OIDC_CLIENT_ID`, `DPDP_OIDC_CLIENT_SECRET` | unset | Single sign-on (OIDC). Turns local sign-in off |
| `DPDP_OIDC_NAME` | `your organisation's SSO` | Label on the sign-in button |
| `DPDP_OIDC_ROLES_CLAIM` | `realm_access.roles` | Token claim that carries roles |
| `DPDP_SESSION_SECRET` | random per start | Session cookie signing secret (set it in production) |
| `DPDP_SESSION_HTTPS_ONLY` | `1` | Send the session cookie over HTTPS only |
| `DPDP_DB_ALLOWED_HOSTS` | unset | Database hosts the web app may reach (comma-separated) |
| `DPDP_DB_MAX_TABLES` / `DPDP_DB_TIME_BUDGET` / `DPDP_DB_SAMPLE_ROWS` | `500` / `600` s / `100` | Database scan limits (installation caps; modes cannot exceed them) |
| `DPDP_MAX_PAGES` / `DPDP_WEB_PAGE_CAP` | `10` / dictionary | Website pages by default / at most |
| `DPDP_WEB_PAGE_TIMEOUT` / `DPDP_WEB_TIME_BUDGET` / `DPDP_WEB_OBSERVE_MS` | dictionary | Website timing limits |
| `DPDP_CHROMIUM_ARGS` | unset | Extra Chromium flags, separated by `\|\|` |
| `DPDP_MAX_REPO_MB` | `500` | Largest repository download |
| `DPDP_WORKERS` / `DPDP_RATE_PER_HOUR` / `DPDP_MAX_SCANS_PER_DAY` | `2` / `20` / `0` (no limit) | Scan concurrency and limits |
| `DPDP_SCHEDULES` | `0` | `1` runs daily or weekly rescans of saved sources |
| `DPDP_TICKET_WEBHOOK_URL` | unset | HTTPS webhook for breach-case tickets |
| `DPDP_RULEPACK` | bundled | Path to an alternative rule pack |
| `DPDP_ROW_LOCATORS` | `1` | Primary keys of rows to fix (In-depth database scans), encrypted for 30 days. `0` turns it off and deletes what was kept |
| `DPDP_SCAN_DB_URL` | unset | CLI only: database to scan when `--db` is not given |
| `DPDP_DEMO_SITE` / `DPDP_DEMO_PORT` | off / `8000` | Demo mode: serve the demo website and allow only that path on the app's own port |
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
  P[(Data register<br/>policy profile)] --> E
  E --> S[10 areas, issues, release gate]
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
