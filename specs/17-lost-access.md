# 17. Lost access is not a repair

A database account can lose the right to see a table. The next scan then does not find the table, its checks pass, and the old
gap would look repaired. This page says when a gap may close.

## The rule

A gap in a database or in files closes only when **every place where it was open was read again** by a scan that was at least as
deep, and that was complete, or in which only single tables were not read completely (see "Each table by itself"). `record.py` decides it, in one place (`gaps`). All other pages ask there.

| What the later scan found | Status in History |
|---|---|
| Every place was read again and the check passed | Fixed |
| Only a sample of a large table was read, but every row was searched for exactly the types that were found there, and nothing was left | Fixed, with the proof |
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
- A table of which only a sample of the rows was read is not read completely. A gap there closes only with a proof, see below.
- The checks that compare two tables (use after withdrawal, a parent's yes) wait until every table was read.
- When the time ran out, a limit of the mode was reached, or a person stopped the scan, nothing closes, as before.

## A large table: the proof

A scan reads 100 values of a column in Standard and 1,000 in In-depth. That cannot show that nothing is left in 60,000 rows. So the
database itself searches every row (`scanners/repaired.py`), and a gap about numbers with a known form closes when, in this scan,

1. each of its places was searched in **every row**,
2. for **exactly the types** that were found there,
3. the search finished in time, and
4. nothing was found.

The record keeps the proof for each place: the type, the rows searched, 0 found. Never a value. The check itself may stay "Not tested"
for the rest of the database. History, "What changed", "What's new" and "Check again" ask the same function.

- **No proof:** another type, a database without this search, no time left, row rules, a lost right, an empty table, a table larger
  than the mode allows (1,000,000 rows in Standard), a column with binary data, a text of more than 8,192 characters that may hold such a
  number, or more than 3,000 different values that look like one.
- **The search is wider than the search for rare numbers.** There a doubt means "do not accuse". Here a doubt means "do not call it
  fixed". It sees a number with dots or spaces, in the digits of another script, in Base64, in hexadecimal and with %20. The few cells
  that remain are judged in memory by the same recognisers as in a scan.
- **The database must first find known made-up examples.** If it misses one, it reads our patterns in another way, and there is no proof.
- **Moved values:** when the old place is proven clean and the check finds something at another place only, the old gap is fixed and a
  new gap starts. Each says where the other one is.
- Tried on SQLite, PostgreSQL 16 and MariaDB 10.11 with 60, 120, 3,000 and 60,000 rows. Not tried on MySQL. SQL Server, Oracle and
  MongoDB have no such search.

### Which database checks can prove a repair in a large table

| Check | Can it? | How, or what a person should do |
|---|---|---|
| DB-SEC-001 readable identifiers | Yes, with the proof | A search of every row for the types that were found |
| DB-SEC-003 identifiers in logs | Yes, with the proof | The same |
| DB-SEC-004 readable data in a test copy | Yes, with the proof | The same, also for phone numbers and email addresses. Not for names or addresses |
| DB-CON-001 used after withdrawal | Yes | The database counts every row |
| DB-RET-002 kept too long | Yes | The database counts every row |
| DB-CHD-001 children without a parent's yes | Yes | The database counts every row |
| DB-RET-001 no date for retention | Yes | It looks at the columns, not at the rows |
| DB-SEC-002 a sensitive column without protection | No | The person who looks after the database confirms that every row is protected, and keeps the answer |
| DB-UID-001 an Aadhaar Virtual ID | No | The same person confirms that they were deleted, then removes or renames the column |
| DB-INV-003 possible personal data | No | Someone who knows the table looks at it and says in the Data map what it holds |
| DB-SEC-005 a private detail in a message template | No | Someone who knows the messages reads the templates again |
| DB-INV-004 data that needs extra care | No | It says that such data is there. It ends when the column is deleted: "No longer applies" |
| DB-INV-001, DB-INV-002 | No gap | They are for information |

## What an entry of the record holds

Version 2 of an entry adds the names of all tables and columns that were read, which tables were not read, empty or partly read, which
tables each check did not see completely, and up to 2,000 places of each open check. With more places, everything must be read again.
For DB-SEC-001, DB-SEC-003 and DB-SEC-004 each place has its types, and a scan has its proofs: table, column, type, rows searched. Never
a value. The types of older entries are taken from their kept result.

Entries of older versions hold three places and the number of tables. When one of these places is not there any more, or fewer tables
were read than before, the gap stays open.
