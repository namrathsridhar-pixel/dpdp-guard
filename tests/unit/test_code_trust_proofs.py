"""Stage A1 follow-up: a control is shown as found only when all its parts are in the code (specs/14-trustworthy-checks.md, appendix 2).

For each control: real examples that must pass, look-alikes that must not, and a broken version of the real example
(the same code with the part that makes it work taken out). A keyword or a name alone never passes. Made-up code only.
"""

import pytest
from code_trust_helpers import APP, JS_APP, scan

FLASK = "from flask import Flask, request\nfrom flask_login import current_user\napp = Flask(__name__)\n"


def passes(files, rule, base=None):
    """("Found", evidence) when all parts of the control are in the code. Never "Passed": only a person can say it works."""
    r = scan(files, base={"app.py": APP} if base is None else base)
    check = r["checks"][rule]
    assert check["outcome"] != "Passed"
    return "Found" if check.get("found") else check["outcome"], check["evidence"]


# ---------------------------------------------------------------- consent records (CODE-CON-001)
CONSENT_MODEL = """from sqlalchemy import Column, Integer, String, DateTime
class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    purpose = Column(String)
    notice_version = Column(String)
    given_at = Column(DateTime)
    withdrawn_at = Column(DateTime)
"""
CONSENT_WRITE = """def record_consent(user, purpose):
    session.add(ConsentRecord(user_id=user.id, purpose=purpose, notice_version="v4", given_at=now()))
    session.commit()
"""
CONSENT_SQL = (
    "CREATE TABLE consents (\n  id serial primary key,\n  person_id int not null,\n  purpose text not null,\n"
    "  notice_version text not null,\n  consented_at timestamptz not null,\n  withdrawn_at timestamptz\n);\n"
)


@pytest.mark.parametrize(
    "files",
    [
        {"models.py": CONSENT_MODEL, "views.py": CONSENT_WRITE},
        {
            "db/schema.sql": CONSENT_SQL,
            "consent.py": 'def save(cur, p):\n    cur.execute("INSERT INTO consents (person_id, purpose, notice_version, consented_at) VALUES (%s,%s,%s,now())", p)\n',
        },
    ],
)
def test_a_consent_table_that_is_written_to_passes(files):
    got, ev = passes(files, "CODE-CON-001")
    assert got == "Found", ev
    assert "writes to it at" in ev[0] and ":" in ev[0]


@pytest.mark.parametrize(
    "files",
    [
        # look-alike: one yes/no field on the user
        {
            "models.py": "class User(Base):\n    id = Column(Integer)\n    email = Column(String)\n    consent = Column(Boolean)\n",
            "views.py": "def signup(email):\n    session.add(User(email=email, consent=True))\n",
        },
        # look-alike: a table of consent texts, not of people's consent
        {
            "models.py": "class ConsentText(Base):\n    id = Column(Integer)\n    locale = Column(String)\n    body = Column(String)\n",
            "views.py": "def add_text(t):\n    session.add(ConsentText(locale='hi', body=t))\n",
        },
        # broken: the real table, never written
        {"models.py": CONSENT_MODEL},
        # broken: written, but nothing records the withdrawal
        {"models.py": CONSENT_MODEL.replace("    withdrawn_at = Column(DateTime)\n", ""), "views.py": CONSENT_WRITE},
    ],
)
def test_consent_without_a_complete_written_record_does_not_pass(files):
    got, ev = passes(files, "CODE-CON-001")
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- rights routes (CODE-CON-002, CODE-DPR-001 to 004)
WITHDRAW = (
    FLASK
    + """@app.post("/consent/withdraw")
def withdraw():
    rec = ConsentRecord.query.filter_by(user_id=current_user.id).first()
    rec.withdrawn_at = utcnow()
    db.session.commit()
    return {"ok": True}
"""
)


@pytest.mark.parametrize(
    "rule,files,base",
    [
        ("CODE-CON-002", {"routes.py": WITHDRAW}, None),
        (
            "CODE-DPR-001",
            {
                "me.js": "app.get('/me/data', auth, async (req, res) => {\n  const rows = await db.query('SELECT * FROM users WHERE id = $1', [req.user.id]);\n  res.json(rows);\n});\n"
            },
            {"app.js": JS_APP},
        ),
        (
            "CODE-DPR-002",
            {
                "routes.py": FLASK
                + '@app.delete("/account")\ndef delete_account():\n    db.session.delete(current_user)\n    db.session.commit()\n    return "", 204\n'
            },
            None,
        ),
        (
            "CODE-DPR-003",
            {
                "routes.py": FLASK
                + '@app.post("/grievances")\ndef file_grievance():\n    g = Grievance(user_id=current_user.id, text=request.json["text"], status="open")\n    db.session.add(g)\n    db.session.commit()\n    return {"id": g.id}\n'
            },
            None,
        ),
        (
            "CODE-DPR-004",
            {
                "routes.py": FLASK
                + '@app.post("/me/nominee")\ndef set_nominee():\n    current_user.nominee_name = request.json["name"]\n    db.session.commit()\n    return {"ok": True}\n'
            },
            None,
        ),
    ],
)
def test_a_working_rights_route_passes(rule, files, base):
    got, ev = passes(files, rule, base)
    assert got == "Found", ev


@pytest.mark.parametrize(
    "rule,files",
    [
        # look-alikes
        (
            "CODE-CON-002",
            {
                "r.py": FLASK
                + '@app.post("/market-data/unsubscribe")\ndef u():\n    feed.stop()\n    return {"ok": True}\n'
            },
        ),
        (
            "CODE-DPR-001",
            {"r.py": FLASK + '@app.get("/admin/sales/export-data")\ndef e():\n    return {"rows": Sale.query.all()}\n'},
        ),
        (
            "CODE-DPR-002",
            {
                "r.py": FLASK
                + '@app.post("/coupons/deactivate")\ndef d():\n    c = Coupon.query.get(request.json["id"])\n    c.active = False\n    db.session.commit()\n    return {}\n'
            },
        ),
        ("CODE-DPR-003", {"r.py": FLASK + '@app.get("/reports/complaints-by-product")\ndef e():\n    return []\n'}),
        # broken versions of the real routes
        (
            "CODE-CON-002",
            {
                "routes.py": WITHDRAW.replace(
                    '    rec = ConsentRecord.query.filter_by(user_id=current_user.id).first()\n    rec.withdrawn_at = utcnow()\n    db.session.commit()\n    return {"ok": True}',
                    '    return "not implemented", 501',
                )
            },
        ),
        ("CODE-DPR-002", {"routes.py": FLASK + '@app.delete("/account")\ndef delete_account():\n    return "", 204\n'}),
    ],
)
def test_a_route_that_only_looks_right_does_not_pass(rule, files):
    got, ev = passes(files, rule)
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- scheduled deletion (CODE-RET-001)
PURGE = (
    "def purge_inactive_users():\n    db.execute(\"DELETE FROM users WHERE last_login < now() - interval '3 years'\")\n"
)
BEAT = 'app.conf.beat_schedule = {"purge": {"task": "tasks.purge_inactive_users", "schedule": crontab(hour=3)}}\n'


@pytest.mark.parametrize(
    "files",
    [
        {"tasks.py": "@app.task\n" + PURGE, "celery_app.py": BEAT},
        {
            "jobs.py": "import schedule\ndef purge_old_customers():\n    cutoff = now() - timedelta(days=1095)\n    Customer.objects.filter(closed_at__lt=cutoff).delete()\n\nschedule.every().day.do(purge_old_customers)\n"
        },
    ],
)
def test_a_scheduled_job_that_deletes_old_personal_data_passes(files):
    got, ev = passes(files, "CODE-RET-001")
    assert got == "Found", ev


@pytest.mark.parametrize(
    "files",
    [
        # look-alikes: old carts, and people deleted without any age rule
        {
            "jobs.py": "import schedule\ndef purge_carts():\n    db.execute(\"DELETE FROM cart_items WHERE created_at < now() - interval '30 days'\")\nschedule.every().day.do(purge_carts)\n"
        },
        {
            "jobs.py": "import schedule\ndef purge_test_users():\n    db.execute(\"DELETE FROM users WHERE email LIKE '%@test.example'\")\nschedule.every().day.do(purge_test_users)\n"
        },
        # broken: the real job, but nothing runs it
        {"tasks.py": "@app.task\n" + PURGE},
    ],
)
def test_deletion_that_is_not_a_scheduled_age_rule_on_personal_data_does_not_pass(files):
    got, ev = passes(files, "CODE-RET-001")
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- encryption of sensitive fields (CODE-SEC-005)
@pytest.mark.parametrize(
    "files",
    [
        {
            "store.py": "from cryptography.fernet import Fernet\nf = Fernet(KEY)\ndef store(aadhaar_number):\n    return save(f.encrypt(aadhaar_number.encode()))\n"
        },
        {
            "models.py": "from sqlalchemy_utils import StringEncryptedType\nclass Customer(Base):\n    id = Column(Integer)\n    aadhaar_number = Column(StringEncryptedType(String, KEY))\n"
        },
    ],
)
def test_encryption_applied_to_the_sensitive_field_passes(files):
    got, ev = passes(files, "CODE-SEC-005")
    assert got == "Found", ev


@pytest.mark.parametrize(
    "files",
    [
        # look-alikes: bcrypt for passwords only; encryption of a field that is not sensitive
        {
            "u.py": "import bcrypt\ndef setpw(password):\n    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())\n"
        },
        {
            "u.py": "from cryptography.fernet import Fernet\nf = Fernet(KEY)\ndef keep(email):\n    return save(f.encrypt(email.encode()))\n"
        },
        # broken: a helper named encrypt that returns its input unchanged; and a plain hash, which is not encryption
        {
            "crypto.py": "def encrypt(value):\n    return value\n",
            "store.py": "def store(aadhaar_number):\n    return save(encrypt(aadhaar_number))\n",
        },
        {
            "store.py": "import hashlib\ndef store(aadhaar_number):\n    return save(hashlib.sha256(aadhaar_number.encode()).hexdigest())\n"
        },
    ],
)
def test_encryption_that_does_not_cover_the_sensitive_field_does_not_pass(files):
    got, ev = passes(files, "CODE-SEC-005")
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- audit of access to personal data (CODE-SEC-006)
VIEW = (
    FLASK
    + """@app.get("/customers/<cid>")
def view_customer(cid):
    c = Customer.query.get(cid)
    AuditLog.create(actor=current_user.id, action="view", record=cid)
    return {"email": c.email, "phone": c.phone_number}
"""
)


@pytest.mark.parametrize(
    "files",
    [
        {"views.py": VIEW},
        {
            "models.py": "from auditlog.registry import auditlog\nclass Customer(models.Model):\n    email = models.EmailField()\n    phone_number = models.CharField(max_length=15)\nauditlog.register(Customer)\n"
        },
    ],
)
def test_an_audit_record_written_where_personal_data_is_read_passes(files):
    got, ev = passes(files, "CODE-SEC-006")
    assert got == "Found", ev


@pytest.mark.parametrize(
    "files",
    [
        # look-alikes: a list named access_log; an audit write that has nothing to do with personal data
        {"audit.py": "access_log = []\n"},
        {"health.py": "def health():\n    audit.log('ping')\n    return 'ok'\n"},
        # broken: the audit helper does nothing
        {
            "audit.py": "def write_audit(event):\n    pass\n",
            "views.py": VIEW.replace("AuditLog.create(", "write_audit("),
        },
    ],
)
def test_an_audit_that_proves_nothing_does_not_pass(files):
    got, ev = passes(files, "CODE-SEC-006")
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- age gate with a parent's consent (CODE-CHD-001)
@pytest.mark.parametrize(
    "files",
    [
        {
            "signup.py": "def register(child_name, date_of_birth, guardian_email):\n    age = years_since(date_of_birth)\n    if age < 18:\n        require_parental_consent(guardian_email)\n    return store(child_name)\n"
        },
        {
            "signup.js": "function signup(dob, guardianEmail, childName) {\n  if (ageFrom(dob) < 18) {\n    return requestGuardianConsent(guardianEmail);\n  }\n  return save(childName);\n}\n"
        },
    ],
)
def test_an_age_check_that_asks_for_a_parents_consent_passes(files):
    base = {"app.js": JS_APP} if next(iter(files)).endswith(".js") else None
    got, ev = passes(files, "CODE-CHD-001", base)
    assert got == "Found", ev


@pytest.mark.parametrize(
    "files",
    [
        # look-alikes: an "18+" label; a constant and a consent field that are never used together
        {"k.py": 'LABEL = "18+ only"\ndef reg(child_name, guardian_name): return store(child_name)\n'},
        {
            "k.py": "MIN_AGE = 18\nclass Child(Base):\n    child_name = Column(String)\n    parental_consent = Column(Boolean)\n"
        },
        # broken: the age is checked but nothing asks a parent; and the age used is not the DPDP one (under 18)
        {
            "signup.py": "def register(child_name, date_of_birth, guardian_email):\n    age = years_since(date_of_birth)\n    if age < 18:\n        pass\n    return store(child_name)\n"
        },
        {
            "signup.py": "def register(child_name, date_of_birth, guardian_email):\n    age = years_since(date_of_birth)\n    if age < 13:\n        require_parental_consent(guardian_email)\n    return store(child_name)\n"
        },
    ],
)
def test_an_age_gate_without_a_parents_consent_for_under_18s_does_not_pass(files):
    got, ev = passes(files, "CODE-CHD-001")
    assert got == "Needs Review", ev


# ---------------------------------------------------------------- harder look-alikes found while building the proofs
@pytest.mark.parametrize(
    "rule,files,base",
    [
        # a response field or a dictionary is not a stored record
        (
            "CODE-CON-002",
            {
                "w.js": "app.post('/consent/withdraw', (req, res) => { res.statusCode = 200; res.json({ id: req.user.id }); });\n"
            },
            {"app.js": JS_APP},
        ),
        (
            "CODE-CON-002",
            {
                "r.py": FLASK
                + '@app.post("/consent/withdraw")\ndef w():\n    prefs = {"user": current_user.id}\n    prefs.update({"consent": False})\n    return prefs\n'
            },
            None,
        ),
        # reading a setting is not reading the person's data
        (
            "CODE-DPR-001",
            {
                "r.py": FLASK
                + '@app.get("/my-data")\ndef d():\n    log(current_user.id)\n    cfg = settings.get("x")\n    return "ok"\n'
            },
            None,
        ),
        # sessions are not a table about people; an id rule is not an age rule
        (
            "CODE-RET-001",
            {
                "jobs.py": 'import schedule\ndef purge_sessions():\n    db.execute("DELETE FROM user_sessions WHERE expires_at < now()")\nschedule.every().day.do(purge_sessions)\n'
            },
            None,
        ),
        (
            "CODE-RET-001",
            {
                "jobs.py": 'import schedule\ndef purge_users():\n    started = now()\n    db.execute("DELETE FROM users WHERE id < 100")\nschedule.every().day.do(purge_users)\n'
            },
            None,
        ),
        # the word encrypt in a comment on a column; a decryption
        (
            "CODE-SEC-005",
            {
                "models.py": "class Customer(Base):\n    id = Column(Integer)\n    aadhaar_number = Column(String, comment='stored unencrypted')\n"
            },
            None,
        ),
        ("CODE-SEC-005", {"s.py": "def show(aadhaar_number):\n    return kms.decrypt(aadhaar_number)\n"}, None),
        # an audit call or a parent's consent written only inside a string
        ("CODE-SEC-006", {"v.py": 'def v(user):\n    print("call audit(x) later", user.email)\n'}, None),
        (
            "CODE-CHD-001",
            {
                "s.py": 'def register(child_name, date_of_birth):\n    age = years_since(date_of_birth)\n    if age < 18:\n        raise ValueError("parental consent required")\n    return store(child_name)\n'
            },
            None,
        ),
    ],
)
def test_harder_look_alikes_do_not_pass(rule, files, base):
    got, ev = passes(files, rule, base)
    assert got == "Needs Review", ev


def test_express_me_returning_the_signed_in_person_passes():
    got, ev = passes(
        {"me.js": "app.get('/me', auth, (req, res) => res.json(req.user));\n"}, "CODE-DPR-001", {"app.js": JS_APP}
    )
    assert got == "Found", ev


@pytest.mark.parametrize(
    "rule,files",
    [
        # seed data in a .sql file is not the application writing consent records
        (
            "CODE-CON-001",
            {
                "db/schema.sql": CONSENT_SQL
                + "INSERT INTO consents (person_id, purpose, notice_version, consented_at) VALUES (1, 'x', 'v1', now());\n"
            },
        ),
        # an in-memory list named audit_log is not an audit record
        (
            "CODE-SEC-006",
            {"v.py": "audit_log = []\ndef view(user):\n    audit_log.append(user.email)\n    return user.email\n"},
        ),
    ],
)
def test_seed_data_and_lists_named_like_controls_do_not_pass(rule, files):
    got, ev = passes(files, rule)
    assert got == "Needs Review", ev
