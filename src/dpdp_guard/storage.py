"""SQLite persistence: scans, suppressions (FR-11.5–11.7, FR-14.1)."""

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from . import auditlog
from .datatypes import TEXT

DB_PATH = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db"))


class _Lock:
    """One user of the shared connection at a time. Whoever asks again while holding it would wait for ever, so this
    says so at once: inside together() only the functions that take the connection ("conn") may be used."""

    def __init__(self):
        self._lock, self._holder = threading.Lock(), 0

    def __enter__(self):
        if self._holder == threading.get_ident():
            raise RuntimeError("storage: this thread holds the lock already. Use the functions that take conn")
        self._lock.acquire()
        self._holder = threading.get_ident()

    def __exit__(self, broke_off, *_):
        try:
            if broke_off and _db is not None and _db.in_transaction:
                _db.rollback()  # else the next save would write the first half of this one
        finally:
            self._holder = 0
            self._lock.release()


_lock = _Lock()  # every use of the shared connection
_opening = threading.Lock()  # the first start

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(
  id TEXT PRIMARY KEY, created_at REAL, repo_url TEXT, site_url TEXT, label TEXT,
  status TEXT, step TEXT, error TEXT, score INTEGER, risk TEXT, report TEXT, pdf BLOB);
CREATE INDEX IF NOT EXISTS scans_target ON scans(repo_url, site_url, created_at);
CREATE TABLE IF NOT EXISTS row_locators(
  scan_id TEXT PRIMARY KEY, target TEXT, created_at REAL, expires_at REAL, sealed TEXT);
CREATE TABLE IF NOT EXISTS scan_record(
  scan_id TEXT PRIMARY KEY, written_at REAL, body TEXT);
CREATE TABLE IF NOT EXISTS page_pictures(
  scan_id TEXT, key TEXT, target TEXT, page TEXT, jpeg BLOB, created_at REAL, PRIMARY KEY(scan_id, key));
CREATE TABLE IF NOT EXISTS profile(
  key TEXT PRIMARY KEY, value TEXT, note TEXT, updated_by TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS evidence(
  id TEXT PRIMARY KEY, obligation_id TEXT, kind TEXT, status TEXT, title TEXT, note TEXT,
  checklist TEXT, filename TEXT, media_type TEXT, sha256 TEXT, content BLOB,
  owner TEXT, created_by TEXT, created_at REAL, expires_at TEXT,
  reviewed_by TEXT, reviewed_at REAL, review_note TEXT);
CREATE INDEX IF NOT EXISTS evidence_ob ON evidence(obligation_id);
CREATE TABLE IF NOT EXISTS db_hosts(
  host TEXT PRIMARY KEY, note TEXT, added_by TEXT, added_at REAL);
CREATE TABLE IF NOT EXISTS code_hosts(
  host TEXT PRIMARY KEY, note TEXT, added_by TEXT, added_at REAL);
CREATE TABLE IF NOT EXISTS connections(
  id TEXT PRIMARY KEY, org_id TEXT, provider TEXT, server TEXT, account TEXT, way TEXT, secret TEXT, refresh_secret TEXT,
  ends_at REAL, rights TEXT, created_by TEXT, created_at REAL, last_used_at REAL, state TEXT);
CREATE TABLE IF NOT EXISTS schedules(
  id TEXT PRIMARY KEY, repo_url TEXT, site_url TEXT, label TEXT, every_days INTEGER, next_at REAL,
  last_scan_id TEXT, created_by TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS cases(
  id TEXT PRIMARY KEY, type TEXT, title TEXT, status TEXT, opened_at REAL, aware_at REAL, due_at REAL,
  data TEXT, created_by TEXT, closed_at REAL);
CREATE TABLE IF NOT EXISTS case_events(
  case_id TEXT, at REAL, actor TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS outbox(
  id TEXT PRIMARY KEY, case_id TEXT, channel TEXT, payload TEXT, status TEXT, requested_by TEXT, requested_at REAL,
  approved_by TEXT, approved_at REAL, result TEXT);
CREATE TABLE IF NOT EXISTS audit(
  at REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS orgs(id TEXT PRIMARY KEY, name TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, org_id TEXT, sub TEXT, email TEXT, name TEXT, status TEXT, created_at REAL, last_seen REAL);
CREATE UNIQUE INDEX IF NOT EXISTS users_sub ON users(org_id, sub);
CREATE TABLE IF NOT EXISTS grants(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, org_id TEXT, role TEXT, scope_type TEXT, scope_id TEXT,
  active INTEGER, granted_by TEXT, granted_at REAL);
CREATE TABLE IF NOT EXISTS invitations(
  id TEXT PRIMARY KEY, org_id TEXT, email TEXT, roles TEXT, status TEXT, invited_by TEXT, created_at REAL,
  sent_at REAL, expires_at REAL);
CREATE TABLE IF NOT EXISTS sources(
  id TEXT PRIMARY KEY, org_id TEXT, kind TEXT, name TEXT, target TEXT, settings TEXT, secret TEXT,
  enabled INTEGER, version INTEGER, created_by TEXT, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS source_versions(
  source_id TEXT, version INTEGER, settings TEXT, secret_changed INTEGER, changed_by TEXT, changed_at REAL);
CREATE TABLE IF NOT EXISTS suppressions(
  fingerprint TEXT PRIMARY KEY, rule_id TEXT, target_key TEXT, reason TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS resolutions(
  id TEXT PRIMARY KEY, org_id TEXT, scan_id TEXT, rule_id TEXT, instance_id TEXT, kind TEXT, reason TEXT,
  evidence_ref TEXT, basis TEXT, requested_by TEXT, requested_at REAL, decided_by TEXT, decided_at REAL, state TEXT);
CREATE TABLE IF NOT EXISTS data_register(
  id TEXT PRIMARY KEY, org_id TEXT, category TEXT, purpose TEXT, basis TEXT, retention TEXT, shared_with TEXT,
  collected_at TEXT, updated_by TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS register_history(
  org_id TEXT, entry_id TEXT, category TEXT, was TEXT, became TEXT, changed_by TEXT, changed_at REAL);
CREATE TABLE IF NOT EXISTS custom_types(
  id TEXT PRIMARY KEY, org_id TEXT, key TEXT, name TEXT, sensitive INTEGER, pattern TEXT, words TEXT, updated_by TEXT,
  updated_at REAL, search INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS policy_profile(
  org_id TEXT, section TEXT, value TEXT, updated_by TEXT, updated_at REAL, PRIMARY KEY(org_id, section));
CREATE TABLE IF NOT EXISTS policy_history(
  org_id TEXT, section TEXT, value TEXT, updated_by TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS demo_loads(
  id INTEGER PRIMARY KEY AUTOINCREMENT, org_id TEXT, kind TEXT, item TEXT, loaded TEXT, before TEXT, at REAL, by TEXT,
  removed_at REAL);
CREATE TABLE IF NOT EXISTS products(
  id TEXT PRIMARY KEY, org_id TEXT, name TEXT, description TEXT, owner TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS column_answers(
  id TEXT PRIMARY KEY, org_id TEXT, source_id TEXT, tbl TEXT, col TEXT, answer TEXT, reason TEXT, fingerprint TEXT,
  actor TEXT, at REAL);
CREATE INDEX IF NOT EXISTS column_answers_src ON column_answers(org_id, source_id, tbl, col, at);
CREATE TABLE IF NOT EXISTS place_work(
  org_id TEXT, target TEXT, grp TEXT, owner TEXT, due TEXT, actor TEXT, at REAL, PRIMARY KEY(org_id, target, grp));
CREATE TABLE IF NOT EXISTS place_checks(
  org_id TEXT, scan_id TEXT, place TEXT, status TEXT, says TEXT, actor TEXT, at REAL, PRIMARY KEY(org_id, scan_id, place));
CREATE TABLE IF NOT EXISTS missing_places(
  org_id TEXT, scan_id TEXT, tbl TEXT, col TEXT, said TEXT, actor TEXT, at REAL, PRIMARY KEY(scan_id, tbl, col));
CREATE TABLE IF NOT EXISTS finding_reviews(
  org_id TEXT, scan_id TEXT, instance_id TEXT, rule_id TEXT, decision TEXT, reason TEXT, actor TEXT, at REAL,
  PRIMARY KEY(org_id, scan_id, instance_id));
"""


def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


_db = None


def db():
    """The app database, opened on first use. Nobody gets the connection before its tables exist."""
    global _db
    if _db is None:
        with _opening:
            if _db is None:
                _db = _open()
    return _db


def _open():
    """A new connection with every table and column of this version (migrations.py)."""
    from . import migrations

    c = _conn()
    try:
        c.execute("PRAGMA journal_mode=WAL").fetchone()  # a page can read while a scan saves
        migrations.bring_up_to_date(c, DB_PATH, tables)
    except BaseException:
        c.close()
        raise
    return c


def tables(c: sqlite3.Connection) -> None:
    """Step 1: the tables and columns that every version before the numbered steps had. Never changed any more: a new table
    or column is a new step in migrations.py."""
    c.rollback()
    c.executescript("BEGIN IMMEDIATE;" + SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(scans)")}
    if "activity" not in cols:
        c.execute("ALTER TABLE scans ADD COLUMN activity TEXT")
    if "step_log" not in cols:  # per-step outcomes confirmed by the server
        c.execute("ALTER TABLE scans ADD COLUMN step_log TEXT")
    if "db_label" not in cols:
        c.execute("ALTER TABLE scans ADD COLUMN db_label TEXT")
    scols = {r[1] for r in c.execute("PRAGMA table_info(scans)")}
    for col in (
        "source_id",
        "run_kind",
        "parent_id",
        "initiated_by",
        "initiator",
        "config_version",
        "detail",
        "idem",
        "summary",
        "scan_type",
        "scan_mode",
        "live",
        "shared_viewers",
        "left_out",
        "matched_source",
    ):
        if col not in scols:  # run history (RBAC phase 2, BR-25)
            c.execute(f"ALTER TABLE scans ADD COLUMN {col} TEXT DEFAULT ''")
    srccols = {r[1] for r in c.execute("PRAGMA table_info(sources)")}
    for col in (
        "owner_name",
        "owner_team",
        "product_id",
        "every",
        "next_at",
        "schedule_uid",
        "schedule_note",  # why the last scheduled rescan did not start
    ):  # v2: owners, products, schedules
        if col not in srccols:
            c.execute(f"ALTER TABLE sources ADD COLUMN {col} TEXT DEFAULT ''")
    hcols = {r[1] for r in c.execute("PRAGMA table_info(schedules)")}
    for col in ("source_id", "owner_uid"):
        if col not in hcols:
            c.execute(f"ALTER TABLE schedules ADD COLUMN {col} TEXT DEFAULT ''")
    if "basis_note" not in {r[1] for r in c.execute("PRAGMA table_info(data_register)")}:
        c.execute("ALTER TABLE data_register ADD COLUMN basis_note TEXT DEFAULT ''")  # own words about the legal basis
    if "search" not in {r[1] for r in c.execute("PRAGMA table_info(custom_types)")}:
        c.execute(
            "ALTER TABLE custom_types ADD COLUMN search INTEGER DEFAULT 1"
        )  # 0: recorded only, no scan looks for it
    # Every record belongs to an organisation (RBAC BR-06). One organisation per install until phase 5.
    for t in ("scans", "evidence", "profile", "schedules", "cases", "audit", "suppressions", "db_hosts", "outbox"):
        if "org_id" not in {r[1] for r in c.execute(f"PRAGMA table_info({t})")}:
            c.execute(f"ALTER TABLE {t} ADD COLUMN org_id TEXT DEFAULT 'default'")
    c.execute("INSERT OR IGNORE INTO orgs VALUES('default','My organisation',?)", (time.time(),))
    # lists of scans read these columns; without an index every list reads past all the stored reports
    c.execute("CREATE INDEX IF NOT EXISTS scans_source ON scans(source_id, created_at)")
    c.execute("CREATE INDEX IF NOT EXISTS scans_created ON scans(created_at)")
    c.execute("CREATE INDEX IF NOT EXISTS scans_idem ON scans(idem)")


def stopped_by_restart() -> None:
    """Scans that ran when the app was closed cannot go on. Called by the app when it starts, never when another
    program only opens the database."""
    with _lock:
        db().execute("UPDATE scans SET status='error', error='Interrupted by server restart' WHERE status='running'")
        db().commit()


def _all(sql, args=()) -> list:
    """Every row of a question to the database, read while nobody else uses the connection."""
    with _lock:
        return db().execute(sql, args).fetchall()


def _one(sql, args=()):
    """The first row of a question to the database, or None."""
    with _lock:
        return db().execute(sql, args).fetchone()


def _exec(sql, args=(), said: tuple = ()):
    """One change. said: (who, what, about what, more) for the audit log, in the same save: both are kept, or none."""
    with together() as conn:
        cur = conn.execute(sql, args)
        if said:
            auditlog.put(conn, *said)
        return cur


@contextmanager
def together():
    """Several saves as one: all of them are kept, or none. Yields the connection for the functions below that take it as
    their first argument (conn). They never take the lock and never commit, because this holds the lock once for all."""
    with _lock:
        conn = db()
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        conn.commit()


QUICK_DAYS = 30  # how long the result of a quick check is kept


def create_scan(scan_id, repo_url, site_url, label, db_label="", **run):
    """run: source_id, run_kind (run/rescan/retry/scheduled), parent_id, initiated_by, initiator, config_version."""
    db()
    extra = {
        k: str(v or "")
        for k, v in run.items()
        if k
        in (
            "source_id",
            "run_kind",
            "parent_id",
            "initiated_by",
            "initiator",
            "config_version",
            "scan_type",
            "idem",
            "scan_mode",
            "matched_source",
            "left_out",
        )
    }
    if extra.get("scan_type") == "public":
        extra["keep_until"] = str(time.time() + QUICK_DAYS * 86400)  # the column makes a number of it
    cols = ["id", "created_at", "repo_url", "site_url", "label", "status", "step", "db_label", *extra]
    _exec(
        f"INSERT INTO scans({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
        (
            scan_id,
            time.time(),
            repo_url or "",
            site_url or "",
            label,
            "running",
            "Queued",
            db_label or "",
            *extra.values(),
        ),
    )


def update_scan(scan_id, **kw):
    """Update fields of a scan row."""
    if "report" in kw and not isinstance(kw["report"], (str, type(None))):
        kw["report"] = json.dumps(kw["report"], default=list)
    cols = ", ".join(f"{k}=?" for k in kw)
    _exec(f"UPDATE scans SET {cols} WHERE id=?", (*kw.values(), scan_id))


def get_scan(scan_id):
    """One scan with its report, or None."""
    with _lock:
        row = db().execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["report"] = json.loads(d["report"]) if d["report"] else None
    d["step_log"] = json.loads(d.get("step_log") or "{}")
    return d


def list_scans(limit=25, offset=0):
    """Most recent scans, newest first."""
    with _lock:
        rows = (
            db()
            .execute(
                "SELECT id, created_at, label, status, score, risk, site_url, repo_url, summary, parent_id, "
                "scan_type, source_id, initiated_by, initiator, db_label, error, scan_mode, shared_viewers, keep_until, "
                "config_version FROM scans ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            .fetchall()
        )
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["summary"] = json.loads(d.get("summary") or "{}")
        except ValueError:
            d["summary"] = {}
        out.append(d)
    return out


def set_shared(scan_id, on):
    """Share a finished report with viewers, read-only. Off by default; the caller checks the permission."""
    _exec("UPDATE scans SET shared_viewers=? WHERE id=?", ("1" if on else "", scan_id))


def previous_scan(repo_url, site_url, before, db_label="", scan_type="org", owner="", mode=None, source_id=None):
    """The previous run of the same target and kind. A public check compares only with the same person's checks.
    Another mode reads a different scope, so it is never the baseline; a saved source compares with its own runs
    (found on the laptop: a Standard run of a source was compared with an In-depth New scan of the same address)."""
    q = (
        "SELECT id FROM scans WHERE repo_url=? AND site_url=? AND COALESCE(db_label,'')=? "
        "AND status='done' AND created_at<? AND COALESCE(NULLIF(scan_type,''),'org')=?"
    )
    args = [repo_url or "", site_url or "", db_label or "", before, scan_type or "org"]
    if mode:
        q += " AND COALESCE(NULLIF(scan_mode,''),'standard')=?"
        args.append(mode)
    if source_id:
        q += " AND source_id=?"
        args.append(source_id)
    if scan_type == "public":
        q += " AND (COALESCE(NULLIF(initiated_by,''), initiator)=?)"
        args.append(owner)
    with _lock:
        row = db().execute(q + " ORDER BY created_at DESC LIMIT 1", args).fetchone()
    return get_scan(row["id"]) if row else None


# ---------------------------------------------------------------- row locators: which rows to fix, encrypted, 30 days
LOCATOR_DAYS = 30


def locators_on() -> bool:
    """Row locators are kept unless DPDP_ROW_LOCATORS=0."""
    import os

    return os.environ.get("DPDP_ROW_LOCATORS", "1") != "0"


def locators_wanted(scan: dict | None) -> bool:
    """True only for an In-depth scan of one of the organisation's own saved sources, with the feature on. Never for
    Schema only or Standard, never for an external check, and never for a typed target that is not a saved source."""
    s = scan or {}
    return (
        locators_on() and s.get("scan_mode") == "deep" and s.get("scan_type") != "public" and bool(s.get("source_id"))
    )


# ---------------------------------------------------------------- the scan record (record.py)
def record_add(scan_id: str, body: dict):
    """Write the record entry of a scan. An entry that exists is never changed: that is what makes it a record."""
    _exec("INSERT OR IGNORE INTO scan_record VALUES(?,?,?)", (scan_id, time.time(), json.dumps(body, sort_keys=True)))


def record_get(scan_ids: list[str]) -> dict[str, dict]:
    """{scan id: entry} for the scans that have one."""
    out = {}
    with _lock:
        for i in range(0, len(scan_ids), 500):
            part = scan_ids[i : i + 500]
            marks = ",".join("?" * len(part))
            for r in db().execute(f"SELECT scan_id, body FROM scan_record WHERE scan_id IN ({marks})", part):
                out[r["scan_id"]] = json.loads(r["body"])
    return out


# ---------------------------------------------------------------- pictures of public pages, for a website finding
PICTURES_KEPT = 3  # scans of the same website that keep their pictures


def pictures_on() -> bool:
    """Pictures of public pages are kept unless DPDP_PAGE_PICTURES=0."""
    import os

    return os.environ.get("DPDP_PAGE_PICTURES", "1") != "0"


def pictures_purge():
    """Delete every picture when the feature is switched off."""
    if not pictures_on():
        _exec("DELETE FROM page_pictures", ())


def pictures_save(scan_id: str, items: list[dict]):
    """Keep the pictures of one website scan; the oldest scans of the same website give theirs up."""
    pictures_purge()
    row = get_scan(scan_id)
    if not row or not items or not pictures_on():
        return
    target = row.get("site_url") or ""
    for x in items[:12]:
        _exec(
            "INSERT OR REPLACE INTO page_pictures VALUES(?,?,?,?,?,?)",
            (scan_id, x["key"], target, x["page"], x["jpeg"], time.time()),
        )
    _exec(
        "DELETE FROM page_pictures WHERE target=? AND scan_id NOT IN "
        "(SELECT scan_id FROM page_pictures WHERE target=? GROUP BY scan_id ORDER BY MAX(created_at) DESC LIMIT ?)",
        (target, target, PICTURES_KEPT),
    )


def pictures_list(scan_id: str) -> dict[str, str]:
    """{key: page address} of the pictures kept for a scan."""
    pictures_purge()
    return {r["key"]: r["page"] for r in _all("SELECT key, page FROM page_pictures WHERE scan_id=?", (scan_id,))}


def picture_get(scan_id: str, key: str) -> bytes | None:
    """One picture as JPEG, or None."""
    pictures_purge()
    r = _one("SELECT jpeg FROM page_pictures WHERE scan_id=? AND key=?", (scan_id, key))
    return r["jpeg"] if r else None


def locators_purge():
    """Delete expired row locators, or all of them when the feature is switched off."""
    if locators_on():
        _exec("DELETE FROM row_locators WHERE expires_at<?", (time.time(),))
    else:
        _exec("DELETE FROM row_locators", ())


def locators_save(scan_id: str, rows: list[dict]):
    """Keep the primary keys of rows to fix, encrypted with the app's key (see locators_wanted). The previous list of
    the same source is deleted, also when nothing is left to fix, so only the latest In-depth scan has one."""
    from . import vault

    locators_purge()
    row = get_scan(scan_id)
    if not row or not locators_wanted(row):
        return
    target = row["source_id"]
    _exec("DELETE FROM row_locators WHERE target=?", (target,))
    if not rows:
        return
    now = time.time()
    _exec(
        "INSERT OR REPLACE INTO row_locators VALUES(?,?,?,?,?)",
        (scan_id, target, now, now + LOCATOR_DAYS * 86400, vault.seal(json.dumps(rows))),
    )


def locators_get(scan_id: str) -> tuple[list[dict], float | None]:
    """(rows to fix, when they expire); ([], None) when there are none, they expired or the key changed."""
    from . import vault

    locators_purge()
    row = _one("SELECT sealed, expires_at FROM row_locators WHERE scan_id=?", (scan_id,))
    if not row:
        return [], None
    try:
        return json.loads(vault.open_sealed(row["sealed"])), row["expires_at"]
    except ValueError:
        return [], None


def add_suppression(fingerprint, rule_id, target_key, reason):
    """Record a suppressed finding fingerprint."""
    _exec(
        "INSERT OR REPLACE INTO suppressions VALUES(?,?,?,?,?,'default')",
        (fingerprint, rule_id, target_key, reason, time.time()),
    )


def suppressions():
    """All suppressed fingerprints."""
    with _lock:
        rows = db().execute("SELECT * FROM suppressions").fetchall()
    return {r["fingerprint"]: dict(r) for r in rows}


def log_step(scan_id, step, state):
    """Record a step outcome the server has confirmed (done / empty / failed)."""
    with _lock:
        row = db().execute("SELECT step_log FROM scans WHERE id=?", (scan_id,)).fetchone()
        log = json.loads((row and row[0]) or "{}")
        log[step] = state
        db().execute("UPDATE scans SET step_log=? WHERE id=?", (json.dumps(log), scan_id))
        db().commit()


# ---------------- Organisation profile, evidence, audit (Steps 15, 16, 18) ----------------
def audit(actor, action, target, detail=""):
    """A line of the audit log about something that is saved nowhere else, for example a sign-in."""
    with together() as conn:
        auditlog.put(conn, actor, action, target, detail)


def audit_put(conn, actor, action, target, detail=""):
    """A line of the audit log in the same save as the change."""
    auditlog.put(conn, actor, action, target, detail)


def audit_check() -> dict:
    """Is every line of the audit log as it was written?"""
    with _lock:
        return auditlog.check(db())


def audit_log(limit=200):
    """Most recent audit entries, newest first."""
    with _lock:
        return [dict(r) for r in db().execute("SELECT * FROM audit ORDER BY no DESC LIMIT ?", (limit,)).fetchall()]


def get_profile():
    """The organisation profile."""
    with _lock:
        rows = db().execute("SELECT * FROM profile").fetchall()
    return {r["key"]: dict(r) for r in rows}


def answers():
    """Applicability answers by question key."""
    return {k: v["value"] for k, v in get_profile().items() if v["value"] not in (None, "")}


def set_answer(key, value, note, actor):
    """Save one applicability answer."""
    _exec(
        "INSERT OR REPLACE INTO profile VALUES(?,?,?,?,?,'default')",
        (key, value, note, actor, time.time()),
        said=(actor, "profile.set", key, f"{value} {note or ''}".strip()),
    )


def add_evidence(rec: dict, actor: str, actor_id: str = "") -> str:
    """Store submitted evidence and return its ID. actor_id: who it was. A name can change, or belong to two people."""
    import uuid

    eid = uuid.uuid4().hex[:12]
    cols = [
        "id",
        "obligation_id",
        "kind",
        "status",
        "title",
        "note",
        "checklist",
        "filename",
        "media_type",
        "sha256",
        "content",
        "owner",
        "created_by",
        "created_at",
        "expires_at",
        "created_by_id",
    ]
    vals = {**rec, "id": eid, "created_by": actor, "created_at": time.time(), "created_by_id": actor_id}
    if isinstance(vals.get("checklist"), (dict, list)):
        vals["checklist"] = json.dumps(vals["checklist"])
    _exec(
        f"INSERT INTO evidence({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
        [vals.get(c) for c in cols],
        said=(actor, f"evidence.{rec['kind']}", rec["obligation_id"], eid),
    )
    return eid


def review_evidence(eid, status, note, actor, actor_id="", alone=False):
    """Approve, reject or return evidence. alone: nobody else is there, so no second person looked at it."""
    now = time.time()
    with _lock, db() as conn:
        updated = conn.execute(
            "UPDATE evidence SET status=?, reviewed_by=?, reviewed_at=?, review_note=?, reviewed_by_id=?, alone=? WHERE id=?",
            (status, actor, now, note, actor_id, int(alone), eid),
        )
        if updated.rowcount:
            audit_put(conn, actor, f"evidence.{status}", eid, "Evidence reviewed")


def list_evidence(obligation_id=None, with_content=False):
    """Evidence records, optionally for one obligation."""
    cols = (
        "*"
        if with_content
        else (
            "id, obligation_id, kind, status, title, note, checklist, filename, media_type, sha256, "
            "owner, created_by, created_by_id, created_at, expires_at, reviewed_by, reviewed_at, review_note, alone"
        )
    )
    q, a = f"SELECT {cols} FROM evidence", cast(tuple[Any, ...], ())
    if obligation_id:
        q, a = q + " WHERE obligation_id=?", (obligation_id,)
    with _lock:
        rows = db().execute(q + " ORDER BY created_at DESC", a).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["checklist"] = json.loads(d["checklist"]) if d.get("checklist") else None
        out.append(d)
    return out


def get_evidence(eid):
    """One evidence record, or None."""
    with _lock:
        r = db().execute("SELECT * FROM evidence WHERE id=?", (eid,)).fetchone()
    return dict(r) if r else None


# ---------------- Schedules (Step 19) ----------------
def add_schedule(repo_url, site_url, label, every_days, actor):
    """Add a scheduled rescan."""
    import uuid

    sid = uuid.uuid4().hex[:10]
    _exec(
        "INSERT INTO schedules(id, repo_url, site_url, label, every_days, next_at, last_scan_id, created_by, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (
            sid,
            repo_url or "",
            site_url or "",
            label,
            every_days,
            time.time() + every_days * 86400,
            None,
            actor,
            time.time(),
        ),
        said=(actor, "schedule.add", label, f"every {every_days} days"),
    )
    return sid


def list_schedules():
    """All scheduled rescans."""
    with _lock:
        return [dict(r) for r in db().execute("SELECT * FROM schedules ORDER BY next_at").fetchall()]


def delete_schedule(sid, actor):
    """Delete a scheduled rescan."""
    _exec("DELETE FROM schedules WHERE id=?", (sid,), said=(actor, "schedule.delete", sid))


def latest_scans_per_target():
    """The latest finished scan for each target."""
    with _lock:
        rows = (
            db()
            .execute(
                "SELECT s.id FROM scans s JOIN (SELECT repo_url, site_url, COALESCE(db_label,'') d, MAX(created_at) m "
                "FROM scans WHERE status='done' AND COALESCE(scan_type,'')!='public' GROUP BY repo_url, site_url, COALESCE(db_label,'')) x "
                "ON s.repo_url=x.repo_url AND s.site_url=x.site_url AND COALESCE(s.db_label,'')=x.d AND s.created_at=x.m"
            )
            .fetchall()
        )
    return [get_scan(r["id"]) for r in rows]


# ---------------- Cases and clocks (Step 20) ----------------
def add_case(rec, actor, org_id="default"):
    """Open a privacy case (rights request, grievance or breach) and return its ID."""
    import uuid

    cid = uuid.uuid4().hex[:10]
    _exec(
        "INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            cid,
            rec["type"],
            rec["title"],
            "open",
            rec["opened_at"],
            rec.get("aware_at"),
            rec.get("due_at"),
            json.dumps(rec.get("data", {})),
            actor,
            None,
            org_id,
        ),
    )
    case_event(cid, actor, "opened", rec["title"])
    return cid


def case_event(cid, actor, kind, detail=""):
    """Append an event to a case's history."""
    _exec(
        "INSERT INTO case_events VALUES(?,?,?,?,?)",
        (cid, time.time(), actor, kind, detail[:1000]),
        said=(actor, f"case.{kind}", cid, detail[:200]),
    )


def get_case(cid, org_id="default"):
    """One case of this organisation with its events, or None."""
    with _lock:
        r = db().execute("SELECT * FROM cases WHERE id=? AND org_id=?", (cid, org_id)).fetchone()
        ev = db().execute("SELECT * FROM case_events WHERE case_id=? ORDER BY at", (cid,)).fetchall() if r else []
    if not r:
        return None
    d = dict(r)
    d["data"] = json.loads(d["data"] or "{}")
    d["events"] = [dict(e) for e in ev]
    return d


def update_case(cid, **kw):
    """Update fields of a case."""
    if "data" in kw:
        kw["data"] = json.dumps(kw["data"])
    cols = ", ".join(f"{k}=?" for k in kw)
    _exec(f"UPDATE cases SET {cols} WHERE id=?", (*kw.values(), cid))


def list_cases(open_only=False, org_id="default"):
    """This organisation's cases, optionally only open ones: open first, then by what is due first."""
    q = "SELECT * FROM cases WHERE org_id=?" + (" AND status='open'" if open_only else "")
    q += " ORDER BY status='open' DESC, COALESCE(due_at, opened_at)"
    with _lock:
        rows = db().execute(q, (org_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["data"] = json.loads(d["data"] or "{}")
        out.append(d)
    return out


def add_outbox(case_id, channel, payload, actor, org_id="default", actor_id=""):
    """Queue a notification for a case."""
    import uuid

    oid = uuid.uuid4().hex[:10]
    _exec(
        "INSERT INTO outbox(id,case_id,channel,payload,status,requested_by,requested_at,org_id,requested_by_id) "
        "VALUES(?,?,?,?,'pending',?,?,?,?)",
        (oid, case_id, channel, json.dumps(payload), actor, time.time(), org_id, actor_id),
    )
    case_event(case_id, actor, "action.requested", f"{channel}: {payload.get('summary', '')}")
    return oid


def list_outbox(case_id=None):
    """Queued notifications, optionally for one case."""
    q, a = "SELECT * FROM outbox", cast(tuple[Any, ...], ())
    if case_id:
        q, a = q + " WHERE case_id=?", (case_id,)
    with _lock:
        rows = db().execute(q + " ORDER BY requested_at DESC", a).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def get_outbox(oid):
    """One queued notification, or None."""
    with _lock:
        r = db().execute("SELECT * FROM outbox WHERE id=?", (oid,)).fetchone()
    return {**dict(r), "payload": json.loads(r["payload"])} if r else None


def set_outbox(oid, **kw):
    """Update fields of a queued notification."""
    cols = ", ".join(f"{k}=?" for k in kw)
    _exec(f"UPDATE outbox SET {cols} WHERE id=?", (*kw.values(), oid))


# ---------------- Allowed database hosts (managed in the UI) ----------------
# ---------------------------------------------------------------- accounts at GitHub and GitLab (connections.py)
_SHOWN = "id, org_id, provider, server, account, way, ends_at, rights, created_by, created_at, last_used_at, state"


def list_code_hosts():
    """Servers with code that somebody allowed, besides github.com and gitlab.com."""
    with _lock:
        return [dict(r) for r in db().execute("SELECT * FROM code_hosts ORDER BY host").fetchall()]


def add_code_host(host, note, actor):
    _exec(
        "INSERT OR REPLACE INTO code_hosts VALUES(?,?,?,?)",
        (host, note, actor, time.time()),
        said=(actor, "code_host.allowed", host, note),
    )


def remove_code_host(host, actor):
    _exec("DELETE FROM code_hosts WHERE host=?", (host,), said=(actor, "code_host.removed", host))


def list_connections(org_id="default"):
    """Without the secrets."""
    with _lock:
        rows = (
            db().execute(f"SELECT {_SHOWN} FROM connections WHERE org_id=? ORDER BY created_at", (org_id,)).fetchall()
        )
    return [dict(r) for r in rows]


def connection(cid, org_id="default"):
    """Without the secrets, or None. Another organisation's connection is not found."""
    with _lock:
        r = db().execute(f"SELECT {_SHOWN} FROM connections WHERE id=? AND org_id=?", (cid, org_id)).fetchone()
    return dict(r) if r else None


def connection_secrets(cid, org_id="default"):
    """With the sealed secrets: only for connections.py."""
    with _lock:
        r = db().execute("SELECT * FROM connections WHERE id=? AND org_id=?", (cid, org_id)).fetchone()
    return dict(r) if r else None


def connection_save(org_id, provider, server, account, way, sealed, sealed_refresh, ends_at, rights, actor):
    """A new connection, or new secrets for the same account at the same server: its sources work again then."""
    now = time.time()
    with together() as conn:
        old = conn.execute(
            "SELECT id FROM connections WHERE org_id=? AND provider=? AND server=? AND account=?",
            (org_id, provider, server, account),
        ).fetchone()
        cid = old["id"] if old else uuid.uuid4().hex[:12]
        if old:
            conn.execute(
                "UPDATE connections SET way=?, secret=?, refresh_secret=?, ends_at=?, rights=?, created_by=?, "
                "created_at=?, state='ok' WHERE id=?",
                (way, sealed, sealed_refresh, ends_at, rights, actor, now, cid),
            )
        else:
            conn.execute(
                "INSERT INTO connections VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,'ok')",
                (cid, org_id, provider, server, account, way, sealed, sealed_refresh, ends_at, rights, actor, now),
            )
        audit_put(conn, actor, "connection.renewed" if old else "connection.made", f"{account} at {server}", way)
    return cid


def connection_renewed(cid, sealed, sealed_refresh, ends_at):
    _exec(
        "UPDATE connections SET secret=?, refresh_secret=?, ends_at=?, state='ok', last_used_at=? WHERE id=?",
        (sealed, sealed_refresh, ends_at, time.time(), cid),
    )


def connection_state(cid, state):
    _exec("UPDATE connections SET state=? WHERE id=? AND state!='off'", (state, cid))


def connection_used(cid):
    _exec("UPDATE connections SET last_used_at=? WHERE id=?", (time.time(), cid))


def connection_drop(cid, org_id, keep, actor):
    """Delete both secrets. keep: sources still point to it, so the line stays, without secrets."""
    with together() as conn:
        r = conn.execute("SELECT account, server FROM connections WHERE id=? AND org_id=?", (cid, org_id)).fetchone()
        if not r:
            return
        if keep:
            conn.execute(
                "UPDATE connections SET secret='', refresh_secret='', ends_at=NULL, state='off' WHERE id=?", (cid,)
            )
        else:
            conn.execute("DELETE FROM connections WHERE id=?", (cid,))
        audit_put(conn, actor, "connection.removed", f"{r['account']} at {r['server']}")


def list_db_hosts():
    """Database hosts an Admin has allowed."""
    with _lock:
        return [dict(r) for r in db().execute("SELECT * FROM db_hosts ORDER BY host").fetchall()]


def add_db_host(host, note, actor):
    """Allow a database host."""
    _exec(
        "INSERT OR REPLACE INTO db_hosts VALUES(?,?,?,?,'default')",
        (host, note, actor, time.time()),
        said=(actor, "dbhost.allow", host, note or ""),
    )


def db_host_put(conn, host, note, actor) -> bool:
    """Allow a database host inside together(), unless it is allowed already: an entry that exists is never changed."""
    if conn.execute("SELECT 1 FROM db_hosts WHERE host=?", (host,)).fetchone():
        return False
    conn.execute("INSERT INTO db_hosts VALUES(?,?,?,?,'default')", (host, note, actor, time.time()))
    audit_put(conn, actor, "dbhost.allow", host, note or "")
    return True


def remove_db_host(host, actor):
    """Remove an allowed database host."""
    _exec("DELETE FROM db_hosts WHERE host=?", (host,), said=(actor, "dbhost.remove", host))


# ---------------- Users, role grants and invitations (RBAC phase 1) ----------------
from .auth import ROLES as _ROLES  # noqa: E402
from .auth import normalise_role  # noqa: E402


class AccessError(ValueError):
    """A change refused by a business rule (shown to the Admin as is)."""


def _grants(user_id):
    return [
        dict(r)
        for r in db().execute("SELECT * FROM grants WHERE user_id=? AND active=1 ORDER BY id", (user_id,)).fetchall()
    ]


def _with_roles(row):
    if not row:
        return None
    u = dict(row)
    u["grants"] = _grants(u["id"])
    u["roles"] = sorted({g["role"] for g in u["grants"] if g["scope_type"] == "org"})
    if u["status"] == "active" and u.get("ends_on") and u["ends_on"] < _today():
        u["status"] = "ended"  # from the next click on, as with a suspension
    return u


def _today() -> str:
    from .dates import INDIA

    return datetime.now(INDIA).date().isoformat()


def get_user(user_id, org_id="default"):
    """One user with their roles, or None."""
    with _lock:
        return _with_roles(db().execute("SELECT * FROM users WHERE id=? AND org_id=?", (user_id, org_id)).fetchone())


def list_users(org_id="default"):
    """Users in an organisation."""
    with _lock:
        rows = (
            db().execute("SELECT * FROM users WHERE org_id=? AND status!='removed' ORDER BY name", (org_id,)).fetchall()
        )
        return [_with_roles(r) for r in rows]


def _active_admins(org_id, excluding=None):
    return (
        db()
        .execute(
            "SELECT COUNT(DISTINCT u.id) FROM users u JOIN grants g ON g.user_id=u.id AND g.active=1 AND g.role='admin' "
            "AND g.scope_type='org' WHERE u.org_id=? AND u.status='active' AND u.id IS NOT ? "
            "AND (COALESCE(u.ends_on,'')='' OR u.ends_on>=?)",
            (org_id, excluding, _today()),
        )
        .fetchone()[0]
    )


def _set_roles(user_id, org_id, roles, actor):
    db().execute("UPDATE grants SET active=0 WHERE user_id=? AND scope_type='org' AND active=1", (user_id,))
    for r in roles:
        db().execute(
            "INSERT INTO grants(user_id,org_id,role,scope_type,scope_id,active,granted_by,granted_at) "
            "VALUES(?,?,?,'org',?,1,?,?)",
            (user_id, org_id, r, org_id, actor, time.time()),
        )


class FirstAdmin(AccessError):
    """Nobody is here yet. The first person becomes Admin, and must show the code of the server before."""


def nobody_yet(org_id="default") -> bool:
    return _one("SELECT COUNT(*) FROM users WHERE org_id=?", (org_id,))[0] == 0


def sign_in(sub, email, name, idp_roles, org_id="default", confirmed=None, older="", first_ok=True):
    """Find or create the member for a verified identity. Returns (user, how) or raises AccessError.

    BR-01: the first person to sign in to an empty organisation becomes Admin.
    Otherwise a pending invitation for the e-mail address, or roles set in the identity provider, grant access.
    confirmed: the addresses that the service vouches for; only they find an invitation. older: the ID under which an
    earlier version saved this person. first_ok: the first person has shown the setup code.
    """
    email = (email or "").lower() or None
    with _lock:
        row = db().execute("SELECT * FROM users WHERE org_id=? AND sub=?", (org_id, sub)).fetchone()
        if not row and older:
            row = db().execute("SELECT * FROM users WHERE org_id=? AND sub=?", (org_id, older)).fetchone()
            if row:
                db().execute("UPDATE users SET sub=? WHERE id=?", (sub, row["id"]))
        if row:
            if _with_roles(row)["status"] != "active":
                raise AccessError("Your access to this organisation is suspended or has ended. Ask an Admin.")
            db().execute(
                "UPDATE users SET last_seen=?, name=?, email=COALESCE(?,email) WHERE id=?",
                (time.time(), name, email, row["id"]),
            )
            db().commit()
            return _with_roles(db().execute("SELECT * FROM users WHERE id=?", (row["id"],)).fetchone()), "existing"
        first = db().execute("SELECT COUNT(*) FROM users WHERE org_id=?", (org_id,)).fetchone()[0] == 0
        if first and not first_ok:
            raise FirstAdmin("Enter the setup code of the server.")
        inv = None
        for address in confirmed if confirmed is not None else [email] if email else []:
            inv = inv or (
                db()
                .execute(
                    "SELECT * FROM invitations WHERE org_id=? AND email=? AND status='pending' AND expires_at>? "
                    "ORDER BY created_at DESC",
                    (org_id, address, time.time()),
                )
                .fetchone()
            )
        if first:
            roles, how = ["admin"], "first_user"
        elif inv:
            roles, how = json.loads(inv["roles"]), "invitation"
        elif idp_roles and {r for r in (normalise_role(x) for x in idp_roles) if r}:
            roles, how = sorted({r for r in (normalise_role(x) for x in idp_roles) if r}), "identity_provider"
        else:
            raise AccessError(
                "You have no access to DPDP Guard yet. Ask an Admin to invite you."
                + (
                    " Your sign-in service did not confirm your e-mail address, so an invitation could not be found."
                    if email and confirmed is not None and email not in confirmed
                    else ""
                )
            )
        uid = uuid.uuid4().hex[:12]
        db().execute(
            "INSERT INTO users(id,org_id,sub,email,name,status,created_at,last_seen,ends_on) "
            "VALUES(?,?,?,?,?,'active',?,?,?)",
            (uid, org_id, sub, email, name, time.time(), time.time(), inv["ends_on"] if inv else ""),
        )
        _set_roles(
            uid,
            org_id,
            roles,
            {
                "first_user": "system",
                "invitation": inv["invited_by"] if inv else "",
                "identity_provider": "identity provider",
            }[how],
        )
        if inv:
            db().execute("UPDATE invitations SET status='accepted' WHERE id=?", (inv["id"],))
        audit_put(db(), name, "user.joined", email or sub, f"{how}: {','.join(roles)}")
        db().commit()
    return get_user(uid, org_id), how


def set_user_roles(user_id, roles, actor, org_id="default"):
    """BR-03 last Admin, BR-07 no self-change of roles. Runs under one lock, so concurrent requests are safe."""
    roles = sorted(set(roles) & set(_ROLES))
    if not roles:
        raise AccessError("Choose at least one role, or remove the user instead.")
    with _lock:
        u = _with_roles(db().execute("SELECT * FROM users WHERE id=? AND org_id=?", (user_id, org_id)).fetchone())
        if not u:
            raise AccessError("No such user.")
        if actor.get("id") == user_id:
            raise AccessError("You cannot change your own roles. Ask another Admin.")
        if "admin" in u["roles"] and "admin" not in roles and _active_admins(org_id, user_id) == 0:
            raise AccessError("This is the last active Admin. Make someone else Admin first.")
        _set_roles(user_id, org_id, roles, actor["name"])
        audit_put(
            db(), actor["name"], "user.roles", u["email"] or u["name"], f"{','.join(u['roles'])} -> {','.join(roles)}"
        )
        db().commit()


def set_user_status(user_id, status, actor, org_id="default"):
    """Activate or disable a user."""
    if status not in ("active", "suspended", "removed"):
        raise AccessError("Unknown status.")
    with _lock:
        u = _with_roles(db().execute("SELECT * FROM users WHERE id=? AND org_id=?", (user_id, org_id)).fetchone())
        if not u:
            raise AccessError("No such user.")
        if actor.get("id") == user_id:
            raise AccessError("You cannot suspend or remove yourself.")
        if status != "active" and "admin" in u["roles"] and _active_admins(org_id, user_id) == 0:
            raise AccessError("This is the last active Admin. Make someone else Admin first.")
        db().execute("UPDATE users SET status=? WHERE id=?", (status, user_id))
        if status == "removed":
            db().execute("UPDATE grants SET active=0 WHERE user_id=?", (user_id,))
        audit_put(db(), actor["name"], f"user.{status}", u["email"] or u["name"])
        db().commit()


def _end_date(said: str) -> str:
    """The last day on which somebody may come in, or "" for no end."""
    if not (said := (said or "").strip()):
        return ""
    try:
        day = datetime.strptime(said, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise AccessError("Choose a date for the last day, or leave it empty.") from None
    if day < _today():
        raise AccessError("The last day must not be in the past. To end access now, suspend the person.")
    return day


def set_user_end(user_id, ends_on, actor, org_id="default"):
    """The last day of a consultant. Never for oneself, and never for the last Admin."""
    day = _end_date(ends_on)
    with _lock:
        u = _with_roles(db().execute("SELECT * FROM users WHERE id=? AND org_id=?", (user_id, org_id)).fetchone())
        if not u:
            raise AccessError("No such user.")
        if actor.get("id") == user_id:
            raise AccessError("You cannot set an end date for yourself. Ask another Admin.")
        if day and "admin" in u["roles"] and not _lasting_admins(org_id, user_id):
            raise AccessError("This is the last Admin without an end date. Make someone else Admin first.")
        if (u.get("ends_on") or "") == day:
            return
        db().execute("UPDATE users SET ends_on=? WHERE id=?", (day, user_id))
        audit_put(db(), actor["name"], "user.end_date", u["email"] or u["name"], day or "no end")
        db().commit()


def _lasting_admins(org_id, excluding) -> int:
    return sum(
        u["status"] == "active" and "admin" in u["roles"] and not u.get("ends_on") and u["id"] != excluding
        for u in map(_with_roles, db().execute("SELECT * FROM users WHERE org_id=?", (org_id,)).fetchall())
    )


def invite(email, roles, actor, org_id="default", days=14, ends_on=""):
    """Create an invitation and return it. ends_on: the last day on which this person may come in."""
    ends_on = _end_date(ends_on)
    email = (email or "").strip().lower()
    if "@" not in email or len(email) > 254:
        raise AccessError("Enter a valid e-mail address.")
    roles = sorted(set(roles) & set(_ROLES))
    if not roles:
        raise AccessError("Choose at least one role.")
    with _lock:
        if (
            db()
            .execute("SELECT 1 FROM users WHERE org_id=? AND email=? AND status!='removed'", (org_id, email))
            .fetchone()
        ):
            raise AccessError("This person is already a member. Change their roles instead.")
        db().execute(
            "UPDATE invitations SET status='revoked' WHERE org_id=? AND email=? AND status='pending'", (org_id, email)
        )
        iid = uuid.uuid4().hex[:12]
        now = time.time()
        db().execute(
            "INSERT INTO invitations(id,org_id,email,roles,status,invited_by,created_at,sent_at,expires_at,ends_on) "
            "VALUES(?,?,?,?,'pending',?,?,?,?,?)",
            (iid, org_id, email, json.dumps(sorted(set(roles))), actor["name"], now, now, now + days * 86400, ends_on),
        )
        audit_put(db(), actor["name"], "invitation.sent", email, ",".join(sorted(set(roles))))
        db().commit()
    return iid


def list_invitations(org_id="default"):
    """Invitations in an organisation."""
    with _lock:
        rows = (
            db()
            .execute(
                "SELECT * FROM invitations WHERE org_id=? AND status='pending' ORDER BY created_at DESC", (org_id,)
            )
            .fetchall()
        )
    return [{**dict(r), "roles": json.loads(r["roles"]), "expired": r["expires_at"] < time.time()} for r in rows]


def update_invitation(iid, action, actor, org_id="default", days=14):
    """Resend or revoke an invitation."""
    with _lock:
        inv = (
            db()
            .execute("SELECT * FROM invitations WHERE id=? AND org_id=? AND status='pending'", (iid, org_id))
            .fetchone()
        )
        if not inv:
            raise AccessError("This invitation is no longer pending.")
        if action == "revoke":
            db().execute("UPDATE invitations SET status='revoked' WHERE id=?", (iid,))
        else:
            now = time.time()
            db().execute("UPDATE invitations SET sent_at=?, expires_at=? WHERE id=?", (now, now + days * 86400, iid))
        audit_put(db(), actor["name"], f"invitation.{'revoked' if action == 'revoke' else 'resent'}", inv["email"])
        db().commit()


# ---------------- Data sources and runs (RBAC phase 2) ----------------
def _source_row(r):
    if not r:
        return None
    s = dict(r)
    s["settings"] = json.loads(s["settings"] or "{}")
    s["has_secret"] = bool(s.pop("secret"))  # the sealed value never leaves storage except via source_secret()
    return s


def list_sources(org_id="default"):
    """Saved data sources."""
    with _lock:
        return [
            _source_row(r)
            for r in db().execute("SELECT * FROM sources WHERE org_id=? ORDER BY name", (org_id,)).fetchall()
        ]


def get_source(sid, org_id="default"):
    """One saved data source, or None."""
    with _lock:
        return _source_row(db().execute("SELECT * FROM sources WHERE id=? AND org_id=?", (sid, org_id)).fetchone())


def source_secret(sid):
    """Sealed secret for the scan worker only."""
    with _lock:
        r = db().execute("SELECT secret FROM sources WHERE id=?", (sid,)).fetchone()
    return r["secret"] if r else ""


def save_source(sid, kind, name, target, settings, actor, sealed_secret=None, org_id="default"):
    """Create (sid=None) or update a source; every change of settings or secret is a new version."""
    with together() as conn:
        return source_put(conn, sid, kind, name, target, settings, actor, sealed_secret, org_id)


def source_put(conn, sid, kind, name, target, settings, actor, sealed_secret=None, org_id="default"):
    """save_source() inside together()."""
    now = time.time()
    if sid is None:
        sid, ver = uuid.uuid4().hex[:10], 1
        conn.execute(
            "INSERT INTO sources(id, org_id, kind, name, target, settings, secret, enabled, version, "
            "created_by, created_at, updated_at) VALUES(?,?,?,?,?,?,?,1,1,?,?,?)",
            (sid, org_id, kind, name, target, json.dumps(settings), sealed_secret or "", actor, now, now),
        )
    else:
        cur = conn.execute("SELECT * FROM sources WHERE id=? AND org_id=?", (sid, org_id)).fetchone()
        if not cur:
            raise AccessError("No such data source.")
        ver = cur["version"] + 1
        secret = cur["secret"] if sealed_secret is None else sealed_secret
        conn.execute(
            "UPDATE sources SET name=?, target=?, settings=?, secret=?, version=?, updated_at=? WHERE id=?",
            (name, target, json.dumps(settings), secret, ver, now, sid),
        )
    conn.execute(
        "INSERT INTO source_versions VALUES(?,?,?,?,?,?)",
        (sid, ver, json.dumps(settings), int(sealed_secret is not None), actor, now),
    )
    changed = ", credential changed" if sealed_secret is not None else ""
    audit_put(conn, actor, "source.saved", name, f"version {ver}{changed}")
    return sid


def set_source_enabled(sid, enabled, actor, org_id="default"):
    """Enable or disable a data source."""
    with together() as conn:
        source_switch(conn, sid, enabled, actor, org_id)


def source_switch(conn, sid, enabled, actor, org_id="default"):
    """set_source_enabled() inside together()."""
    conn.execute("UPDATE sources SET enabled=? WHERE id=? AND org_id=?", (int(enabled), sid, org_id))
    audit_put(conn, actor, "source.enabled" if enabled else "source.disabled", sid)


_OF_A_SCAN = (
    "row_locators",
    "scan_record",
    "scan_places",
    "page_pictures",
    "place_checks",
    "missing_places",
    "finding_reviews",
    "resolutions",
)


def quick_purge(now: float) -> int:
    """Delete the quick checks whose time is over. The audit log says that they ran, and nothing of what they found."""
    with together() as conn:
        late = "SELECT id FROM scans WHERE scan_type='public' AND keep_until<? AND status!='running'"
        ids = [r[0] for r in conn.execute(late, (now,)).fetchall()]
        for scan in ids:
            scan_drop(conn, scan)
    return len(ids)


def scan_drop(conn, scan: str) -> None:
    """Delete one scan and all that hangs on it, inside together()."""
    for table in _OF_A_SCAN:
        conn.execute(f"DELETE FROM {table} WHERE scan_id=?", (scan,))
    conn.execute("DELETE FROM scans WHERE id=?", (scan,))


def source_drop(conn, sid: str, org_id="default") -> int:
    """Delete one source with its scans and all that hangs on them, inside together(). Returns how many scans it had. Only
    for the demo's own sources (demo_data.py). The audit log stays."""
    if not conn.execute("SELECT 1 FROM sources WHERE id=? AND org_id=?", (sid, org_id)).fetchone():
        return 0
    scans = [r[0] for r in conn.execute("SELECT id FROM scans WHERE source_id=?", (sid,)).fetchall()]
    for scan in scans:
        scan_drop(conn, scan)
    conn.execute("DELETE FROM row_locators WHERE target=?", (sid,))
    target = "source:" + sid  # record.target
    conn.execute("DELETE FROM place_work WHERE org_id=? AND target=?", (org_id, target))
    gone = "SELECT issue FROM issue_notes WHERE org_id=? AND target=?"
    conn.execute(f"DELETE FROM issue_events WHERE org_id=? AND issue IN ({gone})", (org_id, org_id, target))
    conn.execute("DELETE FROM issue_notes WHERE org_id=? AND target=?", (org_id, target))
    for table in ("column_answers", "schedules", "source_versions"):
        conn.execute(f"DELETE FROM {table} WHERE source_id=?", (sid,))
    conn.execute("DELETE FROM grants WHERE scope_type='source' AND scope_id=?", (sid,))
    conn.execute("DELETE FROM product_links WHERE org_id=? AND ? IN (caller, other)", (org_id, sid))
    conn.execute("DELETE FROM sources WHERE id=? AND org_id=?", (sid, org_id))
    return len(scans)


def grant_on_source(user_id, role, source_id, actor, org_id="default"):
    """Give a user a role on one source. A second time changes nothing."""
    with _lock:
        if (
            db()
            .execute(
                "SELECT 1 FROM grants WHERE user_id=? AND role=? AND scope_type='source' AND scope_id=? AND active=1",
                (user_id, role, source_id),
            )
            .fetchone()
        ):
            return
        db().execute(
            "INSERT INTO grants(user_id,org_id,role,scope_type,scope_id,active,granted_by,granted_at) "
            "VALUES(?,?,?,'source',?,1,?,?)",
            (user_id, org_id, role, source_id, actor["name"], time.time()),
        )
        who = db().execute("SELECT name FROM users WHERE id=?", (user_id,)).fetchone()
        audit_put(db(), actor["name"], "grant.source", source_id, f"with {who[0] if who else user_id}")
        db().commit()


def share_systems(user_id, wanted, actor, org_id="default"):
    """Exactly these systems are shared with this person from now on. Roles that somebody has in another way stay."""
    from .auth import TEAM

    if actor.get("id") and actor["id"] == user_id:
        raise AccessError("You cannot share a system with yourself. Ask another Admin.")
    there = {x["id"] for x in list_sources(org_id)}
    grants = (get_user(user_id, org_id) or {}).get("grants") or []
    have = {g["scope_id"]: g["id"] for g in grants if g["scope_type"] == "source" and g["role"] == TEAM}
    for sid in sorted(set(wanted) & there - set(have)):
        grant_on_source(user_id, TEAM, sid, actor, org_id)
    for sid in sorted(set(have) - set(wanted)):
        revoke_grant(have[sid], actor, org_id)


def revoke_grant(grant_id, actor, org_id="default"):
    """Remove a source role grant."""
    with together() as conn:
        g = conn.execute(
            "SELECT g.scope_id, u.name FROM grants g LEFT JOIN users u ON u.id=g.user_id "
            "WHERE g.id=? AND g.org_id=? AND g.scope_type!='org' AND g.active=1",
            (grant_id, org_id),
        ).fetchone()
        if g:
            conn.execute("UPDATE grants SET active=0 WHERE id=?", (grant_id,))
            audit_put(conn, actor["name"], "grant.revoked", g["scope_id"], f"with {g['name'] or 'a person who left'}")


def systems_shared(org_id="default") -> dict[str, dict[str, int]]:
    """{person: {system: number of the grant}}, for the page of people."""
    rows = _all(
        "SELECT g.id, g.user_id, g.scope_id FROM grants g JOIN sources s ON s.id=g.scope_id "
        "WHERE g.scope_type='source' AND g.active=1 AND g.org_id=? ORDER BY g.id",
        (org_id,),
    )
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        out.setdefault(r["user_id"], {})[r["scope_id"]] = r["id"]
    return out


def source_grants(source_id, org_id="default"):
    """Role grants on one source."""
    with _lock:
        return [
            dict(r)
            for r in db()
            .execute(
                "SELECT g.id, g.role, u.name, u.email, u.id AS user_id FROM grants g JOIN users u ON u.id=g.user_id "
                "WHERE g.scope_type='source' AND g.scope_id=? AND g.active=1 AND g.org_id=? AND u.status='active'",
                (source_id, org_id),
            )
            .fetchall()
        ]


def running_scan(source_id="", label=""):
    """Duplicate guard: a queued or running scan for the same source (or the same ad-hoc target)."""
    with _lock:
        if source_id:
            r = db().execute("SELECT id FROM scans WHERE source_id=? AND status='running'", (source_id,)).fetchone()
        else:
            r = (
                db()
                .execute(
                    "SELECT id FROM scans WHERE (source_id IS NULL OR source_id='') AND label=? AND status='running'",
                    (label,),
                )
                .fetchone()
            )
    return r["id"] if r else None


def scans_since(ts, org_id="default"):
    """Scans started after a Unix time."""
    with _lock:
        return db().execute("SELECT COUNT(*) FROM scans WHERE created_at>=? AND org_id=?", (ts, org_id)).fetchone()[0]


def scans_for_source(source_id, limit=10):
    """Most recent scans of one source."""
    with _lock:
        return [
            dict(r)
            for r in db()
            .execute(
                "SELECT id, created_at, status, risk, run_kind, parent_id, initiator, initiated_by, config_version, score, "
                "scan_mode, source_id, scan_type, shared_viewers FROM scans WHERE source_id=? ORDER BY created_at DESC LIMIT ?",
                (source_id, limit),
            )
            .fetchall()
        ]


def scan_by_idem(key):
    """Idempotency: the scan already created for this form submission, if any (WS-01, AC-03)."""
    if not key:
        return None
    with _lock:
        r = db().execute("SELECT id FROM scans WHERE idem=? AND created_at>?", (key, time.time() - 86400)).fetchone()
    return r["id"] if r else None


def save_review(org, scan_id, instance_id, rule_id, decision, reason, actor):
    """The audit entry and the decision must commit or roll back together."""
    now = time.time()
    with _lock, db() as conn:
        if decision == "withdraw":
            removed = conn.execute(
                "DELETE FROM finding_reviews WHERE org_id=? AND scan_id=? AND instance_id=?",
                (org, scan_id, instance_id),
            )
            if not removed.rowcount:
                return False
        else:
            conn.execute(
                "INSERT OR REPLACE INTO finding_reviews VALUES(?,?,?,?,?,?,?,?)",
                (org, scan_id, instance_id, rule_id, decision, reason, actor, now),
            )
        auditlog.put(
            conn,
            actor,
            "finding.review",
            f"{scan_id} {rule_id} {instance_id}",
            f"{decision} {reason}",
            org_id=org,
            at=now,
        )
    return True


RESOLUTION_STATES = ("pending", "approved", "rejected", "withdrawn")


def request_resolution(org, scan_id, rule_id, instance_id, kind, reason, evidence_ref, basis, actor):
    """Owner decision 4: an evidence-backed false-positive resolution (one observation) or a justified Not Applicable
    decision (one control on this scan). It earns nothing until a different authorised person approves it."""
    import uuid

    rid_ = uuid.uuid4().hex[:12]
    now = time.time()
    with _lock, db() as conn:
        if conn.execute(
            "SELECT 1 FROM resolutions WHERE org_id=? AND scan_id=? AND rule_id=? AND instance_id=? AND kind=? "
            "AND state IN ('pending','approved')",
            (org, scan_id, rule_id, instance_id or "", kind),
        ).fetchone():
            return None
        conn.execute(
            "INSERT INTO resolutions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rid_,
                org,
                scan_id,
                rule_id,
                instance_id or "",
                kind,
                reason,
                evidence_ref,
                basis,
                actor,
                now,
                "",
                None,
                "pending",
            ),
        )
        auditlog.put(
            conn,
            actor,
            "resolution.request",
            f"{scan_id} {rule_id} {instance_id or '-'}",
            f"{kind} {rid_}",
            org_id=org,
            at=now,
        )
    return rid_


def decide_resolution(org, res_id, action, actor):
    """approve / reject by a different person; withdraw by the requester or an approver. Atomic with its audit entry."""
    now = time.time()
    with _lock, db() as conn:
        row = conn.execute("SELECT * FROM resolutions WHERE org_id=? AND id=?", (org, res_id)).fetchone()
        if not row:
            return "missing"
        if action in ("approve", "reject"):
            if row["state"] != "pending":
                return "stale"
            if row["requested_by"] == actor:
                return "self"
            state = "approved" if action == "approve" else "rejected"
        elif action == "withdraw":
            if row["state"] not in ("pending", "approved"):
                return "stale"
            state = "withdrawn"
        else:
            return "invalid"
        conn.execute(
            "UPDATE resolutions SET state=?, decided_by=?, decided_at=? WHERE id=?", (state, actor, now, res_id)
        )
        auditlog.put(
            conn,
            actor,
            f"resolution.{action}",
            f"{row['scan_id']} {row['rule_id']} {row['instance_id'] or '-'}",
            f"{row['kind']} {res_id}",
            org_id=org,
            at=now,
        )
    return "ok"


def resolutions(scan_id, org="default"):
    """Finding resolutions recorded for a scan."""
    with _lock:
        rows = (
            db()
            .execute("SELECT * FROM resolutions WHERE org_id=? AND scan_id=? ORDER BY requested_at", (org, scan_id))
            .fetchall()
        )
    return [dict(r) for r in rows]


def reviews(scan_id, org="default"):
    """Review decisions recorded for a scan."""
    with _lock:
        rows = db().execute("SELECT * FROM finding_reviews WHERE org_id=? AND scan_id=?", (org, scan_id)).fetchall()
    return {r["instance_id"]: {k: r[k] for k in ("decision", "reason", "at")} for r in rows}


# ---------------------------------------------------------------- data register (specs/08-criteria.md §4)
REGISTER_FIELDS = ("category", "purpose", "basis", "basis_note", "retention", "shared_with", "collected_at")


def register_rows(org_id="default", old: bool = False):
    """Rows of the data register, as every check reads them (activities.rows). old: only the older entries, one for each
    type of data and purpose, also those that a person put into an activity already."""
    from . import activities

    found = _all("SELECT * FROM data_register WHERE org_id=? ORDER BY category, purpose COLLATE NOCASE, id", (org_id,))
    rows = [dict(r) for r in found]
    return rows if old else activities.rows(rows, org_id)


def register_import(
    given: list[tuple[str, dict, str]],
    actor: str,
    org_id="default",
    seen: dict | None = None,
    types: list | tuple = (),
) -> int:
    """Save what a file says about several entries, all or nothing: (type, {field: text}, ID) changes only the given
    fields of that entry; without an ID it is a new entry, and a use of its own when the type has one already.

    seen: {ID: entry_version() the person saw in the comparison, and type: "" for a type that had no entry}; Changed when
    it differs now, and when the purpose was recorded meanwhile. types: data types that the person chose to add with this
    file, saved first."""
    with together() as conn:
        for kind in types:
            custom_type_put(conn, kind, actor, org_id)
        rows = conn.execute("SELECT * FROM data_register WHERE org_id=?", (org_id,)).fetchall()
        have = {r["id"]: dict(r) for r in rows}
        held = {r["category"] for r in rows}
        for category, _, rid in given:
            gone = rid and (rid not in have or have[rid]["category"] != category)
            other = rid in (seen or {}) and not gone and entry_version(have[rid]) != (seen or {})[rid]
            if gone or other or (not rid and category in held and (seen or {}).get(category) == ""):
                raise Changed(category)
        for category, values, rid in given:
            rec = {**have.get(rid, {}), **values, "category": category}
            try:
                _another_purpose(conn, rec, org_id, rid or None)
            except SameUse:
                raise Changed(category) from None
            register_put(conn, rec, actor, org_id, rid or None)
    return len(given)


class NotYours(LookupError):
    """The entry does not exist in this organisation."""


class SameUse(ValueError):
    """This type is recorded with the same purpose already. Nothing was saved."""


class Changed(RuntimeError):
    """Somebody saved something else since this person opened the page. Nothing was saved."""


def version(value) -> str:
    """A short mark of stored content. A form sends it back, so that nobody saves over a change they have not seen."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def entry_version(row: dict) -> str:
    """version() of a register entry."""
    return version({k: row.get(k) or "" for k in REGISTER_FIELDS})


def register_save(rec: dict, actor: str, org_id="default", rid: str | None = None, seen: str | None = None) -> str:
    """Create or update a data-register row and return its ID. The earlier version is kept (register_history).

    rid: an existing row of this organisation; NotYours otherwise, so nobody can take over another one's row.
    seen: entry_version() of what the person had on the page; Changed when the entry is no longer that."""
    with together() as conn:
        if rid and seen is not None and entry_version(_register_row(conn, rid, org_id)) != seen:
            raise Changed(rid)
        _another_purpose(conn, rec, org_id, rid)
        return register_put(conn, rec, actor, org_id, rid)


def _another_purpose(conn, rec: dict, org_id: str, rid: str | None):
    """SameUse when another entry of this type has the purpose that rec brings. A purpose that stays is not asked about."""
    plain = lambda text: " ".join(str(text or "").lower().split())
    said, rows = plain(rec.get("purpose")), _entries(conn, org_id, str(rec["category"]))
    if said and any(r["id"] == rid and plain(r["purpose"]) == said for r in rows):
        return
    if said and any(r["id"] != rid and plain(r["purpose"]) == said for r in rows):
        raise SameUse(rec["category"])


def register_put(conn, rec: dict, actor: str, org_id="default", rid: str | None = None) -> str:
    """register_save() inside together()."""
    new = {k: str(rec.get(k) or "").strip()[:300] for k in REGISTER_FIELDS}
    if new["basis"]:
        new["basis_note"] = (
            ""  # a basis of the Act was chosen: the explanation is no longer needed (the history keeps it)
        )
    old = _register_row(conn, rid, org_id) if rid else None
    if rid and old and all(old[k] == new[k] for k in REGISTER_FIELDS):
        return rid
    rid = rid or uuid.uuid4().hex[:12]
    now = time.time()
    _register_write(conn, {"id": rid, "org_id": org_id, **new, "updated_by": actor, "updated_at": now})
    _register_changed(conn, org_id, rid, new["category"], old, new, actor, now)
    audit_put(conn, actor, "register.save", rid, new["category"])
    return rid


def _register_write(conn, row: dict):
    cols = ("id", "org_id", *REGISTER_FIELDS, "updated_by", "updated_at")
    marks = ",".join("?" * len(cols))
    conn.execute(
        f"INSERT OR REPLACE INTO data_register({', '.join(cols)}) VALUES({marks})", [row.get(c) or "" for c in cols]
    )


def register_restore(conn, rid: str, row: dict | None, actor: str, org_id="default"):
    """Put a row back exactly as it stood there, with its old author and time, or take it away (row None), inside
    together(). The history gets the change like any other; it is never rewritten."""
    now = conn.execute("SELECT * FROM data_register WHERE id=? AND org_id=?", (rid, org_id)).fetchone()
    fields = lambda r: {k: r[k] or "" for k in REGISTER_FIELDS} if r else None
    if row:
        _register_write(conn, {**row, "id": rid, "org_id": org_id})
    else:
        conn.execute("DELETE FROM data_register WHERE id=? AND org_id=?", (rid, org_id))
    new = {k: row.get(k) or "" for k in REGISTER_FIELDS} if row else None
    category = (row or dict(now or {})).get("category") or ""
    _register_changed(conn, org_id, rid, category, fields(now), new, actor, time.time())


def _register_row(conn, rid: str, org_id: str) -> dict:
    row = conn.execute("SELECT * FROM data_register WHERE id=? AND org_id=?", (rid, org_id)).fetchone()
    if not row:
        raise NotYours(rid)
    return {k: row[k] or "" for k in REGISTER_FIELDS}


def _register_changed(conn, org_id, rid, category, old, new, actor, now):
    keep = lambda v: json.dumps(v, ensure_ascii=False) if v else None
    conn.execute(
        "INSERT INTO register_history VALUES(?,?,?,?,?,?,?)", (org_id, rid, category, keep(old), keep(new), actor, now)
    )


def register_delete(rid: str, actor: str, org_id="default"):
    """Delete a data-register row; its last version stays in the history. NotYours when it is not this organisation's."""
    with together() as conn:
        register_drop(conn, rid, actor, org_id)


def register_drop(conn, rid: str, actor: str, org_id="default"):
    """register_delete() inside together()."""
    old = _register_row(conn, rid, org_id)
    conn.execute("DELETE FROM data_register WHERE id=? AND org_id=?", (rid, org_id))
    _register_changed(conn, org_id, rid, old["category"], old, None, actor, time.time())
    audit_put(conn, actor, "register.delete", rid, "")


def register_history(org_id="default", limit=50) -> list[dict]:
    """Changes to the register, newest first: {category, was, became, by, at}. was is None for a new entry, became for a
    removed one."""
    rows = _all("SELECT * FROM register_history WHERE org_id=? ORDER BY changed_at DESC LIMIT ?", (org_id, limit))
    load = lambda v: json.loads(v) if v else None
    return [
        {
            "category": r["category"],
            "entry": r["entry_id"],
            "was": load(r["was"]),
            "became": load(r["became"]),
            "by": r["changed_by"],
            "at": r["changed_at"],
        }
        for r in rows
    ]


def custom_types(org_id="default") -> list[dict]:
    """The organisation's own data types: name, column names, pattern, and whether scans search for them. Example values are
    never stored."""
    with together() as conn:
        return _types(conn, org_id)


def _types(conn, org_id: str) -> list[dict]:
    """custom_types() inside together()."""
    return [_type(r) for r in conn.execute("SELECT * FROM custom_types WHERE org_id=? ORDER BY name", (org_id,))]


def _type(row) -> dict:
    words = [w for w in (row["words"] or "").split(",") if w]
    return {**dict(row), "sensitive": bool(row["sensitive"]), "search": bool(row["search"]), "words": words}


def type_version(kind: dict) -> str:
    """version() of one of custom_types()."""
    return version({k: kind[k] for k in ("name", "sensitive", "search", "pattern", "words")})


def custom_type_save(rec: dict, actor: str, org_id="default", tid: str | None = None, seen: str | None = None) -> str:
    """Add one own data type, or change the one with this ID (already validated by datatypes.check_own_type). A changed
    type keeps its key, so its entry in the register and earlier reports still belong to it.

    seen: type_version() of what the person had on the page; Changed when it is something else by now."""
    with together() as conn:
        now = conn.execute("SELECT * FROM custom_types WHERE id=? AND org_id=?", (tid or "", org_id)).fetchone()
        if seen is not None and now and type_version(_type(now)) != seen:
            raise Changed(tid)
        return custom_type_put(conn, rec, actor, org_id, tid)


def custom_type_put(conn, rec: dict, actor: str, org_id="default", tid: str | None = None) -> str:
    """custom_type_save() inside together()."""
    from . import activities

    words, search = ",".join(rec["words"]), int(rec.get("search", True))
    fields = (rec["name"], int(rec["sensitive"]), rec["pattern"], words, search, actor, time.time())
    if tid:
        if not conn.execute("SELECT 1 FROM custom_types WHERE id=? AND org_id=?", (tid, org_id)).fetchone():
            raise NotYours(tid)
        conn.execute(
            "UPDATE custom_types SET name=?, sensitive=?, pattern=?, words=?, search=?, updated_by=?, updated_at=? "
            "WHERE id=? AND org_id=?",
            (*fields, tid, org_id),
        )
        audit_put(conn, actor, "datatype.change", tid, rec["name"])
        return tid
    if conn.execute("SELECT 1 FROM custom_types WHERE key=? AND org_id=?", (rec["key"], org_id)).fetchone():
        raise Changed(rec["key"])  # somebody else added it a moment ago
    tid = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO custom_types(id, org_id, key, name, sensitive, pattern, words, search, updated_by, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (tid, org_id, rec["key"], *fields),
    )
    audit_put(conn, actor, "datatype.add", tid, rec["name"])
    for r in _entries(conn, org_id, TEXT + rec["name"]):  # an entry that was kept as text belongs to the type again
        register_put(conn, {**r, "category": rec["key"]}, actor, org_id, r["id"])
    activities.rename_type(conn, TEXT + rec["name"], rec["key"], actor, org_id)
    return tid


def _entries(conn, org_id: str, category: str) -> list[dict]:
    """The register entries of one category; a name kept as text counts in capital and small letters."""
    rows = conn.execute("SELECT * FROM data_register WHERE org_id=?", (org_id,)).fetchall()
    return [dict(r) for r in rows if r["category"].lower() == category.lower()]


def type_with_entry(kind: dict, entry: dict | None, actor: str, org_id="default"):
    """Add a data type and its entry in the register in one save: both, or neither. entry None: only the type."""
    with together() as conn:
        custom_type_put(conn, kind, actor, org_id)
        if entry is not None:
            if _entries(conn, org_id, kind["key"]):
                raise Changed(kind["key"])  # its entry was kept as text a moment ago: never written over
            register_put(conn, {**entry, "category": kind["key"]}, actor, org_id)


def removal_version(kind: dict, entries: list[dict]) -> str:
    """version() of what the dialog "Remove" shows: the type and its entries in the register."""
    return version([type_version(kind), *(sorted(map(entry_version, entries)) or [""])])


def custom_type_delete(tid: str, actor: str, org_id="default", keep: bool = False, seen: str | None = None):
    """Remove one own data type and its entry in the data register, in one save. The history keeps the entry.

    keep: the entry stays in the register as text, under the name of the type; no scan compares it any more.
    seen: removal_version() of what the person had on the page; Changed when it is something else by now."""
    from . import activities

    with together() as conn:
        row = conn.execute("SELECT * FROM custom_types WHERE id=? AND org_id=?", (tid, org_id)).fetchone()
        if not row:
            raise NotYours(tid)
        entries = _entries(conn, org_id, row["key"])
        if seen is not None and removal_version(_type(row), entries) != seen:
            raise Changed(tid)
        conn.execute("DELETE FROM custom_types WHERE id=? AND org_id=?", (tid, org_id))
        for r in entries:
            if keep:
                register_put(conn, {**r, "category": TEXT + row["name"]}, actor, org_id, r["id"])
            else:
                register_drop(conn, r["id"], actor, org_id)
        if keep:
            activities.rename_type(conn, row["key"], TEXT + row["name"], actor, org_id)
        else:
            activities.without_type(conn, row["key"], actor, org_id)
        audit_put(conn, actor, "datatype.delete", tid, row["name"])


# ---------------------------------------------------------------- DPDP questionnaire (brief §9)
def policy_raw(org_id="default") -> dict:
    """The answers of the questionnaire as they were saved, without what the other records say. "_meta": who and when."""
    rows = _all("SELECT section, value, updated_by, updated_at FROM policy_profile WHERE org_id=?", (org_id,))
    out = {}
    for r in rows:
        try:
            out[r["section"]] = json.loads(r["value"])
        except ValueError:
            continue
    out["_meta"] = {
        r["section"]: {"by": r["updated_by"], "at": r["updated_at"], "v": version(r["value"])} for r in rows
    }
    return out


def policy_get(org_id="default") -> dict:
    """The current answers of the organisation, with its profile, its vendors and the facts of its policies. Until the
    profile is saved, it is made from the older answers (org_profile.moved)."""
    from . import org_profile, topics, vendors

    out = policy_raw(org_id)
    vendors.into(out, org_id)
    if not out.get("profile") and (old := org_profile.moved(get_profile(), out)):
        out["profile"] = old
    topics.into(out, org_id)
    return out


def policy_save(section: str, value, actor: str, org_id="default"):
    """Save one section; the previous value is kept in the history and the change is audited (no personal values)."""
    with together() as conn:
        return policy_put(conn, section, value, actor, org_id)


def policy_save_all(sections: dict, actor: str, org_id="default", seen: dict | None = None):
    """Save the sections of one step together. seen: {section: version() of what the person had on the page, "" for none};
    Changed when one of them is something else by now, and then nothing is saved."""
    with together() as conn:
        for section, mark in (seen or {}).items():
            row = conn.execute(
                "SELECT value FROM policy_profile WHERE org_id=? AND section=?", (org_id, section)
            ).fetchone()
            if (version(row["value"]) if row else "") != mark:
                raise Changed(section)
        for section, value in sections.items():
            policy_put(conn, section, value, actor, org_id)


def policy_versions(section: str, org_id="default") -> list[dict]:
    """Every version of one section, newest first: {value, by, at}."""
    sql = (
        "SELECT value, updated_by, updated_at FROM {} WHERE org_id=? AND section=? ORDER BY updated_at DESC, rowid DESC"
    )
    rows = [r for t in ("policy_profile", "policy_history") for r in _all(sql.format(t), (org_id, section))]
    return [{"value": json.loads(r["value"]), "by": r["updated_by"], "at": r["updated_at"]} for r in rows]


def policy_put(conn, section: str, value, actor: str, org_id="default") -> bool:
    """policy_save() inside together(). False when nothing changed."""
    now, raw = time.time(), json.dumps(value, sort_keys=True)
    old = conn.execute(
        "SELECT value, updated_by, updated_at FROM policy_profile WHERE org_id=? AND section=?", (org_id, section)
    ).fetchone()
    if old and old["value"] == raw:
        return False
    _policy_write(conn, org_id, section, old, raw, actor, now)
    auditlog.put(conn, actor, "policy.save", section, "", org_id=org_id, at=now)
    return True


def _policy_write(conn, org_id, section, old, raw, by, at):
    if old:
        conn.execute(
            "INSERT INTO policy_history VALUES(?,?,?,?,?)",
            (org_id, section, old["value"], old["updated_by"], old["updated_at"]),
        )
    if raw is None:
        conn.execute("DELETE FROM policy_profile WHERE org_id=? AND section=?", (org_id, section))
    else:
        conn.execute("INSERT OR REPLACE INTO policy_profile VALUES(?,?,?,?,?)", (org_id, section, raw, by, at))


def policy_restore(conn, section: str, row: dict | None, org_id="default"):
    """Put a section back exactly as it stood there ({value, updated_by, updated_at}), or take it away (None), inside
    together(). What stood there until now goes to the history."""
    old = conn.execute(
        "SELECT value, updated_by, updated_at FROM policy_profile WHERE org_id=? AND section=?", (org_id, section)
    ).fetchone()
    raw = row["value"] if row else None
    _policy_write(conn, org_id, section, old, raw, row and row["updated_by"], row and row["updated_at"])


def policy_history(org_id="default", limit=50):
    """Earlier versions of the DPDP questionnaire, newest first."""
    rows = _all(
        "SELECT section, updated_by, updated_at FROM policy_history WHERE org_id=? ORDER BY updated_at DESC LIMIT ?",
        (org_id, limit),
    )
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- what the demo loaded (demo_data.py)
def demo_loads(conn, org_id="default") -> list[dict]:
    """What the demo loaded and nobody has removed yet, oldest first, inside together(). The allowed host is one for the
    whole installation, whoever loaded the demo."""
    rows = conn.execute(
        "SELECT * FROM demo_loads WHERE (org_id=? OR kind='host') AND removed_at IS NULL ORDER BY id", (org_id,)
    )
    load = lambda v: json.loads(v) if v else None
    return [{**dict(r), "loaded": load(r["loaded"]), "before": load(r["before"])} for r in rows.fetchall()]


def demo_load_add(conn, kind: str, item: str, loaded: dict | None, before: dict | None, actor: str, org_id="default"):
    """Remember one thing the demo loaded and what stood there before, inside together()."""
    keep = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True) if v is not None else None
    conn.execute(
        "INSERT INTO demo_loads(org_id, kind, item, loaded, before, at, by) VALUES(?,?,?,?,?,?,?)",
        (org_id, kind, item, keep(loaded), keep(before), time.time(), actor),
    )


def demo_load_close(conn, load_id: int):
    """This load is no longer there: it was removed, or another demo took its place."""
    conn.execute("UPDATE demo_loads SET removed_at=? WHERE id=?", (time.time(), load_id))


def demo_load_change(conn, load_id: int, loaded: dict):
    """The demo itself added something to what it loaded, such as a scan of `demo seed`."""
    text = json.dumps(loaded, ensure_ascii=False, sort_keys=True)
    conn.execute("UPDATE demo_loads SET loaded=? WHERE id=?", (text, load_id))


def as_it_stands(conn, table: str, org_id="default") -> list[dict]:
    """Every row of one table of this organisation, inside together()."""
    if table not in ("data_register", "policy_profile", "sources", "scans", "register_history", "policy_history"):
        raise ValueError(table)
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE org_id=? ORDER BY rowid", (org_id,))]


# ---------------------------------------------------------------- products (brief §6.5)
def products(org_id="default"):
    """Products of the organisation."""
    return [dict(r) for r in _all("SELECT * FROM products WHERE org_id=? ORDER BY name", (org_id,))]


def product_save(name: str, description: str, owner: str, actor: str, org_id="default", pid: str | None = None) -> str:
    """Create or update a product and return its ID."""
    pid = pid or uuid.uuid4().hex[:10]
    _exec(
        "INSERT OR REPLACE INTO products VALUES(?,?,?,?,?,?)",
        (pid, org_id, name.strip()[:120], (description or "").strip()[:300], (owner or "").strip()[:120], time.time()),
        said=(actor, "product.save", pid, name[:120]),
    )
    return pid


def source_meta(sid: str, actor: str, org_id="default", **kw):
    """Owner, team, product and schedule of a saved source (brief §8)."""
    with together() as conn:
        source_meta_put(conn, sid, actor, org_id, **kw)


def source_meta_put(conn, sid: str, actor: str, org_id="default", **kw):
    """source_meta() inside together()."""
    allowed = {
        k: str(v or "")[: 300 if k == "schedule_note" else 120]
        for k, v in kw.items()
        if k in ("owner_name", "owner_team", "product_id", "every", "next_at", "schedule_uid", "schedule_note")
    }
    if not allowed:
        return
    sets = ", ".join(f"{k}=?" for k in allowed)
    conn.execute(f"UPDATE sources SET {sets} WHERE id=? AND org_id=?", (*allowed.values(), sid, org_id))
    audit_put(
        conn,
        actor,
        "source.meta",
        sid,
        ", ".join(f"{k}={v}" for k, v in allowed.items() if k not in ("next_at", "schedule_note")),
    )


def due_sources(now=None, org_id="default"):
    """Saved sources whose daily or weekly rescan is due (brief §8)."""
    now = now or time.time()
    rows = _all(
        "SELECT id FROM sources WHERE org_id=? AND enabled=1 AND every IN ('daily','weekly') "
        "AND CAST(COALESCE(NULLIF(next_at,''),'0') AS REAL) <= ?",
        (org_id, now),
    )
    return [r["id"] for r in rows]


def org_name(org_id="default") -> str:
    """Display name of the organisation."""
    r = _one("SELECT name FROM orgs WHERE id=?", (org_id,))
    return r["name"] if r else "My organisation"


def org_rename(org_id: str, name: str):
    _exec("UPDATE orgs SET name=? WHERE id=? AND name<>?", (name, org_id, name))


LIVE_MAX = 200


def live_add(scan_id: str, item: dict):
    """Append one masked finding preview to a running scan (capped; duplicates of rule and place are dropped)."""
    with _lock:
        row = db().execute("SELECT live FROM scans WHERE id=?", (scan_id,)).fetchone()
        items = json.loads(row["live"] or "[]") if row else []
        key = (item.get("rule_id"), item.get("where"))
        if any((i.get("rule_id"), i.get("where")) == key for i in items):
            return
        item = {**item, "n": len(items) + 1}
        items = (items + [item])[-LIVE_MAX:]
        db().execute("UPDATE scans SET live=? WHERE id=?", (json.dumps(items), scan_id))
        db().commit()


def live_items(scan_id: str, after: int = 0) -> list:
    """Live findings of a scan after a sequence number."""
    row = _one("SELECT live FROM scans WHERE id=?", (scan_id,))
    return [i for i in json.loads((row["live"] if row else None) or "[]") if i.get("n", 0) > after]


# ---------------------------------------------------------------- answers about tables and columns (file 16, C1)
COLUMN_ANSWERS = ("about", "not", "cleared")


def column_answer_save(
    source_id: str,
    table: str,
    column: str | None,
    answer: str,
    reason: str,
    fingerprint: str,
    actor: str,
    org_id="default",
) -> str:
    """Keep one answer about a table (column None) or a column of a saved database. Every answer is kept: the latest one
    counts, "cleared" withdraws it. Only names, the answer, a short reason and the column's fingerprint (its type, the
    shape of its values in words and its link) are stored, never a value."""
    if answer not in COLUMN_ANSWERS:
        raise ValueError("Choose about people, not about people, or clear the answer")
    aid = uuid.uuid4().hex[:12]
    _exec(
        "INSERT INTO column_answers(id, org_id, source_id, tbl, col, answer, reason, fingerprint, actor, at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            aid,
            org_id,
            source_id,
            table,
            column or "",
            answer,
            (reason or "")[:200],
            fingerprint or "",
            actor,
            time.time(),
        ),
        said=(actor, "columns.answer", source_id, f"{table}{'.' + column if column else ''}: {answer}"),
    )
    return aid


# ---------------------------------------------------------------- the list of issues (issues.py)
def scan_places_save(scan_id: str, body: dict):
    """The locations of a finished scan, written once by each version of issues.locations."""
    _exec("INSERT OR REPLACE INTO scan_places VALUES(?,?,?)", (scan_id, time.time(), json.dumps(body, sort_keys=True)))


def scan_places(scan_ids: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(scan_ids), 500):
        part = scan_ids[i : i + 500]
        marks = ",".join("?" * len(part))
        for r in _all(f"SELECT scan_id, body FROM scan_places WHERE scan_id IN ({marks})", part):
            out[r["scan_id"]] = json.loads(r["body"])
    return out


def issues_owned(member_id: str, org_id="default") -> set[str]:
    """The issues that were given to this person. Asked with their own ID, never with a name."""
    if not member_id:
        return set()
    return {
        r["issue"] for r in _all("SELECT issue FROM issue_notes WHERE org_id=? AND owner_id=?", (org_id, member_id))
    }


def issue_notes(issues: list[dict], org_id="default") -> dict[str, dict]:
    """{issue: what people did with it}. An issue of the records has no scan that says when it began, so the day it was
    first shown is kept."""
    have = {r["issue"]: dict(r) for r in _all("SELECT * FROM issue_notes WHERE org_id=?", (org_id,))}
    now = time.time()
    for i in issues:
        if i["target"] == "records" and i["id"] not in have:
            _exec(
                "INSERT OR IGNORE INTO issue_notes(org_id, issue, target, first_seen) VALUES(?,?,?,?)",
                (org_id, i["id"], "records", now),
            )
            have[i["id"]] = {"issue": i["id"], "first_seen": now}
    return have


def state_of_data() -> tuple:
    """Changes with every write to the database, by this program or by another one. For what is worked out once and kept."""
    with _lock:
        c = db()
        return DB_PATH, c.total_changes, c.execute("PRAGMA data_version").fetchone()[0]


def issue_note(issue: dict, who_id: str, who: str, what: str, org_id="default", **say):
    """One step of an issue: what is now true, and a line in its history. Both, or none."""
    now = time.time()
    for k in ("repaired", "accepted"):
        if f"{k}_by" in say:
            say[f"{k}_at"] = now if say[f"{k}_by"] else None
    known = ("owner_id", "owner", "due", "repaired_by", "repaired_at", "accepted_by", "accepted_at", "alone")
    say = {k: v for k, v in say.items() if k in (*known, "decision", "about", "reason", "until")}
    detail = ", ".join(str(say[k]) for k in ("owner", "due", "reason", "until") if say.get(k))
    with together() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO issue_notes(org_id, issue, target) VALUES(?,?,?)",
            (org_id, issue["id"], issue["target"]),
        )
        sets = ", ".join(f"{k}=?" for k in say)
        conn.execute(f"UPDATE issue_notes SET {sets} WHERE org_id=? AND issue=?", (*say.values(), org_id, issue["id"]))
        conn.execute(
            "INSERT INTO issue_events(org_id, issue, at, who_id, who, what, detail) VALUES(?,?,?,?,?,?,?)",
            (org_id, issue["id"], now, who_id, who, what, detail[:500]),
        )
        audit_put(conn, who, f"issue.{what}", issue["id"], f"{issue['where']}: {detail}" if detail else issue["where"])


def issue_events(issue_id: str, org_id="default") -> list[dict]:
    return [
        dict(r) for r in _all("SELECT * FROM issue_events WHERE org_id=? AND issue=? ORDER BY at", (org_id, issue_id))
    ]


def work_save(target: str, group: str, owner: str, due: str, actor: str, org_id="default"):
    """Who fixes a table, a file or a check, and by when. Kept for the target, so the next scan of it keeps the plan."""
    line = (actor, "work.saved", group, f"by {due}" if due else "")
    if owner or due:
        _exec(
            "INSERT OR REPLACE INTO place_work(org_id, target, grp, owner, due, actor, at) VALUES(?,?,?,?,?,?,?)",
            (org_id, target, group, owner, due, actor, time.time()),
            line,
        )
    else:
        _exec("DELETE FROM place_work WHERE org_id=? AND target=? AND grp=?", (org_id, target, group), line)


def work_list(target: str, org_id="default") -> dict[str, dict]:
    """{table, file or check: {owner, due, at}} for one target."""
    rows = _all("SELECT grp, owner, due, at FROM place_work WHERE org_id=? AND target=?", (org_id, target))
    return {r["grp"]: dict(r) for r in rows}


def place_check_save(scan_id: str, place: str, status: str, says: str, actor: str, org_id="default"):
    """What a second look at one place showed. The scan itself is a record and stays as it was."""
    _exec(
        "INSERT OR REPLACE INTO place_checks(org_id, scan_id, place, status, says, actor, at) VALUES(?,?,?,?,?,?,?)",
        (org_id, scan_id, place, status, says, actor, time.time()),
        said=(actor, "place.checked", scan_id, f"{place}: {status}"),
    )


def place_checks(scan_id: str, org_id="default") -> dict[str, dict]:
    rows = _all("SELECT place, status, says, at FROM place_checks WHERE org_id=? AND scan_id=?", (org_id, scan_id))
    return {r["place"]: dict(r) for r in rows}


def missing_save(scan_id: str, table: str, column: str, said: str, actor: str, org_id="default"):
    """What a person says about a table or a column that a scan did not find: "deleted" or "lost". Empty takes the answer
    back. The scan itself is a record and stays as it was."""
    words = {"deleted": "deleted on purpose", "lost": "we lost the right to read it"}
    what = f"{table}{'.' + column if column else ''}: {words.get(said, 'answer withdrawn')}"
    line = (actor, "table.missing", scan_id, what)
    if said:
        _exec(
            "INSERT OR REPLACE INTO missing_places(org_id, scan_id, tbl, col, said, actor, at) VALUES(?,?,?,?,?,?,?)",
            (org_id, scan_id, table, column, said, actor, time.time()),
            line,
        )
    else:
        _exec("DELETE FROM missing_places WHERE scan_id=? AND tbl=? AND col=?", (scan_id, table, column), line)


def missing_said(scan_ids: list[str]) -> dict[str, list[dict]]:
    """{scan id: what people said about places that this scan did not find}"""
    out: dict[str, list[dict]] = {}
    for i in range(0, len(scan_ids), 500):
        part = scan_ids[i : i + 500]
        for r in _all(f"SELECT * FROM missing_places WHERE scan_id IN ({','.join('?' * len(part))})", part):
            said = {"table": r["tbl"], "column": r["col"], "said": r["said"], "who": r["actor"], "at": r["at"]}
            out.setdefault(r["scan_id"], []).append(said | {"scan": r["scan_id"]})
    return out


def column_answers(source_id: str, org_id="default") -> list[dict]:
    """The answers that count now for one saved database: the latest per table or column, without cleared ones."""
    rows = _all("SELECT * FROM column_answers WHERE org_id=? AND source_id=? ORDER BY at", (org_id, source_id))
    latest: dict = {}
    for r in rows:
        latest[(r["tbl"], r["col"])] = r
    return [
        {
            "table": r["tbl"],
            "column": r["col"] or None,
            "answer": r["answer"],
            "reason": r["reason"],
            "fingerprint": r["fingerprint"],
            "by": r["actor"],
            "at": time.strftime("%Y-%m-%d", time.localtime(r["at"])),
        }
        for r in latest.values()
        if r["answer"] != "cleared"
    ]


def column_answer_history(source_id: str, org_id="default") -> list[dict]:
    """Every answer ever given for one saved database, oldest first."""
    rows = _all(
        "SELECT tbl, col, answer, reason, actor, at FROM column_answers WHERE org_id=? AND source_id=? ORDER BY at",
        (org_id, source_id),
    )
    return [dict(r) for r in rows]


def column_answers_for_scan(scan_id: str) -> tuple[str | None, list[dict]]:
    """(saved source, its answers) for a scan of an organisation's saved database; (None, []) for an external check."""
    row = _one(
        "SELECT s.source_id, src.org_id FROM scans s JOIN sources src ON src.id = s.source_id WHERE s.id=?", (scan_id,)
    )
    if not row or not row["source_id"]:
        return None, []
    return row["source_id"], column_answers(row["source_id"], row["org_id"] or "default")
