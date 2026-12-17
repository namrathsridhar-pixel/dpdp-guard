# DPDP Guard v1.0 — Design

## 1. Architecture

```
 Browser ──► FastAPI web app ──► Scan job (background thread, in-memory store)
                                   │
              ┌────────────────────┴─────────────────────┐
     Repo scanner                                   Website scanner
     • git shallow clone                            • Playwright/Chromium (OSS)
     • Gitleaks (OSS) → secrets                     • network log vs tracker list
     • dictionary + validators → PII inventory      • consent banner / pre-ticked boxes
     • pattern checks → logs, hashing, SDKs,        • privacy notice phrase checks
       rights endpoints, retention, consent…        • HTTPS + security headers
              └────────────────────┬─────────────────────┘
                          Signals (rule_id + evidence)
                                   │
                 DPDP layer: rules.yaml + obligations.yaml
                 → findings with clause refs, obligation status, score
                                   │
              Dashboard (Jinja2 HTML) · JSON · PDF (Chromium print)
```

## 2. Decisions
| # | Decision | Reason |
|---|---|---|
| D1 | Python 3.12 + FastAPI + Jinja2 | Fast to build, single process |
| D2 | Reuse **Gitleaks** for secrets, **Playwright/Chromium** for websites and PDF | Mature OSS, permissive licences |
| D3 | v1.0 uses our own dictionary + validators instead of Presidio/Semgrep | Same-day demo; Presidio (MIT) and Opengrep (LGPL) slot into the same signal interface in v1.1 |
| D4 | Our own curated tracker list | Avoids GPL/NC licence questions of third-party lists for now |
| D5 | Scanners emit **signals**; only the DPDP layer knows about clauses | Swap detectors without touching legal mapping |
| D6 | No persistence; results kept in memory | Demo scope |

## 3. Data model
```
Signal:     rule_id, evidence{file,line|url, snippet(masked)}, extra{}
Finding:    rule_id, title, severity, dpdp_ref[], obligations[], rationale, remediation, evidence
Obligation: id, theme, ref, summary, check, status(PASS|FAIL|NOT_EVALUATED|MANUAL), findings[]
Report:     meta{target, scanned_at, rulepack_version, tool_version}, score, findings[],
            obligations[], inventory{pii_fields[], trackers[], cookies[], forms[], sdks[]}, errors[]
```

## 4. Rule evaluation
- Each rule has `target: repo|website`. If a target was scanned, all its rules are **evaluated**; a rule with no signals passes.
- Obligation status: any linked evaluated rule failed → FAIL; at least one linked rule evaluated and none failed → PASS; check type `manual` → MANUAL; otherwise NOT_EVALUATED.
- Some rules are **conditional** (e.g. child-data age gate only if child fields exist); the scanner simply emits no signal when the condition does not apply.
- Score: weights BLOCKER 10, CRITICAL 8, MAJOR 5, MINOR 2, INFO 0. Obligation weight = max weight of its rules. Score = Σ weight(PASS) / Σ weight(PASS+FAIL) × 100.

## 5. Security
- Token passed only to `git clone` via URL; scrubbed from any error text; never logged/stored.
- Clone dir deleted in `finally`.
- Masking helper is the only way evidence snippets enter a report.
- Website scan: navigation timeout 30 s, no form submission, no clicks.

## 6. Layout
```
specs/                  constitution, requirements, design, tasks
rulepack/               obligations.yaml, rules.yaml, dictionaries/*.yaml, VERSION
src/dpdp_guard/         app.py, cli.py, engine.py, validators.py, masking.py, report.py
  scanners/             repo.py, website.py
  templates/            index.html, scan.html, report.html
demo/                   sample-app (seeded violations), sample-site
tests/
Dockerfile, THIRD_PARTY_NOTICES.md
```

## 7. Deployment
Docker image runs `uvicorn`. Hosting target after the demo: Cloudflare Containers (Workers Paid) or any container host; Cloudflare Pages alone is not enough (needs git + Chromium).
