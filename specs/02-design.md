# DPDP Guard — Design (v1.3)

> **Status:** Implemented · **Created:** 2026-12-17 · **Last updated:** 2026-12-19  
> v1.3 design. Scoring is superseded by 06-points.md and 08-criteria.md.  
> Screens and results have changed since (no score from v3; see 12-v5.md); the architecture below still holds.

## 1. Architecture

```
 Browser ──► FastAPI app (basic auth · rate limit · URL checks)
               │  POST /scan → SQLite row → worker pool (DPDP_WORKERS, default 2)
               ▼
        run_scan(progress=…)  ──────────────────────────────────────────┐
   ┌───────────────┴────────────────┐                                    │ step updates
 Repo scanner                    Website scanner                         ▼
 • git shallow clone (token)     • Playwright/Chromium                SQLite (scans,
 • size/file limits              • crawl: links + sitemap.xml           suppressions)
 • dictionaries + validators     • banner in page or iframe
   → personal-data inventory     • reject flow in a fresh context
 • patterns → logs, hashing,     • notice phrases, DPO/grievance,
   SDKs, endpoints, retention      languages, HTTPS, headers
 • Gitleaks → secrets
   └───────────────┬────────────────┘
          Signals (rule_id + masked evidence)
                   │
   DPDP engine: rules.yaml + obligations.yaml (+ legal/pages.yaml)
   → findings, obligation status, score, risk, summary, top fixes, comparison
                   │
   Dashboard (Jinja2) · PDF (Chromium print) · JSON · SARIF · CLI exit code
```

## 2. Decisions
| # | Decision | Reason |
|---|---|---|
| D1 | Python 3.12 + FastAPI + Jinja2, server-rendered pages | One process, no build step, works offline |
| D2 | Reuse **Gitleaks** (secrets) and **Playwright/Chromium** (website + PDF) | Mature OSS with permissive licences |
| D3 | Standard detectors (Presidio, phonenumbers) + own field-name dictionaries | Maintained, tested open source for identifiers (v1.5); Indian field names stay ours |
| D4 | Own curated tracker list | Avoids GPL/non-commercial list licences |
| D5 | Scanners emit **signals**; only the engine knows clauses | Detectors change without touching the legal mapping |
| D6 | **SQLite** for scans and suppressions; running scans marked failed on restart | History and comparison survive restarts with no extra service |
| D7 | Gazette PDFs ship inside the rule pack (`rulepack/legal/`) and are served at `/legal/act.pdf`, `/legal/rules.pdf` | References link to the official page offline and on any host |
| D8 | `legal/pages.yaml` maps each section/rule number to its PDF page | Links open at the right page; regenerate when the PDFs change |
| D9 | Report is one page with tabs; the PDF prints every tab | One template for screen and print |

## 3. Data model
```
Signal:     rule_id, evidence{file,line | url, snippet(masked), categories}
Finding:    rule_id, title, severity, ref[], obligations[], remediation, target, evidence, fingerprint
Obligation: id, theme, ref, summary, check, effective, quote, source,
            status(PASS|FAIL|NOT_EVALUATED|MANUAL), failed_rules[]
Report:     meta{repo_url, site_url, scanned_at, tool_version}, score, risk, summary[], top_fixes[],
            findings[], suppressed[], obligations[], themes{}, severity_counts{}, comparison,
            inventory{repo{pii_fields, sdks}, website{pages, trackers, cookies, banner, reject_flow, …}},
            legal_review, effective{date, days_left}, errors[]
Scan row:   id, created_at, repo_url, site_url, label, status, step, score, risk, report(JSON), error
```

## 4. Rule evaluation

The authoritative contract is [model 3.0](06-points.md). Collectors describe what ran and provide evidence. The engine classifies checks and links them to obligations. Only explicit passes count. The engine separates confirmed issues, possible findings and inventory. A suppressed match gives no automatic credit. The points module owns both weighted ledgers and the release gate.

Reports store an immutable scan snapshot. The server projects authorised decisions over a copy and reassesses manual evidence for the dashboard, HTML, JSON, SARIF and PDF. Decisions and their audit records are committed together. The scan comparison uses the original technical snapshots. Historical columns remain untouched.

## 4a. Scan scope and detection details

**Website: which pages**
- Page 1 is the given URL. Candidates come from links on page 1 and `sitemap.xml` (one level of sitemap index): same site only, no file downloads, no duplicates.
- Rank = position of the first `crawl_priority` word (`website.yaml`) found in link text + URL path; unmatched links go last; ties keep discovery order.
- Visit page 1 + the top `DPDP_MAX_PAGES − 1` (default 9). Links found on later pages are not followed.

**Website: what is matched** (`website.yaml`)
- Network requests vs `trackers` → WEB-CON-001; repeated after clicking a `reject_buttons` match in a fresh context → WEB-CON-004.
- Banner via `consent_banner` words (page and iframes); buttons classified by `reject_buttons` / `accept_buttons` / `preference_buttons`.
- Notice found via `privacy_link`; content via `notice_phrases` per rule (English + starter Hindi).
- Languages: `hreflang` tags, `indian_language_names` in page text, `<html lang>` in `indian_langs` → WEB-NOT-012 (advisory); notice `<html lang>` outside `indian_langs` → WEB-NOT-006.

**Repository: which files** (`repo.py`, not yet in YAML)
- Extensions in `SRC_EXT`; folders in `SKIP_DIRS` pruned; skip > 1 MB, minified and lock files; max 20,000 files; repo max `DPDP_MAX_REPO_MB`.

**Repository: personal data, two methods**
- *Names* (`Classifier`, `pii_fields.yaml`): `code_only()` drops comments and quoted text but keeps `{…}`/`${…}` interpolations → identifiers → split camel/snake case into words → drop `ignore` / `ignore_parts` / > 6 words → match category terms as whole-word sequences (longest first) → inventory. Code files only (not .json/.xml).
- *Values* (`validators.py`): regex candidates on the raw line, confirmed by Verhoeff (Aadhaar), Luhn (card), PAN format, Indian mobile → CODE-SEC-001; values masked to the last 4 digits.
- Presence rules fire on the line (logs, weak hash, real IDs). Absence rules fire for the whole codebase only when their precondition holds (routes / personal data / child data / sensitive data).
- Secrets: Gitleaks `detect --no-git --redact`; if missing, CODE-SEC-003 is skipped.

**Why a duty can be Not checked**
1. Its target was not scanned. 2. A precondition did not hold (no notice, no routes, no child data). 3. A tool was missing (Gitleaks). 4. The scan or page failed to load. The report does not yet show which of these applied.

## 5. Security
- Token is used only in the clone URL, scrubbed from errors, never stored or logged.
- Clone directory is deleted in `finally`; repo size and file count are capped.
- Website URLs resolving to private/internal addresses are refused (`DPDP_ALLOW_PRIVATE=1` for local tests only). Since v1.4 the same check applies to **every browser request** (redirects, sub-pages, scripts, images) through a route guard, and to sitemap fetches, which also do not follow redirects. TLS certificates are verified.
- "Same site" uses the registrable domain from the Public Suffix List (tldextract, bundled snapshot, no network), so unrelated `*.co.in` sites are not crawled together.
- Identifier detection (v1.5): Presidio recognisers (Aadhaar Verhoeff, PAN, card Luhn, GSTIN, passport, voter ID, vehicle, email) on a blank spaCy tokenizer, plus phonenumbers for mobiles. Per-type minimum scores and reported/mask-only lists are in `rulepack/dictionaries/code_patterns.yaml`. A cheap pre-filter skips lines that cannot hold an identifier.
- Repository scans skip symbolic links, so files outside the scan root are never read.
- Gitleaks: a non-zero exit (with `--exit-code 0`) is treated as a tool failure and the secret check is skipped, not passed.
- The web app never scans local paths (CLI only).
- Source snippets are replaced with category summaries. Website evidence uses structural observations in place of arbitrary text. Validated identifiers use masked previews.
- Releases: the rule pack is bundled in the wheel (`dpdp_guard/_rulepack`). Gitleaks downloads are checked against the published SHA-256 in the Dockerfile and the Action. Action inputs reach the shell only as quoted environment variables. Report artifacts are kept for 7 days.
- Optional basic auth (`DPDP_PASSWORD`) and per-IP rate limit.

## 6. UI
- `_base.html` layout (top bar, breadcrumbs, footer) + `_style.html` design tokens (colours, badges, tables, tabs, callouts).
- `_cite.html` macros: `refs` (clause → readable label + PDF link), `where` (finding → GitHub `blob/HEAD/<file>#L<line>` or page URL), `status`, `sev`.
- Pages: `index.html` (scan form), `progress.html` (steps + timer), `report.html` (tabs), `obligation.html` (law → checks → evidence).
- Accessibility: keyboard tabs (arrow keys), visible focus, status in words, no horizontal scroll at 390 px.

## 7. Layout
```
specs/                  constitution, requirements, design, tasks
rulepack/               obligations.yaml, rules.yaml, dictionaries/*.yaml, VERSION
  legal/                act.pdf, rules.pdf, pages.yaml
src/dpdp_guard/         app.py, cli.py, engine.py, report.py, storage.py, rulepack.py, validators.py, masking.py
  scanners/             repo.py, website.py
  templates/            _base, _style, _cite, index, progress, report, obligation
demo/                   sample-app, sample-site, sample-site-banner, sample-site-iframe
docs/legal/             README.md, RECONCILIATION.md
tests/
Dockerfile, render.yaml, action.yml, THIRD_PARTY_NOTICES.md
```

## 8. Deployment
- **Docker** image (Playwright base + Gitleaks) runs `uvicorn`; data in `/data`.
- **Hugging Face Spaces** (Docker SDK, port 8000): configured in the README header; blocked at present by the account's free-CPU quota.
- **Laptop + Cloudflare quick tunnel**: free public link while the laptop is on.
- **Render** (`render.yaml`, paid Starter plan): the free 512 MB plan is too small for Chromium.
- Environment: `DPDP_PASSWORD`, `DPDP_WORKERS`, `DPDP_RATE_PER_HOUR`, `DPDP_MAX_PAGES`, `DPDP_MAX_REPO_MB`, `DPDP_DB`, `DPDP_RULEPACK`.

### Local scan credentials and status
Queue only an opaque single-use handle for ad hoc connection secrets. Expire it after ten minutes
or on process loss. Saved sources retain their existing vault and permissions. A connection test
checks read-only session settings on allowed database hosts, without starting a scan or checking
account-wide privileges. Expose real activity and interruption without retrying automatically.

### Scan failure recovery
- Preserve the selected mode through form validation and rescans. Require confirmation before a new In-depth scan.
- Separate Git transport, checkout, access, time and size failures using fixed messages. Never persist command output. Permit one HTTP/1.1 retry on a transient transfer failure within the original download deadline. Keep TLS validation and size limits.
- Isolate unreadable pages, preserve inspected evidence and mark incomplete inspections partial. A failed start page or browser startup gets no score. Keep progress time visible while polling.

### Repository scan progress
Show download, source analysis, privacy and security controls, then report generation. Show file counts during analysis and the actual remaining task during review. Record finished stages as they complete. Overlap the independent Gitleaks process with source analysis after checkout validation, join before cleanup and retain untested credentials when unavailable. Preserve dictionary precedence, file limits and checks.
