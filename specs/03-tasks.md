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

## v1.1 backlog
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
