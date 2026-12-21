# Demo script: Academy Learning Platform

A fictional public-sector training provider, seeded by `dpdp-guard demo seed`. Everything is synthetic: no real
people, no real company's branding, no real personal data. Each persona's walk-through takes about 10 minutes.

## 1. Set up (Windows PowerShell, once)

```bash
python -m pip install -e .
```

```bash
python -m playwright install chromium
```

```bash
$env:DPDP_DEMO_SITE="1"; $env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; dpdp-guard demo seed --reset
```

The seed takes about two minutes. It runs real scans through the engine and back-dates them to build history. If
Chromium is missing it skips the website history and says how to add it.

To link the full Academy PostgreSQL database, start it first:

```bash
& "C:\Users\Namrath HS\pgsql\bin\pg_ctl.exe" -D "C:\Users\Namrath HS\pgsql\data" -o "-p 55432" start
```

Then open the source **Academy database (PostgreSQL)**, choose Settings and enter the `academy_reader` password.
Alternatively, set `$env:DPDP_DEMO_PG_PASSWORD` before seeding; the password is sealed in the vault and never printed.

Start the app:

```bash
$env:DPDP_DEMO_SITE="1"; $env:DPDP_LOCAL_LOGIN="1"; $env:DPDP_DB_ALLOWED_HOSTS="127.0.0.1"; python -m uvicorn dpdp_guard.app:app
```

Open http://127.0.0.1:8000. In local mode there is one full-access Owner and no sign-in screen (v3). To sign in as
each role instead, also set `$env:DPDP_SINGLE_USER="0"` and `$env:DPDP_DEMO_ROLES="1"` before starting the app; the
sign-in page then offers each role. Products, the Learn pages (How we test, What we check, Glossary) and Users are
hidden in v3; set `$env:DPDP_SHOW_PRODUCTS="1"`, `$env:DPDP_SHOW_LEARN="1"` or `$env:DPDP_SHOW_USERS="1"` to show them.

**What the seed creates**

| Item | Contents |
|---|---|
| Organisation | Academy Learning Platform |
| People | Asha Rao (Admin), Priya Menon (Compliance manager / DPO), Ravi Kumar (Engineer), Dev Singh (Contributor), Meera Iyer (Viewer / director) |
| Products | **Learner portal**: the website and its API. **Training records**: the databases |
| Sources | Academy website (before fix), Academy website (after fix), Learner portal API (demo repository), Academy database (SQLite demo copy), Academy database (PostgreSQL, 127.0.0.1:55432) |
| Data register and policy | **Empty after the seed** (v3). Press **Load demo data** on the Data register and on the Policy profile to fill them; it asks first and keeps anything already saved. The demo values: 12 register categories (DOB and Address without retention; issued identifiers and device identifiers left undeclared on purpose). 6 processors, one with no contract and one in negotiation. DPO and grievance contacts (30 days). Breach plan (72 hours) and its document. 3 consent purposes, one without a notice version. Children: No. Significant Data Fiduciary: No. The breach plan document is always seeded |
| History | 3 scans each of the repository, the SQLite database and both website versions, over the last two months |
| Shared with viewers | The latest Learner portal API, SQLite database and (when Chromium is installed) after-fix website reports: 2 or 3. Everything else starts unshared |

## 2. Expected results

These are the results of the seeded history, as the app shows them (rule pack 1.11.0). Every report shows the 10 DPDP
areas, the issues to fix (critical, major, minor), how many checks gave a clear result, and the release gate. No score
is shown. Live rescans of the same sources give the same check results.

After `demo seed --reset` the Data register and Policy profile are empty, so the seeded scans were compared with an
empty register: most policy checks need review and the data found is undeclared. After **Load demo data** on both
pages, rescan a source to see the Academy values used. `demo seed --reset --demo-data` loads them before the seeded
scans, which gives the second column.

| Source, latest scan | As seeded (empty register) | Seeded with `--demo-data` | What the app shows |
|---|---|---|---|
| Learner portal API | 3 of 10 areas met · 1 major issue · gate Insufficient evidence | 6 of 10 met · 1 major, 2 minor · gate Pass | Hard-coded secret and Aadhaar removed; consent, rights, grievance, erasure and masked logging added: every code check passes. With the demo data, REG-002 (DOB and Address have no retention), POL-005 (HelpDesk Cloud has no contract) and POL-006 (the diversity survey has no notice version) fail |
| Academy database (SQLite demo copy) | 1 of 10 met · 1 major · Insufficient evidence | 4 of 10 met · 2 major, 2 minor · Insufficient evidence | Card patterns removed from claims, audit logs and errors; queued recommendations after withdrawal cancelled (DB-CON-001 Failed → Passed). DB-SEC-002 (an `otp` column) and DB-RET-001 (legacy contacts with no dates) stay Needs review on purpose. The **Personal data found** table lists each type, table.column and count, never a value |
| Academy website (after fix) | 1 of 10 met · 1 critical, 1 major · Fail | 4 of 10 met · 1 critical, 1 major, 2 minor · Fail | Trackers wait for consent; Reject, withdrawal and preferences work; the notice is complete. The one critical issue is plain HTTP, because the demo runs on your laptop without TLS |
| Academy website (before fix) | 0 of 10 met · 1 critical, 4 major · Fail | 2 of 10 met · 1 critical, 4 major, 2 minor · Fail | Google Analytics and Meta Pixel load before any choice; no Reject button; a pre-ticked recommendations box; the notice lacks rights, withdrawal, Board and grievance wording (Needs review) |

The first scans: Learner portal API 0 of 10 areas met (2 critical issues) as seeded, 2 of 10 with the demo data. Fixing
the register and policy in the Compliance head walk-through (declare the missing categories and retention, sign the
HelpDesk Cloud contract, add the notice version), then rescanning, turns those checks Passed. Seen on the owner's
laptop on 21 Dec 2026.

**Academy PostgreSQL** (full dataset, 8.2 million rows), saved connection with the consent link confirmed:

| Check | Before `remediation.sql` | After |
|---|---|---|
| DB-SEC-001 readable card patterns (Standard) | Failed | Passed |
| DB-SEC-003 identifiers in audit logs | Failed | Passed |
| DB-CON-001 recommendations queued after withdrawal | **Failed: 857 rows** | Passed |
| Rare pattern in `import_errors` (row 999) | Found by In-depth (Deep) only | Passed |
| DB-SEC-002 `otp` column, DB-RET-001 legacy contacts | Needs review | Needs review (residual by design) |
| DB-INV-002 identifiers you issue | `officials.employee_code` listed | Unchanged |

After the remediation rescan, the source page shows **What changed since the last scan**, for example
"DB-CON-001 … Failed → Passed", and the trend chart.

## 3. Walk-throughs by persona

### Viewer (Meera Iyer, read-only), 2 minutes
Sign in as **Viewer** (`DPDP_DEMO_ROLES=1`).
1. **Overview** lists only the reports shared with viewers, under "Shared with you". There are no setup steps and no
   scan buttons.
2. Open one: it says "Shared with viewers (read-only)". There is no Rescan, Export, Share or review control.
3. Sign in as **Compliance manager**, open another report and use **Share with viewers** (or **Stop sharing with
   viewers**) under the title. Sign back in as Viewer to see it appear or disappear. Each change is in the Audit log.

### Director / CXO, 5 minutes
1. **Scans.** The latest scan of each source: areas met out of 10 and the issues to fix. **History** lists every scan.
2. Open **Learner portal API**, latest scan, then its first scan: from 0 to 3 areas met as seeded, with the critical
   issues gone. The board PDF (Export) gives the same summary on one page.
3. With `DPDP_SHOW_PRODUCTS=1`: **Products** shows readiness per product and the days left until 13 May 2027.

### Compliance head / DPO (Priya Menon), 10 minutes
0. **Load the demo data first.** Open **Data register** and press **Load demo data**, confirm, then do the same on
   **Policy profile**. Both start empty, so without this step the steps below have nothing to show. Rescan a source
   afterwards to see its register and policy checks.
1. Open the latest scan of **Academy database (SQLite demo copy)**. Read the top of the report: areas met, issues to
   fix, how many checks gave a clear result, and the release gate. Then the **Personal data found** table.
2. Open the criteria cards: **Consent and lawful use** (DB-CON-001), **Retention and deletion**, **Security safeguards**.
3. **Data register.** The issued identifiers and device identifiers were found but not declared: use **Declare**.
   Import `data-register.csv` (download the template) to see a bulk update.
4. **Policy profile.** HelpDesk Cloud has no contract (POL-005 Failed); the diversity survey has no notice version
   (POL-006 Failed). Fix both, save, and see the checks turn Passed. The history keeps each earlier version.
5. Each area that a database scan cannot check says so ("Not covered by this scan type", with the scan type that
   does check it).
6. **Export** (top right of a report): PDF (board summary first), Findings (CSV, one row per match), JSON, SARIF and
   the evidence pack (zip). The legal note sits under "About these results" at the end of the report.

### CISO / security, 5 minutes
1. **Learner portal API**, first scan: CODE-SEC-001 (Aadhaar in code) is Failed, a critical issue; CODE-SEC-003
   (committed secrets) is Failed when Gitleaks is installed, otherwise Not tested. The latest scan shows them fixed.
2. Database: DB-SEC-001 and DB-SEC-003 in the first standard scan, Passed after remediation.
3. **Policy profile → Breach response**: owner and the 72-hour Board report (Rule 7).

### Engineering manager (Ravi Kumar), 10 minutes
1. **Data sources.** The owner, team and schedule are on each source. The PostgreSQL connection is set to weekly;
   its page explains that scheduled rescans are off until the app is started with `$env:DPDP_SCHEDULES="1"`.
2. Open **Academy database (PostgreSQL)**: **Test connection** ("Read-only session verified"), then run Standard.
   DB-CON-001 is Failed with 857 rows because the consent link is confirmed on the connection (see **Consent links**).
3. Apply the fix in pgAdmin or psql (`remediation.sql` from the dataset), run again, and read **What changed**.
4. CI: `dpdp-guard scan --repo . --mode standard` exits 1 on Fail, 2 on insufficient evidence, 0 on Pass.

### Developer (Dev Singh), 5 minutes
1. Open the first **Learner portal API** scan, then a finding: What (the evidence), Where (`app/main.py` line),
   Law (Act and Rule chips), Fix.
2. Mark one Needs review item **Not an issue** with a reason. It is audited, and it is no longer counted in the results.

### Product owner, 5 minutes
1. With `DPDP_SHOW_PRODUCTS=1`: **Products → Learner portal**: what personal data it handles (register), where
   (scans), declared against found, and the readiness date before 13 May 2027.
