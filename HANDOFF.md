# DPDP Guard: handoff

- **Repository:** https://github.com/namrathsridhar-pixel/dpdp-guard
- **Working branch:** `feat/product-v2`, cut from `feat/criteria-report`. Not merged; nothing is pushed to `main`.
- **Brief:** `specs/09-product-v2-brief.md`. Research: `specs/10-research.md`. Plan: `specs/11-plan.md`.
- **Status:** see `docs/verification.md` for the pass/fail table against brief §13 and §14.
- **Owner's setup:** Windows PowerShell, portable PostgreSQL on port 55432 holding the Academy dataset.

## 1. What the product is

A scanner for websites, GitHub repositories and databases, checked against India's DPDP Act 2023 and DPDP Rules
2025. It also checks the organisation's declared policy (data register and policy profile) against both the law
and what the scans find. Every result carries evidence, the Act section and the Rules clause, and the fix. It never
claims certification, never shows penalty amounts and always keeps the disclaimer.

## 2. Run

```bash
python -m pip install -e .
```

```bash
python -m playwright install chromium
```

```bash
$env:DPDP_DEMO_SITE="1"; $env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; dpdp-guard demo seed --reset
```

```bash
$env:DPDP_DEMO_SITE="1"; $env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; python -m uvicorn dpdp_guard.app:app
```

Tests:

```bash
python -m pytest -q
```

Accuracy report (refresh after changing rules or the corpus; a test checks it is current):

```bash
python -m bench.accuracy --publish src/dpdp_guard/accuracy.json
```

## 3. Environment switches

| Variable | Effect |
|---|---|
| `DPDP_LOCAL_LOGIN=1` | Local sign-in; one "Full access" persona. `DPDP_DEMO_ROLES=1` offers each role instead |
| `DPDP_DEMO_SITE=1` | Serves the before/after demo website at `/demo-site/`, allows only that path on the app's own port (`DPDP_DEMO_PORT`, default 8000) through the private-address guard, and enables the seeded demo repository and SQLite sources |
| `DPDP_SCHEDULES=1` | Runs daily and weekly rescans of saved sources (off by default; the owner chose manual scans in iteration 1, so this is opt-in pending approval) |
| `DPDP_DB_ALLOWED_HOSTS` | Database hosts the web app may reach |
| `DPDP_ALLOW_PRIVATE=1` | Tests only |

## 4. What v2 added (on top of `feat/criteria-report`)

| Area | Change | Code |
|---|---|---|
| Database | DB-CON-001 use after consent withdrawn (Academy: 857 rows), DB-RET-002 retention against the register, DB-INV-002 issued identifiers (Rule 14(5)); error tables are logs; parental-consent link across tables | `scanners/database.py`, `policy.py` |
| Website | WEB-CON-007 withdrawal as easy as giving (Rule 3(c)(i)), WEB-CON-008 session recording on form pages, WEB-NOT-013 notice at collection, WEB-NOT-014 consent manager mention; own tracker database extended (no NC-licensed lists) | `scanners/website_rules.py`, `rulepack/dictionaries/website*.yaml` |
| Repository | Honest "N of M files scanned"; PR mode `--changed-since`; `summary.md` for a PR comment; fix examples per language | `scanners/repo.py`, `report.py`, `rulepack/fixes.yaml`, `docs/examples/github-pr-gate.yml` |
| Score | Grade A–E from the same score; never a bare 0; cap reason; Provisional range; "How this score works" drawer; criterion scores; applies-from dates | `points.explain`, `criteria.py`, `_verdict.html` |
| Vocabulary | One set of terms; glossary page; retired labels kept out by a test | `vocab.py`, `/glossary` |
| Coverage | Every legal requirement mapped to website / repository / database / documents; validator rejects a rule whose duties cite a Rule when it cites none | `coverage.py`, `/what-we-check`, `packcheck.py` |
| Accuracy | Tuning set 440 cases (8 sectors, seen during development): 0 false "Failed" in 127, 9 of 136 problems left to review. Blind set 132 cases (6 new sectors, committed before its single run on 20 Dec 2026): 0 false "Failed" in 66, 0 missed. Shown as counts with a 95% bound, never as "100%" | `bench/`, `/how-we-test` |
| Policy | Policy profile with history; POL-001..007; processors count for REG-003; CSV/Excel import; purpose suggestions; one-click Declare | `policy.py`, `register.py`, `/policy` |
| Sources | Owner, team, product, schedule, confirmed consent links, guided read-only setup SQL, diff since the last scan, trend | `diff.py`, `schedule.py`, `source.html` |
| Readiness | Products page: readiness per product and organisation, top risks, countdown | `products.py`, `/products` |
| UX | Home: readiness, three starts, what changed, onboarding checklist; report: top 3 actions; board PDF page; findings CSV | `index.html`, `_board.html` |
| Demo | `dpdp-guard demo seed`: Academy Learning Platform, people in every role, 2 products, 5 sources, policy, 3 real back-dated scans per demo source | `demo.py`, `demo_site/`, `docs/demo-script.md` |

## 5. Rules that must hold

- Never store or log personal values, cookie values, credentials, query strings, raw HTML or raw network bodies.
  Database passwords and tokens are write-only.
- Never claim certification or "100% compliant"; never show penalty amounts; keep the disclaimer.
- Tests use local fixtures only. No model identifiers in code, commits or PRs.
- Do not push to `main`, deploy or open PRs without the owner's approval.

## 6. Open items

See `docs/verification.md` (§3, "Not done"). In short: §14 verification on the owner's Windows machine has not been
run, because this cloud session could not reach it. Also: syntax-tree analysis for JS/TS, Java and Go (Python only
today); MongoDB and SQL Server scanning (SQL Server role SQL is provided, scanning is not); live streaming of findings
during a scan.
