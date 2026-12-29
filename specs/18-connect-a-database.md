# 18. Connect a database

One template (`_connect.html`) for the first page, for "Add source" and for the settings of a saved source. Four steps: which
database, connect, test connection, choose what to scan.

## What is offered

A tile is one file in `connectors/databases/`. A tile is there only when the scanner can read that kind of database. There are no
tiles for later. For everything else: export the tables as CSV and use Files.

| Tile | Read with | What we tested against |
|---|---|---|
| PostgreSQL | pg8000 | A real server, version 16, with and without encryption |
| MariaDB | PyMySQL | A real server, version 10.11, with and without encryption |
| MySQL | PyMySQL | A stand-in only |
| SQL Server, Oracle, MongoDB | python-tds, oracledb, pymongo | Stand-ins only |
| Amazon RDS and Aurora, Azure, Google Cloud SQL, Supabase, Neon, MongoDB Atlas | the driver of that kind | Not tested with the real service. The hints come from the public documentation of each |

## The encrypted line

| Choice | What it means |
|---|---|
| Automatic | As before: encrypted when the server offers it, else not. The test says which it was |
| Required | No encryption: we stop before the user name and the password are sent |
| Required, and check the certificate | Also stops for a wrong certificate or a wrong server name. The certificate of a company can be pasted; it is not a secret |

A cloud tile starts with "Required" or stricter. Oracle offers "Automatic" only: our driver has no encryption that we could prove.
SQL Server is always encrypted; the certificate is checked for Azure, or when a person asks for it.

A saved password never goes over a less safe line than the one it was saved for: a weaker choice, or another certificate, needs the
password again.

## Which server

Only servers on the list of allowed servers are contacted. The list compares names as they are written, not addresses: another name
for the same server, or a dot at the end, is another server. The page offers one button to allow this one server, only to a person
who may do it (`settings.databases`). Nobody else sees the button, and nothing is ever allowed silently.

SQL Server can send a client on to another server. We follow only inside `*.database.windows.net`.

## The test

The answer is a list of points: server answers, line encrypted, user accepted, account can only read, tables that can be read. Each
is Good, Please check or Stopped. The texts are ours. A message of a driver is never shown, because it can hold a user name or an
address. A scan that cannot connect uses the same texts.

## Which tables

- Everything is ticked at first. A table that the account cannot read stays in the list, marked.
- Saved are the names that were **left out**, not the ones that were ticked. So a new table is scanned, and the result names it.
- "Always include new tables" can be switched off. Then a table that was not there on that day is left out, and named as newer.
- A left-out table is never opened, also not by the second look at one place.
- The result names every left-out table, and no sentence speaks about the whole database. A check that found nothing says "Not
  tested" where it would have said "does not apply". No gap in a left-out table closes (`17-lost-access.md`).
- The choice is part of the version of the source, like the server and the user.
- Another server, database or user empties the choice on the page: it does not fit any more.
- A list of tables that arrives broken is refused. If it were ignored, tables would be read that somebody left out.

A source saved before this page existed has none of these settings and works as before.

## What is kept

A check from the first page keeps no user, no password and no choice. A saved source keeps its password sealed (`vault.py`), as
before. The certificate, the line and the table names are kept as plain settings.
