# User guide

How to run DPDP Guard, scan, read a report and keep your organisation's records. Start with the
[README](../../README.md); how each scan works stage by stage is in [How DPDP Guard works](how-it-works.md).

## Start the app

**Windows, with a double-click.** Open the project folder and double-click `Start-DPDP-Guard.bat`. It needs Python (python.org, choose
*Install for me only*; no admin rights). The first start takes a few minutes, then the browser opens. To stop the app, close the window.

**Windows (PowerShell), from the project folder.** One command updates `main`, installs, and starts the app:

```bash
.\scripts\start-local.ps1
```

Add `-Reset` for fresh demo data (`-Reset -SkipWebsite` takes under a minute), `-Tests` to run the fast tests first,
or `-NoUpdate` to stay on the branch you are on. Then open http://127.0.0.1:8000.

**Linux or macOS:**

```bash
pip install -e .
```

```bash
playwright install chromium
```

```bash
dpdp-guard web
```

**Docker:**

```bash
docker build -t dpdp-guard .
```

```bash
docker run -p 8000:8000 dpdp-guard
```

Optional: install [Gitleaks](https://github.com/gitleaks/gitleaks/releases) on the `PATH` to find committed secrets.

To let other people test, see [Let other people test it](hosting.md).

## The menu

| Menu | What it is for |
|---|---|
| **Home** | Where your organisation stands, the five steps, and the next thing to do |
| **1 Set up** | The profile of your organisation: each fact is asked once and decides which duties apply |
| **2 Record** | The data register (what you do with personal data), your vendors, your privacy notices and your policies |
| **3 Scan** | Your systems: websites, code repositories, databases and folders. Each has one page with its issues, the data found and the checks |
| **4 Fix** | One list of all open issues. Each issue has one page, an owner and a date |
| **5 Prove** | Every duty with its proof, and the evidence pack |
| **Requests and breaches** | Complaints, requests, breaches, near misses and letters of the Board or the Government, each with its steps and its clock |
| **People**, **Audit log** | Who may do what, and every scan, save, export and access change |
| **Quick check** | A one-time check of a website, a public code repository or files. It never counts for your organisation and is deleted after 30 days |

Addresses of older versions, also saved links, lead to the new pages.

## Run a scan

On **Scans**, choose **Website**, **Code repository**, **Database**, **Files** or **Saved source**, and type the address or
choose the files.

**What we will check** first names the types of personal data the scan looks for, which is always on, then lists the checks
as plain questions. Everything is on; switch off a question, or open it and
untick single checks. What you switch off appears in the report as "Left out by you", never as passed, and counts as not
checked in DPDP readiness until the next full scan. "Cookies only" and "Privacy notice only" are quick choices.

Under **More options**:

- **Owned by our organisation: add to Data sources (in scope).** Tick it for your own website, code or database. The
  target is saved as an organisation source (a database password is sealed and never shown again), compared with your
  data register and policies, and counted in DPDP readiness. Only an Admin can add a source.
- **Not ticked: External check · DPDP Act and Rules only.** For anyone else's website or code. Only you (and Admins) see it;
  it is never compared with your records and never counts in DPDP readiness.
- A quick check stays a quick check, also for the address of a saved source. Tick "Owned by our organisation" to scan it as
  that source and compare it with your register.

| Kind | Modes |
|---|---|
| Website | **Quick** (about 30 seconds) or **In-depth** (up to 50 pages, usually 1 to 2 minutes, up to 5 on a slow site) |
| Code | **Quick** (about 30 seconds) or **In-depth** (up to 2 minutes) |
| Database | **Schema only** (names and types, under a minute), **Standard** (samples values, the most personal tables first, stops at 5 minutes), **In-depth** (samples more, stops at 30 minutes; organisation sources only; asks you to confirm) |
| Files | **Schema only** (names of the columns, no value), **Standard** (reads every row, stops at 5 minutes), **In-depth** (looks closely at more values, stops at 30 minutes; asks you to confirm) |

"What this scan can and cannot see" shows the plan before anything runs. While it runs, a live page shows the current
step and the gaps found so far. When a time limit is reached, the report lists what was not
reached as Not checked: missing evidence is never a pass. A website result still stands when only ordinary pages were left
out; without the privacy notice, a contact page or the cookie test there is no overall result.

## Read a report

Every result has the same tabs and the same four words:

| Word | Meaning |
|---|---|
| ✕ **Fix** | The scan saw clear evidence |
| ? **Check** | A warning sign, not proof. Someone who knows the system looks once and decides |
| ✓ **OK** | No problem was found here |
| … **Your answer** | A question only you can answer |

A result is a list of **places**: a column or a table, a line of code, or a part of a website. A place is listed once, however
many checks noticed it, so the numbers are the same on every screen.

- **Overview**: how many places, which to fix first, what the system knows about a person, and what the scan did not see. A
  code result also has one checklist of what the law expects. "Not found" does not mean missing: it may be in another
  repository or a tool you use.
- **Fix list**: every place, by table, file or part of the site, or by problem. Choose an **owner** and a **date** for each
  group. They stay for the next scan. **Download as a plan (CSV)** gives the list as a plan of work.
- **Each issue** says **Required by law**, with the section, or **Good practice**; how much work it is (Small, Medium or Large, with
  the reason); and how many people it can be about, at most. Lists and plans are sorted by result, severity, people and effort.
- **Whose number is this?** is asked about a phone number in the code. **Our business number** closes the issue, with your name and
  the date. **A person's number** makes it a problem to fix. The answer holds for that file and that name. When the number there
  changes, or when it has no name in the code, the next scan asks again.
- **Data map**: for a database, every table and column (open **Say what a column is** to answer for one; columns that look
  the same are then suggested, and you tick them); for code, which data is where and which company receives it; for a
  website, the forms, trackers and cookies.
- **One place** shows where it is, how sure we are, what the law asks and how to fix it.
  - Database: the table with dots in place of the values, a query to see it yourself (it shows the last 4 characters at most),
    and how many accounts can read the table. **Check this table again** reads only that table after a fix. The scan itself
    stays as it was; the next scan confirms the fix.
  - Code: the lines around it, how the data gets there, and often a new line to copy. Text, comments and long numbers are
    hidden, because they could be a real value.
  - Website: a picture of the page, and wording to copy.
  - Files: the file, the sheet and the column, and how to find them. **Check this file again** reads only that file after a fix.
- **Is this a real problem?** and **Not right?** on a place record your decision. The place then leaves the list as a whole.

When a website, a repository or a database are scanned together, there is one Fix list for all of them and a Data map for
each.

**All checks** is the same result in full, for a compliance team or an auditor. It also counts your policies, which the
Overview leaves to DPDP readiness:

- **Verdict**: how many of the areas *this scan tests* are not met, for example "Not met in 2 of the 4 areas this scan
  tests". A website tests 4 areas on its own; an organisation source also brings in your register and policies.
  The other areas are named, with where they are tested.
- **Issues to fix** by severity (critical, major, minor), how many checks gave a clear result, and the **release gate**
  (Pass, Fail, or Insufficient evidence).
- **Do these first**: the three most severe open items, each with the law and the fix.
- **Results by area**: open an area to see each check, where it was found, the law and the fix.
- **About this scan**: the mode, what was read, the rule-pack version and the legal-review status.
- **Export**: board PDF, findings CSV, JSON, SARIF and a signed evidence pack.

No score, grade or points are shown. Results are technical indicators mapped to the Act and Rules, not a certification.

## History: what was found, and when it was fixed

**Scans** lists every scan with its date, who ran it, what it found **at that time**, and what was new or fixed since the
scan before. Entries are written once. Later changes to your register, policy answers or our checks never alter them.

**Gaps** lists every gap with its life, and one square per scan (red to fix, amber to check, green passed, striped not
checked).

- **Fixed** means a complete scan, at least as deep as the one that found it, read every place again and the check passed. The
  date is when a scan confirmed it; the work may have been done earlier.
- **Not checked again since** means later scans were lighter, stopped early, left the check out or did not find the place. It is not
  a fix. When a table was not there, the page asks what happened: "It was deleted on purpose" or "We lost the right to read it".
- **No longer applies** means that nothing of the gap is left: the table is gone, or a person said that it was deleted on purpose. It
  is never counted as fixed. If the table comes back, the answer is void and the same gap goes on.
- **Came back after a fix** means the same gap was seen again on the same source.
- **Passed after the check changed** means our own check was updated in between, so nobody can call it a fix.

**Waiting for acceptance**, a tab under **Fix**, holds what a scan did not find any more and nobody accepted yet. These problems do not count
as open. Whoever may accept a repair sees them on **Home** under **Waiting for you**. Nobody can accept their own repair; the list says so.

Filter by source, type, status or dates, and press **Download** for a spreadsheet an auditor can read. It holds names,
dates, results and places, never a value. You see only the record of scans you may see.

## Your organisation's records

The tabs **Data register**, **Vendors**, **Notices** and **Policies** hold what you say about yourself.

**Data register.** One entry for each thing you do with personal data, such as "Enrol learners". Seven questions: what you do, why
you need the data, whose data, which data, why it is allowed, how long you keep it, and who else gets it. Nine further facts stand
under **More details**, for example the systems, the notice and the law behind a longer period. An entry says **Complete**, or
exactly what is missing. Write a period as a number, a unit and what it counts from: "3 years after the last sign-in". One type of
data can have a period of its own.

An entry says **Does not match a scan** when a scan of one of its systems found something else, for example: "Email was found in Course
app and is not in this activity". Choose the type, or tick **Not part of this activity**. Your name and the date stand beside that
answer. When people agreed and the period is long, the page asks whether a law wants you to keep the data longer. This is only a question.

Three ways to start: typical activities of your sector, what a scan found in a system, or an Excel file. Typical activities are
suggestions. None of them counts before you saved it, and why it is allowed and how long always stay open for you to say.

*Older entries.* Before, the register had one entry for each type of data. Entries with the same purpose and the same legal basis now
make one proposed activity. Open **Look at them**, compare it with your older entries, give it a short name, and save it. Take a type of data out to split a
proposal, or tick several to put them together. Until you save, everything counts as before. Afterwards the older entries can be read
and deleted, and **Back to the older entries** takes your decision back.

**Vendors.** Everybody who gets data from you, in one list. Services that your scans saw stand on top until you
add them or say **Not a vendor of ours**, with a reason. Such a service comes back when a scan sees it in another system. Vendors from
the older questionnaire are in the list as you wrote them, marked "Taken over, not looked at yet". "We have no vendors" is an answer of its
own; an empty list is not. A vendor that works for you is **Complete** only while a signed contract is running, and when somebody has
read that it asks for safeguards. Otherwise the list says, for example, "No contract" or "Contract not read yet". A contract that ends within 60 days stands on Home under "Due soon".

**Notices.** Each version of a privacy notice, with a link or a file (PDF, Word or text, up to 10 MB). The app reads the text and shows
for each point of section 5 and Rule 3: Found, Not found or Needs review, with the sentence. An open point says why, and
what to write. You can answer **It is in the text**, with the sentence or the page, or **It is missing**. A link is
opened only when you press **Open and read it**.

**Data types.** At the foot of the data register, **Data types you added**:

*Not in the list?* The search in the first step also finds usual other names ("mobile", "employee number"). If your data is
really not there, choose **Not in the list? Add a data type**. One save makes the type and its entry. **Should scans search
for it?** starts on No: the type is then only recorded, and the register and the Data map say "Not searched by scans". With Yes
you give usual column names or a pattern with made-up examples; you may leave the purpose empty and record it later. **Data
types you added** lists them, with Edit and Remove. Before a type is removed you see its entry and can **keep the entry as
text**. Under Policies, Security, More details, you can make an added type stricter.

*One type, several uses.* You may hold phone numbers for invoices (8 years) and for advertising (90 days). Each use is an entry
of its own, with its own purpose. When a type is in the register already, the page asks: **Change this entry** or **Add another
use**. The same purpose twice is refused. A scan cannot know which use a row belongs to. So it compares with the longest of your
limits and names it. Rows that are older than a shorter limit stay a question, and a use without a limit that can be checked is
never a pass. Adding a use never makes a result better.

*Shorter than one year?* Rule 8(3) asks you to keep personal data and logs for at least one year for the purposes in the Seventh
Schedule. The register then shows a hint. You can still save. Rows that are older than your own limit but younger than one year
are a question for you and your lawyer; the scanner does not advise to delete them.

*For which system?* A scan of a system is compared with the activities that name this system under **More details**. A phone number that is
recorded for the delivery in your shop says nothing about a newsletter form on your website. The result is then "recorded, but not for
this system", and it is a question. When an activity names no system, the app asks once: "Which systems is this used in?" Choose the
systems, or **None of these**, for example for paper files. Older entries cannot name a system. Look at them and save them as
activities first.

*A period for each system.* A database for marketing is compared with the period of your marketing, and a database for invoices with the
period of your invoices. When one database serves both, nobody can tell which use a row belongs to, so it is a question.

*Another law, or a legal hold.* Under **More details** you write which other law wants the data longer, with its section and its period.
It keeps the data for its own purpose only: rows that are older than your own period are then a question, and the advice is to stop
using them for anything else. For an order or a legal claim you write since when, until when and who decided it. While it lasts, nobody
is told to delete these rows. When it is over, the app says so.

Under **Import or export** you download the register as Excel or read an Excel or CSV file. One row is one activity, and several entries in one cell
are separated by a semicolon. A file of an older version, with one row for each type of data, works as well. You see every change
before it is saved. A name that we do not know is listed and never guessed, and an empty cell changes nothing.

**Policies.** What you do that no scan can see, in five topics: requests and complaints, consent, security, breach, deleting. Three
more are there only when your profile says that they apply: children and guardians, Significant Data Fiduciary, benefits of the State.
Press a topic to open it. Only one is open at a time.

*Facts in place of promises.* The page asks for a date, a name, a number or a document: "When did you last check who has access?"
"For how many months are logs kept?" If there is nothing yet, tick **Not yet** or **Nobody yet**. This is an honest No, and it becomes an
issue. A field that you leave empty stays open. **Good practice** is marked; the law does not ask for it. A date in the future is refused.

*Each topic has one state:*

| State | What it means |
|---|---|
| Missing: ... | A fact is not there yet |
| You said no: ... | An honest No, or a fact that is less than the law asks, such as logs for 6 months |
| Self-declared, no proof yet | Every fact is there, but nobody has seen a proof |
| Proof seen | Every duty of the topic has a proof: a scan, or a document that somebody read |
| Does not apply | Your profile says so |

*Your earlier answers stay.* A Yes from an older version still counts, and the page says "You said yes on 12 December 2026. Add the
date to prove it." A No stays an issue until you give the fact. Nothing is turned into a date, a name or a document for you.

*Nothing is asked twice.* What a notice must say is read from the notice. What a contract says stands at the vendor. Why data is
needed stands at the activity. Encryption is seen by a scan. **Your earlier answers**, at the end of the page, shows the older answers
that another page answers now, with a link.

Never write a personal value such as an Aadhaar number, or a password, into a field: it is refused and not stored.

**What you said, and what we found** (Overview of your own source) compares your Yes answers with the scan. *Does not match*:
the scan has clear evidence against the answer. *To check*: a warning sign. *Supported*: the checks for it passed, which
is not proof. Everything else is your word only, so keep a document ready. An external check never shows this.

**DPDP readiness** combines the latest scan of every organisation source that is switched on with your register and
policies, area by area (each area takes the worst result). External checks never count.

- **Met:** every scan that tests the area found no problem, and your answers fit the law.
- **Answered, keep your documents ready:** no scan can test this area, and all your answers fit the law. This is your word,
  not proof, so the area is counted apart ("8 of 10 areas met, 1 answered") and never as Met.
- **Not proven yet:** an answer is missing or "Not sure", or a scan still needs your decision.
- **Not met:** a scan found a problem, or you answered "No".

## Demo data

**To show a database scan:** on **Scans**, choose **Database** and press **Load demo database: with problems** or
**Load demo database: without problems**, then **Start scan**. The app starts its own private PostgreSQL server for this, on this computer only, fills
it with made-up data and stops it when the app stops. It never touches a server you run yourself. Without PostgreSQL the
same data is scanned from a file. It uses the PostgreSQL programs it finds; `DPDP_DEMO_PG_HOME` names another folder.

Press **Load demo data** (top-right on the Data register or Policies) and pick a scenario:

- **Positive:** a well-protected organisation. Every policy answer is Yes; the database scan should meet every
  area.
- **Negative:** an organisation with gaps: readable card, Aadhaar, PAN and bank numbers, phone numbers in logs, overdue rows,
  messages after withdrawal and honest No answers. The checks should fail.

Each scenario fills the register and the policies, and adds its database (about 340,000 synthetic rows) as
an organisation source; keep "Scan the scenario's database now" ticked to scan it straight away. "Fill only this page
with the Academy example" loads the fictional Academy organisation into one page and keeps what you already saved.

**Remove demo data** stands beside it while there is demo data. The window first shows what will be removed, what of yours will
be restored, and what will stay. What you entered yourself always stays. A demo entry that you changed stays unless you tick
it. Demo data that an earlier version loaded is only named, and stays unless you tick it. While a scan of the demo database
runs, nothing is removed. The audit log and the history of the register are never deleted. On the command line
`dpdp-guard demo clear` does the same; it names the people, products and documents that stay.

## Code repositories

On **Scans**, choose **Code repository**. There are two ways:

- **Paste a link** to a public repository at GitHub or GitLab.
- **Connect an account** once. Then you see its repositories, tick up to 20, choose the branch of each, and scan them. An Admin
  connects the account; a privacy officer can use it.

To connect, choose GitHub or GitLab. For a server of your own company, open **On your own server?** and type its name.

| Way | What you do |
|---|---|
| Sign in with the browser | Press **Get a code**, open the page that is shown, and type the code there. The button is there only when your installation is registered at the service |
| Access token | Make one that can only read, and paste it. GitHub: a fine-grained token with "Contents: read" and "Metadata: read". GitLab: `read_api` and `read_repository` |

With **Owned by our organisation** ticked, every repository becomes a source, and you can scan it again without typing anything.
We read exactly the branch you chose. If it is gone, the scan does not start and says so; we never take another branch.

**Disconnect** deletes the access here. The sources stay, but cannot be scanned until you connect the same account again. The right
at GitHub or GitLab itself ends only when you take it away there; the page gives you the link.

Not read: other repositories inside a repository (Git submodules) and large files kept elsewhere (Git LFS). The result says how many
other repositories were not read, and the checks that read code do not pass then.

### Several repositories, one product
A web app often has no record of consent, because its API has it. Open the page of the system, then **Product** near the end, and put
both into the same product. Then the app looks in all of them before it says that something is missing.

| What you see | What it means |
|---|---|
| **Handled in** another repository | This code calls that repository and keeps no data itself, or a person said that it looks after this code too |
| **Asked once for the whole product** | Nobody has it. The issue stands once, at the repository that should have it |
| A question: does it cover this code too? | It exists in the other repository, and nothing shows for sure that it is meant for this code |
| **Not checked** | The other repository was not scanned yet. Scan it first |

A problem at one place, such as an Aadhaar number in the code, always stays with its own repository.

## Databases

On **Scans**, choose **Database**. Four steps: choose the database, connect, **Test connection**, and **Choose what to scan**.
The tiles for Amazon, Azure, Google Cloud SQL, Supabase, Neon and MongoDB Atlas fill in the port and say where to find the name of
the server. Is yours not there? Export the tables as CSV and use Files.

**Connect** has two ways. Both ask for the same things.

| Way | What you do |
|---|---|
| **Paste one line** | Paste the connection string that your database service shows, such as `postgresql://reader:password@db.example.in:5432/shop`. It stays hidden. It also chooses the kind of database and the port |
| **Fill in the fields** | Type the server, the database, the user and the password |

If you paste the whole line into **Server**, it moves to **Paste one line**. Write special characters in the password as they are, or with
percent signs. A line that asks for encryption is followed. A line that switches encryption off, names several servers, or starts with
`jdbc:` is not accepted, and the page says why.

| Encrypted line | What it means |
|---|---|
| Automatic | Encrypted when the server offers it. The test says whether it is |
| Required | Without encryption we stop, before the user name and the password are sent |
| Required, and check the certificate | Also proves that it is the right server. You can paste the certificate of your company |

Every table is ticked at first. A table you leave out is not read, and the result names it as "Left out by you". New tables are
scanned and named as new, unless you switch that off.

Use a **read-only** user, ideally on a replica. The page has the commands for PostgreSQL,
MySQL, SQL Server, Oracle and MongoDB. An Admin allows the server first, with one press on the same page or under **Allowed servers**. On a saved database source, **Consent links** say which
table records withdrawals and which holds later processing: with a confirmed link, data used after withdrawal is
reported as Failed. Retention periods come from the data register.

The scanner reads names, types, row estimates and a bounded sample per column, recognises identifiers in memory and
keeps only counts and masked hints. Password, OTP and key columns are never read.

What makes a check fail depends on the type and the place. Aadhaar and card numbers must never be readable; PAN,
passport, voter ID, driving licence, bank account, UPI and ABHA numbers must be encrypted, masked or tokenised. Phone
numbers, emails and dates of birth may be readable in application tables, but not in logs, analytics or test copies.
Names and addresses are listed or need review. The PDF shows what each column needs and what was seen;
you can make a type stricter under Policies, Security, never looser. The full list is in
[Scanner limitations](scanner-limitations.md#what-is-detected-and-how).

An **In-depth** scan of an organisation source also lists **rows to fix**: the primary keys of up to 100 rows per flagged
column, never a value, with **Export fix list (CSV)**. Only Compliance and Engineering Managers see it. It is encrypted
and deleted after 30 days or by the next In-depth scan; `DPDP_ROW_LOCATORS=0` turns it off. Schema only, Standard and
external checks never collect it.

## Files

Many copies of personal data are in exports and lists. Choose **Files** on **Scans**, and then one of two ways:

- **Upload files** from your computer, up to 500 files and 100 MB together. They are checked once: we keep them in memory,
  never write them to a disk, and remove them when the scan ends. Only you (and Admins) see the result.
- **A folder on the list.** The owner of the installation decides which folders may be read, in the setting
  `DPDP_FILE_FOLDERS` on the server (full paths; separate several with `:`, on Windows with `;`), and starts DPDP Guard again.
  Nobody can add a folder in the browser. With Docker, mount the folder first, read-only. Tick **Owned by our organisation**
  to save the folder as a source: then it is compared with your data register, scanned again when you like, and each file can
  be checked again after a fix.

We read Excel (`.xlsx`, also hidden sheets), `.csv`, `.json`, text and log files, PDF and Word (`.docx`), with the checks of a
database. A PDF or Word file that is a privacy notice also gets the checks of a notice. The
**Overview** shows under **What we read**:

- the files that were read, with their rows and sheets,
- the files that could not be opened, why, and what you can do. For example a workbook with a password: save a copy without
  it, or look at it yourself,
- how many files of each other kind were not read: pictures, e-mails, presentations, old Word files (`.doc`), archives and more.

A file that was not read can hold personal data too. So the result never says that there is none, and the checks stay open.
The best fix for an export is often to delete it. DPDP Guard never changes, moves or deletes your files.

An **In-depth** scan of a saved folder also lists **rows to fix** by their row number in the file.

## Command line and CI

```bash
dpdp-guard scan --repo . --url https://www.example.in --out dpdp-report
```

```bash
dpdp-guard scan --db "postgresql://reader:password@db.internal:5432/shop" --no-pdf
```

```bash
dpdp-guard scan --repo . --changed-since origin/main
```

The CLI exits 1 when the gate fails, 2 for insufficient evidence or an incomplete scan, and 0 when it passes, and writes
`report.sarif` and `summary.md`. The gate defaults to `--fail-on CRITICAL` on confirmed findings. Database policy from
the command line: `--policy policy.yaml` with `retention_days: {EMAIL: 1095}` and `consent_links: [...]`. SQLite files
(`sqlite:///file.db`) can be scanned from the command line. `dpdp-guard validate-pack` checks the rule pack. Workflow
examples are in [examples/](examples/).

Try the bundled samples:

```bash
dpdp-guard scan --repo demo/sample-app --out dpdp-report
```

```bash
python demo/sample-db/make_db.py
```

```bash
dpdp-guard scan --db "sqlite:///demo/sample-db/shop.sqlite" --no-pdf
```

## Evidence packs

Export → **Signed evidence pack**. Anyone can check it offline with the public key from `/pack/public-key`:

```bash
dpdp-guard verify dpdp-guard-pack-<scan>.zip --public-key dpdp-guard.pem
```

The signing key is created next to the app's database (`signing-key.pem`) or read from `DPDP_SIGNING_KEY`. Back it up
with the `secret-key` file that seals saved passwords.

## Sign-in and roles

**Single-user installation (default).** With no single sign-on or password set, there is one **Administrator** with
full access and no sign-in screen. Anyone who can reach the server can use it, so keep it on a trusted computer. The
Audit log says so too.

**The sign-in of your company**, with Microsoft, Google, Keycloak or Okta. One service for one installation.

| Setting | Example |
|---|---|
| `DPDP_OIDC_ISSUER` for Microsoft | `https://login.microsoftonline.com/<Directory (tenant) ID>/v2.0`. Never `common`: everybody could sign in |
| `DPDP_OIDC_ISSUER` for Google | `https://accounts.google.com`, with `DPDP_OIDC_DOMAIN` = `example.in` |
| `DPDP_OIDC_ISSUER` for another service | `https://sso.example.in/realms/dpdp` |
| `DPDP_PUBLIC_URL` | `https://guard.example.in`, the address people open. Needed behind a proxy |
| `DPDP_OIDC_CLIENT_ID` / `DPDP_OIDC_CLIENT_SECRET` | from the provider |
| `DPDP_SESSION_SECRET` | 32 or more random characters |
| `DPDP_OIDC_ROLES_CLAIM` | Where the service writes roles. Microsoft: `roles`. Google: none. Others: `realm_access.roles` |

At Microsoft or Google, register DPDP Guard as a web application and enter this address for the answer:
`https://guard.example.in/auth/callback`. At Microsoft choose "Accounts in this organizational directory only".

The service confirms who someone is; DPDP Guard decides what they may do. The first person who signs in becomes
**Admin** and must enter the **setup code** that the server wrote into its log when it started. The Admin invites others
under **People** and gives each a role: **Admin**, **Privacy officer** or **Team member**. A person is known by the ID
of the service, never by the e-mail address. An invitation is found only with an address that the service confirms: the
sign-in name at Microsoft, a verified address at Google. Somebody from another organisation is refused. Roles of the
service count at the first sign-in; after that they are changed under **People**. The permission matrix is in [specs/04-rbac.md](../../specs/04-rbac.md). Without SSO,
`DPDP_PASSWORD` sets one shared password. Every setting is listed in the README.

**Internal websites.** A scan reads public websites. For a website inside your network an Admin opens **Systems**, **Allowed
servers**, **Internal websites** and enters one address with its port, a reason and a last day. Then it can be saved as a
system and scanned. The quick check never reads it. Other internal addresses that its pages ask for stay closed, and the
addresses where a cloud hands out keys can never be allowed.

## Accuracy and performance

Synthetic data only. See [scanner accuracy](../dev/scanner-accuracy.md), [scanner performance](../dev/scanner-performance.md)
and [scanner limitations](scanner-limitations.md).

```bash
python -m bench.accuracy --split all --modes quick,standard,deep
```

```bash
python -m bench.perf db --rows 100000,1000000 --modes quick,standard,deep
```

## Security notes

- A token typed for one scan is used once to download the code and never stored. The access of a connected account, or a token that an
  Admin saves on a source, is kept encrypted like a password and never shown again.
- What is sent where: the access of an account goes only to the server it was made for. We ask that server for the name of the
  account, its repositories and branches, and the code. We send nothing about your results.
- Clones are deleted after each scan. Code is never run.
- Website scans refuse private and internal addresses, and keep no page HTML, cookie values, query strings or field
  values.
- Pictures of public pages are kept beside a website scan for its latest 3 scans. Email addresses, long numbers and PANs
  are masked and form fields emptied before the picture is taken. They open only for people who may see the scan and are
  never in a report file or export. `DPDP_PAGE_PICTURES=0` turns them off and deletes them.
- Database scans connect only to allowed hosts, prove the session is read-only first, and keep counts, never values.
- Files are read from memory or from the owner's list of folders only. A link that leads out of the folder is not followed,
  macros are not run, and a person or a number in the name of a file is masked.
- Identifier values are masked in every output and export.
