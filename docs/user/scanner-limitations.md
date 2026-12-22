# Scanner limitations

Known, measured or by-design limits. A result never claims more than the scan saw: anything that could not be checked
is shown as **Not checked**, never counted as a pass.

## All scans

- **Samples and time limits:** findings describe what was inspected within the mode's time limit. A clean sample does
  not prove absence ("no matches in N inspected values").
- **No legal conclusions:** results are technical indicators mapped to the bundled Act and Rules. Clause references and
  quotes are verified against the Gazette; how the law is split into duties and checks still needs review by a DPDP
  lawyer.
- **External checks** use DPDP rules only. They are never compared with your data register or policy profile and never
  count in DPDP readiness.
- **Duties that are processes, not systems** (rights requests, breach handling, DPIA, audits) are evidenced by your
  answers in the Policy profile questionnaire, not proven by a scan.

## Website

- **What is read:** public pages reachable within the link depth of the mode, the sitemap, the cookie banner and the
  privacy notice. Nothing behind a login, no form submissions, no purchases.
- **Consent journeys:** before any choice, Reject, a revisit after a saved Reject, and Preferences run by default.
  Accept, and withdrawal after Accept, run only when you approve Accept. See [Website journeys](website-journeys.md).
- **Missing reject control (WEB-CON-005):** a banner with no visible reject control is Needs review, not Failed,
  because absence cannot be proven from button text alone.
- **Languages:** English wording rules are the most complete. Hindi and Kannada notices have fixtures; other languages
  return Needs review rather than pass or fail.
- **PDF notices:** read locally, up to 60 pages and 10 MiB. Image-only, encrypted or malformed PDFs are reported as
  unreadable, with a reason; there is no OCR.

## Code repository

- **What is read:** the latest version of one branch, without running anything. Libraries, build output, minified and
  very large files are skipped; a truncated read turns "absent from the codebase" checks into Not checked.
- **Data flows:** traced within a file for Python, JavaScript/TypeScript, Java and Go; not across services.
- **"Control present" checks** (consent records, rights endpoints, retention jobs) look for code patterns. Finding one
  is a lead, not proof that it works.
- **Gitleaks** must be installed for committed-secret checks; without it CODE-SEC-003 is Not checked, never Passed.
- **Phone numbers** rely on Google's phone-number library; numbers it does not classify as mobile can be missed.

## Database

- **Engines:** PostgreSQL and MySQL/MariaDB in the app; SQLite from the command line and for the bundled samples. SQL
  Server and MongoDB are not supported yet.
- **Access:** a scan sees only what the read-only user sees. Dynamic masking for that user can make readable storage
  look masked.
- **Sampling:** Standard reads a bounded sample per column (PostgreSQL uses TABLESAMPLE on large tables; other engines
  read the first rows). In-depth reads more and spreads the SQLite sample across the table. Rare values can be missed.
- **What makes a check fail:** readable Aadhaar, PAN, card, phone, passport or voter ID values. Other recognised types
  (UPI, IFSC, driving licence, ABHA, IMEI, IP, MAC, IBAN, GPS) are listed for your inventory until the benchmark proves
  them.
- **Free text:** notes and comments are checked for identifiers that have a format, not for names and addresses, which
  would need an AI model; none is used.
- **Use after withdrawal** (DB-CON-001) is Failed only with a confirmed consent link on the source; an automatically
  detected link is Needs review.
- **Credential columns** (password, token, OTP, secret, key) are classified by name only. Their values are never read.
- **No inferences from samples:** encryption at rest is never inferred from sampled values, and a retention breach is
  never inferred from old records alone without a declared retention period.

## Scan execution

- Typed passwords and tokens are held as one-time handles that expire after 10 minutes and are used once by the worker.
- Saved credentials are sealed with the app's secret key and can never be viewed again.
- Scans can be stopped. A restart marks running scans as interrupted and never restarts them on its own.
- Scheduled rescans are off unless the installation switches them on.
