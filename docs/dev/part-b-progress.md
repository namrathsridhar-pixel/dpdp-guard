# Part B, the records: progress

Branch `feat/records`, started on 1 January 2027 from `release/new-structure` (6cc095b). The task is SPEC-6.

| Task | State |
|---|---|
| B1 Tables, older entries become activities | Done |
| B2 The forms, Excel | Done, with the changes of 2 January 2027. The owner looks at it again |
| B3 Policies with facts | Done |
| B4 Compare by activity and system | Done. The owner looks at it |
| B5 a) Duties a1 to a5, with the exact quote and the page | Done |
| B5 b) Corrections d5 to d9 | Done |
| B5 c) WEB-DPO-001 | Done |
| B5 d) Exemptions of Rule 12(2), research, transfers without a vendor | Done |
| B6 Five new checks | Done (`joined.py`, `scanners/published.py`, DB-SEC-006, rule pack 1.19.0) |
| B7 Linked repositories as one product | Done (`linked.py`, `scanners/calls.py`) |
| B8 Sectors: proposed questions for the lawyer | Done: `sector-questions-for-the-lawyer.md`. Nothing of it is in the product. Several official texts must still be read |
| End: merge `main`, demo data, guide, three widths, report | Missing |

## How it is built
- `activities.py`, `vendors.py`, `notices.py`: one module for each record, with its own tables. `records.py`: the history.
- One new step of the database: "Activities, vendors and notices". It only makes tables. It copies and converts nothing.
- **Every check reads `storage.register_rows()`.** It gives the older entries that wait, and one line for each type of data of each
  activity, in the shape of an older entry. So no check had to change, and confirming a proposal without a change changes no result.
- A proposal is worked out when the page is opened. It is never stored, so it cannot count.
- `register_moved` says which older entry became part of which activity. Such an entry can be read and deleted.
- Vendors of the questionnaire stay where they are until somebody saves them. `vendors.into()` puts the list where the checks look.

- `topics.py`: the topics, their fields and their state. `policy_facts` holds one row for each topic. **Every check still reads
  `storage.policy_get()`.** `topics.into()` puts the facts where the older questions stood, so no check had to change. An organisation that
  saved no fact gets exactly the results of before.
- **Since B4 a scan is compared with the activities of its system.** `register.recorded()` says "no", "which", "here", "open" or
  "elsewhere" for a type of data, `register.for_system()` gives the entries whose period counts, and `activities.as_entries()` gives each
  line its systems, its other law and its legal hold. Without the ID of a system (the command line) the type alone is compared, as before.
- A field that nobody touched is not stored. So an older Yes never becomes a fact by pressing Save.

## Decisions
| Question | Decision |
|---|---|
| Two entries with the same purpose in other capital letters | One proposal. The text of the first one is used |
| An entry without a purpose | Stays alone. Nothing says what it belongs to |
| A period that is not one number and one unit, or says more than that | Stays in the words of the person, and the form asks |
| One entry of a proposal has no period, the others have one | It stays open for that type. It does not get the period of the others |
| A name in "Shared with" | Never a vendor by itself. The form asks: a vendor of the list, a new one, not a vendor, or later |
| Same name as a vendor of the list | This vendor is offered first. It counts only after saving |
| Two proposals with different legal bases are put together | The basis is empty, and the person chooses |
| A type of data is taken out of a proposal | Its older entry keeps waiting, for an activity of its own |
| An activity is deleted | Its older entries stay to read and do not count again. "Back to the older entries" brings them back |
| "Legitimate use (s.7)" of an older entry | Stays, and the form says that the clause is not said yet |
| Demo entries that somebody confirmed | The activity counts as demo data. When it was changed, "Remove demo data" asks first |
| B2: the page for entries by type of data | It has the address `/records/register/entries` and stays until the end of part B, because own data types are added there. At the end it keeps only the own data types |
| B2: the vendors in the old questionnaire | Its step only links to the list. Nobody writes a vendor in two places |
| B2: two points of a notice that must not be there (a visit as consent, a term that takes away a right) | They say "Not in the text" when all is well, never "Found" |
| B2: the sentence of a notice | It is shown with e-mail addresses and numbers hidden. A check keeps only its length, so the sentence is found again in the text by that length. When two sentences are as long, none is shown |
| B2: an answer of a person about a point | It holds for this text. A new file or link is read anew, and the older answers go |
| B2: older entries that wait, and Excel | They are not in the Excel file, and a row with the same purpose is refused on import. Otherwise they would count twice |
| B2: a vendor is deleted | Activities that named it ask again who gets the data. It never becomes "Nobody" |
| B2: step 2 on Home | The register counts as complete when every activity is complete and no older entry waits |
| B2: a demo is loaded over another one | Activities and vendors of the earlier demo go when nobody changed them. Own ones stay |
| B2, changes: when is a vendor complete | It works for us and has a signed contract that is running, with the day it was signed, and somebody has read that it asks for safeguards. Without an end date the contract counts as running. A vendor that decides on its own needs none |
| B2, changes: an activity against a scan | Only its own systems count. Data that another activity of the same system holds is no contradiction. "Not part of this activity" keeps the name and the date. This changes no result of a scan |
| B2, changes: children | The question comes when the scan found the type "Child / guardian data" in one of its systems |
| B2, changes: what is a long period | More than 3 years, and consent is the reason. It is only a question, and the activity stays complete |
| B2, changes: "Not a vendor of ours" | The answer holds for the systems where the service is seen on that day. Another system brings the question back |
| B2, changes: a name for an activity | Never made by the app. An activity from an older file has no name, says "Name is missing" and is shown by its purpose |
| B2, changes: "Who answers questions" | The notice page wants a sentence about questions, or a data protection or privacy officer. The check of the scanner is as it was |
| B2, changes: a link of a notice | Each redirect is looked at before it is followed (`notices._leads_to`), because the browser does not show redirects to the guard |
| B3: an older answer and a fact | The fact counts. An emptied fact takes the older answer away too, and the question is open |
| B3: what a notice, a vendor or an activity says | It counts before an older answer, but only when it answers the question completely. A word that was not found in a notice is a question and never a No, and it does not take an older No away |
| B3: an older number of hours above 72 for the report to the Board | It stays an issue until somebody names who tells the Board. Nobody is asked for hours: the law says 72 |
| B3: logs | One number of months for both rules (6(1)(e) and 8(3)). Below 12 is an issue |
| B3: encryption | Not asked. It is open until a scan of a system is finished |
| B3: "Is only the needed data collected?" | One sentence at the activity, for each sensitive type. The activity counts as complete without it, but the question of section 6(1) stays open |
| B3: deleting | The way is said for each system, with the last day. One system without a way is an issue, one that is not said yet keeps the question open |
| B3: the yearly duties of a Significant Data Fiduciary | The dates of the last assessment and the last audit. In the first 12 months after the notification "Not yet" is open and not an issue |
| B3: a topic that the profile does not decide yet | It says "Missing: whether it applies to you" and links to the profile. Its questions can be answered, but they are not listed as missing |
| B3: good practice (second step at sign-in, own phones, test of the plan, CERT-In) | Marked as good practice or as another law, and never an open point |
| B3: a demo loaded over own facts | The demo says that it replaces the policies, so its answers count while it is loaded. The facts sleep, and count again after "Remove demo data". A fact that a person adds meanwhile stays |
| B4: a type that is recorded for other systems only | "Needs review", and the same issue as before (the same number), with other words |
| B4: an activity that names no system | One question for the activity, and only when a scan found one of its types in a system that no activity names for it. Older entries get one question together. It can never be "Passed" until it is answered |
| B4: "None of these" | A new answer to "Which systems is this used in?", for example for paper files. It counts as an answer |
| B4: a system that was deleted | It counts as not said. An activity whose systems are all gone is asked again |
| B5 a): three new duties | L4 (a purpose that no law forbids), G6 (directions of the Board), G7 (a secret request of the Government). 62 duties now. R4 names the vendors, P1 has the exception of s.11(2) |
| B5 a): an open answer to a new question | It changes no result of a check. The duty says that it is open. A "nobody yet" is "Needs review" |
| B5 a): the version of the rule pack | 1.19.0, raised once for B5 and B6 |
| B6: all new checks | They only ask ("Needs review"). The addresses of a notice are compared during the scan and are not kept |
| B7: a call to a named server | Not kept. It says nothing for sure about our own systems, and its address could hold anything |
| B7: who counts as the one that handles it | A repository that this code calls, when this code keeps no data itself. Or a person said so. Else it is a question |
| B5 a): letters | Two new types under Requests and breaches: a letter of the Board (60 days for an appeal) and a request of the Government. The day that stands in the letter sets the clock |
| B5 b), d7: "the parent tells us their identity and age" | An older answer with the old words counts as this one. It is "Needs review" and asks who issued the details. It is never "Failed" |
| B5 b), d6 | The profile of B1 and B2 already had "2 crore or more" and the line about sellers on a marketplace. The rule pack says it now too |
| B5 b), d5, d8, d9 | Words and quotes only. No answer changes its result |
| B5 c): what "Passed" needs | The data protection or privacy officer with a contact. Or a sentence that sends questions about personal data to a contact of the company. Each word of what the questions are about must be on a list, so "this notice of meeting" does not count |
| B5 c): questions without a subject ("If you have any questions, write to ...") | They count for a grievance officer and for an address such as privacy@ or dpo@. For any other address it is "Needs review" |
| B5 c): a notice says that no officer is appointed yet, and sends questions to somebody | "Needs review", as before. A refusal counts more than a promise |
| B5 c): a notice in a file | A file does not say whose it is. An address of a second company needs "us" or "our" beside it. When only one address of another company stands in the file, the app cannot see it. A scan still says "Needs review" for each file, because nobody can see there that it is published |
| B5 d): exemptions by purpose (Rule 12(2)) | B2 already asked for them in an activity. Now they reach the checks. "Children are tracked" is "Needs review" and no longer "Failed". A missing check of the parent is still "Failed" when another activity with children has no exemption |
| B5 d): research (s.17(2)(b)) | A new legal reason in the data register. It lifts no duty. It opens the questions of the Second Schedule, without the two that are only about benefits of the State |
| B5 d): transfers without a vendor | When the profile says that data goes abroad, or "I do not know", the check about contracts and transfers stays open without a vendor. Its question names own servers and companies of the group |
| B5 d): Consent Managers as customers | The profile says "The duties of a Consent Manager are not covered here". `how-it-works.md` says it too |
| B4: services (REG-003) | Still compared by name only. Nobody asked for more |
| B4: a period, when only other systems have the type | Every period stays in the comparison, so old rows are still found. Nothing can pass: "recorded for other systems only" |
| B4: an activity without a system, and the periods | Its period counts beside those of the system, as a further use. So rows between the two are a question |
| B4: another law | It needs the law and its period. Without the period it is a question at the activity. A law that ends earlier than your own period changes nothing |
| B4: a legal hold without an end | It lasts until somebody writes an end. When the end is over, the app says so and the usual advice is back |
| B4: a legal hold of an activity | It holds for every type of this activity in its systems. Old rows stay "Needs review", and the advice is not to delete |
| B4: who decided on a legal hold | A role or a name. A phone number or an e-mail address is refused, also in the Excel file |
| B4: a hold in the Excel file that is not understood | It is not read, and the page says how to write it. Nothing is guessed |

## For the session that builds part C
- **Reading a link:** after the join, `notices.read_link` must use the gate as `scan_website` does:
  `with website._gate(col.demo) as col.gate, sync_playwright() as p: browser = website._launch(p, col.gate)`.
  `notices._leads_to` opens the address once by itself to look for redirects. This must go through the gate too, or go away when the
  gate refuses redirects into a network. The tests `test_7_...` in `test_records_second_look.py` must stay green.
- **Later, when part C is in `main` (said by the owner):** remove `notices._leads_to`, because it looks the name up a second time, and a
  name that changes its answer could still lead inside. The guard of part C checks every connection and each redirect. Take the reason
  from `col.gate.refused`. Use `website._gate` and `website._launch(p, col.gate)`. Part C adds 4 steps to `migrations.STEPS`; the steps of
  part B go behind them.
- **Migrations:** part B added three steps at the end of `STEPS`: "Activities, vendors and notices", "Services that are no vendors" and "Policies with facts".
  Whoever joins `main` second moves the own steps behind.
- **Roles:** two empty lists say "Your privacy officer ...", which is the new name. No other role is named, and the code asks only for
  permissions. Part B starts no new program.
- `_menu.html` is yours. It still says "Data register" and "Policies and vendors". The pages are now `/records/register`,
  `/records/vendors`, `/records/notices`, `/records/policies`. Each list shows these four as tabs.

## Good to know
- The commit of B1 (d83ea25) made the table `notices` with other columns. A database that was opened with exactly that commit does not
  work with a later one. Use a new database for trying out this branch.

## Tests that changed, and why
| Test | Why |
|---|---|
| `test_lost_tables.py`, a date | It failed on the first nine days of a month. The other session makes the same change |
| Tests that open `/records/register` and look at entries by type of data (ten files, `test_demo_seed.py`, two browser tests) | The same page has the address `/records/register/entries`. Only the address changed |
| `test_v4_ui.py`, `test_other_answer_pages.py`, the vendors in the questionnaire | The step shows the list and a link. What somebody wrote about a contract is on the page of the vendor |
| Changes of 2 January: `test_activities.py`, `test_activity_pages.py`, an import of an older file | A proposal has no name any more; the tests find it by its purpose, and a person writes the name |
| Changes of 2 January: `test_vendor_notice_pages.py` | A vendor needs a contract that was read; a grievance officer alone is "Needs review"; "It is in the text" needs the place; an address without `https://` is accepted |
| Changes of 2 January: `test_demo_data.py`, `test_questionnaire.py` | "Load demo data" is there only where the demo is switched on |
| `test_vendor_notice_pages.py`, the refused files | The cases have short names. A test name with 10 MB in it stopped the runs on Windows |
| `test_vendor_notice_pages.py`, `test_records_second_look.py`, the states of a vendor | The list shows the most important state and "and 3 more". The page shows all |
| B3: tests that filled in the thirteen steps (`test_other_answer_pages.py`, `test_questionnaire.py`, `test_policy_profile.py`, `test_v4_ui.py`, `test_protection_policy.py`, `test_data_type_rest.py`, `test_demo_data.py`, `test_requests_and_breaches.py`, `test_declarations_trust.py`, `test_profile_page.py`) | The form is gone. What they check stays: they use the new page, or store an older answer with `older()` in `helpers.py` |
| B3: five tests in `test_other_answer_pages.py` and `test_policy_followups.py` | They tested parts of the old form that are gone ("Other, please explain" on the page, "Check your answers", the last questions of the vendor step). `test_policy_topics.py` has the tests of the new page |
| B3: `test_policy_profile.py`, 120 days for a reply | It was refused. Now it is saved as an honest fact and is an issue |
| B3: `test_page_words.py` | The page is called "Policies" |
| B3: `test_records_browser.py` | The words "Income or salary" are on the page twice now. The test looks at the tick box, and also fills in the new question |
| B3: `test_several_uses.py`, `test_one_year_rule.py`, `test_vendor_notice_pages.py`, `test_rule_5.py`, `test_add_data_type.py`, `test_demo_seed.py`, `test_other_answer_browser.py` | Only the page where they look changed |
| B4: `test_score_match.py`, a type that is declared | An older entry alone is a question now. The test confirms it as an activity of the system, and then it passes |
| B4: `test_policy_topics.py`, no fact is asked twice | The list got the seven new fields of the activity |

## Still to do at the End
- The activities of the demo need their systems. Until then the demo asks in which systems the data of its older entries is.
- The demo still loads answers in the shape of the thirteen steps. It gets facts with the new demo organisation.
- `policy.py` still holds the code that read and checked the old form (`normalise`, `problems`, `step_state`, `OWN_HINT`). Only tests use it, to
  store older answers. It goes with the new demo.
- README, `demo-script.md` and `how-it-works.md` still say "DPDP questionnaire". The guide is up to date.

## Failing tests
None.
