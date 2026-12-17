"""SQLite persistence: scans, suppressions (FR-11.5–11.7, FR-14.1)."""
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db"))
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(
  id TEXT PRIMARY KEY, created_at REAL, repo_url TEXT, site_url TEXT, label TEXT,
  status TEXT, step TEXT, error TEXT, score INTEGER, risk TEXT, report TEXT, pdf BLOB);
CREATE INDEX IF NOT EXISTS scans_target ON scans(repo_url, site_url, created_at);
CREATE TABLE IF NOT EXISTS profile(
  key TEXT PRIMARY KEY, value TEXT, note TEXT, updated_by TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS evidence(
  id TEXT PRIMARY KEY, obligation_id TEXT, kind TEXT, status TEXT, title TEXT, note TEXT,
  checklist TEXT, filename TEXT, media_type TEXT, sha256 TEXT, content BLOB,
  owner TEXT, created_by TEXT, created_at REAL, expires_at TEXT,
  reviewed_by TEXT, reviewed_at REAL, review_note TEXT);
CREATE INDEX IF NOT EXISTS evidence_ob ON evidence(obligation_id);
CREATE TABLE IF NOT EXISTS audit(
  at REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS suppressions(
  fingerprint TEXT PRIMARY KEY, rule_id TEXT, target_key TEXT, reason TEXT, created_at REAL);
"""


def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


_db = None


def db():
    global _db
    if _db is None:
        _db = _conn()
        _db.executescript(SCHEMA)
        cols = {r[1] for r in _db.execute("PRAGMA table_info(scans)")}
        if "step_log" not in cols:  # per-step outcomes confirmed by the server
            _db.execute("ALTER TABLE scans ADD COLUMN step_log TEXT")
        if "db_label" not in cols:
            _db.execute("ALTER TABLE scans ADD COLUMN db_label TEXT")
        _db.execute("UPDATE scans SET status='error', error='Interrupted by server restart' WHERE status='running'")
        _db.commit()
    return _db


def _exec(sql, args=()):
    with _lock:
        cur = db().execute(sql, args)
        db().commit()
        return cur


def create_scan(scan_id, repo_url, site_url, label, db_label=""):
    db()
    _exec("INSERT INTO scans(id, created_at, repo_url, site_url, label, status, step, db_label) VALUES(?,?,?,?,?,?,?,?)",
          (scan_id, time.time(), repo_url or "", site_url or "", label, "running", "Queued", db_label or ""))


def update_scan(scan_id, **kw):
    if "report" in kw and not isinstance(kw["report"], (str, type(None))):
        kw["report"] = json.dumps(kw["report"], default=list)
    cols = ", ".join(f"{k}=?" for k in kw)
    _exec(f"UPDATE scans SET {cols} WHERE id=?", (*kw.values(), scan_id))


def get_scan(scan_id):
    with _lock:
        row = db().execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["report"] = json.loads(d["report"]) if d["report"] else None
    d["step_log"] = json.loads(d.get("step_log") or "{}")
    return d


def list_scans(limit=25):
    with _lock:
        rows = db().execute("SELECT id, created_at, label, status, score, risk FROM scans ORDER BY created_at DESC LIMIT ?",
                            (limit,)).fetchall()
    return [dict(r) for r in rows]


def previous_scan(repo_url, site_url, before, db_label=""):
    with _lock:
        row = db().execute("SELECT id FROM scans WHERE repo_url=? AND site_url=? AND COALESCE(db_label,'')=? "
                           "AND status='done' AND created_at<? ORDER BY created_at DESC LIMIT 1",
                           (repo_url or "", site_url or "", db_label or "", before)).fetchone()
    return get_scan(row["id"]) if row else None


def add_suppression(fingerprint, rule_id, target_key, reason):
    _exec("INSERT OR REPLACE INTO suppressions VALUES(?,?,?,?,?)", (fingerprint, rule_id, target_key, reason, time.time()))


def suppressions():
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
    _exec("INSERT INTO audit VALUES(?,?,?,?,?)", (time.time(), actor or "anonymous", action, target, detail[:500]))


def audit_log(limit=200):
    with _lock:
        return [dict(r) for r in db().execute("SELECT * FROM audit ORDER BY at DESC LIMIT ?", (limit,)).fetchall()]


def get_profile():
    with _lock:
        rows = db().execute("SELECT * FROM profile").fetchall()
    return {r["key"]: dict(r) for r in rows}


def answers():
    return {k: v["value"] for k, v in get_profile().items() if v["value"] not in (None, "")}


def set_answer(key, value, note, actor):
    _exec("INSERT OR REPLACE INTO profile VALUES(?,?,?,?,?)", (key, value, note, actor, time.time()))
    audit(actor, "profile.set", key, f"{value} {note or ''}".strip())


def add_evidence(rec: dict, actor: str) -> str:
    import uuid
    eid = uuid.uuid4().hex[:12]
    cols = ["id", "obligation_id", "kind", "status", "title", "note", "checklist", "filename", "media_type", "sha256",
            "content", "owner", "created_by", "created_at", "expires_at"]
    vals = {**rec, "id": eid, "created_by": actor, "created_at": time.time()}
    if isinstance(vals.get("checklist"), (dict, list)):
        vals["checklist"] = json.dumps(vals["checklist"])
    _exec(f"INSERT INTO evidence({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", [vals.get(c) for c in cols])
    audit(actor, f"evidence.{rec['kind']}", rec["obligation_id"], rec.get("title") or rec.get("note") or "")
    return eid


def review_evidence(eid, status, note, actor):
    _exec("UPDATE evidence SET status=?, reviewed_by=?, reviewed_at=?, review_note=? WHERE id=?",
          (status, actor, time.time(), note, eid))
    audit(actor, f"evidence.{status}", eid, note or "")


def list_evidence(obligation_id=None, with_content=False):
    cols = "*" if with_content else ("id, obligation_id, kind, status, title, note, checklist, filename, media_type, sha256, "
                                     "owner, created_by, created_at, expires_at, reviewed_by, reviewed_at, review_note")
    q, a = f"SELECT {cols} FROM evidence", ()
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
    with _lock:
        r = db().execute("SELECT * FROM evidence WHERE id=?", (eid,)).fetchone()
    return dict(r) if r else None
