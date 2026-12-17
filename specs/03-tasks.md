# DPDP Guard — Tasks (rule pack 1.3.0, app 1.3.0)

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

## v1.3 (feedback after first real use)
- [x] T26 Reject wrong link types in each field (browser + server) — US-1.3
- [x] T27 Progress shows only the chosen targets' steps, finer steps, elapsed timer — US-1.4
- [x] T28 Rules aligned to gazette: 1-year minimum retention in erasure fix, 90-day grievance period, language check advisory — US-4.3, US-5.2
- [x] T29 Readable clause labels linked to the gazette PDF page; clickable GitHub file:line / page URL — US-2.3, US-3.1
- [x] T30 UI redesign: design system, shared layout, tabbed report per persona, grouped issues, obligation page — US-2.5, NFR accessibility
- [x] T31 Specs (requirements, design, tasks) brought in line with v1.3
- [x] T32 WEB-CON-001 evidence points to the scanned page (tracker host in the snippet)
- [x] T33 Design: scan scope and detection details documented (§4a)

## Open — waiting for a decision
- [ ] Single link box that detects website vs GitHub (would change US-1.3)
- [ ] Short management PDF (2–3 pages) alongside the full PDF
- [ ] Neutral rule titles so a Pass row reads correctly (e.g. "Personal data in logs" instead of "Personal data written to logs")
- [ ] Hosting: unblock Hugging Face CPU quota, or choose Render Starter / Cloud Run

## Gaps found while walking through the scans (proposed, not started)
- [ ] Website: optional "pages to always check" and "skip pages containing" fields
- [ ] Repository: optional "only these folders" / "skip these folders" fields
- [ ] Move `SRC_EXT` / `SKIP_DIRS` / limits into `rulepack/dictionaries/scan_scope.yaml`
- [ ] Report shows scan scope: pages visited and why, folders included/excluded
- [ ] Show the reason next to every "Not checked" (no website scanned, no child data, Gitleaks missing, notice not found…)
- [ ] Follow links one level beyond the home page when priority slots remain
- [ ] Notice phrases for other Eighth Schedule languages (a Tamil-only notice currently fails WEB-NOT-002…005 wrongly)
- [ ] Check the consent request / banner language too (s.6(3)), not only the notice
- [ ] Personal data in .json/.xml schemas and in field names in other Indian languages

## Backlog
- [ ] Legal review of the 52-obligation breakdown by counsel (status → approved)
- [ ] Presidio (India recognisers) for value detection; Opengrep taint rules for real data flow
- [ ] Database scanning (Postgres/MySQL schema + sampling)
- [ ] AI-assisted reading of privacy policies, quoting the sentence relied on
- [ ] Upload policy documents to evidence process obligations
- [ ] Hindi + other Eighth Schedule language phrases for notices
- [ ] Accept-path tracker test; logged-in pages; GitHub login for private repos
- [ ] Cross-border (X1): flag data flows to restricted countries once notified
- [ ] PR comments, GitLab CI, SonarQube/DefectDojo export, data-inventory export
