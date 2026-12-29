# 17. Lost access is not a repair

A database account can lose the right to see a table. The next scan then does not find the table, its checks pass, and the old
gap would look repaired. This page says when a gap may close.

## The rule

A gap in a database or in files closes only when **every place where it was open was read again** by a scan that was at least as
deep, and that was complete, or in which only single tables were not read completely (see "Each table by itself"). `record.py` decides it, in one place (`gaps`). All other pages ask there.

| What the later scan found | Status in History |
|---|---|
| Every place was read again and the check passed | Fixed |
| A place is not listed any more, and this kind of database may hide tables | Not checked again since … (it stays open) |
| A place is there, but its rows were not read: no right, no time left, left out, no rows, or only a part of the rows | Not checked again since … |
| A place is not listed any more, and this kind of database lists every table | No longer applies |
| A person says that the table was deleted on purpose | No longer applies, with the name of the person and the day |

"No longer applies" is never counted as fixed: not in the totals, not in the spreadsheet, not in a report. When one place was
repaired and another is gone, the gap is "No longer applies" too.

If a table comes back, it is scanned again. A person's answer counts for that absence only: it is void then, and the same gap goes
on, with its first date.

## What each kind of database shows

| Kind | Lists a table that the account may not read | How we know |
|---|---|---|
| PostgreSQL | Yes | Tested on version 16 with our own list of tables |
| SQLite, a folder of files | Yes | There are no rights inside one file. A folder that cannot be opened makes the scan partial |
| MariaDB | No, it hides the table | Tested on version 10.11 |
| MySQL | No | As MariaDB, not tested |
| SQL Server, Oracle, MongoDB | We treat it as No | Not tested, so the stricter answer counts |

## Row rules

A database can show an account only some rows of a table (row level security). Then the table is only partly read. The result names
it, the scan is "partial", no check about it passes or "does not apply", and no gap there is fixed. What failed stays failed.

- PostgreSQL: `row_security_active()` for this account. Tested on version 16.
- SQL Server: enabled security policies with a FILTER predicate. Only an account with the right VIEW DEFINITION (or ALTER ANY
  SECURITY POLICY) can see them. Without that right the result says that we could not see it. Tested against a stand-in only.
- Oracle: enabled policies for SELECT in `ALL_POLICIES`, unless the account has EXEMPT ACCESS POLICY. Tested against a stand-in only.
- MySQL, MariaDB, SQLite and MongoDB have no such rules for a table. A view can do the same there, and views are not read.

## Each table by itself

One table with row rules, or one that the account may not read, does not hold up the others. For every scan that missed nothing else,
the scanner says for each check which tables it did not see completely (`looked["held"]`).

- The check: not passed for the whole database. Its text names the table. The scan is "partial", and the top of the result names it.
- A gap whose places are all in other tables, read completely, with nothing found there any more: Fixed.
- A gap with a place in that table: Not checked again. A gap is one check on one source, so a gap in both tables waits for both.
- A table of which only a sample of the rows was read is not read completely.
- The checks that compare two tables (use after withdrawal, a parent's yes) wait until every table was read.
- When the time ran out, a limit of the mode was reached, or a person stopped the scan, nothing closes, as before.

## What an entry of the record holds

Version 2 of an entry adds the names of all tables and columns that were read, which tables were not read, empty or partly read, which
tables each check did not see completely, and up to 2,000 places of each open check. With more places, everything must be read again. Never a value.

Entries of older versions hold three places and the number of tables. When one of these places is not there any more, or fewer tables
were read than before, the gap stays open.
