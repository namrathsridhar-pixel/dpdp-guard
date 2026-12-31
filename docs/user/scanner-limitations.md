# Scanner limitations

Known, measured or by-design limits. A result never claims more than the scan saw: anything that could not be checked
is shown as **Not checked**, never counted as a pass.

## All scans

- **Samples and time limits:** findings describe what was inspected within the mode's time limit. A clean sample does
  not prove absence ("no matches in N inspected values").
- **A table that is not there any more:** most databases hide a table when the account loses the right to read it. A scan cannot tell
  this from a deleted table, so the gap stays open until a person says what happened. PostgreSQL also lists tables that the account
  may not read (tested on version 16), so there a missing table is gone. MariaDB hides them (tested on 10.11). SQL Server, Oracle
  and MongoDB were not tested and are treated as if they hide them.
- **Row rules (row level security):** when a rule of the database hides rows from the account, the table counts as partly read and no
  check that covers it passes. A gap in another table can still be fixed, when every place of that gap was read completely. PostgreSQL was tested. SQL Server and Oracle are asked in the way their documentation describes, but this was
  not tested with a real server. SQL Server shows its rules only to an account with the right VIEW DEFINITION; without it the result
  says so. A view that shows only some rows, and SQL Server's Dynamic Data Masking (the account sees masked values instead of the real
  ones), are not recognised.
- **No legal conclusions:** results are technical indicators mapped to the bundled Act and Rules. Clause references and
  quotes are verified against the Gazette; how the law is split into duties and checks still needs review by a DPDP
  lawyer.
- **External checks** use DPDP Act and Rules only. They are never compared with your data register or DPDP questionnaire and never
  count in DPDP readiness.
- **Duties that are processes, not systems** (rights requests, breach handling, DPIA, audits) are evidenced by your
  answers in the DPDP questionnaire, not proven by a scan.
- **Texts in your own words** ("Other, please explain", notes, links to a proof) are kept and shown, not checked. We cannot check a
  text against the law and never open a link, so such an answer stays on Needs review.
- **Personal values in these texts** are recognised by their form: Aadhaar, PAN, card, passport, voter ID and similar numbers, email
  addresses and phone numbers. A name, or a number in an unusual form, is not noticed.
- **Remove demo data** knows exactly what this version loaded. Demo data from an earlier version is recognised only when it is
  still word for word the same, and stays unless you tick it.

## Website

- **What is read:** public pages reachable within the link depth of the mode, the sitemap, the cookie banner and the
  privacy notice. Nothing behind a login, no form submissions, no purchases.
- **Consent journeys:** before any choice, Reject, a revisit after a saved Reject, and Preferences run by default.
  Accept, and withdrawal after Accept, run only when you approve Accept. See [Website journeys](website-journeys.md).
- **A slow site** is read only in part: the visit stops at the time limit, and the report names how many pages were left out.
  Two visits of the same slow site can therefore read different pages and give different answers.
- **Embedded YouTube videos and Facebook plugins** collect data by themselves, also when the site has no advertising of its
  own. They need review; the advertising pixel of Facebook and advertisements of the site still fail the check.
- **Missing reject control (WEB-CON-005):** a banner with no visible reject control is Needs review, not Failed,
  because absence cannot be proven from button text alone.
- **Consent by use (WEB-CON-009)** is read in English, Hindi and Hindi in Latin letters. **Giving up a right (WEB-CON-010)** is
  read in English only. A sentence in another language gives Not tested with the name of the language, also when only one page
  has one. A language that is written in Latin letters and is neither English nor Hindi is noticed for the larger European
  languages, Malay and Indonesian, not for Tamil or Telugu in Latin letters.
- **Languages:** English wording rules are the most complete. Hindi and Kannada notices have fixtures; other languages
  return Needs review rather than pass or fail.
- **Notices in other words:** a right is recognised when one sentence gives the person an action on their own data ("You
  are entitled to review which information we handle about you"). One contact given for every request about personal data
  counts as the route for access, correction and erasure, not for withdrawal, grievance or the Board.
- **Refusing cookies:** if "Allow necessary only" opens a second panel, the scan switches the optional purposes off and
  saves, and reports that refusing takes two clicks. A panel it cannot read is left alone and needs review.
- **Open-ended lists** ("examples of data that might be collected") need review; they never fail. How long cookies last is
  advice only: the Act and Rules do not ask a notice to say it.
- **Pictures** show public pages as a first-time visitor sees them. Email addresses, long numbers and PANs are masked;
  names and faces that a site publishes on those pages are not. A PDF notice has no picture. A picture is an aid: no check
  is decided from it.
- **PDF notices:** read locally, up to 60 pages and 10 MiB. Image-only, encrypted or malformed PDFs are reported as
  unreadable, with a reason; there is no OCR.
- **Form fields** are matched to the types below by autocomplete token, name or label. This is an inventory: it does not
  change a website check. Labels in Indian scripts are not matched yet.
- **Accuracy figures** for websites are measured on observation-level fixtures; browser collection is covered by separate
  browser tests against local sites.

## Code repository

- **What is read:** the latest version of one branch, without running anything. Libraries, build output, minified and
  very large files are skipped; a truncated read turns "absent from the codebase" checks into Not checked.
- **Data flows:** traced within a file for Python, JavaScript/TypeScript, Java, Go, PHP and C#; not across services. A call
  whose name is built while the program runs cannot be followed, and the result says so.
- **Old versions:** passwords and keys that were deleted from the files are looked for in the last 50, 200 or 1,000 commits
  of one branch, by mode. Other branches and tags are not read. The history is read through an own, empty Git folder, so
  that settings in a folder from somebody else cannot start a program.
- **What Gitleaks finds** by a name such as "key" is dropped when the value is four or more plain words, such as the web
  address of a product. A pointer to a secret store is no password. The app key of Firebase and the site key of a captcha go
  to every visitor: they need review and never fail.
- **SMS and e-mail services** are known by the name of their library (Twilio, SendGrid, the message services of AWS and
  others in the same list). When the calls through such a library cannot be followed, the result is "could not confirm". A
  service with a library that the scan does not know is not seen.
- **Test folders** are known by their usual names, also those of Android and Gradle (`src/androidTest`) and modules such as
  `api-test`. What is found there is shown as test data and never fails.
- **"Control present" checks** (consent records, rights endpoints, retention jobs) look for code patterns. Finding one
  is a lead, not proof that it works.
- **Gitleaks** must be installed for committed-secret checks; without it CODE-SEC-003 is Not checked, never Passed.
- **Phone numbers** rely on Google's phone-number library; numbers it does not classify as mobile are found only beside a word
  for a phone or `+91`, and are a question for a person. "Spoke to Meena (71...) today" has no such word and is missed.
- **Personal data in logs:** Python, JavaScript, TypeScript, Java, Go, PHP and C# are read by syntax tree; other languages use
  patterns. An IP address or device ID in a log is not reported, because a log may hold it (Rule 6(1)(c)).
- **Files used as a log** are found in the same seven languages when the code names them log, debug, dump, trace or tmp, or adds
  lines to a text file. Not reported: a file that is written anew under a name the scan cannot see with content it cannot see
  (`write(path, data)`), and a CSV file named as an export. Error objects written to a log are not reported either.
  Not followed yet: a PHP `SplFileObject`, and in JavaScript and TypeScript a write stream that is kept in a field of a class
  and the file handle of `open` from `fs/promises`. In a new test of 12 cases, two for each language, 9 were found; the other
  three were of these kinds.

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
| Name | Offline list: Offline list of Indian names: needs review, never proof | Yes | Allowed with access controls | No |
| Address | Offline list: PIN code with an address word or an Indian place: needs review, never proof | Yes | Allowed with access controls | No |
| Location | Format and context: Latitude and longitude pair next to a location word | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Date of birth / age | Format and context: A date or age from 0 to 120 in a birth-date or age column | Yes | Allowed with access controls | Only in logs, analytics or test copies |
| Child / guardian data | No | Yes | Protect | No |
| Gender | No | Yes | Allowed with access controls | No |
| Device / online identifier | Format and context: IMEI by its check digit, MAC address, IP address next to a device word | Yes | Allowed with access controls | Only in analytics or test copies |
| Caste or tribe | Offline list: GEN, OBC, SC, ST or EWS in a table about people: needs review, never proof | Yes | Protect | No |
| Religion or belief | Offline list: A short list of religions in a table about people: needs review, never proof | Yes | Protect | No |
| Income or salary | No | Yes | Protect | No |
| Pregnancy or maternity | No | Yes | Protect | No |
| Mental health | Offline list: A short list of conditions in a table about people: needs review, never proof | Yes | Protect | No |
| Identifier you issue (employee code, enrolment ID) | No | Your own ID columns | Allowed with access controls | No |
<!-- types:end -->

- **Protection expected** is this product's reading of "appropriate" security in Rule 6(1)(a). The Act does not list a protection for each type. An organisation can make it stricter in DPDP questionnaire, never looser.
- **Data types you added** (Data register) are listed or need review. They never fail a check, because nobody has measured their false alarms.
- **One type with several uses.** A scan cannot know which use a row belongs to. It compares with the longest limit and names it.
  Rows that are older than a shorter limit need a person's look. The export of the register has a line for each use.
- **A type that is only recorded** ("Should scans search for it?" on No) is not searched by scans. The Data register and the Data map say so. It is never shown as "not found".
- **Two scans that did not search for the same types** are not compared for those types: "What's new" and the comparison say so.
- **The name of an added type** needs Latin letters or digits, and at most 60 characters. A name only in Hindi script is not possible
  yet.
- **Checksum luck:** about 1 in 10 random numbers passes a check digit. When a column of long numbers matches no more often than luck explains, it is not reported. A few real Aadhaar or card numbers mixed into thousands of order numbers can therefore be missed.
- **Names and addresses in text** are compared with a small offline list of Indian names and places. A name outside the list is not found. No AI model is used, local or cloud.

## Database

- **Hidden values:** a token, hash or masked value cannot be read, so its type comes from the column's name and its
  protection from the shape of the values. A misleading name does not help or harm: readable values are always checked
  (`pan_encrypted` with readable PANs fails, and so does an Aadhaar number in `note_code`). A column with a vague name that
  holds only hidden values is not identified. Declare it in the data register.
- **Engines:** PostgreSQL, MySQL/MariaDB, SQL Server, Oracle and MongoDB in the app; SQLite from the command line and for
  the bundled samples. The same made-up shop gives the same findings and counts on all of them. SQL Server was tested with
  version 2022, Oracle with 26ai Free and MongoDB with 7.0; other versions were not tried.
  The newer comparisons of consent and of a parent's yes were tried on PostgreSQL 16, MariaDB 10.11 and SQLite, and not yet
  on SQL Server and Oracle. When a database cannot answer, the check says "could not confirm".
- **SQL Server** has no read-only session. The scan sends only `SELECT` and never commits, and "Test connection" says so when
  the account could change data. The line is always encrypted; the certificate is checked for Azure SQL only.
- **Oracle:** the name of the service is asked for, not the older SID. Every transaction is read-only. The scan does not
  encrypt the line itself (the password is never sent as it is): use a private network. XML and LONG columns are read in
  the sample, but not searched row by row. Oracle refuses a table that was changed a second before the scan;
  the result then says that it could not be read.
- **MongoDB:** a collection is shown as a table and a field as a column; a field inside another is written
  `contact > email`, and a list is read as JSON. Up to 100,000 documents (or 60 MB) of a collection are copied into memory,
  never to disk. Of a larger one the scan copies a random sample of up to 20,000; the search for rare numbers, the counts and
  the retention check then run on the server, for every document. Consent dates and links by value between such large
  collections are not compared, and the result says so. Fields whose names look like values (a phone number as a key) are not
  read one by one. MongoDB has no declared keys, so links between collections come from names and values.
- **Access:** a scan sees only what the read-only user sees. Dynamic masking for that user can make readable storage
  look masked.
- **Random sample, not every row:** Standard reads up to 100 values per column and In-depth up to 1,000, chosen at random.
  Small tables use a random sort, large PostgreSQL tables use `TABLESAMPLE`, and other large tables are read from random
  places by primary key. A large MySQL table without a number as its primary key, or a database that refuses, gives the
  first rows; the report says which method each table got.
- **Exact counts** are rows that match the format. SQLite also applies the check digit; PostgreSQL and MySQL cannot, so
  their count can be slightly high. If the database does not answer in time, an estimate is shown and labelled.
- **JSON columns** are read field by field, up to 200 fields a row and 8 levels deep. A field name that may itself be
  personal data is shown as `*`.
- **Stored files** (JPEG, PNG, PDF, HEIC, WebP, TIFF, GIF) are recognised from their first 16 bytes. They are never opened
  and there is no OCR, so the scan cannot say what they show.
- **Linked tables** are followed for up to 3 links. Links that are not declared are guessed from column names and shown
  as such.
- **Rare numbers.** A sample can miss what is in a few rows only. So the database searches every row for Aadhaar, PAN, card,
  UPI and ABHA numbers (in logs and test copies also phone numbers and email addresses). It also searches for passport,
  voter ID, driving licence and bank account numbers, but only where a word names the number ("passport no. M1234567",
  in English and ten Indian scripts): one letter and seven digits alone can be an order code, and is not reported. An
  account is a bank account only when the text also speaks of a bank or a payment; else it is listed as an ID number. On
  153 made-up sentences kept apart while building, 84% of such numbers were found, with no false alarm in 89 others. A column
  with more than 3,000 look-alikes is not searched to its end, and the result says so. Standard does this for tables up to
  1 million rows, In-depth for all, within a time limit of one minute for each table. About one random 12-digit number in ten
  passes the Aadhaar check digit, so a find counts as Fix only when luck is ruled out (less than one chance in a million),
  or when the word for it stands before the number. Real numbers hidden among thousands of other numbers of the same length
  in one column cannot be told apart. A search reads whole tables: use a replica or a quiet hour for a busy database.
- **Categories.** Every column about a person gets one of 16 categories, such as health or money, from its type, its name or
  the note that the database keeps about it. The text of a note is read and never kept. A category is a label: it never
  passes or fails a check. On 170 made-up columns kept apart while building, 78% got the right one, 12% a wrong one and 10%
  none. A name that says nothing, without a note, stays "about a person".
- **Phone numbers in logs.** Ten digits that begin with 6 to 9 are a phone number or an order number. They count as Fix only
  when `+91` or the nearest word says so ("OTP sent to 98...", in English and ten Indian scripts); else a person decides. The
  answer does not depend on which rows the sample meets.
- **Views** are listed with their columns, by name only: they show data of the tables, so nothing is read or counted twice.
  A stored view (materialized view) keeps a copy of the data and is read like a table. Who may open a view is not read.
- **Message templates** in a table are recognised by their placeholders (`{{diagnosis}}`, `##pan##`). A private detail in one is
  a question for a person, never a failed check. Placeholders that are only numbered (`{{1}}`, `{#var#}`) say nothing.
- **What has no number format**, such as names, addresses and illnesses in text, is seen in the sample only. The result says
  how sure that is.
- **Links by values** are looked for when no key and no name shows one: at least 5 different values, 95% of them found in a
  key of a table about people. Numbers up to 5 digits, and numbers without gaps, prove nothing and only become a hint in the
  question. The search takes at most a minute; what was not compared is said under "How this was checked". Such a link lists
  columns as being about a person. It never fails a check, and a link to another database is not seen.
- **Rows to fix** are listed only by an In-depth scan of an organisation source: up to 100 primary keys per flagged
  column, encrypted for 30 days. Schema only, Standard and external checks never collect them. There is no list when the
  table has no primary key, when the key is itself personal data, or when the type has no fixed format.
- **A format alone is not proof.** A find is a question ("Check") and not a "Fix" when something speaks against it: most numbers of
  that form fail the check digit, at most five values stand on many rows each (your own helpline or UPI ID), the codes share
  their first letters, the address belongs to a team or a program, or the table is about machines, animals or companies. The
  reason stands beside the find. A bank account or UPI ID of a vendor is a question too: the vendor may be a company or one person.
- **A column named token** is still read. If nearly all its values are valid Aadhaar, card or PAN numbers, it is a Fix: the
  values cannot say whether they are tokens that only look like the real numbers. Passport, voter ID, licence and bank account
  numbers have no check digit, so in such a column they are a question.
- **Copies for tests:** series such as user001@, user002@ are a question. Realistic made-up names cannot be told from real ones.
- **Use after withdrawal** (DB-CON-001) is Failed only with a confirmed consent link on the source, and when the data was
  used on a later day than the withdrawal. Use on the same day, a status or a decision the scan does not know, and the delivery of
  goods (s.6(5): goods already ordered and paid for) are Needs review. So is a link that the scan found by itself.
- **Credential columns** (password, token, OTP, secret, key) are classified by name only. Their values are never read. A
  column named for a protected identifier, such as `card_token`, is read to see that it really holds tokens.
- **No inferences from samples:** encryption at rest is never inferred from sampled values, and a retention breach is
  never inferred from old records alone without a declared retention period.

## Files

- **What is read:** Excel (`.xlsx`, `.xlsm`), CSV and other text tables, JSON and JSON lines, text files, logs, PDF and Word
  (`.docx`). Presentations, old Word files (`.doc`), pictures, sound, e-mails, archives, web pages, program code, copies of databases and old Excel files (`.xls`,
  `.xlsb`) are counted by kind and not opened. In a workbook, comments, pictures, attached files and the data behind a pivot
  table are not read, and the result says so.
- **PDF and Word:** the text and the answers in form fields are read, by a separate process with limits: 50 MB, 500 pages,
  5 million characters and 60 seconds for one file. A location is a page, a paragraph, or a row of a table. Pictures and
  attached files inside are not read, and the result says so. A scanned PDF has no text and is "Not checked". A number that is
  split over two lines is not seen.
- **Privacy notice in a file:** recognised by the name of the file or by a heading in its first lines. A notice under another
  heading gets the search for personal data only.
- **Limits:** up to 5,000 files and 500 tables in one scan, 1 million rows of one table, and 400 MB for all tables together,
  because the copy lives in memory. What is over a limit is named and never passes. An upload holds up to 500 files.
- **Passwords:** a protected workbook is not opened. There is no field for its password, on purpose.
- **Rows:** every row is searched for numbers with a format. Names, addresses and illnesses have none, so they are seen in the
  rows that are looked at closely only: 100 in Standard, 1,000 in In-depth.
- **Digits that Excel dropped:** a long number shown as `1.23457E+11` lost its last digits in the file itself. It is a question
  for a person.
- **Who can open a file** is not checked, and copies in mails, downloads or shared folders are not seen.
- **Check this file again** reads one file of a saved folder. It cannot show that the data was not copied into another file:
  the next scan of the folder does. An uploaded file has to be uploaded again.

## Scan execution

- Typed passwords and tokens are held as one-time handles that expire after 10 minutes and are used once by the worker.
- Saved credentials are sealed with the app's secret key and can never be viewed again.
- Scans can be stopped. A restart marks running scans as interrupted and never restarts them on its own.
- Scheduled rescans are off unless the installation switches them on.
