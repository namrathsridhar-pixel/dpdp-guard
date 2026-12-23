# Checks that can be trusted: what changed

## Database (stage A3)
A check passes only when everything it needs was read. Otherwise it says what stayed open, for example "100 of 20,000 rows of
tickets were read".

| Topic | Now |
|---|---|
| Names such as `..._token`, `..._hash` | A name is a claim: the values are looked at. Base64 is not protection; a plain hash of a PAN or Aadhaar number is weak |
| Column types | Decimal, float, XML and untyped columns are read, and the digits of every script |
| Passwords, one-time codes, keys | Still never read, not even by a query. Whether they are well kept stays open |
| Not a person's number | Company PANs (4th letter not P), published test cards, account numbers in cloud resource names |
| One single number | Fails only in a column named for it; elsewhere a person is asked |
| Children | Only a parent's or guardian's yes counts, for each child, over the whole table where the database can count it |
| Dates | Found by whole words and by value. The creation date fills in for people who were never active; an edit date never proves that a row is new |
| Withdrawn consent | Purposes are compared without capital letters; a new consent ends the finding; purposes another law may require go to a person |
| Free text | Text without a known format never proves that nothing personal is there |

Where: `scanners/database.py` with one small module for each topic: `db_dates.py`, `db_children.py`, `db_consent.py`,
`db_secrets.py`. The queries were run on SQLite, PostgreSQL 16 and MariaDB 10.11.

Known limits: a sample cannot pass a check on values (searching every row comes later); an unusual word for "withdrawn" leaves
the check open; names in Indian scripts are not recognised.

## Controls found in code (stage A1 and its follow-up)
| Topic | Now |
|---|---|
| A word, a comment, a bare route | A weak sign: "Not proven yet", with what is missing |
| All parts of a control are in the code | "Found in the code, please confirm", with file and line. Never "Passed" |
| Why not "Passed" | 34 broken controls were written after the rules, by someone who had not built them. 31 passed at first: a withdrawal route that switched consent on, an Aadhaar number masked only in a log line, `page < 18` taken as an age |
| How it is confirmed | A person opens the place and records "Checked by us: this control works". It then stops being asked about; it is not counted as passed |
| Log retention | The one control a scan can pass: a number of days was read |

Known limits: NestJS and Django class-based routes, PHP and Ruby are not followed; one encryption call for each type counts, not
every place that stores it. Tests: `test_code_trust_*.py`, `test_code_found_controls.py`.
