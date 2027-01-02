# Changelog

All notable changes to DPDP Guard are recorded here. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). The application version (`pyproject.toml`) and the
rule-pack version (`rulepack/VERSION`) are versioned separately; rule-pack versions are noted where they changed.

This file was written from the Git history on 2026-12-20 and is kept up to date since. No release has been tagged yet,
so the dates below are the dates the work landed, not release dates.

## [Unreleased]

### Security
- **Each scan runs in a process of its own.** **Stop** now ends every scan, also one of a website or of code, and one that still waits. A scan
  that needs too much memory or disk is ended, and says why. Its folder is always deleted.
- **The browser that scans websites cannot be led inside a network.** Every connection is checked and goes to exactly the checked address.
  Before, a redirect in a frame, a WebSocket, a call between browsers and a changing name server could reach an address inside.
- Git, Gitleaks, the readers and the browser do not get the passwords and keys of the app any more. In Docker the app does not run as root.
- **Sign-in with Microsoft and Google only for the own organisation.** The server does not start with a setting that lets everybody in. The
  first Admin needs the setup code from the log of the server.

- **The audit log is numbered and sealed.** A line that somebody changed, removed or added in the database shows on the page Audit log, with its
  number. Each evidence pack names the last line. A change and its line in the log are one save now.
- A save that broke off in the middle left its first half for the next save. It is taken back at once now.

### Added
- **A repair that waits has its own place.** Home shows **Waiting for you** to whoever may accept a repair, and **Fix** has the tab **Waiting
  for acceptance** with the button in each row. Whoever repaired an issue sees it there without the button, and why. Before, such an issue
  stood under **Closed**, and nobody was told. The number of open issues is counted as before.
- **Connect a database with one pasted line.** **Paste one line** and **Fill in the fields** stand side by side. A line in the field **Server**
  moves to the right place. The line chooses the kind of database, a password in it may hold @ : / ? # %, and a cloud's `sslmode=require` is
  kept. The line stays hidden, and no error repeats a part of it. A password with a + works for MongoDB now.
- **The demo is a whole company now.** `dpdp-guard demo seed` makes an online school for adults: two code repositories that work together, a
  website before and after the repair, six activities, six vendors, a notice in two versions, policies with facts, two requests and one closed
  exercise. Every day is counted from today. `--no-records` leaves the records out. Issues have owners and dates, one repair waits to be
  accepted, and two documents were handed in by one person and accepted by another.
- **Several repositories, one product.** Put the repositories of one product together on the page of a system. A record of consent, a way to
  complain or the deletion of old data is then asked once for the product. What another repository has counts only when this code calls it
  and keeps no data of its own, or when a person says so. Else it is a question. A repository that nobody scanned is "Not checked", never
  "Not found". A problem at one place always stays with its own repository.
- **A scan and your records side by side** (rule pack 1.19.0, 78 checks). Each of these only asks, it never says "wrong": the notice names
  another time to answer a complaint than your records; the notice names another e-mail address; a service gets personal data, and your
  list of vendors does not fit; every account of the database may read a table with personal data. The addresses are compared while the
  scan runs and are not kept. A vendor without a valid contract now also shows in which system a scan saw it.
- **Internal websites can be scanned** when an Admin allows the exact address, with a reason and a last day, under Allowed servers. Only in My
  organisation, never in a quick check. Each use is in the audit log.

### Changed
- Home says "Your target" or "Set by law" beside a request, and the lists of the records break no word in the middle.
- **Three roles: Admin, Privacy officer, Team member.** A team member sees the systems that an Admin shared with them and the single issues
  that somebody gave to them, and may run quick checks. Compliance Manager is now called Privacy officer. Engineer, Contributor and Viewer
  stay for the people who have them and are given to nobody new. Nobody gets more rights by this update.
- **One right ends with this update:** an older Contributor could start a scan of any saved system whose address they knew, although they
  could not open it. Now a Contributor scans only the systems that an Admin shared with them, as the specification always said. Share the
  systems on the page of each system.
- **Who is the same person** is decided by the ID and no longer by the name. Who approves alone sees "Not checked by a second person".
- A person can get a last day on the page People. After it the access ends at the next click.

### Removed
- The guided view (`DPDP_VIEW`) and the pages Journey, What's new, Scan, Fix and Ask. The five steps and the list of issues took their
  place, and every old address leads there. An issue whose table was not found again says "Not checked again" in the list too.

### Added
- **The data register says what you do.** An activity such as "Enrol learners" has its data, its people, its legal reason, its period and
  its vendors. Older entries become proposals, one for each purpose and legal basis. They count as before until a person confirms,
  changes, splits or joins them. Nothing is converted by itself, and nothing is made up.
- **Vendors and notices are lists of their own.** One list of vendors with the data they get, the country, the contract and its dates.
  Services that a scan saw stand on top. A notice has a version, a date and its text as a link or a file, and the app shows which points
  of section 5 and Rule 3 are in it, why a point is open, and what to write.
- **The register as Excel, out and in again**, with one row for each activity. Files of older versions still work, and every change is
  shown before it is saved. The file to fill in has a sheet "Choices" with every allowed word, and lists to choose from.
- **Policies ask for facts, not for promises.** Five topics, and up to three more when the profile says that they apply, take the place of
  the thirteen steps. Each asks for a date, a name, a number or a document, and has one state: "Missing: ...", "Self-declared, no proof
  yet" or "Proof seen". An older Yes stays and asks for the date. An older No stays an issue until the fact is there. Nothing is asked
  twice: what a notice, a contract, an activity or a scan says is read there. Logs for less than 12 months are an issue.
- **Three duties that were missing.** A purpose that no law forbids (s.4), directions of the Data Protection Board (s.27(2), s.32), and
  requests of the Government that must stay secret (Rule 23(2)). Each has its exact words and its page. A letter of the Board and a
  request of the Government are new types under Requests and breaches, with the 60 days for an appeal. Vendors are asked whether they
  keep data and logs for one year (Rule 8(3)).
- **Questions that are closer to the law.** "The parent tells us their identity and age" is a question now: the cases in Rule 10 want
  details that a trusted body issued. The answer to "see my data" names what you do with the data and which data each company got
  (s.11(1)). Three years without contact start at the latest of three dates (Third Schedule).
- **Who answers questions about personal data** (`WEB-DPO-001`, s.8(9)). A grievance officer for complaints alone is "Needs review" now.
  "Questions about your personal data? Write to privacy@..." is enough, with or without an officer. Questions about an order, a job or
  another company are not. Websites, notices in files and the notice page read with the same rule.
- **Exemptions and transfers that were lost.** Research is a legal reason now and asks for the standards of the Second Schedule (s.17(2)(b),
  Rule 16). An exemption by purpose for children (Rule 12(2)) turns "Failed" into a question. Data that goes abroad without a vendor is
  asked about too (s.16).
- **Each system is compared with its own activities.** A type of data that is recorded for another system is now a question: "Phone number
  is in your records, but not for Website". Before, this passed. An activity that names no system is asked about once, not once for each
  type of data. An issue that was open before stays the same issue.
- **Each system has its own periods.** A marketing database is compared with the marketing period and not with the period of the invoices.
  The period of another system is no reason to pass.
- **A longer period has a reason.** An activity holds the other law with its section and its period, and a legal hold with its start, its
  end and who decided it. The data is kept for this reason only. Nobody is told to delete rows under a legal hold.
- **Why do you need it?** An activity asks this once for each sensitive type of data, such as health or caste.
- **The list of vendors shows one state**, the most important one, and "and 4 more". The page of the vendor shows all of them.
  "When the contract was signed is missing" is now "Signing date missing".
- **"Complete" means complete.** A vendor that works for you is complete only while a signed contract is running and somebody has read
  that it asks for safeguards. An activity is complete only when no scan of its systems says something else, for example "Email was found
  in Course app and is not in this activity". A person can say that it is not part of it, with name and date.
- **The history of an entry shows the old and the new value**, and a service that a scan saw can be marked "Not a vendor of ours", with a
  reason. It comes back when a scan sees it in another system.
- **The whole demo can be shown, from the first page to the evidence pack.** In the made-up database one press repairs an issue, so that the
  next scan finds it fixed and a second person accepts it. The button reaches the app's own demo data only. **Prove** now offers the
  evidence pack of each system. A browser test walks the 12 steps on a computer and on a phone.
- **PDF and Word files** (`.docx`), in a folder or uploaded: searched for personal data, with the page, the paragraph or the row of a
  table as the location. A privacy notice in such a file gets the checks of a notice. Each file is read by a separate process with limits
  of time, memory, pages and text. A scanned, protected or broken file is "Not checked", with the reason.
  Comments and the answers of a form are read as well. A contact in a file is a question, because the Act asks for a published one.
- **Each issue says "Required by law", with the section, or "Good practice".** It also says how much work the repair is (Small, Medium or
  Large, with the reason, never in hours) and how many people it can be about. The lists are sorted by result, severity, people and
  effort. **Download as a plan** gives the list of issues with the same facts; the plan of one system has the same columns.
- **Whose number is this?** For a phone number in the code, a person answers "Our business number", which closes the issue with name and
  date, or "A person's number", which makes it a problem to fix. The answer holds for that file and that name, until the number there
  changes. The number is never kept, and no hash of it.
- **Connect an account at GitHub or GitLab**, also on a company's own server: sign in with a code or an access token, see the list of
  repositories, tick several, choose the branch, and scan them again later without typing. The access is kept encrypted and goes only to
  the server it was made for. Links to gitlab.com can be pasted too. Tested against a stand-in, not against the real services.
- **Connect a database in four steps**: choose (also Amazon, Azure, Google Cloud SQL, Supabase, Neon, MongoDB Atlas), connect, test, and
  choose schemas and tables. The test says each point apart. An encrypted line can be required, and the certificate checked. Tables left
  out are named in the result and never pass; new tables are scanned and named.
- **Rule 5, benefits and services of the State** (rule pack 1.17.0, 59 duties): a new duty L3, one question that decides whether it
  applies, and six questions about the standards of the Second Schedule. Accuracy, time limit and security are linked to the questions
  that ask for them already.
- The official correction of the Rules (G.S.R. 892(E), 10 December 2025) opens beside the Act, the Rules and the Order. Only words
  change. No duty and no date changes.
- The two made-up databases (with and without problems) are always on the Database tab, not only in demo mode. With a company sign-in they are
  off; `DPDP_DEMO_DATABASES` decides otherwise.
- The Removal of Difficulties Order, 2026 (S.O. 5458(E), 6 October 2026): the two duties it touches show the new words of section 9(1)
  and section 10(2)(c)(ii) and open the Gazette text. No duty and no check changes.
- `Start-DPDP-Guard.bat`: start the app on Windows with a double-click.
- A guide to let other people test one copy behind a password, with a file of made-up customers (`docs/user/hosting.md`).
- **A new view: Scan, Fix, Prove.** It leads from one thing to do to the next: the start page names the next problem, "Fix" shows one
  problem at a time (as per the DPDP Act, what we found, what should be there, done when), and "Prove" asks one question at a time.
  Everybody chooses with "Try the new view" and "Back to the classic view" in the menu; the classic view is unchanged.
  It is off by default. `DPDP_VIEW=choice` lets everybody choose, `DPDP_VIEW=guided` makes it the first view.
- **Journey of your data** (from DPDP readiness): choose a kind of data, such as phone numbers, and see where your scans saw it: in
  a form, in the code, in a log, sent to another company, in a database, in files. What must be fixed is the same as on the result
  pages. A step that nobody scanned says "Not looked at yet", and one that was read in part says so.
- **What's new**: only the new places with personal data and the new companies since the scan before. Two scans that did not look
  equally deep are not compared.
- **Remove demo data.** A window shows first what will be removed, what of yours will be restored and what will stay. Your own entries
  always stay, changed demo entries stay unless you tick them, and a mistake in the middle changes nothing. `dpdp-guard demo clear`
  does the same on the command line and also removes the sources and scans of `demo seed` when nobody changed them.
- **"Other, please explain"** where no answer fits, for the legal basis, the vendor's role and contract, and the questions with a result.
  Such an answer stays on Needs review: it never counts as met and never fails. Every yes-or-no question can have a note and a link
  to a proof, which change no result. "Check your answers" lists all of them.
- **One way to add a data type:** "Not in the list? Add a data type" in the window "Record data we hold". The type and its entry are one
  save. "Should scans search for it?" starts on No; such a type says "Not searched by scans" and never "not found".
- An import of the register asks for each type that is not in the list, and adds none by itself.
- An added data type can be made stricter under "Protection by data type". It still never fails a check.

### Changed on 31 December 2026
- A scan of a database with hundreds of tables takes about a fifth less time. The results are the same.
- **After the first pilot test by a developer** (rule pack 1.18.0, 77 checks):
  - **New question: a page with personal data that may be open without login** (CODE-SEC-012). An address that reads and returns data about
    people, with no login check in the handler, before it or for the whole app. It asks; it never fails and never passes. When a login
    may be checked elsewhere it says "could not confirm". Tested with 14 open pages and 54 look-alikes.
  - **A login that ends in a log is no longer "Passed"** when it goes through a function of your own, an audit or activity log, or the
    format of a log library.
  - **"Committed" now means that Git holds the file.** A password in a file that Git ignores is listed, not counted. One in a file that is
    new and not ignored is a question: the next commit could share it.
  - A number named as the number of the business is no find. A WhatsApp or contact number in the settings is a question, not "Failed".
  - Fix examples are only shown in the language of the project. Nine checks got a JavaScript example; they had only Python.
  - Column names about medicines, treatment, laboratory results and family history count as health data. Only as whole names, and not in
    a table of products or codes. Tested with 63 look-alikes.
  - The address of an internal website is refused in the form, with the reason. Before, the scan started and then failed.
  - The sector question names the sectors that have no extra questions yet.
- **A number that is only an example is no longer "Failed".** The hint of a form field, "for example 98...", the example of an API, a file of
  made-up data and a number that visitors can call are listed as "Looks like an example": seen, not counted. We cannot know whether a
  number belongs to a real person, so the page asks to look at each. 72 new cases in the accuracy test (now 803).
- **No link that ends in "404".** A find in an old version opens that version. Where a part of the file name or address is hidden, there is no
  link, and the page says why. A private repository opens only for people who are signed in there.
- **A quick check stays apart from your organisation.** It never becomes an organisation scan by itself, and it is not judged with your
  profile or documents. Its evidence pack holds nothing of the organisation. This replaces the rule of 20 December.
- **A complaint or request counts from the day you received it** (section 13(2)), not from the day it was typed in.
- "40,000 full Aadhaar numbers, not masked or encrypted" instead of "in plain text": a masked number is text too, and it is no problem.
- A privacy contact that is only a name is a question. Good practice in the document checklists is no longer called law.
- Evidence documents open only for the people who work with evidence. A request without a person has no rights. "Back" never leaves the app.
- The command line beside the app no longer stops a running scan. Lists of scans use an index. One failed name lookup no longer blocks a
  website until the next start.

### Fixed
- An Aadhaar or card number without its last digit is not repaired: anyone can work that digit out again. History and "check again" no
  longer call it fixed, also in a small table.
- Connecting a database: the hint "may hold personal data" also looks at the names of the columns, so a table named "dealers" gets it too.
- The result names a table that you left out once at the top, and no longer in every line of "What we did not see".
- **A repair in a large table can be "fixed" now.** A scan reads only a sample of a large table, so a real repair stayed "not checked
  again" for ever. Now the database searches every row for the types that were found there. Nothing left: the gap is fixed, and History
  says how we know ("60,000 rows searched for Aadhaar number, 0 found"). One value left, no time, or no such search: not fixed, and the
  page says what to do. Values that moved to another column are a new gap. "Check again" no longer calls a large table fixed from a
  sample. For SQLite, PostgreSQL and MariaDB (specs/17).
- **Lost access is never a repair.** A gap in a database or in files is "Fixed" only when every place where it was open was read
  again. A table that is not there any more stays "Not checked again" until a person says that it was deleted on purpose, and then it
  "No longer applies": never fixed, also not in totals, spreadsheets and reports. The result names the tables that were not there.
- **Row rules (row level security).** A table where the database hides rows from the account is only partly read: the result names it
  and no check about it passes. What failed stays failed. Each table is decided by itself: a gap in another table that was read
  completely can still be fixed. The same counts for a table that the account may not read any more.
- Data register and questionnaire: when two people change the same thing, the second one is told. Before, the later save won silently.
- Questionnaire: an answer to only the last questions about vendors was not saved, without a word.
- Texts that are too long are refused with the limit. Before, they were cut without a word.
- A demo database no longer writes over your own entry for 127.0.0.1.
- Databases: a date of birth inside JSON, or in a field whose name is only a number, is noticed. The check for children's data
  (DB-CHD-001) asks a person then, and no longer says "not applicable".
- Website: a page whose script never ends no longer holds up the scan for ever, and every scan after it. Each question to a page has a
  limit of 20 seconds, a stuck page is not asked again, and what could not be seen is not tested, never passed.
- Phone numbers in sentences: a landline, or a number of a newer mobile series, is noticed when the words beside it speak of a phone
  ("please call on 71...", "मेरा नंबर 71... है"). It is a question for a person, never "Failed". Without such a word ten digits stay
  quiet, because an order number looks the same. On 40 sentences written after the rule was finished it noticed 37, and it took none of
  100 look-alikes for a phone number.
- `render.yaml` asked for a plan with 512 MB of memory, which its own note called too small. It asks for 2 GB now.
- SQL Server: the check "does a parent's yes still count?" runs there now. The database refused the query, so the result was always
  "Not tested".
### Changed
- With an access token, a repository that moved to another address is no longer followed: the scan does not start and says so.
- A repository with other repositories inside (Git submodules): the result says how many were not read, and the checks that read code no
  longer pass.
- The driver for MySQL and MariaDB must be version 1.2 or newer. Older ones went on without encryption and did not say so.
- Accuracy is now said with all numbers: 731 different made-up cases, 0 false alarms, 155 of 164 planted problems found, 9 missed
  (Standard scan). Before, each case was counted once for each of the three scan modes, and the misses were not named.
- "As per the DPDP Act and Rules" and "DPDP Act and Rules only" on every page.
- **Several uses of one type of data.** "Phone number" for invoices and "Phone number" for advertising are two entries, each with its own
  purpose and time limit. The page and the import ask whether something is a change or another use. A scan compares with the
  longest limit and names it; adding a use never makes a result better.
- **The one-year rule.** A time limit shorter than one year gets a hint in the data register, its export and the questionnaire: Rule 8(3)
  asks you to keep personal data and logs for at least one year. Rows that are older than your own limit but younger than one year
  are a question, and nothing advises to delete them. It never fails a check.
- The documents no longer name the websites and repositories of our real-world scans. The results and lessons stay.
- **"Policy profile" is now called "DPDP questionnaire"**, in the menu, on the pages, in the exports and the guides. The address
  `/policy` stays.
- A vendor is called "vendor" everywhere, not "processor" or "service" in one place and "vendor" in the next.
- Removing a data type you added shows its entry first. You can keep the entry as text.
- Every finding has four parts, always in this order, on its page, in the PDF and on the page of one column or line of code:
  1. As per the DPDP Act, 2. What we found, 3. What should be there instead, 4. How you see that it is done.
- One situation, one text. Logs, weak hashes, message templates and readable, sensitive or logged columns say what to do for a
  password, for an ID or card number and for other data apart, and only for what was found. "Kept too long" says: delete or make
  anonymous. What the one-year minimum of Rule 8(3) means stands in its own sentence. 17 website reasons that had the advice
  of another situation have their own, and a service we do not know is no longer called a recorder of visits.
- Every check that can need a person asks one question of its own, and says what a yes and a no mean.
- Data register: "Add data type" is now "Record data we hold". The start page says that there are 27 built-in types plus the ones
  you added, with a link.

### Fixed
- Website scan: an embedded YouTube video was called "Google Ads" and a Facebook page plugin "Meta Pixel", and the check for
  services before a choice failed (WEB-CON-001, WEB-CON-002). Both are now a question with their right name. The real pixel
  and the site's own advertisements still fail.
- Code scan: when a code file was left out because it took too long or could not be opened, the checks about logs, other companies and weak hashing
  could still pass. They now say "could not confirm" and name the file. A busy computer no longer loses the first file: the
  reader loads its patterns before the time for a file starts.
- Code scan: a phone number or an e-mail address given to a cloud message service (SMS, e-mail) is a question also when the
  program keeps the client in a class. A client whose messages cannot be followed is "could not confirm", in every language that
  the scan reads. Both said "No personal data was seen going to outside services" (CODE-TP-002).
- Code scan, no longer "Failed" (each was found on a real public project and is repeated with invented data in a test): values in
  Android and Gradle test folders (`src/androidTest/java`) and in modules such as `api-test`; a part of a UUID that looks like a
  passport number; a key of the keyboard such as "shift+enter"; the web address of a product ("url_key"). The app key of Firebase and the site key of a captcha go to
  every visitor, so they are a question and no proven secret. The secret key of a captcha still fails.
- Personal data written to a file that is used as a log no longer gives "Passed" (CODE-SEC-002): PHP, Python, JavaScript,
  TypeScript, Java, Go and C#. A file counts as a log when its name or folder says log, debug, dump, trace or tmp, or when lines are
  added to a text file. One field and a whole form are both "Needs review". Exports, uploads, templates, caches, counters and
  settings stay quiet. A field named in brackets, such as `$_POST['aadhaar']`, is read now, also in an ordinary logger call. Places
  that the scan cannot judge are one line for each project with their number: "could not confirm", never a pass.
- Website: consent by scrolling, staying, going on, doing nothing or closing the banner is found (WEB-CON-009), in English, Hindi and
  Hindi in Latin letters, also when the sentence does not name cookies, and also in a banner that comes late or stands in a frame. A
  text in a language that the check cannot read is "Not tested" and names the language. The same holds for WEB-CON-010.
- DPDP readiness: good answers no longer pull an area down. An area is Met when every scan of it passed and all answers are good. An
  area that no scan can test, such as breach response, says "Answered, keep your documents ready" and is counted apart. Result
  page, exports and command line use the same rule.
- Daily and weekly rescans run with one user and no sign-in. When one is skipped or refused, the source page says so and why. While
  scheduling is off for the installation, the choice cannot be made and does not look active.
- The first start with an empty database no longer stops with "no such table" when many requests come at the same moment, and
  every use of the shared database connection has its lock.
- A very long row of signs beside a number, such as 60,000 "=" in one line of a log or one field of a table, no longer holds up
  a scan of files, databases or code: it took a quarter of an hour.
- Older reports keep their numbers. After every update of the rule pack each stored report said "0 issues to fix", also when the
  scan had found critical ones. It now shows what was found on its day and asks for a new scan.
  The first page of its PDF names these issues too: it said "Issues to fix 1" and below it "No failed check in this scan".
- Databases (rule pack 1.16.2): a check says "Passed" only when it saw what it needed.
  - The same Aadhaar, PAN or card number is found when it is written with dots, slashes or a prefix, as hexadecimal, as Base64
    inside a sentence or twice over, as the key of a JSON field, or deep inside a long JSON text. "enc:" and "tok_" before a
    readable number no longer count as protection.
  - A phone number beside a diagnosis no longer makes the diagnosis "fine".
  - Use after withdrawal (DB-CON-001) compares the person, not the shop or the campaign; the time of use, not only the planned
    time; every withdrawal column and every monthly table. When the two tables name purposes in different words, or share no
    person, the answer is "could not confirm".
  - A parent's yes (DB-CHD-001) is an answer: "consent required", a checked phone number, "never", a yes that has run out, a later
    no, or another child's yes in the same school does not count.
  - Retention (DB-RET-002) also covers data that no column name announces, and names a table whose data has no declared period.
- Website scan: consent banners that appear late, stand inside the page, use a shadow root, are long or are in an Indian language
  are recognised. A consent tool that loaded without a visible banner is a question. Notices called "Data policy", in Indian
  languages, at `?page_id=` or `#/privacy` are read; one on another website is a question. "Coming soon", a page that is not found
  and a product called "privacy screen" are no notice. Rights that are only for people in the EU, a copy of an invoice, and a
  nomination for an award do not count. Search boxes and hotel filters are no forms for personal data, and an ordinary form
  with a captcha is no bot check.
- Code scan: a person's own account is found under the usual addresses of Express, NestJS, Spring, JAX-RS, Django, FastAPI, Flask,
  Laravel, ASP.NET and Next.js. "kid", "pupil", "passport" and "pan" are judged by the file they stand in. A line number
  belongs to the file that is named, counts are never negative, and taking an item out of a list no longer "deletes data".
  A sign-in token in an old version of a file is judged like one in the files of today: expired or an example is a question.
- A "No" in the policy profile fails a check only when the Act or the Rules ask for it of this organisation: section 17 for
  Government bodies and notified start-ups, the year of Rule 8(3), Government requests, sector rules. The three years of the Third
  Schedule and the yearly audit of Rule 13 are asked. Crèches, day care and school transport have their exemption. Quotes from
  the law show where they are cut.
- One file with thousands of nested brackets no longer ends a code scan, twenty slow search patterns are repaired, and a slow
  computer no longer costs a file.
- On Windows the temporary copy of a repository is deleted completely. Git's own files stayed behind.
- A wrong address or an incomplete form shows a page in plain words instead of program text. Two links in a database result led
  nowhere.
- Code scan: one small file could hold up a scan for ever. Two patterns are repaired, and every real scan reads the files in a
  process of its own with a time limit for each file. A file that takes too long is named and never counts as passed.
- Code scan: three checks said "passed" for usual code. Values are now followed through variables, maps and arrays in Java, Go,
  PHP and C# too, the libraries of other companies are known by their import (boto3 messages, Stripe, Razorpay, Firebase), and
  MD5 and SHA-1 are recognised in the usual calls of each language and inside a helper function. When data goes to another
  company or to a log and the scan cannot see what is in it, the check says so with the place.
- Code scan: rules of a form ("required|min:8"), translated labels, digits inside decimals, UUIDs and drawings, and names beside
  the word "key" are no longer called passwords, cards or keys. Examples in the description of an API are a question, and so is a
  saved sign-in token that has expired.
- Code scan: a proven find is never pushed out of the list by fifty possible ones, and long file names are shown.
- Databases (rule pack 1.16.1): 15 kinds of false alarms. PANs of companies, tokens and badge numbers, masked UPI IDs, document
  and memory numbers, the own helpline on every row, warehouse managers and audit firms, message numbers and team mailboxes,
  machines and animals, words inside other words, payment references, times beside an IFSC, series of made-up data and product
  codes are no longer a Fix. The real case beside each one still is. The reason for a doubt stands beside the find
  (`scanners/proof.py`).
- Use after withdrawal (DB-CON-001) compares days and hours, not text: a message sent before the withdrawal, or a person who
  never withdrew, is no longer Failed. A withdrawal for "all" purposes counts, and the delivery of goods already paid for is a question.
- On Windows the scan could not read old versions of a repository: it said "could not be read" each time, so a password deleted
  from the files was not found.

### Security
- Another website, open in the same browser, can no longer change settings or data. Without a sign-in the app answers only
  under its own address; `DPDP_ALLOWED_HOSTS` adds more names. No other site can show the app inside its own page.
- A saved password or token never goes to another server than the one it was saved for. To change the server, an Admin enters
  it again.
- Names and form text can no longer start a formula in a file for a spreadsheet.
- The library that recognises numbers wrote the words around a match to the log of the server. It writes nothing now.
- A repository can no longer switch off the search for committed passwords with its own Gitleaks settings or a comment. What it
  asks to leave out is shown as a question.

### Added
- **Files** as a source: choose a folder or upload files, and see the result on the screens of a database: Overview, Fix list,
  Data map, All checks, PDF and lists. Excel (.xlsx), CSV, JSON, text and log files are read; every other file is counted by
  its kind. The Overview says what was read, what could not be opened and what to do about it, and nothing is called clean
  while a file was not read. A place names the file, the sheet (also a hidden one) and the column as the file writes it.
  An older report of files keeps its numbers too and names the files that were not read, beside the number of issues, in the
  PDF and on the start page. For uploads it says "Upload the files again", because uploaded files are not kept.
  A cell or a row of an Excel file with an address that does not exist is skipped and counted, and then no check passes. The
  rest of the sheet is read; before, one such cell lost the whole sheet or took the place of the cell before it. Of two cells
  with one address the first one is read, and the second one is said to be skipped.
- **Check this file again** reads one file of a folder after a fix. "Not found any more" is said only when the same file and
  sheet were read to the end, and never when the file is gone or the data stands in another column now.
- Only uploads, and the folders that the owner lists on the server (`DPDP_FILE_FOLDERS`), can be scanned; no page shows a
  path. An upload (up to 100 MB, `DPDP_MAX_UPLOAD_MB`) stays in memory and is removed when the scan ends, also after an error.
- The code scan reads PHP and C# by syntax tree (Laravel, Symfony, WordPress, ASP.NET Core, Entity Framework), finds
  passwords with special characters, and looks for passwords and keys in old versions of the files.
- The Data map lists the columns of database views. A stored view (materialized view) is read like a table: before, readable
  numbers in such a copy were not seen.
- Check DB-SEC-005 (rule pack 1.16.0): a message template kept in the database puts a private detail into the message. It
  only asks; it never passes or fails.
- SQL Server, Oracle and MongoDB can be scanned, with the same checks as PostgreSQL and MySQL: every column and nested field,
  the search of every row, exact counts, links, consent and retention. The connection form, "Test connection", the set-up
  steps and the queries to copy know each of them. What differs between databases is in `scanners/dialects.py`; MongoDB is
  read by `scanners/mongo.py`. PostgreSQL, MySQL, MariaDB and SQLite get exactly the statements they got before.
- 16 categories of personal data (`rulepack/dictionaries/categories.yaml`): every column about a person now says what it is
  about, also when its exact type is not known. It comes from the type, the column's name (short forms and typing errors
  included) or the note in the database. The Overview shows the categories with the worst status first, and the Data map
  can show one category. Labels only: they never pass or fail a check.
- Numbers that a word names (`scanners/worded.py`): passport, voter ID, driving licence and bank account numbers in text, in
  English and ten Indian scripts, before or after the number, in the sample and in the search of every row. Membership,
  patient and other ID numbers in text are listed.
- The Data map shows the structure of a database: a picture of how the tables lead to a person, and for each table its
  primary key, the data type of every column in plain words, what a column points at, and which tables use it. An arrow
  that is not a key in the database is dashed. The column list (CSV) has the same three facts.
- 14 checks that only ask a person (rule pack 1.15.0). Code: a record opened by its number, exports without a log, a message
  sent before consent is saved, private details in message templates, queues without encryption, data regions outside
  India, error reports from the browser, and data that needs extra care. Database and forms: data that needs extra care.
  Website: age that can be skipped, privacy questions in a general inbox, a notice that is empty without scripts, error
  reports. They never pass and never fail. With nothing to ask they are listed under "Also looked for, and not seen" and
  are not counted.
- "Which of these are you?" in the policy profile: health, banking, education and more. Each sector is one small file in
  `rulepack/sectors/`. It can add questions and notes on other laws; it never hides a duty and changes no result by itself.
- A database result is now shown as places: a column or a table is listed once, with one of four words (Fix, Check, OK, Your
  answer), and every screen counts the same list. Overview, Fix list and Data map replace Summary and Personal data; "All
  checks" stays for auditors, and the PDF is unchanged.
- One page for each place: the table with dots in place of values, a masked query to see it yourself, how sure we are, ways
  to fix it, and "Check this table again", which reads that table only. The scan itself stays as it was.
- A code result has the same screens: the lines around each place with every possible value hidden, how the data gets there,
  a new line to copy where it is certain to be safe, the owner from CODEOWNERS (teams only), one checklist for what the law
  expects, and which company receives which data. A company is named only when its own name is in the call.
- Several sources in one scan share one Fix list and one set of numbers, with a Data map for each.
- A website result has the same tabs and words, by part of the site: connection, cookies and consent, forms, privacy notice.
- Rare values: the database itself searches every row for Aadhaar, PAN, card, UPI and ABHA numbers (in logs also phone and
  email) and gives back only the rows that match. A sample of 100 rows misses a number in 2% of the rows about one time in
  eight. Such a find is a Fix only when luck is ruled out; else it is a question. Standard searches tables up to 1 million
  rows, In-depth all of them, and the result says what was not searched.
- For names, addresses and illnesses, which have no format to search for, the result says how sure the sample is.
- Links that no key and no name shows: when the values of a column are the key of a table about people, that table is about
  people too. The database compares and answers with counts; no value leaves it. Small or running numbers prove nothing and
  only become a hint in the question. Such a link lists columns and can never fail a check.
- Say what one column is, on the Data map. Columns that look the same are then suggested, and you tick them: nothing is
  cleared by itself.
- Large databases: the limit on values is now shared by all columns, so every table is read. Before, 100 rows of the
  riskiest tables used it up: of 720 columns, 256 were read. The result says how many rows were read, and nothing passes on
  fewer rows than the mode promises.
- Long reports open faster: the page list of the Act and Rules is read once, not for every line.
- Owner and date for each table, kept for the next scan, and "Download as a plan (CSV)". The column list as CSV too.
- Who can read a table: how many accounts, and whether everyone can. Account names are never kept.
- A column that holds only IFSC codes is no longer a question: it names a branch of a bank, not a person.
- Vendors: who decides about the data, and what each contract says. A contract without safeguards is named.

## [Merged 2026-12-23] — Requests and breaches, extra questions, healthcare (branch `feat/from-the-plan`)

### Added
- **Requests and breaches** is in the menu, for the people who work on them and for auditors: complaints, requests from people,
  data breaches, vendors that must stop, and near misses, each with its steps and its clock.
- Policy profile: questions beyond the letter of the DPDP Act, each marked with what it rests on. Good practice: a second step at
  sign-in, automatic sign-out, own devices, and the dates of the last access check, training and restore test. Another law:
  CERT-In within 6 hours. They give advice and never change a DPDP result.
- Policy profile: whether erased data leaves the backups too, and settings for health services: the exemption for clinics
  (Rule 12, Fourth Schedule), care without consent (s.7(f) and (g)), and the law behind patient record periods.

### Changed
- Ninety days is shown as law only for a complaint (Rule 14(3)). For the other requests the law names no number of days, so
  the time is your target. Your own shorter published reply time sets the clock.
- A clinic that relies on the exemption is asked to have its limits confirmed. It is neither passed nor failed.

### Fixed
- Order numbers in a log are no longer called phone numbers. The nearest word or +91 decides, and the same data gives the same
  result in every scan.
- The web address of a product (`"url_key": "mens-grey-denim-jeans-28"`) and code that puts a key together are no longer called
  a secret. A pointer to a secret store is not called a password.
- A folder from somebody else can no longer start a program through its Git settings, and one very long line no longer holds
  up the code scan.
- A very long text without a space (a picture stored as text) could hold up a database scan for half a minute per value.
- A single official number that a word names got a vaguer explanation when the sample happened to meet it.
- If the keys of a table cannot be read, the result says so. Before, its links were left out without a word.
- A rare passport, voter ID, licence, bank or ABHA number gave a different result from scan to scan, because it depended on
  which rows the random sample met. The database now searches every row for them.
- "Passport office sent parcel M1234567" was read as a passport number. The nearest word now decides.
- A column with more look-alikes than may come back from the database was called fully searched.
- Two random numbers that pass a check digit in the sample were called sure in about 2 of 100 columns of tracking or order
  numbers. The sample is now judged against luck like the search of every row, which decides when the sample cannot.
- Requests and breaches could be opened by anyone signed in, and were not kept apart by organisation.
- The notice to people after a breach asked for the location, which Rule 7(1) does not; the first notice to the Board had no list.

## [Merged 2026-12-23] — Every column of a database is accounted for (branch `review/every-column`)

### Added
- **Every column.** The Personal data tab lists every column of a database with a state and a reason: proven, likely, about a
  person with no known type, not personal, or not checked. A table we cannot place is asked about once, and the answer is used
  again at the next scan until the table changes. Views and tables over the limit are named.

### Fixed
- A technical name alone never clears a column: `sync_status` that holds "hiv positive", `cdc_risk_group` or `face_digest` stay
  listed as about a person. A table named after people is never in the list that one click confirms.
- One test wrote Indian text in the old Windows character set, so the checks on Windows failed. The product was not affected.

## [Merged 2026-12-23] — Results you can trust (branch `test/joined-checks`)

### Added
- Six duties that were missing: s.6(2), s.7(a), Rule 8(3) erasure, Rule 15, s.16(2) and s.36 with Rule 23. Each has a question.
  A test compares every quote with our copy of the Gazette, word for word.
- "Could not confirm": what a scan could not read or follow is named and never passes. A mere sign, such as a field name, is
  shown as "Not proven yet".
- The access token for a private repository is back under the repository link.
- "Found in the code, please confirm": consent records, rights routes, erasure jobs, encryption, audit records and age checks
  that the code scan can point to, with file and line. Reading code shows that a control exists, not that it works, so it is
  never "Passed"; a person looks once and records the answer.
- Three checks (rule pack 1.14.0): using a site is taken as consent, a term takes away a right, and an Aadhaar Virtual ID is
  stored (a UIDAI rule, not a DPDP one).
- The data register keeps every earlier version of an entry and shows an import before it is saved.
- History has a state of its own for a control that was found in the code: neither fixed nor open.
- The demo's code after the fix really does what its routes say, and the closing demo keeps an answer changed on the way.

### Changed
- Texts that promised too much are corrected: a clean check says what was looked at ("We found code that looks like a consent
  record. Check what it saves"), a "Yes" is "Stated, not proven", and the duties page shows one clear total.
- DPDP readiness names a system only where a scan of it can test something. Your answers are shown once, as "Your answers", and
  never prove that a duty is met. An area is not Met while a system that can test it was not checked.
- "Exclude from future scans" is gone. One click hid every later finding of a check, new ones too. Old exclusions have ended, so
  those findings show again.
- A finding agreed to be wrong stops counting. It is no longer shown as passed.

### Fixed
- Code, website, database, register and policy checks no longer pass on a word, a name, a part of the data or a bare "Yes".
  What changed for each: `docs/changes/`.
- The accuracy figures count a planted problem that "passed" as a false pass too, not only as missed. One such case (a landline
  number in code) was found this way and is now asked about.
- The automatic checks on GitHub failed because a few browser tests ran on machines without a browser. They are now marked
  as browser tests and run in the full suite only.
- Setting "no privacy notice" aside no longer hides what the notice should say.
- The Consent Manager duty applies from 13 May 2027. Law references for logs with personal data and for retention are corrected,
  erasure advice keeps the one-year minimum, and children's checks name the Fourth Schedule exemptions.

## [Merged 2026-12-22] — Scans that finish, clearer failures, a simpler menu

### Changed
- **Database hosts** is no longer in the menu for a single user on their own computer, and a database on that computer
  needs no permission. Any other server must still be allowed once, with a link beside the Host field. With several
  users the page and its rules are unchanged.

### Fixed
- One ordinary page that did not open no longer takes the overall result of a website away. The page is asked for again,
  then listed under "Not checked", and never closes a gap. The result is held back only when a kind of key page (such as
  the privacy notice) was never read, a quarter of the pages failed, or a main cookie test could not run. The report
  names the reason in plain words.
- A website that could not be opened now says what happened, the most likely reason and what to do, with the browser's own
  code, instead of "Page request failed (network)" three times. The scan also asks once more before it gives up.

## [Merged 2026-12-22] — What you said and what we found, and the database reading order

### Fixed
- Database scans read the most personal tables first (IDs, money, health and children, then other personal data, then
  tables about people, logs and free text). A large database could use up its sample limit before an important table.
  The report now says how many tables' values the limit left unread.
- An In-depth database scan can use its full 30 minutes; an installation limit stopped it at 10.
- Standard is described correctly: it samples every text and number column, not only those that look personal.
- The report of a source's first scan no longer says "New since the scan before" on every gap.

### Added
- **What you said, and what we found.** The Summary of your own source sets your policy answers beside the scan: does not
  match, to check, or supported, and how many answers no check of that scan can test. It uses the results the report
  already has, so no gap is counted twice, and only which answers were Yes is read, never a name or an address.
- A 20-minute client demo in docs/user/demo-script.md, rehearsed step by step.

## [Merged 2026-12-22] — The scan record (branch `feat/scan-record`)

### Added
- **A record of every scan**, written once when it ends and never changed: when, who, how deep, and what was found then.
  Scans from before are added from their stored reports. History used to work out old rows with today's register and
  policy answers, so they could change.
- **The life of every gap** (History, Gaps): first seen, last seen, open for how long, fixed when, and whether it came
  back, with one square per scan. A gap closes only when a complete scan, at least as deep as any that saw it, checked it
  again and it passed. A quick scan, a scan that ran out of time or a check that was left out never closes one.
- What was new and what was fixed at each scan, and a note when our own checks changed in between.
- Filters by source, type, status and dates, and a spreadsheet of either view for an auditor. Each download is audited.
- The Summary and the page of a finding say when it was first seen, that it is new, or that it came back.

### Fixed
- "Identifier you issue (employee code, enrolment ID)" is one type on the Summary, not two halves.

## [Merged 2026-12-22] — Simple screens (branch `feat/simple-screens`)

### Added
- **Summary**, the first tab of every report: how many gaps, what to fix, what is in place, what was not checked, and
  what is good to have but not asked by the law. "Gap to fix" only on clear evidence; anything else is a "possible gap".
- **One page per finding** for websites, code, databases and your records: what was seen, the words of the law beside it
  with a link to the page of the Gazette, why it matters, how to fix it with wording to copy, and how to check it by hand.
- **Choose what to check** before a scan, in plain questions. What you switch off is reported as "Left out by you", never
  as passed, and a scan is never compared with one that had a different choice.
- **Pictures of public pages** beside website findings, with the passage highlighted. Email addresses, long numbers and
  PANs are masked and form fields emptied before the picture. Kept beside the scan, never in a report or export, for the
  latest 3 scans of a website. `DPDP_PAGE_PICTURES=0` turns them off and deletes them.

- **Load demo** on the Database tab (demo mode): one press starts a private PostgreSQL server on this computer, fills it
  with a fictional Academy database of about 340,000 rows, with problems or well protected, and has it ready to scan. A
  server you run yourself is never touched. Without PostgreSQL the same data comes from a file, and the page says so. The
  data register and policy profile are filled to match only when they are empty or hold demo entries. The form shows the
  connection that was filled in, with dots for the password, which never reaches the page.

### Changed
- The Summary counts only what this scan found. Gaps from your policy profile, the same in every report, have their own
  section. All checks says that it is the same result in full, and no longer repeats the first three findings.
- A clean result reads "All 10 checks passed" with how much was looked at, or "8 checks passed, 2 not checked". It never says
  ready, safe or compliant; what a scan cannot see stays under Not checked.
- A report of a saved source is titled with its name, not its address.
- The start screen asks one question and has one box. Everything else is under More options.
- **What we will check** says, for website, code and database, every type of personal data the scan looks for (always on),
  every check in plain words, and what is listed for information only. A test keeps it in step with the rule pack.
- **An In-depth website scan reads all its 50 pages.** Four pages load side by side, and it goes on until they are read,
  usually in 1 to 2 minutes and at most 5. A site that refuses fast visitors is asked again, one page at a time.
- Ordinary pages that do not fit in the time limit no longer take the result away. The report says how many were read and
  gives no release decision. A run is partial only when a key page (notice, contact, sign-up, cookies) or a cookie test
  was not reached.
- The Summary lists the types of personal data found. For a database each one says how safe it is (protected, readable and
  fine there, to check, or to fix), so that holding data is never read as a gap.
- The scanning screen shows one large current step and groups the gaps found so far by check.
- The former Findings tab is now All checks. The 10 areas, the release gate, exports and the PDF are unchanged.

### Fixed
- Links to the law open the right page for clauses printed after their section starts: Rule 3(c), Rule 14(1)(a) to (5),
  sections 2(t), 5(3), 6(10) and 8(8) to 8(10) opened one page too early.

## [Merged 2026-12-22] — Website reading (branch `fix/website-policy-reading`, rule pack 1.12.0 → 1.13.0)

Found by reading one real notice line by line next to the scan's own result.

### Fixed
- Rights written in other words are recognised, with one contact for every request as their route.
- The privacy contact is found when the role is first named in a heading and the address comes later.
- A refusal that opens a second panel is finished, tested and reported as two clicks. It used to stop there and say that
  no refusal was offered.
- A banner that slid out of the window or faded out is no longer read as "the refusal was forgotten".
- A form page that links to the notice passes WEB-NOT-013. The page's links were dropped before the check, so no real
  website could pass it.
- An English notice without a language tag is read as English.
- "Our staff can access your personal data" no longer counts as the right to access.

### Added
- A notice that lists personal data only as examples needs review (WEB-NOT-002, Rule 3(b)). Never Failed.
- Whether the notice says how long cookies last: for information only, not asked by the Act or Rules.

## [Merged] — Complete personal-data detection (branch `feat/pii-complete`, rule pack 1.11.0 → 1.12.0)

### Fixed
- In the Policy profile, a follow-up question no longer opens before the question it depends on is answered.
- A `card_token` column is read to see whether it really holds tokens. It was skipped as if it were a sign-in secret.
- A value that holds two types is counted once ("100 of 100 sampled values", not "192 of 100").
- MariaDB databases can be scanned: the connection used a time-limit setting that only MySQL has, so every scan failed.

### Changed
- **Random sampling** replaces reading the first rows, so a problem that starts late in a table is seen. The method used
  is recorded and shown under "How this was checked". When a database refuses, the first rows are read and that is said.
- **Protection tiers.** A database column is judged by what its type needs and where it is, not only by whether it is
  readable. Aadhaar, card numbers, passwords and biometrics are never readable (critical). PAN, passport, voter ID,
  driving licence, bank, UPI, health and child data must be protected (major). Names, phone numbers, emails, addresses
  and similar may be readable in application tables, and fail in log, audit, error and analytics tables and in
  non-production copies. A readable phone number in a customer table therefore no longer fails.
- Log tables are recognised by whole words: `product_catalog` and `blog_posts` are no longer treated as logs.
- A plain hash of an Aadhaar number is Needs review: 12 digits can be reversed by trying every number.
- Columns such as `aadhaar_vault_token` and `card_token` are sampled, so a "token" column that holds real numbers
  fails. Passwords, OTPs, keys and session tokens are still never read.

- **More identifiers can fail a check:** UPI ID, driving licence, ABHA number, IMEI, IP and MAC address, IBAN, GPS
  position and email, each after 0 false alarms on 50 or more look-alikes (`python -m bench.entity_corpus`). An IFSC
  names a bank branch, not a person, so it stays in the inventory. Role mailboxes (`noreply@`, `support@`) and example
  domains are listed but never fail a check.
- Numbers that pass a checksum by luck (about one random 12 or 16 digit number in ten) are no longer reported when the
  rest of the column shows they are references. This removes false alarms that existed before.

### Added
- **Personal data tab:** Required → Observed protection and one verdict per column, with the reason and the law.
  Observed protection is read from the shape of the values: masked, hashed, encrypted, token or readable.
- **Policy profile → Protection by data type:** step 8 of the questionnaire, which now has 13. Make a type stricter than
  the default; it cannot be made looser.
- **More data is noticed:** Hindi and short column names (`pita_naam`, `pata`, `janm_tithi`, `cust_mob`), ration card and
  MGNREGA numbers by column name, bank account numbers next to a bank word or an IFSC, and dates of birth by value. A
  column that shows people under 18 is treated as child data.
- **Names and addresses in free text**, noticed with a small offline list (no AI, no network). They only ever ask a
  person to look: check DB-INV-003, Needs review.
- **Links across tables:** `order_items → orders → customers` is shown as personal data with its path, up to three steps,
  from declared foreign keys first and column names second.
- **Column statistics** (percent different, percent empty, length, shape such as "2 letters, 4 digits"): a nearly unique column in a
  table about people is Needs review. **Combinations** such as date of birth + address + gender are named.
- **Exact counts:** for a flagged column the database counts the matching rows itself and returns one number. If it cannot
  in time, an estimate from the sample is shown and labelled as such.
- **JSON columns** are read field by field and reported by path (`profile.contact.phone`). A key that may itself be
  personal data is shown as `*`. **Stored files** (JPEG, PNG, PDF and others) are recognised from their first bytes and
  need review as possible ID scans; they are never opened.
- **Rows to fix (In-depth scans of an organisation source only):** the primary keys of up to 100 rows for each flagged
  column, and of rows processed after a withdrawal, with **Export fix list (CSV)**. Never collected by Schema only or
  Standard, and never for an external check. Encrypted, for the Compliance and Engineering Managers only, deleted after
  30 days or by the next In-depth scan of the source. Never in the report, JSON, SARIF, PDF, logs or audit log.
  `DPDP_ROW_LOCATORS=0` turns it off.
- **One list of data types for all three scans.** Code scans use the variable name to read a value, as the database uses the
  column name; they recognise the extra Hindi and short names, list UPI, licence, ABHA, IMEI and bank numbers written in
  code, and look for every type in log statements except an IP address or device ID, which a log may hold. Website forms
  are listed by exact type from the field's autocomplete token, name or label. Your own types work in all three.
- **What was looked at:** the Personal data tab says what the scan read and what it did not (by value, by name only, free
  text, JSON, linked tables, stored files, sampling, never read). The DPDP controls page lists every type, how it is found
  and the protection it needs. The demo databases now include KYC records, JSON, scanned IDs and support tickets.
- **Data register → Add your own type:** column names and an optional pattern, checked against made-up examples that are
  never saved. Every database scan and the Excel import use it. It is listed or needs review; it never fails a check.
- **Non-production copy** option on a database source, and check DB-SEC-004 for readable personal data in one.

## Product v5 — 2026-12-22 (merged into `main` as `8ddec04`, rule pack unchanged)

Your organisation's records become guided questionnaires, every scan says plainly whether it belongs to your
organisation, and every screen reads as the product. Scanner detection is unchanged.

### Added
- **Organisation source or external check.** New scan asks, for a website, a repository and a database alike: **Owned
  by our organisation: add to Data sources (in scope)**. Ticked, the target is saved as a data source (a database
  password sealed, never shown again) and run as that source: compared with the data register and policy profile, and
  counted in DPDP readiness. Not ticked, it is an **External check · DPDP rules only**, visible to whoever ran it. The
  two labels are used on New scan, reports, the Scans list, History and DPDP readiness. In-depth stays for organisation
  sources.
- **Policy profile questionnaire.** Twelve steps with a task list, one topic per step, follow-up questions, Save and
  continue, and Check your answers. 66 questions, each citing the duty it evidences and linking to DPDP controls; with
  the scans, all 52 duties in the rule pack are asked or checked. New checks POL-008 to POL-015 (notice, consent, rights,
  security, retention, children and guardians, vendor terms and transfers, Significant Data Fiduciary duties): an
  honest No is Failed, Not sure or no answer is Needs review.
- **Guided data register.** Declare what scans found, complete every entry, add what scans cannot see; Add data type
  asks four short questions (what, why and legal basis, how long, who receives it).
- **Load demo data** sits top-right on the Data register and Policy profile; a scenario fills the register and every
  questionnaire step. DPDP controls shows which questionnaire step answers each duty.

### Changed
- **DPDP readiness** has its own page under Comply; the Scans page is New scan and the latest scan of each source.
- **Copy.** No "Local mode" banner on every page: the single user is the **Administrator** ("Full access · single
  user"), and the full warning is on the Audit log. Screens name the server configuration, not environment variables or
  commands. Demo sources have product names: Academy database (reporting copy), Learner records DB (positive or
  negative scenario); the bundled code shows as a sample repository. The Audit log shows actions, policy steps and
  source names in plain words.
- **Labels that promised too much** were corrected: the register and readiness say external checks are never compared
  or counted; Database hosts no longer says every password is discarded; a weekly rescan says it waits for scheduling.
- **Scripts.** `start-local.ps1 -Reset -SkipWebsite` resets the demo in under a minute.

### Fixed
- A rescan of a saved source joined a running scan in another mode; it now joins only the same mode.
- The "scenario loaded" message never appeared (templates did not receive the request).
- A report of a local folder showed the full path on the computer; it shows the folder name.

## Product v4 — 2026-12-22 (merged into `main` as `1195721`, rule pack 1.11.0)

### Added
- **Live scans:** a progress page with each stage, a "What's happening" feed and the issues found so far.
- **Demo scenarios:** a positive and a negative organisation, each with a data register, policy profile and a synthetic
  SQLite database of about 340,000 rows, loaded from Load demo data and scanned on request.
- **Personal data tab** on database reports: each table and column, the type found, how it was found, the confidence,
  rows, protection and the issue it raises; identifying combinations (date of birth, address, gender) are flagged.
- **DPDP controls page:** the 52 duties of a Data Fiduciary by area, with the Gazette text and how each is checked.
- **Detection:** Microsoft Presidio recognisers for IP, MAC and IBAN; Indian recognisers for UPI, IFSC, driving
  licence, ABHA, IMEI and GPS (inventory only); the column name is passed as context. Benchmark unchanged: 1,572
  cases, 100% precision, no false failures and no false passes.

### Changed
- **Areas are counted out of the areas each scan tests** ("Not met in 2 of the 4 areas this scan tests"); the areas a
  scan cannot see are named with where they are tested. The out-of-10 view is DPDP readiness.
- Clearer report header, the Data register and Policy profile forms, and the New scan form. Database modes state time
  limits: Schema only (under a minute), Standard (stops at 5 minutes), In-depth (stops at 30 minutes).
- Clean table-level database checks pass only when values were really read and the sample was not capped.

## Product v3 — 2026-12-21 (merged into `main` as `536db65`, rule pack unchanged)

A simpler app for one person running scans on their own laptop. The scanner's detection rules and the rule pack are
unchanged. What changed is how results are shown, the two-minute time limit, and the extra fields in database findings.
Every feature that is switched off keeps its code behind a setting.

### Changed
- **Sign-in.** In local mode there is one full-access user (named Owner in v3, Administrator since v5) and no sign-in screen (`DPDP_SINGLE_USER`, on by default;
  `0` brings back the role picker). Roles still apply under SSO.
- **Menu.** Scans, History, Data sources, Database hosts, Data register, Policy profile and Audit log. Products, the
  Learn pages (Glossary, How we test, What we check) and Users are hidden. They return with `DPDP_SHOW_PRODUCTS`,
  `DPDP_SHOW_LEARN` and `DPDP_SHOW_USERS` set to `1`; Users is shown by default under SSO.
- **Scans and History.** The home page shows the New scan form and the latest scan of each source. History lists
  every scan.
- **New scan.** Choose Website, Code repository, Database or Saved source. Websites and code offer Quick and In-depth
  (In-depth is the engine's standard mode); Deep stays available through the API.
- **Time limits.** Quick finishes within 45 seconds and In-depth within 2 minutes, for websites and code, with the
  same check results on the demo scans. When the limit is reached, pages or journeys not reached are listed and the
  run is marked Partial. Database time limits are unchanged.
- **Results.** No score, grade or points are shown. Every report, export and the command line show the 10 DPDP
  areas in a fixed order. Each area is Met, Not met, Needs review, Partly checked, Not checked or Not covered by this
  scan type, with a one-line reason. Reports and exports also show the number of issues to fix by severity, how many
  checks gave a clear result, and the release gate. JSON, SARIF and the PR summary carry no score fields.
  `DPDP_SHOW_SCORE=1` brings the old score display back. Exit codes are unchanged.
- **Wording.** "Compliant" became "Met in the areas checked", and the report heading "Compliance report"
  became "DPDP readiness report" (web page and PDF). No page claims compliance or certification, and the
  disclaimer is still on every page and export.
- **Database findings.** Each finding says what was found, where (database and table.column), how much (counts only)
  and why it did not pass. A new "Personal data found" table lists each type, where it was found and the count. The
  stored example value is gone: no value from a scanned database is stored or shown.
- **Data register and Policy profile.** Both start empty, on a new install and after `demo seed --reset`. Each page
  has a **Load demo data** button that fills the fictional Academy values. It asks first, keeps anything already
  saved unless a second confirmation replaces it, and records the change in the audit log and the policy history.
  `demo seed --demo-data` fills both pages before the demo scans run.

### Added
- Parallel file analysis for large code checkouts (worker processes, same results as a serial run), a Git clone that
  skips files over 1 MB and is time-limited, and a Gitleaks time limit (on timeout, secret scanning shows Not checked).

### Repository
- Repository layout: user and developer documentation moved into `docs/user/` and `docs/dev/`; helper scripts in
  `scripts/`; standard project files (contributing guide, code of conduct, security policy, third-party notices,
  editor and Git attribute settings) added. No behaviour change.

### Removed
- Two unreferenced screenshots from `docs/`, three never-called scheduling helpers in the storage layer and one unused
  import.

## Product v2 — 2026-12-20 (merged into `main` as `cac29f5`, rule pack 1.9.0 → 1.11.0)

### Added
- Share a finished organisation report with Viewers (Compliance manager and Admin, off by default, audited).
- A New scan whose typed website or repository address matches a saved source runs as that source and says
  "Matched to saved source".
- Test and sample data (tests, mocks, fixtures, examples, docs) is never Confirmed or Failed; it is listed for
  review and not scored. Libraries and SDKs skip service-only checks, with the reason shown.
- "Why it needs review" on every Needs review result; 12 benchmark cases from public-repository patterns.
- Database checks: use of data after consent withdrawal, retention breaches, issued-identifier columns, error tables
  used as logs, and identifiers counted from sampled values as well as column names.
- Website checks: withdrawal as easy as giving consent, session recording on form pages, notice at collection and
  consent-manager detection.
- Repository: pull-request mode, per-language fix examples, and syntax-tree analysis for JavaScript, TypeScript, Java
  and Go with data flows from personal fields to logs, network calls and storage.
- Score grade (A–E) with the reason for any cap, a "How this score works" page, per-criterion scores with effective
  dates, "What we check", "How we test" and a glossary.
- Policy profile, data-register import, owners for saved connections, opt-in scheduled rescans (`DPDP_SCHEDULES=1`)
  and a readiness view on the home page.
- Board PDF page and findings CSV export.
- Live findings while a scan runs, time remaining, and a notice when a scan finishes in another tab.
- A blind, held-out accuracy set committed before its first run, and published counts with a 95% bound.
- A demo organisation with a before/after demo website, a demo repository and demo databases.

### Changed
- On organisation scans the data-register and policy checks count in the Compliance score; any failed check caps the
  grade at B (Critical or Blocker at C), so an area that is Not met never shows 100 or grade A.
- Scans of anything other than the organisation's own saved sources are Public checks: DPDP rules only, never
  compared with the organisation's register or policy.
- With fewer than half the checks decided, the headline is a Provisional range, never one number.
- The home page lists sources by the name people gave them.
- The connection form offers only PostgreSQL and MySQL (plus the SQLite demo copy in demo mode).
- CODE-SEC-004 stays *Needs review*: no syntax-tree signal is reported as *Confirmed* until a blind test proves it.
- Every finding cites the DPDP Rules 2025 alongside the Act where a Rule applies.

### Fixed
- Found during laptop verification: a report compared itself with a scan in another mode; download links counted
  as failed pages; Windows paths broke GitHub links; saving a database source's settings erased its consent links; an
  expired GitHub token made public repositories fail as "not found" (the clone is retried without it).

### Removed
- The SQL Server connection preview.

## Criteria report and scanner reliability — 2026-12-19

### Added
- Accuracy benchmark with false-positive fixes, and documentation of scanner accuracy, performance and limitations.
- Database Deep mode samples more rows and spreads its sample; context-aware identifier detection.
- Website link-depth crawl, consent withdrawal and revisit journeys, and Hindi and Kannada fixtures.
- Criteria-first report, evidence for passed checks, and the data register.

### Fixed
- Interrupted Git transfers are recovered, a failing website page no longer stops the scan, and rescans keep their
  mode.
- Findings name the database and column; sample-only outcomes are labelled as such.
- Faster repository classification, with file counts and review progress.

### Removed
- Stale tracked build output; packaging outputs and databases are ignored.

## Assessment model 4.0 — 2026-12-18 (rule pack 1.8.0)

### Added
- Evidence-based website scans, readiness scores with category breakdowns and comparable rescan deltas.
- Role sign-in and role-aware screens; an Engineer role label.
- Quick, Standard and Deep scan modes across all three scanners.
- Rule-pack validation, privacy notices read from PDFs, and a syntax-tree check for personal data in Python logs.
- An overview home page and a single Findings list with filters, evidence, law text and fixes.

### Changed
- Assessment model 4.0 is the single score; missing security headers are advisory.
- Database scans never sample credential columns and cap sampled values at 512 characters.

### Removed
- Scheduled scanning (scans became manual only; opt-in schedules returned in product v2).

## 1.4.0 – 1.9.0 — 2026-12-17 to 2026-12-18

### Added
- 1.4.0: honest and safe results (*Not tested* instead of silent passes).
- 1.5.0: standard open-source detection (Presidio, phonenumbers, Gitleaks).
- 1.6.0: report and scan screen redesign.
- 1.7.0: read-only database scanning.
- 1.8.0: evidence model, organisation profile, SSO and guided evidence.
- 1.9.0: signed evidence packs, monitoring, cases and clocks.
- Database scanning from the web interface with an allowed-hosts page.
- Role-based access control: five roles, data sources with versioned settings, write-only encrypted credentials and
  source-scoped grants.

### Changed
- A clean keyword or pattern scan is no longer treated as proof of compliance.

## 1.0.0 – 1.3.0 — 2026-12-17

### Added
- First release of the specification, the DPDP rule pack and the demo application.
- Notice best-practice checks (rule pack 1.1.0).
- Official Gazette quotes and sources on every obligation; law references linked to the official PDF pages.
- Deployment to Render and Hugging Face Spaces.
- Design system, tabbed report and progress page.
