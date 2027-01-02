"""Demo organisation (brief §10): `dpdp-guard demo seed`.

Creates one complete, fictional organisation, "Vidya Online Academy", for a public-sector training provider. It
matches the Academy test dataset. Everything is synthetic: fictional people (example.org-style addresses), no real
company's branding, no real personal data.

What it creates:
- the organisation name and users in each role;
- two products and their sources: the demo website (served by the app itself under /demo-site/ when
  DPDP_DEMO_SITE=1), the code of the learner app and of the Learner API (local folders, demo mode only), a small Academy-like
  SQLite database (generated here: the "SQLite fallback"), and the saved PostgreSQL connection to the full Academy
  database on 127.0.0.1:55432 (its password is added by the owner in the app, or passed through an environment
  variable; it is never printed);
- the records (demo_company.py): six activities with their systems, six vendors, a notice in two versions, the facts of the
  policies, two requests of people, a closed breach exercise and the breach plan. seed(demo_data=False) leaves them out;
- two or three scans per demo source over the last two months, run through the real engine and back-dated.

Every day is counted from today. Re-running the seed is safe: it skips what exists, unless --reset is given (which only deletes the demo's own app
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
    ("Learner app", r"demo:learner-app"),
    ("Learner API", r"demo:learner-api"),
    ("Academy database (reporting copy)", r"sqlite:///academy-reporting\.db"),
    ("Academy database (PostgreSQL)", r"postgresql://127\.0\.0\.1:55432/academy"),
]
SEEDED_BEFORE = [
    ("Learner portal API", r"demo:academy-portal")
]  # the name that an earlier demo gave to the learner app
RESET = "This deletes everything in this database, also your own data."
# ---------------------------------------------------------------- what a demo before 2 January 2027 loaded
# Only to recognise it in an app that still has it (demo_data._Older). The records of the demo are in demo_company.py now.
REGISTER = [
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
# ----------------------------------------------------------------
CONSENT_LINK = {
    "consent_table": "consent_records",
    "subject": "official_id",
    "withdrawn_at": "withdrawn_at",
    "processing_table": "notification_queue",
    "processing_time": "scheduled_at",
    "purpose": "purpose",
}


POLICY = {  # the answers of the thirteen steps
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
    """The 12 rows of the older demo register (types of data and purposes only, no personal values)."""
    keys = ("category", "purpose", "basis", "retention", "shared_with", "collected_at")
    return [dict(zip(keys, row, strict=True)) for row in REGISTER if row[0] != "CREDENTIAL_FREE"]


def load_demo_data(part: str, actor: str, org_id="default", replace=False) -> dict:
    """Fill the data register ("register": activities, vendors and notices) or the policies ("policy": the profile and the
    facts) with the records of the demo company (demo_company.py).

    What is there already is kept. replace=True replaces the answers of the policies (the page asks first). The audit log
    and the histories record it as any other save, and demo_data keeps what stood there before."""
    from . import demo_company

    if part == "register":
        return demo_company.load_register(actor, org_id)
    if part == "policy":
        return demo_company.load_policies(actor, org_id, replace)
    raise ValueError(part)


def data_dir() -> Path:
    """Folder for the demo copies, next to the app database (DPDP_DB)."""
    base = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db")).resolve().parent
    d = base / "demo"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- the two demo repositories
CODE = Path(__file__).parent / "demo_code"
VERSIONS = {  # the folders of each version of the learner app, one laid over the other
    1: ("every", "v1"),  # five problems, each in one place (tests/integration/test_demo_code.py names them)
    2: ("every", "later", "v2"),  # the key and the ID number are gone, and the consent is recorded
    3: ("every", "later", "v3"),  # the phone number is out of the log, and old accounts are deleted
}


def _write_code(path: Path, folders: list[Path]) -> Path:
    """Copy the files of these folders to path, one folder over the other. "dot-env" becomes ".env"."""
    if path.exists():
        shutil.rmtree(path)
    for folder in folders:
        for file in sorted(f for f in folder.rglob("*") if f.is_file() and "__pycache__" not in f.parts):
            to = path / file.relative_to(folder)
            if to.name.startswith("dot-"):
                to = to.with_name("." + to.name.removeprefix("dot-"))
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, to)
    return path


def write_repo(path: Path, version: int) -> Path:
    """Write the learner app at the given version and return its path."""
    return _write_code(path, [CODE / "learner-app" / name for name in VERSIONS[version]])


def write_api(path: Path) -> Path:
    """Write the Learner API, which the pages of the learner app call, and return its path."""
    return _write_code(path, [CODE / "learner-api"])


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
    today = date.today()
    back = lambda days: (today - timedelta(days=days)).isoformat()
    purpose = "Optional course recommendations"
    for i in range(1, n + 1):
        created = back(30 + (i * 37) % 1400)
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
            (i, i, purpose, "Withdrawn" if withdrawn else "Granted", back(690), back(640) if withdrawn else None),
        )
        if i % 5 == 0:
            status = "Cancelled" if (fixed and withdrawn) else "Queued"
            c.execute(
                "INSERT INTO notification_queue VALUES (?,?,?,?,?,?)", (i, i, "Email", purpose, back(548), status)
            )
        if i % 10 == 0:
            ref = "DEMO_REFERENCE_ONLY" if fixed or i % 40 else f"Card {_luhn_card(i)}"
            c.execute("INSERT INTO training_claims VALUES (?,?,?,?,?)", (i, i, 250000, ref, created))
            detail = "Claim received" if fixed or i % 40 else f"Test payment card {_luhn_card(i)} accepted"
            c.execute("INSERT INTO claim_audit_logs VALUES (?,?,?,?)", (i, i, detail, created))
        if i % 25 == 0:
            c.execute("INSERT INTO legacy_contacts VALUES (?,?,?,?)", (i, i, f"old{i}@academy.example", "Newsletter"))
            c.execute("INSERT INTO legacy_verification VALUES (?,?,?,?)", (i, i, "DISABLED", created))
        c.execute("INSERT INTO login_events VALUES (?,?,?,?)", (i, i, f"192.0.2.{i % 250}", back(11)))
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


def notice_link() -> str:
    """Where version 2 of the notice of the school is published: the repaired demo website."""
    return f"http://127.0.0.1:{_port()}/demo-site/after/privacy.html"


def give_to_team(conn, source_id: str, actor: str, org_id: str = "default"):
    """Ravi repairs the demo database in the story, so a database that is loaded after the seed is shared with Ravi too.
    Only with the made-up person of the demo, never with a real one. Part of the save of the database."""
    from . import auth, storage

    if os.environ.get("DPDP_DEMO_SITE") != "1":
        return
    for (uid,) in conn.execute("SELECT id FROM users WHERE sub='demo-eng' AND org_id=?", (org_id,)).fetchall():
        have = "SELECT 1 FROM grants WHERE user_id=? AND role=? AND scope_type='source' AND scope_id=? AND active=1"
        if conn.execute(have, (uid, auth.TEAM, source_id)).fetchone():
            continue
        conn.execute(
            "INSERT INTO grants(user_id,org_id,role,scope_type,scope_id,active,granted_by,granted_at) "
            "VALUES(?,?,?,'source',?,1,?,?)",
            (uid, org_id, auth.TEAM, source_id, actor, time.time()),
        )
        storage.audit_put(conn, actor, "grant.source", source_id, "with Ravi Kumar")


def seed_records(storage, say, demo_data=True, pg_password_env="DPDP_DEMO_PG_PASSWORD", link="") -> dict:
    """The people, products, sources, records, requests and the document of the demo organisation, without a scan.
    link: the page with the notice, when the demo website runs."""
    from . import demo_company, vault
    from . import demo_data as loads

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
    write_repo(d / "learner-app", 3)
    write_api(d / "learner-api")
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
            (names[2], "repo", "demo:learner-app", {}, None, portal, "Dev Singh", "Platform engineering", ""),
            (names[3], "repo", "demo:learner-api", {}, None, portal, "Dev Singh", "Platform engineering", ""),
            (
                names[4],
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
                names[5],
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
    code = [sid for sid, src in zip(sources, SEEDED, strict=True) if src[0] in ("Learner app", "Learner API")]
    storage.share_systems(users["demo-eng"]["id"], sources, asha)  # Ravi repairs everything, Dev only the code
    storage.share_systems(users["demo-dev"]["id"], code, asha)
    say("Products: Learner portal, Training records · 6 sources")

    if demo_data:
        demo_company.load_register(actor, link=link)
        load_demo_data("policy", actor)
        demo_company.load_cases(actor)
    plan = demo_company.breach_plan()
    import hashlib

    storage.add_evidence(
        {
            "obligation_id": "B3",
            "kind": "document",
            "status": "submitted",  # it waits until somebody accepts it
            "title": DOCUMENT[0],
            "note": DOCUMENT[1],
            "checklist": [],
            "filename": "breach-plan-v2.txt",
            "media_type": "text/plain",
            "sha256": hashlib.sha256(plan).hexdigest(),
            "content": plan,
            "owner": "Head of Security",
            "expires_at": (date.today() + timedelta(days=365 - demo_company.EXERCISE)).isoformat(),
        },
        actor,
    )
    say(
        "Records: "
        + (
            "6 activities, 6 vendors, 1 notice in 2 versions, the policies, 2 requests, 1 breach exercise"
            if demo_data
            else "empty (press Load demo data on the Data register and on Policies)"
        )
        + " · breach plan document"
    )
    return {"sources": sources, "products": [portal, records], "secret": bool(secret), "db_path": db_path}


def seed(*, reset=False, website=True, pg_password_env="DPDP_DEMO_PG_PASSWORD", say=print, demo_data=True) -> dict:
    """Create the demo organisation with its systems, records and scans (demo mode only). The records come first, so that
    the scans compare with them. demo_data=False leaves the records empty."""
    os.environ.setdefault("DPDP_DEMO_SITE", "1")
    if reset:
        say(RESET)
        db_file = Path(os.environ.get("DPDP_DB", "data/dpdp-guard.db"))
        for part in ("", "-wal", "-shm"):  # what was just saved may still stand beside the file
            db_file.with_name(db_file.name + part).unlink(missing_ok=True)
    import importlib

    from . import app as app_mod
    from . import demo_company, storage

    storage = importlib.reload(storage)
    if storage.list_sources():
        say("The demo organisation already exists. Use --reset to start again.")
        return {"skipped": True}
    port, server = _port(), None
    if website:
        try:
            server = _serve_demo_site(port)
        except Exception:  # said below, where the website is scanned
            server = None
    link = notice_link() if server and server.started else ""
    made = seed_records(storage, say, demo_data=demo_data, pg_password_env=pg_password_env, link=link)
    site_before, site_after, repo_src, api_src, sqlite_src, _ = made["sources"]
    d, now, day, actor, db_path = data_dir(), time.time(), 86400, ACTOR, made["db_path"]

    # history: three real scans per demo source, back-dated, improving over time
    # the last scan saw version 2, and version 3 is there now: "Scan again" shows what was repaired since
    repo_v = {v: write_repo(d / f"history-learner-app-v{v}", v) for v in (1, 2)}
    shared = []  # the latest report of each kind is shared with viewers, read-only (a privacy officer's choice)
    for n, (v, ago) in enumerate(((1, 60), (1, 30), (2, 7))):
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
    for v in (1, 2):
        shutil.rmtree(repo_v[v], ignore_errors=True)
    for kind, ago in (("run", 30), ("rescan", 7)):
        _run(storage, app_mod, storage.get_source(api_src), kind, when=now - ago * day, repo=str(d / "learner-api"))
    say("Repository history: 3 scans of the learner app (60, 30 and 7 days ago), 2 of the Learner API")
    fixed = write_database(d / "academy-reporting-fixed.db", fixed=True)
    policy_in = {"retention_days": {"EMAIL": 1095, "NAME": 1095, "PHONE": 1095}, "consent_links": [CONSENT_LINK]}
    for n, (path, mode, ago) in enumerate(((db_path, "quick", 45), (db_path, "standard", 21), (fixed, "standard", 3))):
        if n == 2:  # between the second and the third scan, as it is in real work
            demo_company.give([demo_company.REPAIRED])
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
    write_database(db_path, fixed=True)  # what the last scan saw is what is there now
    say("Database history: 3 scans (quick, standard, after remediation)")
    if website:
        try:
            server = server or _serve_demo_site(port)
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
    given = demo_company.give(demo_company.WORK)
    say(f"Issues: {len(given)} given to Ravi and Dev, and one repair waits for Priya")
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
