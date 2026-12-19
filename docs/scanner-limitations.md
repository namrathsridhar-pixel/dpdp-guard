# Scanner limitations (iteration 2)

These are known, measured or by-design limits. A result never claims more than the scan saw.

## All sources

- **Samples:** findings describe what was inspected. A clean sample does not prove absence ("no matches in N inspected values").
- **No legal conclusions:** results are technical indicators mapped to the bundled Act and Rules. Rule-to-duty mappings are `text-verified`, not counsel-approved.
- **Quick mode:** a screening scan. It never gives a rating or a release Pass, and it reads no database values.

## Website

- **Accuracy figures:** website accuracy is measured on observation-level fixtures. Browser collection is covered by separate browser tests against local sites.
- **Missing reject control (WEB-CON-005):** a banner with no visible reject control returns Needs Review, not Failed, because absence can't be proven from button text alone. It is a false negative in the benchmark (8 of 8).
- **Page depth:** the mode records a link-depth limit, but discovery is the start page plus the sitemap; deeper link-following is not yet enforced. (Remaining work.)
- **Consent journeys:** before any choice, Reject, Accept (only with approval) and Preferences are implemented. The withdrawal-after-acceptance journey and the revisit-after-saved-preference journey are not. (Remaining work.)
- **Language variants:** links to language versions are detected, but English is the only notice language with tested wording rules. There are no Hindi or Kannada fixtures yet, so non-English notices return Needs Review rather than pass or fail.
- **PDF notices:** read locally, up to 60 pages and 10 MiB. Image-only, encrypted or malformed PDFs are reported as unreadable, with a reason; there is no OCR.

## Repository

- **Commit identity:** the commit SHA and branch are not yet recorded or displayed. (Remaining work.)
- **Logging data flow:** a syntax-tree check exists for Python logging calls only. JavaScript and TypeScript use patterns. There is no inter-procedural tracing and no tracing of persistence, analytics or transfer flows yet. (Remaining work.)
- **Phone numbers:** detection relies on the `phonenumbers` library's number types. Some valid-looking numbers it does not classify as mobile are missed (1 benchmark false negative).
- **Gitleaks:** not installed in the benchmark environment. CODE-SEC-003 is therefore Not Tested there, never Passed.
- **Truncated reads:** when the mode's file cap or time limit cuts the read short, "absent from the codebase" rules return Not Tested.

## Database

- **First rows only:** Standard reads the first rows of each table, a bounded sample. Deep spreads its sample across SQLite tables by rowid stride, and PostgreSQL uses TABLESAMPLE on large tables. Other engines read the first rows.
- **Rare values:** these can be missed. On the Academy dataset, Standard missed the single planted value in `import_errors` and Deep found it.
- **Cross-table correlation:** checks such as "notifications queued after withdrawal" are not supported. Use `checks.sql`. This is deferred to cross-source correlation.
- **Credential columns:** password, token, OTP, secret and key columns are classified by name only. Their values are never read.
- **No inferences from samples:** encryption at rest is never inferred from sampled values, and a retention violation is never inferred from old records alone.

## Scan execution

These parts of the brief are not implemented in this iteration:
- one-time credential handles with a 10-minute expiry
- a separate connection test
- the full job-state model (Validating, Discovering, Inspecting, Evaluating, Generating report, Interrupted)
- recovery from interrupted jobs

Today's behaviour:
- Credentials are used once in the worker and never stored for typed scans.
- Scans can be stopped.
- A restart marks running jobs as errored and never restarts them.
