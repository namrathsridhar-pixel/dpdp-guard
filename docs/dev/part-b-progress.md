# Part B, the records: progress

Branch `feat/records`, started on 1 January 2027 from `release/new-structure` (6cc095b). The task is SPEC-6.

| Task | State |
|---|---|
| B1 Tables, older entries become activities | Done |
| B2 The forms, Excel | In work |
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

## Tests that changed, and why
| Test | Why |
|---|---|
| `test_lost_tables.py`, a date | It failed on the first nine days of a month. The other session makes the same change |

## Failing tests
None.
