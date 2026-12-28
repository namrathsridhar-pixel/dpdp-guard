# Report: remove demo data, "Other", own data types

Branch `feat/custom-and-reset`, from `f013667`. Pushed on 28 December 2026 with the owner's OK. Not merged, no pull request. All data in tests and pictures is made up.

## What is built

**A. Remove demo data.** A button beside "Load demo data" on the Data register, the questionnaire and the Database tab. The window shows first
what will be removed, restored and kept. `dpdp-guard demo clear` does the same on the command line.
- Your own entries always stay. A demo entry that you changed stays unless you tick it.
- Everything happens in one step. If something fails in the middle, nothing is changed.
- 127.0.0.1 stays in the allowed addresses if a source of yours uses it.

**B. "Other, please explain".** The last choice in 65 questions, in the answers about each vendor and each consent purpose, and for the legal basis.
- Such an answer stays on Needs review. It never counts as met and never fails.
- Every yes-or-no question can have a note and a link to a proof. They change no result.
- "Check your answers" lists every own text with who, when and a link. All exports mark it.
- Aadhaar, PAN, card and similar numbers, emails and phone numbers are refused and stored nowhere.

**C. One way to add a data type.** "Not in the list? Add a data type" in "Record data we hold". The type and its entry are one save.
- A type that scans do not search for says so in the register, on the Data map and in the journey. It never says "not found".
- Before a type is removed you see its entry and can keep it as text.
- An import asks for each type it does not know. It adds none by itself.
- An added type can be made stricter. It still never fails a check.

**Words.** "Policy profile" is "DPDP questionnaire" everywhere; `/policy` stays. "Vendor" is used in titles, questions and results.

## Where I took the stricter way

- With "Should scans search for it?" on No, the purpose is required. Otherwise the type would do nothing.
- Texts and names that are too long are refused with the limit. Before, they were cut without a word.
- A few questions have no "Other", because they decide which duties apply to you.
- If two people change the same entry or answer, the second one is told and nothing is overwritten.
- Two scans that did not search for the same types are not compared for those types. A missing type is never shown as good news.

## Old faults found and fixed

- An answer to only the last vendor questions was not saved, without a message.
- The demo could write over your own entry for 127.0.0.1.

## Tests

| Check | Result |
|---|---|
| All tests, with browser | 5155 passed, 0 failed, 30 skipped |
| All tests without a browser (`-m "not slow"`) | 5018 passed, 0 failed, 28 skipped |
| `python -m bench.accuracy` | 0 false Failed, 0 false Passed; the output is the same as on `f013667`, letter for letter |
| ruff, format, mypy, `validate-pack` | no finding; 76 rules, 58 duties |
| A database written by `f013667`, opened by this branch | no row lost or changed; two new columns, one new table |
| Pages at 390 px | 11 addresses, none scrolls sideways, no script error |

Skipped, as before: tests that need Gitleaks or a running PostgreSQL, MySQL, SQL Server, Oracle or MongoDB. They cover scans, which did not
change. The two tests of the demo database server refuse to run as the main user of this machine. I ran them as a normal user: 2 passed.

Existing tests that changed, because a text or a column changed on purpose. None was loosened or skipped:
`test_own_types.py` (button name), `test_v4_ui.py` (new export column "Legal basis: note"), `test_declarations_trust.py` (the import now asks
instead of "not readable"), `test_policy_profile.py` (vendor), `test_menu_v3.py`, `test_owned_or_external.py` and `test_questionnaire.py` (page name).

## What it does not do

- Demo data of an older version is recognised only when it is still word for word the same. It stays unless you tick it. If the older version
  had written over your entry, that entry is only in the register history.
- A personal name, or a number in an unusual form, is not noticed in a text.
- The name of an added type needs Latin letters or digits. A name only in Hindi script is not possible yet.
- Several purposes for one data type are still not possible (your decision 5 in the spec).
- Older development documents and specs still say "Policy profile", because they describe an earlier state.

## Open questions

1. When should the branch go into `main`? `main` had not changed when I finished.
2. Should data types with a name only in Hindi script be possible? It needs a new kind of key for each type, so I did not do it here.
