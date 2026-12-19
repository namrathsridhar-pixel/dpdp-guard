# DPDP Guard: handoff for the next AI tool

- **Repository:** https://github.com/namrathsridhar-pixel/dpdp-guard
- **Working branch:** `feat/simple-scoring` (latest commit `41f1895`). Not merged to `main`, and no pull request is open.
- **Status:** all 167 tests pass (`python -m pytest -q`).
- **Owner's setup:** Windows PowerShell. Start the app with `uvicorn dpdp_guard.app:app`; set `DPDP_LOCAL_LOGIN=1` to get the role picker on `/login`.

## 1. What the product is

DPDP Guard is a SonarQube-style scanner. It checks websites, GitHub repositories and databases against India's **Digital Personal Data Protection Act 2023** and the **DPDP Rules 2025**.

Its core value is **evidence-based findings, each mapped to the exact legal section, with the fix**. It is sold to everyone: companies, privacy consultants and auditors. It must never claim compliance or certification, and it must never show penalty amounts.

## 2. Stack

- FastAPI with Jinja2 templates in `src/dpdp_guard/templates`.
- SQLite with an additive migration list in `storage.py`.
- Playwright and Chromium for website scans, Presidio for spotting personal data.
- Starlette sessions, with Authlib OIDC for login.
- The rule pack lives in `rulepack/`. Legal requirements are in `obligations.yaml`; website settings are in `dictionaries/website_v1.yaml`.
- Specs are in `specs/00`–`06`. `06-points.md` is the scoring spec, in plain language.

Key files:

| File | Role |
|---|---|
| `src/dpdp_guard/app.py` | Routes, `/scan`, `website_settings`, `SCAN_SIZES`, `progress_pct`, dashboard, visibility helpers |
| `src/dpdp_guard/points.py` | The single Compliance score |
| `src/dpdp_guard/auth.py` | Roles and permissions: `can`, `can_source`, `owns_scan`, `can_view_scan` |
| `src/dpdp_guard/storage.py` | Scans table (`scan_type` column), `list_scans`, `previous_scan`, `latest_scans_per_target` |
| `src/dpdp_guard/report.py` | Report rendering, `friendly()` progress wording, deadline countdown |
| `src/dpdp_guard/scanners/website.py` | Browser scan: page discovery, consent journeys (Reject, Accept, Preferences), time budget |
| `src/dpdp_guard/scanners/website_rules.py` | The 24 website rules (WEB-CON, NOT, SEC, DPO, DPR, GRV …) |
| `templates/index.html` | First screen: Scan, then History, then Overview |
| `templates/report.html` | Report tabs: Findings, Website checks, Issues, Legal requirements, Scan evidence |
| `templates/_score.html`, `_found.html`, `_manual.html` | Score card, "What we found" and deadlines, paperwork checklist |
| `templates/progress.html` | Progress screen: percentage, bar and time left |

## 3. Product decisions (final; the latest decision wins)

### Criteria report and data register (latest; see specs/08-criteria.md)
- Reports open with a verdict ("Not compliant in N of M areas checked") and "X of Y areas met", then results by 10 criteria, each with passed and failed checks and their evidence.
- The score is always shown; below 80% coverage it is labelled Provisional (this replaces "score withheld").
- Data register at /register: declared personal data vs what organisation scans found (REG-001/002/003). It does not change the score.

### Score
- There is one score, called **"Compliance score"**. Never call it "DPDP score".
- The line under it reads: "Based on automated checks. Not a legal certification."
- Points per check: Critical or Blocker 10, Major 6, Minor 3.
- A passed check earns its points. A failed check earns 0.
- A check to review earns 0 until someone decides:
  - "Not an issue" earns the points;
  - "Yes, it's a problem" moves the check to To fix.
- The score is 100 only when nothing is left to fix or review. If anything is open, the score is capped at 99.
- Any open Critical issue caps the label at **Needs work**.
- Labels: **Good** 80+, **Fair** 60–79, **Needs work** below 60.
- **No score** is shown if more than 25% of the possible points could not be checked.
- If the site has **no privacy notice**, the checks that depend on the notice (NOT, DPO, DPR and GRV rules) count as issues to fix, not as "not checked". Otherwise the worst sites would get "no score".
- Paperwork (internal processes) is a **checklist** ("x of y done") and never changes the score.
- The score card shows the score, its label, chips for to fix / to review / not checked, a line "N of M checks passed", and the disclaimer.
- The per-area bars and the "Release check" were removed from the screen as confusing. The release check exists only in the CLI.

### Scan types
The scan form asks one question: "Is this your organisation's website?"
- **No, just check it** (public, the default):
  - any role except Viewer can run it;
  - up to 50 pages, with a 900 s time budget;
  - the result is visible only to whoever ran it and to Admin;
  - it is excluded from the dashboard.
- **Yes, it's ours** (org):
  - needs the `source.manage` permission;
  - up to 300 pages, with a 2700 s time budget;
  - adds the paperwork checklist and counts in the dashboard.
- There is no "How deep?" choice. An explicit `page_limit` sent to the endpoint still overrides the preset.

### Roles and visibility
- Admin, Compliance Manager, Engineering Manager and Contributor can run public checks.
- **Viewer** cannot run scans and sees only the sources granted to them.
- Compliance Manager and Engineering Manager see all organisation scans.
- Contributor sees the sources granted to them plus their own scans.
- A scan the user may not see returns 404.

### Screens and wording
- The first screen is **Scan**, then **History** (filtered by role), then the **Overview** figures.
- The report opens on **Findings**. Each finding shows its DPDP section badge, the law text and the fix.
- Findings to review are titled with what was observed (the evidence), not with the expectation.
- "What we found on this website" shows:
  - cookie banner;
  - Reject button (shown as a problem if the banner has none);
  - trackers before consent;
  - trackers and cookies seen;
  - privacy notice;
  - forms collecting personal data;
  - HTTPS and security headers;
  - pages checked.
- A **deadline countdown** shows the days left until 13 May 2027, when most requirements apply. Board provisions have applied since 13 Nov 2025 and consent-manager provisions since 13 Nov 2026.
- The tab once called "DPDP duties" is now **"Legal requirements"**, the industry term (Drata, Vanta).
- The progress screen shows a **percentage, a bar and the time left**. It starts near 0% and never goes backwards. It uses standard words, never "crawling":
  - "Connecting to…"
  - "Scanning page X of Y"
  - "Testing cookie consent: Reject"
  - "Analyzing privacy notice"
  - "Generating report"
- A partial scan that still has a score shows an amber **"Mostly complete"** note. A partial scan without a score shows a red "no score" note.

## 4. Verified end to end

- **Local test site `tests/fixtures/website/bad`:** 2 pages, all 24 rules ran, score 8/100, Needs work. It caught:
  - trackers before consent;
  - a pre-ticked consent box;
  - no privacy notice;
  - no HTTPS;
  - missing security headers.
- **Local test site `.../good`:** 4 pages. 15 passed, 7 informational, and only the HTTP and security-header failures.
- **Real site www.tarento.com:** 48 of 50 pages scanned, all 24 rules gave a result. Score **57/100, Needs work**: 7 passed, 4 to fix, 3 to review, 1 not checked.
  - **To fix:**
    - the notice lacks the data principal's rights (s.5(1)(ii), s.11, s.12);
    - it does not mention complaining to the Data Protection Board (s.5(1)(iii));
    - it gives no grievance route (s.8(10), s.13);
    - it does not mention the right to nominate (s.14).
  - **To review:**
    - a withdrawal instruction with no contact route next to it;
    - a privacy contact with no usable contact details;
    - no language declared on the notice.
  - The scan was marked "partial" only because the cloud test environment blocked one CDN host.
- **Fixes for scans above 10 pages:**
  - the request allowance now scales with pages: `max_requests = max(limit, 120 × pages)`;
  - time is reserved for the cookie tests: `reserve_s = min(150, budget // 3)`; page discovery stops early to keep it.

## 5. Rules that must hold

- Never store, log or export these:
  - cookie values;
  - credentials or tokens;
  - query strings;
  - raw network bodies;
  - form field values;
  - full page HTML;
  - database connection strings or passwords.

  The only exception is the encrypted, write-only data-source secrets from the access-control design.
- GitHub tokens are used only for cloning and are never stored.
- Tests use local fixtures only, never public customer sites.
- The scanner blocks private and local addresses (SSRF guard). `DPDP_ALLOW_PRIVATE=1` is for tests only.
- Never claim compliance, never show penalty amounts, and always show the disclaimer.
- Do not push, deploy or open pull requests without the owner's approval.

## 6. Honest rating and what's next

Current rating: about **8/10**. The engine, the legal mapping and the report are strong. To reach SaaS grade (9.5+), it still needs:

1. A guided first run and sample reports for new users.
2. A polished PDF export for clients.
3. Scheduled rescans with emails when results change.
4. Separate accounts for each customer company (multi-tenant), plus billing.
5. Proper layouts for phones.
6. Review decisions for each page, not only for each rule.
7. Possibly bringing in the engine improvements from the rejected branch `fix/evidence-based-scoring-v3`. The owner rejected its approach as hard to understand, so take only engine fixes from it.

## 7. Run and test

Set up:
```bash
pip install -e .
```

Run the tests:
```bash
python -m pytest -q
```

Run the app on Windows PowerShell:
```bash
$env:DPDP_LOCAL_LOGIN="1"; uvicorn dpdp_guard.app:app --reload
```

Get the latest changes:
```bash
git pull origin feat/simple-scoring
```
