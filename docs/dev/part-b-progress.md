# Part B, the records: progress

Branch `feat/records`, started on 1 January 2027 from `release/new-structure` (6cc095b). The task is SPEC-6.

| Task | State |
|---|---|
| B1 Tables, older entries become activities | Done |
| B2 The forms, Excel | Done. The owner looks at the pictures |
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

## For the session that builds part C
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

## Failing tests
None.
