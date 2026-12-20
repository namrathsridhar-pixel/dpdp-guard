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

Open http://127.0.0.1:8000 and choose **Full access**. To sign in as each role instead, also set
`$env:DPDP_DEMO_ROLES="1"` before starting the app; the sign-in page then offers each role.

**What the seed creates**

| Item | Contents |
|---|---|
| Organisation | Academy Learning Platform |
| People | Asha Rao (Admin), Priya Menon (Compliance manager / DPO), Ravi Kumar (Engineer), Dev Singh (Contributor), Meera Iyer (Viewer / director) |
| Products | **Learner portal**: the website and its API. **Training records**: the databases |
| Sources | Academy website (before fix), Academy website (after fix), Learner portal API (demo repository), Academy database (SQLite demo copy), Academy database (PostgreSQL, 127.0.0.1:55432) |
| Policy | 12 register categories (DOB and Address without retention; issued identifiers and device identifiers left undeclared on purpose). 6 processors, one with no contract and one in negotiation. DPO and grievance contacts (30 days). Breach plan (72 hours) and its document. 3 consent purposes, one without a notice version. Children: No. Significant Data Fiduciary: No |
| History | 3 scans each of the repository, the SQLite database and both website versions, over the last two months |

## 2. Expected results

These are the results of the seeded history. Live rescans of the same sources give the same check results; a
scan's score can differ when you change mode.

| Source | First scan | Latest scan | What changed |
|---|---|---|---|
| Learner portal API | 50 | 99 | Hard-coded secret and Aadhaar removed, MD5 replaced by bcrypt, consent, rights, grievance, erasure and masked logging added. 99, not 100, because checks that need review stay open |
| Academy database (SQLite copy) | Quick: no score (metadata only) | 0 → 99 | Card patterns removed from claims, audit logs and errors; queued recommendations after withdrawal cancelled; 99, not 100, because DB-SEC-002 (an `otp` column) and DB-RET-001 (legacy contacts with no dates) stay Needs review on purpose |
| Academy website (after fix) | 49 (before the fix) | 89 | Trackers wait for consent; Reject, withdrawal and preferences work; the notice covers purposes, rights, the Board, grievances and nomination. The one remaining failure, plain HTTP, is because the demo runs on your laptop without TLS |
| Academy website (before fix) | 49 | 49 | Google Analytics and Meta Pixel load before any choice; no Reject button; a pre-ticked recommendations box; the notice lacks rights, withdrawal, Board and grievance wording |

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

### Director / CXO (Meera Iyer), 5 minutes
1. **Products.** Readiness for the organisation and for each product, the three top risks and the days left until
   13 May 2027.
2. Open **Learner portal**. The website went from 49 to 89; the API from 50 to 99.
3. **How we test**, then "Why a scanner, not a chat with an AI model": one page that answers "why not just ask an AI".

### Compliance head / DPO (Priya Menon), 10 minutes
1. Open the latest scan of **Academy database (SQLite demo copy)**. Read the verdict band: grade, score, coverage,
   and **How this score works**.
2. Open the criteria cards: **Consent and lawful use** (DB-CON-001), **Retention and deletion**, **Security safeguards**.
3. **Data register.** The issued identifiers and device identifiers were found but not declared: use **Declare**.
   Import `data-register.csv` (download the template) to see a bulk update.
4. **Policy profile.** HelpDesk Cloud has no contract (POL-005 Failed); the diversity survey has no notice version
   (POL-006 Failed). Fix both, save, and see the checks turn Passed. The history keeps each earlier version.
5. **What we check**: which requirements scans cover and which need documents.
6. Export: **PDF** of the scan (board page first), **CSV** of findings, and the **evidence pack** (zip).

### CISO / security, 5 minutes
1. **Learner portal API**, first scan: CODE-SEC-003 (committed secrets, Blocker) and CODE-SEC-001 (Aadhaar in code)
   are Failed, and the grade is capped. The latest scan shows them fixed.
2. Database: DB-SEC-001 and DB-SEC-003 in the first standard scan, Passed after remediation.
3. **Policy profile → Breach response**: owner and the 72-hour Board report (Rule 7).

### Engineering manager (Ravi Kumar), 10 minutes
1. **Data sources.** The owner, team and schedule are on each source; the PostgreSQL connection rescans weekly once
   `DPDP_SCHEDULES=1` is set.
2. Open **Academy database (PostgreSQL)**: **Test connection** ("Read-only session verified"), then run Standard.
   DB-CON-001 is Failed with 857 rows because the consent link is confirmed on the connection (see **Consent links**).
3. Apply the fix in pgAdmin or psql (`remediation.sql` from the dataset), run again, and read **What changed**.
4. CI: `dpdp-guard scan --repo . --mode standard` exits 1 on Fail, 2 on insufficient evidence, 0 on Pass.

### Developer (Dev Singh), 5 minutes
1. Open the first **Learner portal API** scan, then a finding: What (the evidence), Where (`app/main.py` line),
   Law (Act and Rule chips), Fix.
2. Mark one Needs review item **Not an issue** with a reason. It is audited, and a dismissal never earns points.

### Product owner, 5 minutes
1. **Products → Learner portal**: what personal data it handles (register), where (scans), declared against found,
   and the readiness date before 13 May 2027.
