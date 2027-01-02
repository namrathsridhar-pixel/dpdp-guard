"""Changes to the app's own database, one numbered step after another (SPEC 4, A1).

The number of the last step stands in the database itself (PRAGMA user_version). Before the first change the app copies the
file, and it keeps the last three copies. A step is done completely or not at all. A database from a newer version is never
opened, because this version would not know what stands in it.

A new step goes to the end of STEPS and is never changed after a release."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from . import auditlog

INSIDE_SITES = """CREATE TABLE IF NOT EXISTS inside_sites(
  id INTEGER PRIMARY KEY, org_id TEXT, host TEXT, port INTEGER, reason TEXT, until TEXT,
  added_by TEXT, added_by_id TEXT, added_at REAL, UNIQUE(org_id, host, port))"""  # inside.py
KEPT = 3  # copies made before a change


class NotOpened(Exception):
    """Why the database was left alone, in words for the person who started the app."""


ISSUES = (
    # which locations a scan found, and what a later scan needs to compare with them (issues.py)
    "CREATE TABLE IF NOT EXISTS scan_places(scan_id TEXT PRIMARY KEY, written_at REAL, body TEXT)",
    """CREATE TABLE IF NOT EXISTS issue_notes(
  org_id TEXT, issue TEXT, target TEXT, first_seen REAL, owner_id TEXT, owner TEXT, due TEXT, repaired_by TEXT,
  repaired_at REAL, accepted_by TEXT, accepted_at REAL, alone INTEGER, decision TEXT, reason TEXT, until TEXT,
  PRIMARY KEY(org_id, issue))""",
    """CREATE TABLE IF NOT EXISTS issue_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, issue TEXT, at REAL, who_id TEXT, who TEXT, what TEXT, detail TEXT)""",
    "CREATE INDEX IF NOT EXISTS issue_events_one ON issue_events(org_id, issue, at)",
)


_WHO = "updated_by TEXT, updated_at REAL"
_KEEP = "keep_n INTEGER, keep_unit TEXT, keep_from TEXT, keep_words TEXT"
RECORDS = (
    # what the organisation does with personal data (activities.py), its vendors and its privacy notices. keep_words: an
    # older period in the words of the person, as long as nobody made a number, a unit and a start of it
    f"""CREATE TABLE IF NOT EXISTS activities(
  id TEXT PRIMARY KEY, org_id TEXT, name TEXT, purpose TEXT, people TEXT, basis TEXT, clause TEXT, basis_note TEXT, {_KEEP},
  nobody INTEGER, more TEXT, owner_id TEXT, looked_at REAL, came_from TEXT, made_at REAL, {_WHO})""",
    f"""CREATE TABLE IF NOT EXISTS activity_data(
  org_id TEXT, activity_id TEXT, category TEXT, {_KEEP}, why TEXT, collected_at TEXT, shared_words TEXT, old_id TEXT, {_WHO},
  PRIMARY KEY(org_id, activity_id, category))""",
    f"""CREATE TABLE IF NOT EXISTS vendors(
  id TEXT PRIMARY KEY, org_id TEXT, name TEXT, does TEXT, role TEXT, country TEXT, contract TEXT, signed_on TEXT, ends_on TEXT,
  gets TEXT, terms TEXT, contact TEXT, old_words TEXT, came_from TEXT, looked_at REAL, {_WHO})""",
    f"""CREATE TABLE IF NOT EXISTS activity_vendors(
  org_id TEXT, activity_id TEXT, vendor_id TEXT, gets TEXT, {_WHO}, PRIMARY KEY(org_id, activity_id, vendor_id))""",
    # found: what the checks of a notice saw in its text; answers: what a person corrected
    f"""CREATE TABLE IF NOT EXISTS notices(
  id TEXT PRIMARY KEY, org_id TEXT, name TEXT, version TEXT, valid_from TEXT, link TEXT, file_name TEXT, file_type TEXT,
  file_hash TEXT, content BLOB, found TEXT, answers TEXT, earlier TEXT, earlier_on TEXT, {_WHO})""",
    f"""CREATE TABLE IF NOT EXISTS activity_systems(
  org_id TEXT, activity_id TEXT, source_id TEXT, {_WHO}, PRIMARY KEY(org_id, activity_id, source_id))""",
    # an older entry of the register that a person put into an activity. It can be read and deleted, and counts no more
    """CREATE TABLE IF NOT EXISTS register_moved(
  org_id TEXT, entry_id TEXT, activity_id TEXT, moved_by TEXT, moved_at REAL, PRIMARY KEY(org_id, entry_id))""",
    """CREATE TABLE IF NOT EXISTS records_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, kind TEXT, item TEXT, was TEXT, became TEXT, changed_by TEXT,
  changed_at REAL)""",
    "CREATE INDEX IF NOT EXISTS records_history_one ON records_history(org_id, kind, item, changed_at)",
)


def _quick_checks(c: sqlite3.Connection) -> None:
    """A quick check is kept for 30 days. Those that are there already get 30 days from the day of this update."""
    if "keep_until" not in {r[1] for r in c.execute("PRAGMA table_info(scans)")}:
        c.execute("ALTER TABLE scans ADD COLUMN keep_until REAL")
    c.execute("UPDATE scans SET keep_until=? WHERE scan_type='public'", (time.time() + 30 * 86400,))


def _whose_number(c: sqlite3.Connection) -> None:
    """What an answer about a phone number in the code holds for: the file, the name and the masked number."""
    if "about" not in {r[1] for r in c.execute("PRAGMA table_info(issue_notes)")}:
        c.execute("ALTER TABLE issue_notes ADD COLUMN about TEXT")


def _end_date(c: sqlite3.Connection) -> None:
    """A consultant gets a last day. Empty for everybody who is there already."""
    for table in ("users", "invitations"):
        if "ends_on" not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
            c.execute(f"ALTER TABLE {table} ADD COLUMN ends_on TEXT DEFAULT ''")


def _who_it_was(c: sqlite3.Connection) -> None:
    """The ID of the person beside the name: a name can change, or belong to two people. Old rows keep only the name."""
    for table, columns in {
        "evidence": ("created_by_id TEXT DEFAULT ''", "reviewed_by_id TEXT DEFAULT ''", "alone INTEGER DEFAULT 0"),
        "outbox": ("requested_by_id TEXT DEFAULT ''", "approved_by_id TEXT DEFAULT ''", "alone INTEGER DEFAULT 0"),
    }.items():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column.split()[0] not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column}")


def _all_of(*statements: str) -> Callable[[sqlite3.Connection], None]:
    def step(c: sqlite3.Connection) -> None:
        for sql in statements:
            c.execute(sql)

    return step


# (what changes, in words, how). Step 1 is storage.tables: everything that versions without a number had.
STEPS: list[tuple[str, Callable[[sqlite3.Connection], None]]] = [
    ("One list of issues", _all_of(*ISSUES)),
    ("Quick checks are deleted after 30 days", _quick_checks),
    ("Whose number is this", _whose_number),
    ("Activities, vendors and notices", _all_of(*RECORDS)),
    # a service that a scan saw and that is no vendor: why, who said it, and the systems it was seen in then (vendors.py)
    (
        "Services that are no vendors",
        _all_of(f"""CREATE TABLE IF NOT EXISTS services_aside(
  org_id TEXT, service TEXT, reason TEXT, systems TEXT, {_WHO}, PRIMARY KEY(org_id, service))"""),
    ),
    # what the organisation does about a duty that no scan can see: one row for each topic, its facts as JSON (topics.py)
    (
        "Policies with facts",
        _all_of(f"""CREATE TABLE IF NOT EXISTS policy_facts(
  org_id TEXT, topic TEXT, facts TEXT, {_WHO}, PRIMARY KEY(org_id, topic))"""),
    ),
    # which repository of a product answers for another one, as a person said it: state is "yes" or "no" (linked.py)
    (
        "Repositories of one product",
        _all_of("""CREATE TABLE IF NOT EXISTS product_links(
  org_id TEXT, caller TEXT, other TEXT, state TEXT, said_by TEXT, said_at REAL, PRIMARY KEY(org_id, caller, other))"""),
    ),
    ("People can have a last day", _end_date),
    ("Who handed in a document or a ticket, by ID", _who_it_was),
    ("The lines of the audit log are numbered and sealed", auditlog.start),
    ("Internal websites that an Admin allowed", _all_of(INSIDE_SITES)),
]


def latest() -> int:
    return 1 + len(STEPS)


def version(c: sqlite3.Connection) -> int:
    return c.execute("PRAGMA user_version").fetchone()[0]


def bring_up_to_date(c: sqlite3.Connection, path: Path, tables: Callable[[sqlite3.Connection], None]) -> None:
    """Every step that this database does not have yet. tables: makes the tables of step 1, inside the transaction that is
    open."""
    if (have := version(c)) == latest():
        return
    if have > latest():
        raise NotOpened(
            "This database was used with a newer version of DPDP Guard, so this version does not open it. Nothing was "
            "changed. Install the newer version, or restore a backup from before the update."
        )
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
        copy(c, path, "before-update")
    for n in range(1, latest() + 1):
        c.execute("BEGIN IMMEDIATE")
        try:
            if version(c) < n:  # another program may have done this step while we waited
                tables(c) if n == 1 else STEPS[n - 2][1](c)
                c.execute(f"PRAGMA user_version={n}")
            c.commit()
        except BaseException:
            c.rollback()
            raise


# ---------------------------------------------------------------- copies
def copies(path: Path) -> list[Path]:
    """The copies of this database, oldest first."""
    folder = path.parent / "copies"
    return sorted(folder.glob(f"{path.stem}-*.db")) if folder.is_dir() else []


def copy(c: sqlite3.Connection, path: Path, why: str) -> Path:
    """A complete copy beside the database, taken from the open connection, so nothing that was just saved is missing."""
    folder = path.parent / "copies"
    now = time.time_ns() // 1000  # the names sort by the time they were made
    at = time.strftime("%Y%m%d-%H%M%S", time.localtime(now // 10**6))
    to = folder / f"{path.stem}-{at}-{now % 10**6:06}-{why}.db"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        write(c, to)
    except (OSError, sqlite3.Error) as e:
        with contextlib.suppress(OSError):
            to.unlink()
        raise NotOpened(
            f"The database could not be copied to {folder} ({type(e).__name__}), so nothing was changed. Make room on the "
            "disk or allow the app to write there, and start it again."
        ) from None
    for old in copies(path)[:-KEPT]:
        old.unlink(missing_ok=True)
    return to


def write(c: sqlite3.Connection, to: Path) -> None:
    """The database behind a connection into a new file that only this user may read."""
    os.close(os.open(to, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(to)) as out:
        c.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")  # one file, without a second one beside it
