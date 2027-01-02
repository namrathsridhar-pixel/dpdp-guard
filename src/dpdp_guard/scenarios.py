"""Demo scenarios: one organisation that handles personal data well (positive) and one that does not (negative).

Each scenario is a complete, consistent set: a SQLite database of about 340,000 synthetic rows, and the records of
scenario_records.py: activities, vendors, a notice and the facts of the policies. Loading a scenario replaces the register and
the policies with its own, registers its database as a saved source and (optionally) starts a database scan, so the result can be seen live:

    positive  every type found is declared, identifiers are tokenised or hashed, nothing is kept past its retention
              period, nothing is used after consent was withdrawn, processors are under contract  -> checks pass
    negative  readable card numbers, Aadhaar and phone numbers (also in logs), PAN and bank accounts, a UPI ID inside
              JSON, scanned IDs, names typed into support tickets, an OTP column, rows past retention,
              messages queued after withdrawal, a child flag with no parental consent, undeclared data, a vendor
              with no contract and a purpose without a notice version                                  -> checks fail

Everything is fictional: names are "Learner 123", emails use example.in, numbers are generated to have a valid format
and checksum but belong to nobody. Demo mode only.
"""

from __future__ import annotations

import json
import random
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path

ROWS = {"learners": 120_000, "consent_records": 120_000, "notification_queue": 40_000, "payments": 30_000}
ROWS["app_logs"] = 30_000
ROWS |= {"kyc_records": 3_000, "enrolment_requests": 3_000, "support_tickets": 2_000}
DATA_VERSION = 3  # raise when the tables change, so a database built by an earlier version is built again
SCENARIOS = {
    "positive": {
        "label": "Positive: well-protected organisation",
        "source": "Learner records (without problems)",
        "summary": "Everything declared and protected. The database checks should pass.",
    },
    "negative": {
        "label": "Negative: organisation with gaps",
        "source": "Learner records (with problems)",
        "summary": "Full numbers, overdue rows, use after withdrawal and policy gaps. The checks should fail.",
    },
}
PURPOSE = "Course updates"
CONSENT_LINK = {
    "consent_table": "consent_records",
    "subject": "learner_id",
    "withdrawn_at": "withdrawn_at",
    "processing_table": "notification_queue",
    "processing_time": "scheduled_at",
    "purpose": "purpose",
}
TODAY = date(2026, 12, 1)  # fixed, so the data (and its results) are the same every time


# ---------------------------------------------------------------- valid-format, fictional identifiers
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def aadhaar_like(rng: random.Random) -> str:
    """12 digits with a valid Verhoeff check digit (the format UIDAI uses). Generated, so it is nobody's number."""
    body = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(10))
    c = 0
    for i, ch in enumerate(reversed(body)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    n = body + str(_INV[c])
    return f"{n[:4]} {n[4:8]} {n[8:]}"


def card_like(rng: random.Random) -> str:
    """A 16-digit number in the 4111 test range with a valid Luhn digit: a test card, not a real one."""
    digits = [4, 1, 1, 1] + [rng.randint(0, 9) for _ in range(11)]
    total = 0
    for i, d in enumerate(reversed(digits)):
        d = d * 2 if i % 2 == 0 else d
        total += d - 9 if d > 9 else d
    digits.append((10 - total % 10) % 10)
    s = "".join(map(str, digits))
    return f"{s[:4]} {s[4:8]} {s[8:12]} {s[12:]}"


def mobile_like(rng: random.Random) -> str:
    """A 10-digit number in the Indian mobile format; random digits, so it reaches nobody in particular."""
    while True:
        n = str(rng.choice((7, 8, 9))) + "".join(str(rng.randint(0, 9)) for _ in range(9))
        if len(set(n)) > 3:
            return n


def pan_like(rng: random.Random) -> str:
    """A PAN-shaped value for an individual (fourth letter P); random letters and digits, so it is nobody's."""
    a = lambda n: "".join(rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(n))
    return f"{a(3)}P{a(1)}{rng.randint(1000, 9999)}{a(1)}"


# ---------------------------------------------------------------- databases
def write_database(path: Path, scenario: str, seed: int = 2026) -> Path:
    """Build the scenario database (about 340,000 rows). Fictional values only."""
    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    good = scenario == "positive"
    rng = random.Random(seed + (0 if good else 1))
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    c = sqlite3.connect(tmp)
    c.execute("PRAGMA journal_mode=OFF")
    c.execute("PRAGMA synchronous=OFF")
    if good:
        c.executescript("""
        CREATE TABLE learners (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, mobile_hash TEXT,
            aadhaar_vault_token TEXT, city TEXT, created_at DATE, last_active_at DATE);
        CREATE TABLE payments (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), amount_paise INTEGER,
            card_token TEXT, card_last4 TEXT, created_at DATE);
        CREATE TABLE kyc_records (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), pan_token TEXT,
            bank_account_token TEXT, created_at DATE);
        """)
    else:
        c.executescript("""
        CREATE TABLE learners (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, mobile TEXT, aadhaar_number TEXT,
            date_of_birth DATE, is_minor_user INTEGER, city TEXT, created_at DATE, last_active_at DATE);
        CREATE TABLE payments (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), amount_paise INTEGER,
            card_number TEXT, created_at DATE);
        CREATE TABLE legacy_contacts (id INTEGER PRIMARY KEY, learner_id INTEGER, email TEXT, phone TEXT);
        CREATE TABLE kyc_records (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), pan_number TEXT,
            bank_account_no TEXT, ifsc_code TEXT, id_scan BLOB, created_at DATE);
        CREATE TABLE otp_verification (id INTEGER PRIMARY KEY, learner_id INTEGER, otp TEXT, updated_at DATE);
        """)
    c.executescript("""
    CREATE TABLE consent_records (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), purpose TEXT,
        decision TEXT, recorded_at DATE, withdrawn_at DATE);
    CREATE TABLE notification_queue (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), purpose TEXT,
        scheduled_at DATE, status TEXT);
    CREATE TABLE enrolment_requests (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), payload TEXT,
        created_at DATE);
    CREATE TABLE support_tickets (id INTEGER PRIMARY KEY, learner_id INTEGER REFERENCES learners(id), topic TEXT,
        description TEXT, created_at DATE);
    CREATE TABLE app_logs (id INTEGER PRIMARY KEY, created_at DATE, level TEXT, message TEXT);
    """)
    cities = ("Bengaluru", "Pune", "Jaipur", "Kochi", "Lucknow", "Bhopal", "Guwahati", "Indore")
    n = ROWS["learners"]
    withdrawn = {}
    learners, consents = [], []
    for i in range(1, n + 1):
        # positive: everyone active within the last 2 years; negative: 1 in 4 inactive for 4 to 6 years
        old = (not good) and i % 4 == 0
        active = TODAY - timedelta(days=rng.randint(1460, 2190) if old else rng.randint(1, 700))
        created = active - timedelta(days=rng.randint(0, 300))
        if good:
            learners.append(
                (
                    i,
                    f"Learner {i}",
                    f"learner{i}@example.in",
                    f"{rng.getrandbits(256):064x}",
                    f"tok_{rng.getrandbits(96):024x}",
                    rng.choice(cities),
                    created.isoformat(),
                    active.isoformat(),
                )
            )
        else:
            dob = TODAY - timedelta(days=rng.randint(14 * 365, 60 * 365))
            learners.append(
                (
                    i,
                    f"Learner {i}",
                    f"learner{i}@example.in",
                    mobile_like(rng),
                    aadhaar_like(rng) if i % 3 == 0 else "",
                    dob.isoformat(),
                    1 if (TODAY - dob).days < 18 * 365 else 0,
                    rng.choice(cities),
                    created.isoformat(),
                    active.isoformat(),
                )
            )
        w = None
        if i % 9 == 0:
            w = (TODAY - timedelta(days=rng.randint(30, 400))).isoformat()
            withdrawn[i] = w
        consents.append((i, i, PURPOSE, "Withdrawn" if w else "Granted", created.isoformat(), w))
    ph = ",".join("?" * len(learners[0]))
    c.executemany(f"INSERT INTO learners VALUES ({ph})", learners)
    c.executemany("INSERT INTO consent_records VALUES (?,?,?,?,?,?)", consents)
    queue = []
    for k in range(1, ROWS["notification_queue"] + 1):
        lid = rng.randint(1, n)
        if lid in withdrawn:
            w = date.fromisoformat(withdrawn[lid])
            if good:  # stopped at withdrawal: earlier messages only, or cancelled
                queue.append((k, lid, PURPOSE, (w - timedelta(days=rng.randint(1, 60))).isoformat(), "Sent"))
            else:  # still queued after the person withdrew
                queue.append((k, lid, PURPOSE, (w + timedelta(days=rng.randint(1, 60))).isoformat(), "Queued"))
        else:
            queue.append((k, lid, PURPOSE, (TODAY - timedelta(days=rng.randint(0, 90))).isoformat(), "Sent"))
    c.executemany("INSERT INTO notification_queue VALUES (?,?,?,?,?)", queue)
    pays = []
    for k in range(1, ROWS["payments"] + 1):
        lid = rng.randint(1, n)
        when = (TODAY - timedelta(days=rng.randint(1, 600))).isoformat()
        if good:
            pays.append(
                (
                    k,
                    lid,
                    rng.randint(50_000, 900_000),
                    f"tok_{rng.getrandbits(96):024x}",
                    f"{rng.randint(0, 9999):04d}",
                    when,
                )
            )
        else:
            pays.append((k, lid, rng.randint(50_000, 900_000), card_like(rng), when))
    ph = "?,?,?,?,?,?" if good else "?,?,?,?,?"
    c.executemany(f"INSERT INTO payments VALUES ({ph})", pays)
    logs = []
    for k in range(1, ROWS["app_logs"] + 1):
        lid = rng.randint(1, n)
        when = (TODAY - timedelta(days=rng.randint(0, 300))).isoformat()
        if good or k % 6:
            msg = rng.choice(
                (f"Learner {lid} signed in", f"Course page viewed by learner {lid}", "Nightly job finished")
            )
        else:
            msg = rng.choice((f"OTP sent to {mobile_like(rng)}", f"Payment failed for card {card_like(rng)}"))
        logs.append((k, when, "INFO", msg))
    c.executemany("INSERT INTO app_logs VALUES (?,?,?,?)", logs)
    day = lambda: (TODAY - timedelta(days=rng.randint(1, 600))).isoformat()
    token = lambda: f"tok_{rng.getrandbits(96):024x}"
    ids = [rng.randint(1, n) for _ in range(ROWS["kyc_records"])]
    if good:
        kyc = [(k, lid, token(), token(), day()) for k, lid in enumerate(ids, 1)]
    else:  # PAN and bank account readable, and a picture of the ID (first bytes of a JPEG file, no picture inside)
        scan = b"\xff\xd8\xff\xe0" + bytes(28)
        kyc = [
            (
                k,
                lid,
                pan_like(rng),
                f"{rng.randint(10**11, 10**12 - 1)}",
                f"HDFC0{rng.randint(1000, 999999):06d}",
                scan,
                day(),
            )
            for k, lid in enumerate(ids, 1)
        ]
    c.executemany(f"INSERT INTO kyc_records VALUES ({','.join('?' * len(kyc[0]))})", kyc)
    asks = []
    for k in range(1, ROWS["enrolment_requests"] + 1):
        doc: dict = {"course": rng.choice(("Data basics", "Web design", "Accounting")), "mode": "online"}
        if not good:  # personal data hidden inside a JSON column
            doc["profile"] = {"contact": {"phone": mobile_like(rng)}, "refund": {"upi_id": f"learner{k}@okhdfcbank"}}
        asks.append((k, rng.randint(1, n), json.dumps(doc), day()))
    c.executemany("INSERT INTO enrolment_requests VALUES (?,?,?,?)", asks)
    names = ("Priya Sharma", "Rahul Verma", "Sunita Reddy", "Arjun Nair")
    tickets = []
    for k in range(1, ROWS["support_tickets"] + 1):
        text = rng.choice(
            ("The video stops after two minutes", "Certificate download is slow", "Quiz page shows an error")
        )
        if not good and k % 3 == 0:  # a name typed into free text: only a person can confirm it
            text = f"My name is {rng.choice(names)} and {text[0].lower()}{text[1:]}"
        tickets.append((k, k, "Help", text, day()))
    c.executemany("INSERT INTO support_tickets VALUES (?,?,?,?,?)", tickets)
    if not good:
        c.executemany(
            "INSERT INTO legacy_contacts VALUES (?,?,?,?)",
            [(k, k, f"old{k}@example.in", mobile_like(rng)) for k in range(1, 5001)],
        )
        c.executemany(
            "INSERT INTO otp_verification VALUES (?,?,?,?)",
            [(k, k, f"{rng.randint(0, 999999):06d}", TODAY.isoformat()) for k in range(1, 5001)],
        )
    c.execute(f"PRAGMA user_version={DATA_VERSION}")
    c.commit()
    c.close()
    tmp.replace(path)
    return path


def rows_in(path: Path) -> int:
    con = sqlite3.connect(path)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return sum(con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables)
    finally:
        con.close()


# ---------------------------------------------------------------- register and policy, in the older form
# Nothing loads this any more: scenario_records.py has the same story in activities, vendors, a notice and facts. An app that was
# updated can still hold it, and "Remove demo data" knows it by these words.
_KEYS = ("category", "purpose", "basis", "retention", "shared_with", "collected_at")
REGISTER = {
    "positive": [
        ("NAME", "Learner account and certificates", "Consent (s.6)", "3 years", "CloudHost India", "Sign-up form"),
        (
            "EMAIL",
            "Course updates and sign-in",
            "Consent (s.6)",
            "3 years",
            "CloudHost India, MailRelay",
            "Sign-up form",
        ),
        ("PHONE", "Sign-in codes (stored hashed)", "Consent (s.6)", "3 years", "SMS Gateway Co", "Sign-up form"),
        ("AADHAAR", "Identity check (vault reference key only)", "Legal obligation (s.7)", "3 years", "", "KYC step"),
        ("ADDRESS", "Nearest training centre (city only)", "Consent (s.6)", "3 years", "", "Sign-up form"),
        (
            "CARD",
            "Course fee payments (gateway token only)",
            "Consent (s.6)",
            "3 years",
            "Payments Partner",
            "Checkout",
        ),
        ("PAN", "Fee receipts for tax (token only)", "Legal obligation (s.7)", "3 years", "", "KYC step"),
        ("BANK", "Refunds (token only)", "Consent (s.6)", "3 years", "Payments Partner", "KYC step"),
    ],
    "negative": [
        ("NAME", "Learner account and certificates", "Consent (s.6)", "3 years", "CloudHost India", "Sign-up form"),
        (
            "EMAIL",
            "Course updates and sign-in",
            "Consent (s.6)",
            "3 years",
            "CloudHost India, MailRelay",
            "Sign-up form",
        ),
        ("PHONE", "Sign-in codes and reminders", "Consent (s.6)", "3 years", "SMS Gateway Co", "Sign-up form"),
        ("ADDRESS", "Nearest training centre", "Consent (s.6)", "3 years", "", "Sign-up form"),
        ("DOB", "Eligibility for courses", "Consent (s.6)", "3 years", "", "Sign-up form"),
        # Aadhaar, PAN, bank account, UPI, payment card and child data are held but not declared: REG-001 shows them
    ],
}
_PROCESSORS_OK = [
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
        "country": "India",
        "contract": "Signed",
        "expires": "2027-09-30",
        "categories": "Email, Name",
    },
    {
        "name": "SMS Gateway Co",
        "service": "Sign-in codes",
        "country": "India",
        "contract": "Signed",
        "expires": "2028-06-30",
        "categories": "Phone",
    },
    {
        "name": "Payments Partner",
        "service": "Card payments (tokenised)",
        "country": "India",
        "contract": "Signed",
        "expires": "2029-01-31",
        "categories": "Payment card token",
    },
]
POLICY = {
    "positive": {
        "contacts": {
            "dpo_name": "Priya Menon",
            "dpo_email": "dpo@example.in",
            "grievance_email": "grievance@example.in",
            "grievance_url": "https://example.in/grievance",
            "response_days": 30,
        },
        "breach": {
            "owner": "Head of Security",
            "board_report_hours": 72,
            "plan": "Breach response plan v3",
            "tested": "2026-10-15",
        },
        "processors": _PROCESSORS_OK,
        "purposes": [
            {"purpose": "Course updates", "notice_version": "v4 (Nov 2026)", "optional": False},
            {"purpose": "Optional course recommendations", "notice_version": "v4 (Nov 2026)", "optional": True},
        ],
    },
    "negative": {
        "contacts": {
            "dpo_name": "Priya Menon",
            "dpo_email": "dpo@example.in",
            "grievance_email": "grievance@example.in",
            "grievance_url": "https://example.in/grievance",
            "response_days": 120,
        },
        "breach": {"owner": "", "board_report_hours": 96, "plan": "", "tested": ""},
        "processors": _PROCESSORS_OK[:3]
        + [
            {
                "name": "HelpDesk Cloud",
                "service": "Support tickets",
                "country": "United States",
                "contract": "No contract",
                "expires": "",
                "categories": "Name, Email, Phone",
            }
        ],
        "purposes": [
            {"purpose": "Course updates", "notice_version": "v2 (2024)", "optional": False},
            {"purpose": "Partner offers", "notice_version": "", "optional": True},
        ],
    },
}


# v5 questionnaire answers: the positive organisation answers every duty Yes; the negative one has the gaps a
# compliance officer would really report (they match what its database shows: readable identifiers, overdue rows,
# messages after withdrawal).
_PROFILE = {
    "sectors": ["education"],
    "people": ["customers", "employees"],
    **dict.fromkeys(("body", "benefits", "is_manager", "manager", "exempt"), "no"),
}
_YES = {
    "notice": [
        "before_consent",
        "standalone",
        "itemised",
        "withdraw_link",
        "rights_link",
        "board",
        "languages",
        "earlier_consent",
    ],
    "consent": [
        "affirmative",
        "necessary_only",
        "clear_request",
        "easy_withdrawal",
        "stop_on_withdrawal",
        "legitimate_use",
        "records",
        "no_waiver",
        "stop_on_objection",
    ],
    "rights": ["means_published", "access", "correction_erasure", "nomination"],
    "security": [
        "encryption",
        "access_control",
        "monitoring",
        "continuity",
        "logs_one_year",
        "measures",
        "government_requests",
        "accuracy",
    ],
    "retention": ["erase_when_done", "processors_erase", "keep_logs", "erase_after_minimum"],
    "vendor_terms": [
        "uses_vendors",
        "contract_safeguards",
        "transfers_checked",
        "foreign_state_orders",
        "sector_transfer_rules",
    ],
}
_GAPS = {  # negative scenario: anything not listed is Yes
    "notice": {"languages": "No", "earlier_consent": "Not sure"},
    "consent": {"easy_withdrawal": "No", "stop_on_withdrawal": "No", "records": "Not sure"},
    "rights": {"nomination": "No"},
    "security": {"encryption": "No", "logs_one_year": "Not sure"},
    "retention": {"erase_when_done": "No", "processors_erase": "Not sure", "erase_after_minimum": "No"},
    "vendor_terms": {"contract_safeguards": "No", "transfers_checked": "No"},
}
for _name in ("positive", "negative"):
    _p = POLICY[_name]
    # the unprepared organisation does not know whether the Government has named it
    _p["profile"] = {**_PROFILE, "name": "Vidya Online Academy"}
    _p["profile"] |= {"sdf": "no", "abroad": "no"} if _name == "positive" else {"sdf": "unsure", "abroad": "yes"}
    for _sec, _ids in _YES.items():
        _p[_sec] = {q: (_GAPS.get(_sec, {}).get(q, "Yes") if _name == "negative" else "Yes") for q in _ids}
    # the prepared organisation never keeps a readable or hashed PAN; the other one stays with the defaults
    _p["protection"] = {"stricter": "Yes", "tier_PAN": "A"} if _name == "positive" else {"stricter": "No"}
    _p["rights"]["id_check"] = "One-time code to the registered email or phone"
    _p["contacts"].update({"published": "Yes", "in_responses": "Yes" if _name == "positive" else "No"})
    _p["breach"].update(
        {"board_without_delay": "Yes", "notify_principals": "Yes" if _name == "positive" else "Not sure"}
    )


def register_rows(scenario: str) -> list[dict]:
    return [dict(zip(_KEYS, row, strict=True)) for row in REGISTER[scenario]]


def db_file(scenario: str) -> Path:
    from .demo import data_dir

    return data_dir() / f"scenario-{scenario}.db"


def _version(path: Path) -> int:
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError:
        return -1
    finally:
        con.close()


def ensure_database(scenario: str) -> Path:
    """The scenario database, built on first use (about 340,000 rows; a few seconds)."""
    path = db_file(scenario)
    if not path.exists() or _version(path) != DATA_VERSION:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_database(path, scenario)
    return path


def load(scenario: str, actor: str, org_id: str = "default") -> dict:
    """Replace the data register and the policies with the scenario's (scenario_records.py), and save its database as a source.
    The audit log and the histories record it as any other change, and demo_data keeps what stood there before."""
    from . import demo, demo_company, demo_data, scenario_records, storage

    if scenario not in SCENARIOS:
        raise ValueError(scenario)
    t0 = time.monotonic()
    path = ensure_database(scenario)
    name = SCENARIOS[scenario]["source"]
    target = f"sqlite:///{path.name}"  # matched by its database file, so a renamed source is updated, not duplicated
    settings = {
        "db_kind": "sqlite",
        "database": path.name,
        "host": "",
        "port": "",
        "user": "",
        "consent_links": [CONSENT_LINK],
    }
    others = {f"sqlite:///{db_file(s).name}" for s in SCENARIOS if s != scenario}
    link = scenario_records.notice_page() if scenario == "positive" else ""
    with storage.together() as conn:  # all of it, or nothing
        have = storage.as_it_stands(conn, "sources", org_id)
        old = next((s for s in have if s["target"] == target), None)
        sid = demo_data.put_source(conn, name, target, settings, actor, None, org_id, old)
        demo.give_to_team(conn, sid, actor, org_id)
        done = scenario_records.put(conn, scenario, sid, actor, org_id, link=link)
        for src in have:  # one scenario at a time: the other one's database is switched off
            if src["target"] in others and src["enabled"]:
                storage.source_switch(conn, src["id"], False, actor, org_id)
        said = f"{done['added']} records, policies, source {name}"
        storage.audit_put(conn, actor, "demo.scenario", scenario, said)
    demo_company.read_notices(done["read"], org_id)
    return {"source_id": sid, "rows": rows_in(path), "seconds": round(time.monotonic() - t0, 1)}
