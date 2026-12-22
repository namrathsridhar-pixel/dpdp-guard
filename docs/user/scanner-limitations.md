# Scanner limitations (iteration 2)

These are known, measured or by-design limits. A result never claims more than the scan saw.

## All sources

- **Samples:** findings describe what was inspected. A clean sample does not prove absence ("no matches in N inspected values").
- **No legal conclusions:** results are technical indicators mapped to the bundled Act and Rules. Rule-to-duty mappings are `text-verified`, not counsel-approved.
- **Quick mode:** a screening scan. It never gives a rating or a release Pass, and it reads no database values.

## Website

- **Form fields** are matched to the list below by autocomplete token, name or label. This is an inventory: it does not change a website check. Labels in Indian scripts are not matched yet.
- **Accuracy figures:** website accuracy is measured on observation-level fixtures. Browser collection is covered by separate browser tests against local sites.
- **Missing reject control (WEB-CON-005):** a banner with no visible reject control returns Needs Review, not Failed, because absence can't be proven from button text alone. It is a false negative in the benchmark (8 of 8).
- **Page depth:** the mode records a link-depth limit, but discovery is the start page plus the sitemap; deeper link-following is not yet enforced. (Remaining work.)
- **Consent journeys:** before any choice, Reject, Accept (only with approval) and Preferences are implemented. The withdrawal-after-acceptance journey and the revisit-after-saved-preference journey are not. (Remaining work.)
- **Language variants:** links to language versions are detected, but English is the only notice language with tested wording rules. There are no Hindi or Kannada fixtures yet, so non-English notices return Needs Review rather than pass or fail.
- **PDF notices:** read locally, up to 60 pages and 10 MiB. Image-only, encrypted or malformed PDFs are reported as unreadable, with a reason; there is no OCR.

## Repository

- **Commit identity:** the commit SHA and branch are not yet recorded or displayed. (Remaining work.)
- **Logging data flow:** Python, JavaScript, TypeScript, Java and Go are read by syntax tree; other languages use patterns. An IP address or device ID in a log is not reported, because a log may hold it (Rule 6(1)(c)). There is no inter-procedural tracing and no tracing of persistence, analytics or transfer flows yet. (Remaining work.)
- **Phone numbers:** detection relies on the `phonenumbers` library's number types. Some valid-looking numbers it does not classify as mobile are missed (1 benchmark false negative).
- **Gitleaks:** not installed in the benchmark environment. CODE-SEC-003 is therefore Not Tested there, never Passed.
- **Truncated reads:** when the mode's file cap or time limit cuts the read short, "absent from the codebase" rules return Not Tested.

## What is detected, and how

The same list is used for databases, code and website forms. "Can fail a check" means that a readable value, in a place where this type needs protection, gives Failed. Everything else is listed or needs review.

<!-- types:start (checked by tests/unit/test_catalogue.py against the rule pack) -->
| Type | Found by value | Found by name | Protection expected | Can fail a check |
|---|---|---|---|---|
| Aadhaar number | Checksum: 12 digits with the Verhoeff check digit | Yes | Never readable | Yes, when readable |
| PAN | Format: PAN format with a valid holder type | Yes | Protect | Yes, when readable |
| Passport number | Format and context: Passport format next to a passport word | Yes | Protect | Yes, when readable |
| Voter ID | Format and context: EPIC format next to a voter word | Yes | Protect | Yes, when readable |
| Driving licence | Format and context: State code, year and number next to a licence word | Yes | Protect | Yes, when readable |
| Other government ID (ration card, MGNREGA job card) | No | Yes | Protect | No |
| Bank account | Format and context: 9 to 18 digits next to an IFSC or bank word; IBAN by its check digits | Yes | Protect | Yes, when readable |
| Payment card | Checksum: Card number ranges with the Luhn check digit | Yes | Never readable | Yes, when readable |
| UPI ID | Format: Name @ a known UPI handle | Yes | Protect | Yes, when readable |
| Health data | Format and context: 14-digit ABHA number next to an ABHA word; other health data by name | Yes | Protect | Yes, when readable |
| Biometric | No | Yes | Never readable | No |
| Password / credential | Never read | Yes | Never readable | No |
| Phone number | Format: Indian numbering plan (phonenumbers library) | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Email | Format: Email format; shared mailboxes and example domains are not counted | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Name | Offline name and place list: Offline list of Indian names: needs review, never proof | Yes | Allowed with access controls | No |
| Address | Offline name and place list: PIN code with an address word or an Indian place: needs review, never proof | Yes | Allowed with access controls | No |
| Location | Format and context: Latitude and longitude pair next to a location word | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Date of birth / age | Format and context: A date or age from 0 to 120 in a birth-date or age column | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Child / guardian data | No | Yes | Protect | No |
| Gender | No | Yes | Allowed with access controls | No |
| Device / online identifier | Format and context: IMEI by its check digit, MAC address, IP address next to a device word | Yes | Allowed with access controls | Only in analytics or test copies |
| Identifier you issue (employee code, enrolment ID) | No | Your own ID columns | Allowed with access controls | No |
<!-- types:end -->

- **Protection expected** is this product's reading of "appropriate" security in Rule 6(1)(a). The Act does not list a protection for each type. An organisation can make it stricter in Policy profile, never looser.
- **Your own types** (Data register) are listed or need review. They never fail a check, because nobody has measured their false alarms.
- **Checksum luck:** about 1 in 10 random numbers passes a check digit. When a column of long numbers matches no more often than luck explains, it is not reported. A few real Aadhaar or card numbers mixed into thousands of order numbers can therefore be missed.
- **Names and addresses in text** are compared with a small offline list of Indian names and places. A name outside the list is not found. No AI model is used, local or cloud.

## Database

- **Random sample, not every row:** In-depth reads up to 100 values per column, chosen at random. Small tables use a random sort, large PostgreSQL tables use `TABLESAMPLE`, and other large tables are read from random places by primary key. A large MySQL table without a number as its primary key, or a database that refuses, gives the first rows; the report says which method each table got.
- **Rare values** can still be missed. The exact count is made only for columns where the sample already found something.
- **Exact counts** are rows that match the format. SQLite also applies the check digit; PostgreSQL and MySQL cannot, so their count can be slightly high. If the database does not answer in time, an estimate is shown and labelled.
- **JSON columns** are read field by field, up to 200 fields a row and 8 levels deep. A field name that may itself be personal data is shown as `*`.
- **Stored files** (JPEG, PNG, PDF, HEIC, WebP, TIFF, GIF) are recognised from their first 16 bytes. They are never opened and there is no OCR, so the scan cannot say what they show.
- **Linked tables** are followed for up to 3 links. Links that are not declared are guessed from column names and shown as such.
- **Rows to fix** (In-depth) lists up to 100 primary keys per flagged column, encrypted for 30 days. There is no list when the table has no primary key, when the key is itself personal data, or when the type has no fixed format.
- **Credential columns:** password, token, OTP, secret and key columns are classified by name only. Their values are never read.
- **No inferences from samples:** encryption of the disk is never inferred from sampled values, and a retention violation is never inferred from old records alone.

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
