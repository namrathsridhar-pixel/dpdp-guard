"""Demo organisation (brief §10): `dpdp-guard demo seed`.

Creates one complete, fictional organisation, "Vidya Online Academy", for a public-sector training provider. It
matches the Academy test dataset. Everything is synthetic: fictional people (example.org-style addresses), no real
company's branding, no real personal data.

What it creates:
- the organisation name and users in each role;
- two products and their sources: the demo website (served by the app itself under /demo-site/ when
  DPDP_DEMO_SITE=1), the demo learner-portal repository (a local folder, demo mode only), a small Academy-like
  SQLite database (generated here: the "SQLite fallback"), and the saved PostgreSQL connection to the full Academy
  database on 127.0.0.1:55432 (its password is added by the owner in the app, or passed through an environment
  variable; it is never printed);
- the breach plan document. The data register and DPDP questionnaire start empty (v3): "Load demo data" on each page
  (or seed(demo_data=True)) fills 12 categories (some without retention, two undeclared on purpose), 6 processors,
  contacts, the breach plan, consent purposes with notice versions, children's data and SDF status;
- three historical scans per demo source, run through the real engine and back-dated, showing improvement.

Re-running the seed is safe: it skips what exists, unless --reset is given (which only deletes the demo's own app
database file, never a scanned database).
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

ORG = "Vidya Online Academy"
ROOT = Path(__file__).resolve().parents[2]  # repository root for an editable install
PEOPLE = [  # fictional people: the three roles, and an older role that only reads what was shared
    ("demo-admin", "Asha Rao", "asha.rao@academy.example", ["admin"]),
    ("demo-dpo", "Priya Menon", "priya.menon@academy.example", ["compliance_manager"]),
    ("demo-eng", "Ravi Kumar", "ravi.kumar@academy.example", ["team_member"]),
    ("demo-dev", "Dev Singh", "dev.singh@academy.example", ["team_member"]),
    ("demo-cxo", "Meera Iyer", "meera.iyer@academy.example", ["viewer"]),
]
PRODUCTS = [
    ("Learner portal", "Website and API where public servants register and learn"),
    ("Training records", "Learner, consent, claims and notification databases"),
]
DOCUMENT = ("Breach response plan v2", "Owner: Head of Security. Reviewed yearly.")
HOST_NOTE = "Academy PostgreSQL for the demo (portable server, port 55432)"
SEEDED = [  # the sources of `demo seed`: name and target, to recognise them from before demo_data.py existed
    ("Academy website (before fix)", r"http://127\.0\.0\.1:\d+/demo-site/before/"),
    ("Academy website (after fix)", r"http://127\.0\.0\.1:\d+/demo-site/after/"),
    ("Learner portal API", r"demo:academy-portal"),
    ("Academy database (reporting copy)", r"sqlite:///academy-reporting\.db"),
    ("Academy database (PostgreSQL)", r"postgresql://127\.0\.0\.1:55432/academy"),
]
RESET = "This deletes everything in this database, also your own data."
REGISTER = [  # 12 categories; ISSUED_ID and DEVICE_ID are left out on purpose (undeclared: shown by REG-001)
    (
        "NAME",
        "Learner account and certificates",
        "Consent (s.6)",
        "3 years after the last course",
        "CloudHost India",
        "Registration form",
    ),
    (
        "EMAIL",
        "Course updates, certificates and sign-in",
        "Consent (s.6)",
        "3 years after the last course",
        "CloudHost India, MailRelay",
        "Registration form",
    ),
    (
        "PHONE",
        "Sign-in codes and course reminders",
        "Consent (s.6)",
        "3 years after the last course",
        "SMS Gateway Co",
        "Registration form",
    ),
    ("ADDRESS", "Posting and office records", "Employment (s.7(i))", "", "CloudHost India", "HR import"),
    ("DOB", "Eligibility for leadership courses", "Employment (s.7(i))", "", "", "HR import"),
    ("GENDER", "Anonymous diversity reporting", "Consent (s.6)", "1 year", "", "Optional survey"),
    ("BANK", "Training-claim reimbursements", "Employment (s.7(i))", "7 years", "Payments Partner", "Claims form"),
    ("CARD", "Course fee payments (legacy)", "Consent (s.6)", "", "Payments Partner", "Legacy payments page"),
    ("LOCATION", "Nearest training centre", "Consent (s.6)", "90 days", "", "Mobile app"),
    (
        "HEALTH",
        "Reasonable adjustments for assessments",
        "Consent (s.6)",
        "1 year after the course",
        "",
        "Support request",
    ),
    ("CREDENTIAL_FREE", "", "", "", "", ""),  # placeholder removed below; keeps the list readable
    ("CHILD", "Not collected (adult learners only)", "Consent (s.6)", "", "", ""),
    ("UPI", "Training-claim reimbursements", "Employment (s.7(i))", "7 years", "Payments Partner", "Claims form"),
]
PROCESSORS = [
    {
        "name": "CloudHost India",
        "service": "Hosting and backups",
        "country": "India",
        "contract": "Signed",
        "expires": "2028-03-31",
        "categories": "All learner data",
    },
    {
        "name": "MailRelay",
        "service": "Email delivery",
        "country": "Ireland",
        "contract": "Signed",
        "expires": "2027-09-30",
        "categories": "Email, Name",
    },
    {
        "name": "SMS Gateway Co",
        "service": "Sign-in codes",
        "country": "India",
        "contract": "Signed",
        "expires": "2026-06-30",
        "categories": "Phone",
    },
    {
        "name": "Payments Partner",
        "service": "Reimbursements",
        "country": "India",
        "contract": "Signed",
        "expires": "2029-01-31",
        "categories": "Bank, UPI, Card",
    },
    {
        "name": "Google Analytics",
        "service": "Website analytics",
        "country": "United States",
        "contract": "In negotiation",
        "expires": "",
        "categories": "Device identifiers",
    },
    {
        "name": "HelpDesk Cloud",
        "service": "Support tickets",
        "country": "India",
        "contract": "No contract",
        "expires": "",
        "categories": "Name, Email",
    },
]
CONSENT_LINK = {
    "consent_table": "consent_records",
    "subject": "official_id",
    "withdrawn_at": "withdrawn_at",
    "processing_table": "notification_queue",
    "processing_time": "scheduled_at",
    "purpose": "purpose",
}


POLICY = {  # the Academy DPDP questionnaire, section by section (loaded by "Load demo data")
    "processors": PROCESSORS,
    "contacts": {
        "dpo_name": "Priya Menon",
        "dpo_email": "dpo@academy.example",
        "grievance_email": "grievance@academy.example",
        "grievance_url": "https://academy.example/grievance",
        "response_days": 30,
        "published": "Yes",
        "in_responses": "Yes",
    },
    "breach": {
        "owner": "Head of Security",
        "board_report_hours": 72,
        "plan": "Breach response plan v2 (BR-PLAN-2026)",
        "tested": "2026-09-15",
        "board_without_delay": "Yes",
        "notify_principals": "Yes",
    },
    # v5 questionnaire: a mostly prepared organisation with a few honest gaps
    "profile": {
        "name": ORG,
        "sectors": ["education"],
        "people": ["customers", "employees"],
        "abroad": "yes",
        "countries": "United States",
        **dict.fromkeys(("sdf", "body", "benefits", "is_manager", "manager", "exempt"), "no"),
    },
    "notice": {
        "before_consent": "Yes",
        "standalone": "Yes",
        "itemised": "Yes",
        "withdraw_link": "Yes",
        "rights_link": "Yes",
        "board": "No",
        "languages": "Yes",
        "earlier_consent": "Not sure",
    },
    "consent": {
        "affirmative": "Yes",
        "necessary_only": "Yes",
        "clear_request": "Yes",
        "easy_withdrawal": "Yes",
        "stop_on_withdrawal": "Yes",
        "legitimate_use": "Yes",
        "records": "Yes",
        "no_waiver": "Yes",
        "stop_on_objection": "Yes",
    },
    "rights": {
        "means_published": "Yes",
        "access": "Yes",
        "correction_erasure": "Yes",
        "nomination": "Not sure",
        "id_check": "One-time code to the registered email",
    },
    "security": {
        "encryption": "Yes",
        "access_control": "Yes",
        "monitoring": "Yes",
        "continuity": "Yes",
        "logs_one_year": "No",
        "measures": "Yes",
        "government_requests": "Yes",
        "accuracy": "Yes",
    },
    "protection": {"stricter": "No"},  # the default protection for every data type
    "retention": {
        "erase_when_done": "Yes",
        "processors_erase": "Yes",
        "keep_logs": "Yes",
        "erase_after_minimum": "Yes",
    },
    "vendor_terms": {
        "uses_vendors": "Yes",
        "contract_safeguards": "Yes",
        "transfers_checked": "Yes",
        "foreign_state_orders": "Yes",
        "sector_transfer_rules": "Yes",
    },
    "purposes": [
        {"purpose": "Course updates and certificates", "notice_version": "v3 (2026-11)", "optional": False},
        {"purpose": "Optional course recommendations", "notice_version": "v3 (2026-11)", "optional": True},
        {"purpose": "Diversity reporting survey", "notice_version": "", "optional": True},
    ],
}


def demo_register_rows() -> list[dict]:
    """The 12 Academy register rows (categories and purposes only, no personal values)."""
    keys = ("category", "purpose", "basis", "retention", "shared_with", "collected_at")
    return [dict(zip(keys, row, strict=True)) for row in REGISTER if row[0] != "CREDENTIAL_FREE"]


def load_demo_data(part: str, actor: str, org_id="default", replace=False) -> dict:
    """Fill the data register ("register") or the DPDP questionnaire ("policy") with the Academy demo values.

    Entries that already exist are kept unless replace=True (the page asks first). The audit log and the histories record
    it as any other save, and demo_data keeps what stood there before, all in one save."""
    from . import demo_data, storage, topics

    if part not in ("register", "policy"):
        raise ValueError(part)
    added = kept = 0
    with storage.together() as conn:
        if part == "register":
            have: dict[str, dict] = {}  # of several uses of one type the first makes way, the others stay
            for r in storage.as_it_stands(conn, "data_register", org_id):
                have.setdefault(r["category"], r)
            for rec in demo_register_rows():
                if rec["category"] in have and not replace:
                    kept += 1
                    continue
                demo_data.put_entry(conn, rec, actor, org_id, have.get(rec["category"]))
                added += 1
        else:
            said = {r["section"] for r in storage.as_it_stands(conn, "policy_profile", org_id)}
            said |= {
                s for key, x in topics._rows(conn, org_id).items() if x["facts"] for s in topics.TOPIC[key]["steps"]
            }
            for section, value in POLICY.items():
                if section in said and not replace:
                    kept += 1
                    continue
                demo_data.put_answer(conn, section, value, actor, org_id)
                added += 1
        storage.audit_put(conn, actor, f"{part}.demo_data", org_id, f"{added} loaded, {kept} kept")
    return {"added": added, "kept": kept}


def data_dir() -> Path:
    """Folder for the demo copies, next to the app database (DPDP_DB)."""
    base = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db")).resolve().parent
    d = base / "demo"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- the demo repository: three versions
APP_V1 = """# Academy learner portal API (fictional demo). Version 1: before the privacy work.
import hashlib
import logging

from fastapi import FastAPI

app = FastAPI()
log = logging.getLogger("portal")

DB_PASSWORD = "Pr0d-Xq9!vT7#kLm2@wZ4"
api_key = "a8f3k29dk3mf92kd83jf0slq83jfn2ks"

TEST_AADHAAR = "4987 5632 1010"


@app.post("/learners")
def register(full_name: str, employee_code: str, email: str, mobile_no: str, aadhaar_number: str):
    log.info(f"Registering {full_name} aadhaar={aadhaar_number} mobile={mobile_no}")
    token = hashlib.md5(employee_code.encode()).hexdigest()
    return {"ok": True, "token": token}


@app.get("/learners/{learner_id}")
def get_learner(learner_id: int):
    return {"id": learner_id}
"""
APP_V2 = '''# Academy learner portal API (fictional demo). Version 2: secrets moved out, consent recorded.
import logging
import os

import bcrypt
from fastapi import FastAPI

app = FastAPI()
log = logging.getLogger("portal")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")


class ConsentRecord:
    """Consent per learner and purpose, with the notice version shown and the time of each decision."""
    fields = ("official_id", "purpose", "notice_version", "decision", "recorded_at", "withdrawn_at")


@app.post("/learners")
def register(full_name: str, employee_code: str, email: str, mobile_no: str):
    log.info(f"Registering learner mobile={mobile_no}")
    token = bcrypt.hashpw(employee_code.encode(), bcrypt.gensalt())
    return {"ok": True}


@app.post("/consent/withdraw")
def withdraw_consent(official_id: int, purpose: str):
    return {"withdrawn": purpose}
'''
APP_V3 = """# Academy learner portal API (fictional demo). Version 3: masked logs, rights, grievances, erasure.
import logging
import os
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI
from sqlalchemy.orm import Session

from accounts import get_current_user, get_session, new_session
from models import AuditEntry, ConsentRecord, Grievance, Learner, Nominee

app = FastAPI()
log = logging.getLogger("portal")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
LOG_RETENTION_DAYS = 365  # log_retention: Rule 6(1)(e), one year


@app.post("/learners")
def register(full_name: str, email: str, notice_version: str, session: Session = Depends(get_session)):
    learner = Learner(full_name=full_name, email=email, last_active_at=datetime.utcnow())
    session.add(learner)
    session.flush()
    session.add(
        ConsentRecord(
            learner_id=learner.id,
            purpose="course updates",
            notice_version=notice_version,
            given_at=datetime.utcnow(),
        )
    )
    session.commit()
    log.info("Learner %s registered", learner.id)
    return {"ok": True}


@app.post("/consent/withdraw")
def withdraw_consent(purpose: str, session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    record = session.query(ConsentRecord).filter_by(learner_id=current_user.id, purpose=purpose).first()
    record.withdrawn_at = datetime.utcnow()
    session.commit()
    return {"withdrawn": purpose}


@app.get("/me/data")
def data_summary(session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    learner = session.query(Learner).filter_by(id=current_user.id).first()
    write_audit(session, current_user.id, "viewed own data")
    return {"full_name": learner.full_name, "email": learner.email}


@app.patch("/me")
def update_profile(full_name: str, session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    learner = session.query(Learner).filter_by(id=current_user.id).first()
    learner.full_name = full_name
    session.commit()
    return {"updated": True}


@app.delete("/me")
def delete_account(session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    session.query(ConsentRecord).filter_by(learner_id=current_user.id).delete()
    session.query(Learner).filter_by(id=current_user.id).delete()
    session.commit()
    return {"erased": True}


@app.post("/grievance")
def grievance(text: str, session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    ticket = Grievance(learner_id=current_user.id, text=text, answer_by=datetime.utcnow() + timedelta(days=30))
    session.add(ticket)
    session.commit()
    return {"ticket": ticket.id}


@app.post("/me/nominee")
def nomination(nominee_name: str, session: Session = Depends(get_session), current_user=Depends(get_current_user)):
    session.add(Nominee(learner_id=current_user.id, nominee_name=nominee_name))
    session.commit()
    return {"nominated": True}


def write_audit(session: Session, learner_id: int, action: str):
    session.add(AuditEntry(learner_id=learner_id, action=action, at=datetime.utcnow()))
    session.commit()


def erase_inactive_learners():
    session = new_session()
    session.query(Learner).filter(Learner.last_active_at < datetime.utcnow() - timedelta(days=1095)).delete()
    session.commit()


scheduler = BackgroundScheduler()
scheduler.add_job(erase_inactive_learners, "interval", days=1)
scheduler.start()
"""
MODELS_V3 = """# Academy learner portal: the tables (fictional demo).
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Learner(Base):
    __tablename__ = "learners"
    id = Column(Integer, primary_key=True)
    full_name = Column(String)
    email = Column(String)
    last_active_at = Column(DateTime)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer, ForeignKey("learners.id"))
    purpose = Column(String)
    notice_version = Column(String)
    given_at = Column(DateTime)
    withdrawn_at = Column(DateTime)


class AuditEntry(Base):
    __tablename__ = "audit_entries"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer)
    action = Column(String)
    at = Column(DateTime)


class Grievance(Base):
    __tablename__ = "grievances"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer)
    text = Column(String)
    answer_by = Column(DateTime)


class Nominee(Base):
    __tablename__ = "nominees"
    id = Column(Integer, primary_key=True)
    learner_id = Column(Integer)
    nominee_name = Column(String)
"""
ACCOUNTS_V3 = '''# Academy learner portal: sign-in and database sessions (fictional demo).
import os

from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Learner

new_session = sessionmaker(create_engine(os.environ["DATABASE_URL"]))


def get_session():
    session = new_session()
    try:
        yield session
    finally:
        session.close()


def get_current_user(request: Request):
    """The learner of this browser session; nobody else's data can be asked for."""
    learner = new_session().get(Learner, request.session.get("learner_id"))
    if learner is None:
        raise HTTPException(401)
    return learner
'''
PKG = {
    1: '{"name": "academy-portal", "dependencies": {"react": "18.3.1", "react-ga": "3.3.1", "@segment/analytics-next": "1.70.0"}}',
    2: '{"name": "academy-portal", "dependencies": {"react": "18.3.1", "react-ga": "3.3.1"}}',
    3: '{"name": "academy-portal", "dependencies": {"react": "18.3.1"}}',
}


def write_repo(path: Path, version: int) -> Path:
    """Write the fictional demo repository at the given version and return its path."""
    if path.exists():
        shutil.rmtree(path)
    (path / "app").mkdir(parents=True)
    (path / "app" / "main.py").write_text({1: APP_V1, 2: APP_V2, 3: APP_V3}[version], encoding="utf-8")
    if version == 3:
        (path / "app" / "models.py").write_text(MODELS_V3, encoding="utf-8")
        (path / "app" / "accounts.py").write_text(ACCOUNTS_V3, encoding="utf-8")
    (path / "package.json").write_text(PKG[version] + "\n", encoding="utf-8")
    (path / "requirements.txt").write_text(
        "fastapi==0.115.0\n" + {1: "", 2: "bcrypt==4.2.0\n", 3: "sqlalchemy==2.0.36\napscheduler==3.10.4\n"}[version],
        encoding="utf-8",
    )
    (path / "README.md").write_text(f"# Academy learner portal (fictional demo, version {version})\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- a small Academy-like database (SQLite fallback)
def _luhn_card(seed: int) -> str:
    digits = [4, 1, 1, 1] + [(seed * 7 + i * 3) % 10 for i in range(11)]
    total = 0
    for i, d in enumerate(reversed(digits)):
        d = d * 2 if i % 2 == 0 else d
        total += d - 9 if d > 9 else d
    digits.append((10 - total % 10) % 10)
    s = "".join(map(str, digits))
    return f"{s[:4]} {s[4:8]} {s[8:12]} {s[12:]}"


def write_database(path: Path, fixed: bool = False, n: int = 2000) -> Path:
    """The Academy schema in miniature with the same planted cases (card patterns in claims and logs, queued messages
    after withdrawal, legacy contacts without dates, an 'otp' column holding a disabled marker). fixed applies the
    dataset's remediation. Fictional values only."""
    if path.exists():
        path.unlink()
    c = sqlite3.connect(path)
    c.executescript("""
    CREATE TABLE officials (id INTEGER PRIMARY KEY, employee_code TEXT UNIQUE, full_name TEXT, email TEXT, mobile TEXT,
                            created_at DATE, account_status TEXT);
    CREATE TABLE consent_records (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), purpose TEXT,
                                  decision TEXT, recorded_at DATE, withdrawn_at DATE);
    CREATE TABLE notification_queue (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), channel TEXT,
                                     purpose TEXT, scheduled_at DATE, status TEXT);
    CREATE TABLE training_claims (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), amount_paise INTEGER,
                                  payment_reference TEXT, created_at DATE);
    CREATE TABLE claim_audit_logs (id INTEGER PRIMARY KEY, claim_id INTEGER, event_detail TEXT, created_at DATE);
    CREATE TABLE legacy_contacts (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), email TEXT, channel TEXT);
    CREATE TABLE legacy_verification (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), otp TEXT, updated_at DATE);
    CREATE TABLE login_events (id INTEGER PRIMARY KEY, official_id INTEGER REFERENCES officials(id), ip_address TEXT, logged_at DATE);
    """)
    today = date(2026, 12, 1)
    purpose = "Optional course recommendations"
    for i in range(1, n + 1):
        created = (today - timedelta(days=30 + (i * 37) % 1400)).isoformat()
        c.execute(
            "INSERT INTO officials VALUES (?,?,?,?,?,?,?)",
            (
                i,
                f"EMP{100000 + i}",
                f"Learner {i}",
                f"learner{i}@academy.example",
                f"98XXXXXX{i % 100:02d}",
                created,
                "Active",
            ),
        )
        withdrawn = i % 7 == 0
        c.execute(
            "INSERT INTO consent_records VALUES (?,?,?,?,?,?)",
            (i, i, purpose, "Withdrawn" if withdrawn else "Granted", "2025-01-10", "2025-03-01" if withdrawn else None),
        )
        if i % 5 == 0:
            status = "Cancelled" if (fixed and withdrawn) else "Queued"
            c.execute(
                "INSERT INTO notification_queue VALUES (?,?,?,?,?,?)", (i, i, "Email", purpose, "2025-06-01", status)
            )
        if i % 10 == 0:
            ref = "DEMO_REFERENCE_ONLY" if fixed or i % 40 else f"Card {_luhn_card(i)}"
            c.execute("INSERT INTO training_claims VALUES (?,?,?,?,?)", (i, i, 250000, ref, created))
            detail = "Claim received" if fixed or i % 40 else f"Test payment card {_luhn_card(i)} accepted"
            c.execute("INSERT INTO claim_audit_logs VALUES (?,?,?,?)", (i, i, detail, created))
        if i % 25 == 0:
            c.execute("INSERT INTO legacy_contacts VALUES (?,?,?,?)", (i, i, f"old{i}@academy.example", "Newsletter"))
            c.execute("INSERT INTO legacy_verification VALUES (?,?,?,?)", (i, i, "DISABLED", created))
        c.execute("INSERT INTO login_events VALUES (?,?,?,?)", (i, i, f"192.0.2.{i % 250}", "2026-11-20"))
    c.commit()
    c.close()
    return path


# ---------------------------------------------------------------- seeding
def _run(
    storage,
    app_mod,
    src,
    label_kind,
    *,
    when: float,
    mode="standard",
    repo=None,
    db_url=None,
    site=None,
    site_settings=None,
    db_policy=None,
    initiator="Ravi Kumar",
):
    """One real scan through the engine, stored as an organisation scan of the source and back-dated."""
    from . import demo_data, engine, points
    from .report import run_scan, scan_summary

    scan_id = uuid.uuid4().hex[:10]
    storage.create_scan(
        scan_id,
        src["target"] if src["kind"] == "repo" else "",
        src["target"] if src["kind"] == "website" else "",
        src["name"],
        db_label=src["target"] if src["kind"] == "database" else "",
        source_id=src["id"],
        run_kind=label_kind,
        initiator=initiator,
        config_version=src["version"],
        scan_type="org",
        scan_mode=mode,
    )
    report = run_scan(
        repo,
        None,
        site,
        allow_local=True,
        db_url=db_url,
        mode=mode,
        site_settings=site_settings,
        db_policy=db_policy,
        scan_id=scan_id,
    )
    report.setdefault("meta", {})["scan_type"] = "org"
    prev = storage.previous_scan(
        src["target"] if src["kind"] == "repo" else "",
        src["target"] if src["kind"] == "website" else "",
        when + 1,
        src["target"] if src["kind"] == "database" else "",
        "org",
        "",
    )
    report["comparison"] = engine.compare(report, prev["report"] if prev else None)
    app_mod.org_checks(storage.get_scan(scan_id), report)
    points.snapshot(report, app_mod._assess(report))
    storage.update_scan(
        scan_id,
        status="done",
        step="Done",
        score=report["score"],
        risk=report["risk"],
        report=report,
        summary=__import__("json").dumps(scan_summary(report)),
    )
    storage._exec("UPDATE scans SET created_at=? WHERE id=?", (when, scan_id))
    demo_data.add_scan(src["id"], scan_id)
    return scan_id


def _serve_demo_site(port: int):
    """Serve the app (and so /demo-site/) on the loopback for the website history scans. Daemon thread."""
    import uvicorn

    from .app import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(50):
        if server.started:
            return server
        time.sleep(0.1)
    return server


ACTOR = "Priya Menon"


def _port() -> int:
    return int(os.environ.get("DPDP_DEMO_PORT", "8000"))


def seed_records(storage, say, demo_data=False, pg_password_env="DPDP_DEMO_PG_PASSWORD") -> dict:
    """The people, products, sources and the document of the demo organisation, without a scan."""
    from . import demo_data as loads
    from . import vault

    d, now, day, actor = data_dir(), time.time(), 86400, ACTOR
    storage._exec("UPDATE orgs SET name=? WHERE id='default'", (ORG,))
    users = {}
    for sub, name, email, roles in PEOPLE:
        u, _ = storage.sign_in(sub, email, name, roles)
        if u["roles"] != roles and sub != "demo-admin":
            storage.set_user_roles(u["id"], roles, users.get("demo-admin") or u)
        users[sub] = storage.get_user(u["id"])
    say(f"Organisation: {ORG} · {len(users)} people")

    portal = storage.product_save(*PRODUCTS[0], "Ravi Kumar (Engineering)", actor)
    records = storage.product_save(*PRODUCTS[1], "Priya Menon (DPO)", actor)
    port = _port()
    write_repo(d / "academy-portal", 3)
    db_path = write_database(d / "academy-reporting.db")
    secret = os.environ.get(pg_password_env) or None
    site = {"accept_journey": True}
    link: dict = {"consent_links": [CONSENT_LINK]}
    file = {"db_kind": "sqlite", "database": db_path.name, "host": "", "port": "", "user": ""}
    server = {"db_kind": "postgresql", "host": "127.0.0.1", "port": "55432", "database": "academy"}
    address = f"http://127.0.0.1:{port}/demo-site/"
    names = [name for name, _ in SEEDED]
    sources = []
    with storage.together() as conn:  # the sources and the host, and the list of what the demo made
        for name, kind, target, settings, sealed, prod, owner, team, every in (
            (names[0], "website", address + "before/", site, None, portal, "Ravi Kumar", "Web team", ""),
            (names[1], "website", address + "after/", site, None, portal, "Ravi Kumar", "Web team", "weekly"),
            (names[2], "repo", "demo:academy-portal", {}, None, portal, "Dev Singh", "Platform engineering", ""),
            (
                names[3],
                "database",
                f"sqlite:///{db_path.name}",
                file | link,
                None,
                records,
                "Ravi Kumar",
                "Data platform",
                "",
            ),
            (
                names[4],
                "database",
                "postgresql://127.0.0.1:55432/academy",
                server | {"user": "academy_reader"} | link,
                vault.seal(secret) if secret else None,
                records,
                "Ravi Kumar",
                "Data platform",
                "weekly",
            ),
        ):
            sid = storage.source_put(conn, None, kind, name, target, settings, actor, sealed)
            storage.source_meta_put(
                conn,
                sid,
                actor,
                product_id=prod,
                owner_name=owner,
                owner_team=team,
                every=every,
                next_at=str(int(now + 7 * day)) if every else "",
                schedule_uid=users["demo-eng"]["id"] if every else "",
            )
            loads.put_seeded(conn, sid, actor, "default")
            sources.append(sid)
        loads.put_host(conn, HOST_NOTE, actor, "default")
    asha = users["demo-admin"]
    storage.share_systems(users["demo-eng"]["id"], sources, asha)  # Ravi repairs everything, Dev only the code
    storage.share_systems(users["demo-dev"]["id"], [sources[2]], asha)
    say("Products: Learner portal, Training records · 5 sources")

    if demo_data:
        load_demo_data("register", actor)
        load_demo_data("policy", actor)
    plan = (
        "Breach response plan v2 (fictional demo)\n1. The Head of Security decides that a breach happened.\n"
        "2. Each affected learner is told without delay (nature, extent, timing, impact, mitigation, contact).\n"
        "3. The Board is intimated without delay; the detailed report follows within 72 hours (Rule 7(2)(b)).\n"
        "4. CERT-In is informed within 6 hours where that applies.\n5. Tested in a tabletop exercise on 15 Sep 2026.\n"
    )
    import hashlib

    storage.add_evidence(
        {
            "obligation_id": "B3",
            "kind": "document",
            "status": "pending",
            "title": DOCUMENT[0],
            "note": DOCUMENT[1],
            "checklist": [],
            "filename": "breach-plan-v2.txt",
            "media_type": "text/plain",
            "sha256": hashlib.sha256(plan.encode()).hexdigest(),
            "content": plan.encode(),
            "owner": "Head of Security",
            "expires_at": time.time() + 365 * day,
        },
        actor,
    )
    say(
        "Data register and policy: "
        + ("Academy demo values" if demo_data else "empty (press Load demo data on each page)")
        + " · breach plan document"
    )
    return {"sources": sources, "products": [portal, records], "secret": bool(secret), "db_path": db_path}


def seed(*, reset=False, website=True, pg_password_env="DPDP_DEMO_PG_PASSWORD", say=print, demo_data=False) -> dict:
    """Create the demo organisation, sources and scans (demo mode only). The data register and DPDP questionnaire start
    empty (v3); demo_data=True fills them first, as the "Load demo data" buttons do, so the scans compare with them."""
    os.environ.setdefault("DPDP_DEMO_SITE", "1")
    if reset:
        say(RESET)
        db_file = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db"))
        for part in ("", "-wal", "-shm"):  # what was just saved may still stand beside the file
            db_file.with_name(db_file.name + part).unlink(missing_ok=True)
    import importlib

    from . import app as app_mod
    from . import storage

    storage = importlib.reload(storage)
    if storage.list_sources():
        say("The demo organisation already exists. Use --reset to start again.")
        return {"skipped": True}
    made = seed_records(storage, say, demo_data=demo_data, pg_password_env=pg_password_env)
    site_before, site_after, repo_src, sqlite_src, pg_src = made["sources"]
    d, port, now, day, actor, db_path = data_dir(), _port(), time.time(), 86400, ACTOR, made["db_path"]

    # history: three real scans per demo source, back-dated, improving over time
    repo_v = {v: write_repo(d / f"history-portal-v{v}", v) for v in (1, 2, 3)}
    shared = []  # the latest report of each kind is shared with viewers, read-only (a privacy officer's choice)
    for n, (v, ago) in enumerate(((1, 60), (2, 30), (3, 7))):
        last = _run(
            storage,
            app_mod,
            storage.get_source(repo_src),
            "run" if n == 0 else "rescan",
            when=now - ago * day,
            repo=str(repo_v[v]),
            mode="standard",
        )
    shared.append(last)
    for v in (1, 2, 3):
        shutil.rmtree(repo_v[v], ignore_errors=True)
    say("Repository history: 3 scans (60, 30 and 7 days ago)")
    fixed = write_database(d / "academy-reporting-fixed.db", fixed=True)
    policy_in = {"retention_days": {"EMAIL": 1095, "NAME": 1095, "PHONE": 1095}, "consent_links": [CONSENT_LINK]}
    for n, (path, mode, ago) in enumerate(((db_path, "quick", 45), (db_path, "standard", 21), (fixed, "standard", 3))):
        last = _run(
            storage,
            app_mod,
            storage.get_source(sqlite_src),
            "run" if n == 0 else "rescan",
            when=now - ago * day,
            db_url=f"sqlite:///{path}",
            mode=mode,
            db_policy=policy_in,
        )
    shared.append(last)
    fixed.unlink(missing_ok=True)
    say("Database history: 3 scans (quick, standard, after remediation)")
    if website:
        try:
            server = _serve_demo_site(port)
            for sid, ver in ((site_before, "before"), (site_after, "after")):
                src = storage.get_source(sid)
                for n, (mode, ago) in enumerate((("quick", 50), ("standard", 20), ("standard", 2))):
                    url = f"http://127.0.0.1:{port}/demo-site/{ver if n else 'before'}/"
                    last = _run(
                        storage,
                        app_mod,
                        src,
                        "run" if n == 0 else "rescan",
                        when=now - ago * day,
                        site=url,
                        mode=mode,
                        site_settings={"accept_journey": True},
                    )
                if ver == "after":
                    shared.append(last)
            server.should_exit = True
            say("Website history: 3 scans per website version")
        except Exception as e:  # Playwright or Chromium missing, or the port is busy
            say(
                f"Website history skipped ({type(e).__name__}). Install Chromium with `python -m playwright install "
                f"chromium`, stop anything on port {port}, then run the seed again with --reset."
            )
    for scan_id in shared:
        storage.set_shared(scan_id, True)
        storage.audit(actor, "scan.shared", scan_id, "Shared with viewers (demo seed)")
    say(f"Shared with viewers: {len(shared)} reports (latest repository, database and website after the fix)")
    say("Done. Start the app with DPDP_DEMO_SITE=1 and open http://127.0.0.1:8000. See docs/user/demo-script.md.")
    if not made["secret"]:
        say("Add the Academy PostgreSQL password on the source 'Academy database (PostgreSQL)' (Settings -> Password).")
    return {
        "sources": made["sources"],
        "products": made["products"],
        "shared": shared,
    }
