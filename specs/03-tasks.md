# DPDP Guard — Tasks

## v1.0 demo
- [x] T1 Specs: requirements, design, tasks — all
- [x] T2 Obligation register (52) + rule catalogue + dictionaries — FR-4.1, FR-4.2
- [x] T3 Validators (Verhoeff, Luhn, PAN, mobile) + masking — FR-2.3, FR-5.3, AC-5
- [x] T4 Repo scanner incl. Gitleaks — FR-2
- [x] T5 Website scanner (Playwright) — FR-3
- [x] T6 DPDP engine: findings, obligation status, score — FR-4
- [x] T7 Web dashboard + PDF/JSON download — FR-1, FR-5
- [x] T8 CLI — FR-6
- [x] T9 Demo sample app + sample site + tests — AC-1…AC-5
- [x] T10 Dockerfile + THIRD_PARTY_NOTICES — NFR-2, NFR-3

## v1.0.1
- [x] T11 Notice best-practice checks: sharing, retention, security, cross-border, children (WEB-NOT-007..011) — FR-3.4a

## v1.1 hardening (from review)
- [x] T12 Risk band, executive summary, top fixes, countdown, mapping status — FR-11.1–11.4, 11.8
- [x] T13 SQLite storage, history, comparison, suppressions — FR-11.5–11.7
- [x] T14 Crawl, consent reject flow, banner/preference checks, Indian-language check — FR-12
- [x] T15 Multi-line logs, repo limits — FR-13
- [x] T16 Worker pool, basic auth, rate limit — FR-14
- [x] T17 SARIF, --fail-on gate, GitHub Action — FR-15
- [x] T18 UI: filters, progress, legend, responsive, a11y — FR-16
- [x] T19 docs/legal process — tracked item

## v1.2 agreed scope (requirements review)
- [x] T20 Website / GitHub / Both scan choice — US-1.3
- [x] T21 "Process obligations" wording (replaces "manual/organisational") — US-2.3, US-6.2
- [x] T22 Sitemap crawling — US-1.2
- [x] T23 Consent banners inside iframes (detect + reject flow) — US-5.1
- [x] T24 Obligation detail view: law → checks → evidence — US-2.4
- [x] T25 Gazette PDFs added to docs/legal; `quote` + `source` on all 52 obligations; reconciled (docs/legal/RECONCILIATION.md); rule pack 1.3.0

## v1.2 backlog (remaining)
- [ ] Store official gazette PDFs in `docs/legal/`, quote exact clause text per obligation; legal review
- [ ] Presidio (India recognisers) for value detection; Opengrep taint rules for real data flow
- [ ] Database scanning (Postgres/MySQL schema + sampling)
- [ ] Multi-page crawl, consent-banner interaction (accept/reject) and post-reject tracker check
- [ ] Hindi + other Eighth Schedule language phrases for notices
- [ ] Scan history (SQLite/Postgres), login with GitHub for private repos
- [ ] Deploy to Cloudflare Containers (Dockerfile ready)
- [ ] Cross-border (X1): flag data flows to non-India regions once the government notifies restrictions

## v1.2+
- [ ] GitHub Action / GitLab CI with quality gate, SARIF, PR comments
- [ ] SonarQube / DefectDojo export
- [ ] Data inventory export for DPO, rule-pack auto-update
