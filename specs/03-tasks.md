# DPDP Guard — Tasks (app 1.3.0, rule pack 1.3.0)

How to use this file
- Work top to bottom. Each task lists what it **depends on**; do not start it before those are done.
- Each task has **steps** in order, the **files** it touches and **done when** (the check that closes it).
- Every task ends the same way: tests pass (`python -m pytest -q`), the affected screen is checked at desktop and 390 px, the spec files are updated, commit + push.
- Tasks marked **Decision** need the product owner's answer before step 1.

---

## Done so far (history, in the order built)

| Phase | Tasks | Result |
|---|---|---|
| v1.0 demo | T1–T10 | Specs, 52-duty register, rules, validators, repo + website scanners, engine, dashboard, PDF/JSON, CLI, demos, Dockerfile |
| v1.0.1 | T11 | Best-practice notice checks (WEB-NOT-007…011) |
| v1.1 hardening | T12–T19 | Risk band, summary, top fixes, SQLite history + comparison + suppressions, crawl + reject flow, multi-line logs, worker pool, basic auth, rate limit, SARIF, `--fail-on`, GitHub Action |
| v1.2 | T20–T25 | Website / GitHub / Both choice, sitemap, iframe banners, obligation detail page, gazette quotes on all 52 duties |
| v1.3 | T26–T33 | Wrong-link checks, per-target progress, rules aligned to gazette, clickable law + code links, UI redesign, specs refreshed, WEB-CON-001 evidence fix, detection details in design |

---

## Next: in this order

### Phase A — Make it usable by others (first: nothing else matters if nobody can open it)

**A1. Public hosting** · Decision (free Hugging Face vs paid Render ~$7/month) · Depends on: —
1. Hugging Face: verify email → Space settings → hardware "CPU basic" → restart. If still `limit=0`, contact HF or choose Render.
2. Set secret `DPDP_PASSWORD` on the host.
3. Run one website scan and one GitHub scan on the hosted link.
- Files: none (Dockerfile, README header and `render.yaml` already exist).
- Done when: the public link loads, both scan types finish, and Gitleaks runs (no "not available" warning).

### Phase B — Trust the result (a reviewer must see why something passed or was not checked)

**B1. Show the reason for every "Not checked"** · Depends on: —
1. Engine: record a reason per skipped rule: `target not scanned`, `precondition not met: <which>`, `tool missing: gitleaks`, `scan failed`.
2. Scanners: return the precondition that blocked each conditional rule (no notice, no routes, no child data, no personal data).
3. Report (Obligations tab + obligation page): show the reason next to "Not checked".
4. Tests: one case per reason.
- Files: `engine.py`, `scanners/repo.py`, `scanners/website.py`, `templates/report.html`, `templates/obligation.html`, `tests/`.
- Done when: every Not-checked duty in a website-only and a repo-only demo scan shows a reason.

**B2. Move scan scope into YAML** · Depends on: —
1. Create `rulepack/dictionaries/scan_scope.yaml` with `source_extensions`, `skip_dirs`, `max_file_kb`, `max_files`.
2. Replace the constants in `repo.py` with values loaded from it (same defaults).
3. Test that changing the YAML changes what is scanned.
- Files: `rulepack/dictionaries/scan_scope.yaml`, `rulepack.py`, `scanners/repo.py`, `tests/`.
- Done when: no scope list remains hard-coded in Python.

**B3. Show the scan scope in the report** · Depends on: B2
1. Website: list each visited page with why it was chosen (start page / priority word / sitemap / leftover slot), and pages skipped because of the limit.
2. Code: folders scanned, folders skipped, file count, extensions read.
3. Add both to the Website and Code tabs and to the PDF.
- Files: `scanners/website.py`, `scanners/repo.py`, `templates/report.html`.
- Done when: a reviewer can tell from the report alone what was and was not looked at.

### Phase C — Let the user control scope (after Phase B, so the report shows the effect)

**C1. Website: pages to always check + pages to skip** · Depends on: B3
1. Form: two optional fields under the website box ("Always check these pages", "Skip pages containing").
2. Validate: same site only, max 10 entries, no private addresses.
3. Crawler: visit listed pages first, fill remaining slots by ranking, drop skipped patterns.
4. Save the choices with the scan; show them in the report's scope section.
5. Requirements: extend US-1.2.
- Files: `templates/index.html`, `app.py`, `report.py`, `scanners/website.py`, `storage.py`, `specs/01-requirements.md`, `tests/`.
- Done when: a page that is not linked and not in the sitemap is scanned because the user listed it.

**C2. Repository: only these folders / skip these folders** · Depends on: B2, B3
1. Form: two optional fields under the repo box.
2. Validate: relative paths only, no `..`.
3. `iter_files` applies include first, then exclude, on top of `skip_dirs`.
4. CLI: `--include`, `--exclude`. Show in the report's scope section; extend US-1.1.
- Files: `templates/index.html`, `app.py`, `report.py`, `scanners/repo.py`, `cli.py`, `tests/`.
- Done when: scanning `backend/` only produces no findings from `frontend/`.

**C3. Follow links one level deeper** · Depends on: C1
1. If slots remain, collect links from visited priority pages (privacy, contact, account) and rank them the same way.
2. Record "found on <page>" as the reason.
- Files: `scanners/website.py`, `demo/`, `tests/` (demo notice linked only from `/account`).
- Done when: that demo notice is found.

### Phase D — Fewer wrong results (accuracy)

**D1. Notice phrases for more Indian languages** · Depends on: — (needs native-speaker wording)
1. Collect phrases for WEB-NOT-002…005, DPO, grievance and banner buttons in Tamil, Bengali, Telugu, Marathi, Kannada and Gujarati.
2. Add them to `notice_phrases`, `reject_buttons`, `accept_buttons` and `privacy_link` in `website.yaml`.
3. Add a Tamil-only demo notice and a test that it passes.
- Files: `rulepack/dictionaries/website.yaml`, `demo/`, `tests/`.
- Done when: the Tamil-only demo notice no longer fails WEB-NOT-002…005.

**D2. Language of the consent request (s.6(3))** · Depends on: D1
1. Check that the banner (and signup form, if found) is offered in English or an Eighth Schedule language.
2. New rule in `rules.yaml` linked to duty C5.
- Files: `rules.yaml`, `website.yaml`, `scanners/website.py`, `tests/`.
- Done when: a banner in an unlisted language is flagged.

**D3. Neutral rule titles** · Decision · Depends on: —
1. Rename titles to describe the topic, not the failure ("Personal data in logs", "Trackers before consent").
2. Pass rows show "Not found"; Fail rows show "Found".
- Files: `rulepack/rules.yaml`, templates.
- Done when: a Pass row reads correctly.

**D4. Wider personal-data detection** · Depends on: B2
1. Read key names in `.json` / `.xml` schemas (not values).
2. Add abbreviations and transliterations to `pii_fields.yaml` (`adhr`, `mob_no`, `naam`…), each with a false-positive test.
- Files: `rulepack/dictionaries/pii_fields.yaml`, `scanners/repo.py`, `tests/`.
- Done when: the inventory finds fields in a JSON/OpenAPI schema demo.

### Phase E — Presenting results

**E1. Short management PDF** · Decision · Depends on: B1
1. New template: page 1 score, risk, deadline, top 5 fixes; page 2 duties by area; page 3 process checklist.
2. Second download button "Summary PDF"; keep the full PDF.
- Files: `templates/summary.html`, `report.py`, `app.py`.
- Done when: the summary PDF is 3 pages or fewer for the demo scan.

**E2. Single link box** · Decision (changes US-1.3) · Depends on: —
1. One field: `github.com/owner/repo` means code, anything else means website; optional second field for "Both".
2. Keep the server-side link checks from T26.
- Files: `templates/index.html`, `app.py`, `specs/01-requirements.md`.
- Done when: pasting either link type starts the right scan with no extra choice.

### Phase F — Sign-off

**F1. Legal review of the duty breakdown** · Depends on: — (needs a lawyer; can start now, in parallel)
1. Share `obligations.yaml`, `rules.yaml` and `docs/legal/RECONCILIATION.md` with counsel.
2. Apply changes; set `legal_review.status: approved`, reviewer and date.
- Done when: the report says "mapping approved by counsel".

---

## Later (not sequenced yet)
- Presidio (India recognisers) for value detection; Opengrep taint rules for data flow across functions
- Database scanning (Postgres/MySQL schema + sampling)
- AI-assisted reading of privacy policies, quoting the sentence relied on
- Upload policy documents as evidence for process duties
- Accept-path tracker test; logged-in pages; GitHub login for private repos
- Cross-border (X1) once the government notifies restricted countries
- PR comments, GitLab CI, SonarQube/DefectDojo export, data-inventory export
