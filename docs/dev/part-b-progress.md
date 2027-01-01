# Part B, the records: progress

Branch `feat/records`, started on 1 January 2027 from `release/new-structure` (6cc095b). The task is SPEC-6.

| Task | State |
|---|---|
| B1 Tables, older entries become activities | Done |
| B2 The forms, Excel | Done, with the changes of 2 January 2027. The owner looks at it again |
| B3 Policies with facts | Missing |
| B4 Compare by activity and system | Missing |
| B5 Missing law | Missing |
| B6 Five new checks | Missing |
| B7 Linked repositories as one product | Missing |
| B8 Sectors: proposed questions for the lawyer (last, the official PDFs come later) | Missing |
| End: merge `main`, demo data, guide, three widths, report | Missing |

## How it is built
- `activities.py`, `vendors.py`, `notices.py`: one module for each record, with its own tables. `records.py`: the history.
- One new step of the database: "Activities, vendors and notices". It only makes tables. It copies and converts nothing.
- **Every check reads `storage.register_rows()`.** It gives the older entries that wait, and one line for each type of data of each
  activity, in the shape of an older entry. So no check had to change, and confirming a proposal without a change changes no result.
- A proposal is worked out when the page is opened. It is never stored, so it cannot count.
- `register_moved` says which older entry became part of which activity. Such an entry can be read and deleted.
- Vendors of the questionnaire stay where they are until somebody saves them. `vendors.into()` puts the list where the checks look.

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

## For the session that builds part C
- **Reading a link:** after the join, `notices.read_link` must use the gate as `scan_website` does:
  `with website._gate(col.demo) as col.gate, sync_playwright() as p: browser = website._launch(p, col.gate)`.
  `notices._leads_to` opens the address once by itself to look for redirects. This must go through the gate too, or go away when the
  gate refuses redirects into a network. The tests `test_7_...` in `test_records_second_look.py` must stay green.
- **Later, when part C is in `main` (said by the owner):** remove `notices._leads_to`, because it looks the name up a second time, and a
  name that changes its answer could still lead inside. The guard of part C checks every connection and each redirect. Take the reason
  from `col.gate.refused`. Use `website._gate` and `website._launch(p, col.gate)`. Part C adds 4 steps to `migrations.STEPS`; the steps of
  part B go behind them.
- **Migrations:** part B added two steps at the end of `STEPS`: "Activities, vendors and notices" and "Services that are no vendors".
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

## Open question for the owner
- The check `WEB-DPO-001` of the website scan takes a grievance officer with an address as the privacy contact. Section 8(9) asks for
  somebody who answers questions about the data. The notice page is stricter now. Part B did not change the check.

## Failing tests
None.
