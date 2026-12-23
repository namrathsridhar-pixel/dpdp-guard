"""A control in the code is never "Passed": reading code shows that it exists, not that it works. These broken controls were
written after the rules, by someone who had not built them; 31 of 34 passed at first. Made-up code only."""

import pytest
from code_trust_helpers import APP, scan

CHILD = APP.replace('request.json["email"];', 'request.json["email"]; child_name = request.json["child_name"];')
F = "from flask import Flask, request, abort\nfrom flask_login import current_user\napp = Flask(__name__)\n"
M = """from sqlalchemy import Column, Integer, String, DateTime
class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    purpose = Column(String)
    notice_version = Column(String)
    given_at = Column(DateTime)
    withdrawn_at = Column(DateTime)
"""
E = "from cryptography.fernet import Fernet\nf = Fernet(KEY)\n"


def route(m, p, body):
    return {"r.py": F + f'@app.{m}("{p}")\ndef h():\n' + "".join(f"    {l}\n" for l in body.split("\n"))}


# (name, rule, files): the control is broken, missing its point or something else
BROKEN = [
    (
        "write only in a log text",
        "CODE-CON-001",
        {"m.py": M, "w.py": "def x(e):\n    logger.error('INSERT INTO consent_records failed: %s', e)\n"},
    ),
    (
        "write only in a migration's seed",
        "CODE-CON-001",
        {
            "m.py": M,
            "migrations/0002_seed.py": "def upgrade():\n    op.execute(\"INSERT INTO consent_records (user_id, purpose) VALUES (1, 'demo')\")\n",
        },
    ),
    (
        "written without purpose, notice or time",
        "CODE-CON-001",
        {"m.py": M, "w.py": "def x(u):\n    session.add(ConsentRecord(user_id=u.id))\n    session.commit()\n"},
    ),
    (
        "withdraw route gives consent again",
        "CODE-CON-002",
        route(
            "post",
            "/consent/withdraw",
            "current_user.marketing_consent = True\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "unsubscribe only updates last_seen",
        "CODE-CON-002",
        route("post", "/unsubscribe", "current_user.last_seen = utcnow()\ndb.session.commit()\nreturn {'ok': True}"),
    ),
    (
        "withdraw reads consent, writes a counter",
        "CODE-CON-002",
        route(
            "post",
            "/consent/withdraw",
            "c = current_user.consent\nStats.create(name='withdraw_clicks')\nreturn {'ok': True}",
        ),
    ),
    (
        "my data returns products",
        "CODE-DPR-001",
        route(
            "get",
            "/me/data",
            "if not current_user.is_authenticated:\n    abort(401)\nreturn {'rows': Product.query.all()}",
        ),
    ),
    (
        "my data reads settings row",
        "CODE-DPR-001",
        route("get", "/me/export", "u = current_user.id\nreturn {'v': db.session.query(AppVersion).first()}"),
    ),
    (
        "delete account only logs out",
        "CODE-DPR-002",
        route("delete", "/account", "current_user.last_logout = utcnow()\ndb.session.commit()\nreturn '', 204"),
    ),
    (
        "delete account: unreachable code",
        "CODE-DPR-002",
        route(
            "delete",
            "/account",
            "return 'Please contact support', 200\ndb.session.delete(current_user)\ndb.session.commit()",
        ),
    ),
    (
        "delete account always refused",
        "CODE-DPR-002",
        route("delete", "/account", "abort(403)\ndb.session.delete(current_user)\ndb.session.commit()"),
    ),
    (
        "delete account removes the basket",
        "CODE-DPR-002",
        route("delete", "/account", "db.session.delete(current_user.basket)\ndb.session.commit()\nreturn '', 204"),
    ),
    (
        "complaint route stores a rate limit only",
        "CODE-DPR-003",
        route("post", "/grievances", "RateLimit.create(ip=request.remote_addr)\nreturn {'ok': True}"),
    ),
    (
        "complaint route stores a page view",
        "CODE-DPR-003",
        route(
            "post",
            "/complaints",
            "db.session.add(PageView(path='/complaints'))\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "nominate a colleague for an award",
        "CODE-DPR-004",
        route(
            "post",
            "/nominate",
            "db.session.add(AwardVote(user_id=current_user.id, employee=request.json['employee']))\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "erasure with no age: before now",
        "CODE-RET-001",
        {
            "j.py": "@celery.task\ndef purge_users():\n    User.objects.filter(created_at__lt=now()).delete()\n",
            "s.py": "app.conf.beat_schedule = {'p': {'task': 'j.purge_users', 'schedule': 60}}\n",
        },
    ),
    (
        "another job of the same name runs",
        "CODE-RET-001",
        {
            "a/tmpfiles.py": "def cleanup():\n    os.remove('/tmp/x')\n\nschedule.every().day.do(cleanup)\n",
            "b/admin.py": "def cleanup():\n    User.objects.filter(last_login__lt=now() - timedelta(days=900)).delete()\n",
        },
    ),
    (
        "schedule is commented out in config",
        "CODE-RET-001",
        {
            "j.py": "def purge_users():\n    User.objects.filter(last_login__lt=now() - timedelta(days=900)).delete()\n",
            "s.py": 'HELP = "schedule.every().day.do(purge_users)"\n',
        },
    ),
    (
        "deletes active, not old: after a date",
        "CODE-RET-001",
        {
            "j.py": "def purge_users():\n    if count < 5: User.objects.filter(created_at__gt=now() - timedelta(days=1)).delete()\n\nschedule.every().day.do(purge_users)\n"
        },
    ),
    (
        "masked only in a log line",
        "CODE-SEC-005",
        {
            "k.py": "def save_kyc(aadhaar_number):\n    logger.info('kyc %s', mask(aadhaar_number))\n    db.session.add(Kyc(aadhaar_number=aadhaar_number))\n    db.session.commit()\n"
        },
    ),
    (
        "masked only on the screen",
        "CODE-SEC-005",
        {
            "k.py": "def show(aadhaar_number):\n    return {'aadhaar': mask_aadhaar(aadhaar_number)}\ndef save(aadhaar_number):\n    db.session.add(Kyc(aadhaar_number=aadhaar_number))\n"
        },
    ),
    (
        "encrypted, result thrown away",
        "CODE-SEC-005",
        {
            "k.py": E
            + "def save_kyc(aadhaar_number):\n    f.encrypt(aadhaar_number.encode())\n    db.session.add(Kyc(aadhaar_number=aadhaar_number))\n"
        },
    ),
    (
        "encrypt behind a flag that is off",
        "CODE-SEC-005",
        {
            "k.py": E
            + "ENCRYPT = False\ndef save_kyc(aadhaar_number):\n    v = f.encrypt(aadhaar_number.encode()) if ENCRYPT else aadhaar_number\n    db.session.add(Kyc(aadhaar_number=v))\n"
        },
    ),
    (
        "asks whether it is encrypted",
        "CODE-SEC-005",
        {"k.py": "def check(aadhaar_number):\n    return is_encrypted(aadhaar_number)\n"},
    ),
    (
        "base64 called encrypt",
        "CODE-SEC-005",
        {
            "k.py": "import base64\ndef encrypt(v):\n    return base64.b64encode(v.encode())\ndef save_kyc(aadhaar_number):\n    db.session.add(Kyc(aadhaar_number=encrypt(aadhaar_number)))\n"
        },
    ),
    (
        "audit fee, not an audit record",
        "CODE-SEC-006",
        {"b.py": "def invoice(customer_email):\n    fee = calculate_audit_fee(customer_email)\n    return fee\n"},
    ),
    (
        "password audit tool",
        "CODE-SEC-006",
        {"b.py": "def register(email, password):\n    audit_password_strength(password)\n    return save(email)\n"},
    ),
    ("reads the audit log", "CODE-SEC-006", {"b.py": "def show(email):\n    return get_audit_page(email)\n"}),
    (
        "page < 18 is not an age",
        "CODE-CHD-001",
        {"c.py": "def pages(page, parent_approval):\n    if page < 18 and parent_approval:\n        return page\n"},
    ),
    (
        "usage < 18 and parent approval",
        "CODE-CHD-001",
        {"c.py": "def quota(usage, team):\n    if usage < 18:\n        ask(team.parent_approval)\n"},
    ),
    (
        "parent consent is simply assumed",
        "CODE-CHD-001",
        {"c.py": "def signup(age, email):\n    if age < 18:\n        user.parental_consent = True\n    save(user)\n"},
    ),
    (
        "child let in, consent switched off",
        "CODE-CHD-001",
        {
            "c.py": "def signup(age, email):\n    require_parental_consent = False\n    if age < 18:\n        plan = 'junior'\n    save(email)\n"
        },
    ),
    (
        "child discount",
        "CODE-CHD-001",
        {"c.py": "def price(age, guardian_verified=None):\n    return 5 if age < 18 else 10\n"},
    ),
    (
        "account age, not a person's",
        "CODE-CHD-001",
        {
            "c.py": "def rank(account_age_days, r):\n    if account_age_days < 18:\n        r.guardian_approval_queue()\n"
        },
    ),
]
# the same controls, done right
WORKING = [
    (
        "django consent",
        "CODE-CON-001",
        {
            "m.py": "from django.db import models\nclass Consent(models.Model):\n    user = models.ForeignKey('User')\n    purpose = models.CharField()\n    notice_version = models.CharField()\n    given_at = models.DateTimeField()\n    withdrawn_at = models.DateTimeField(null=True)\n",
            "v.py": "def give(user, p):\n    Consent.objects.create(user=user, purpose=p, notice_version='4', given_at=now())\n",
        },
    ),
    (
        "withdraw",
        "CODE-CON-002",
        route(
            "post",
            "/consent/withdraw",
            "c = ConsentRecord.query.filter_by(user_id=current_user.id).first()\nc.withdrawn_at = utcnow()\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "withdraw by flag",
        "CODE-CON-002",
        route(
            "post", "/unsubscribe", "current_user.marketing_consent = False\ndb.session.commit()\nreturn {'ok': True}"
        ),
    ),
    (
        "my data",
        "CODE-DPR-001",
        route("get", "/me/data", "return Order.query.filter_by(user_id=current_user.id).all()"),
    ),
    (
        "erase",
        "CODE-DPR-002",
        route("delete", "/account", "db.session.delete(current_user)\ndb.session.commit()\nreturn '', 204"),
    ),
    (
        "erase with a guard",
        "CODE-DPR-002",
        route(
            "delete",
            "/account",
            "if not current_user.is_authenticated:\n    abort(401)\ndb.session.delete(current_user)\ndb.session.commit()\nreturn '', 204",
        ),
    ),
    (
        "complaint",
        "CODE-DPR-003",
        route(
            "post",
            "/grievances",
            "db.session.add(Grievance(user_id=current_user.id, text=request.json['text']))\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "nominee",
        "CODE-DPR-004",
        route(
            "post",
            "/nominee",
            "db.session.add(Nominee(user_id=current_user.id, name=request.json['name']))\ndb.session.commit()\nreturn {'ok': True}",
        ),
    ),
    (
        "erasure job",
        "CODE-RET-001",
        {
            "j.py": "def purge_users():\n    User.objects.filter(last_login__lt=now() - timedelta(days=1100)).delete()\n\nschedule.every().day.do(purge_users)\n"
        },
    ),
    (
        "encrypted",
        "CODE-SEC-005",
        {
            "k.py": E
            + "def save_kyc(aadhaar_number):\n    v = f.encrypt(aadhaar_number.encode())\n    db.session.add(Kyc(aadhaar_number=v))\n"
        },
    ),
    (
        "audit",
        "CODE-SEC-006",
        {
            "b.py": "def show(customer_id):\n    c = Customer.query.get(customer_id)\n    AuditLog.create(actor=current_user.id, action='view', target=customer_id)\n    return c.email\n"
        },
    ),
    (
        "age gate",
        "CODE-CHD-001",
        {
            "c.py": "def signup(age, email):\n    if age < 18:\n        return ask_parental_consent(email)\n    save(email)\n"
        },
    ),
]

# Parts that look right to a reader of code. A person opens the place and sees it; the scan says "please confirm".
STILL_SHOWN = {
    "written without purpose, notice or time",
    "withdraw reads consent, writes a counter",
    "my data returns products",
    "delete account only logs out",
    "delete account removes the basket",
    "another job of the same name runs",
    "schedule is commented out in config",
    "deletes active, not old: after a date",
    "encrypted, result thrown away",
    "base64 called encrypt",
    "parent consent is simply assumed",
    "child let in, consent switched off",
}


def check(rule, files):
    return scan(files, base={"app.py": CHILD})["checks"][rule]


@pytest.mark.parametrize("name,rule,files", BROKEN, ids=[b[0] for b in BROKEN])
def test_a_broken_control_never_passes(name, rule, files):
    c = check(rule, files)
    assert c["outcome"] not in ("Passed", "Not Applicable"), c["evidence"]
    assert not c.get("found") or name in STILL_SHOWN, c["evidence"]


@pytest.mark.parametrize("name,rule,files", WORKING, ids=[w[0] for w in WORKING])
def test_a_working_control_is_found_and_a_person_confirms_it(name, rule, files):
    c = check(rule, files)
    assert c["outcome"] == "Needs Review" and c["found"], c["evidence"]
    assert ":" in c["evidence"][0]  # file and line, to open and look


@pytest.mark.parametrize("name", ["age", "user_age", "userAge", "ageInYears", "child_age"])
def test_ages_are_recognised_by_whole_words(name):
    code = f"def signup({name}, email):\n    if {name} < 18:\n        return ask_parental_consent(email)\n    save(email)\n"
    assert check("CODE-CHD-001", {"s.py": code}).get("found")
    wrong = code.replace(name, {"age": "page"}.get(name, name.replace("age", "usage").replace("Age", "Usage")))
    assert not check("CODE-CHD-001", {"s.py": wrong}).get("found")


def test_the_report_asks_for_a_confirmation():
    from dpdp_guard import findings, points

    r = scan(dict(WORKING[4][2]), base={"app.py": APP})
    items = findings.build(r, points.compute(r, None, {}))["items"]
    i = next(x for x in items if x["rule_id"] == "CODE-DPR-002")
    assert (
        i["found"]
        and i["tag"]["text"] == "Found: please confirm"
        and i["gap"].startswith("Found in the code, please confirm:")
    )
    assert "Checked by us: this control works" in i["fix"] and "r.py" in i["say"]
    assert "Checked by us: this control works" in points.DISMISS_REASONS


def test_history_says_found_never_fixed():
    """A gap that ends because its control was found in the code is not "fixed", and does not stay open either."""
    from dpdp_guard import record

    gap = scan({}, base={"app.py": APP})
    found = scan(dict(WORKING[4][2]), base={"app.py": APP})
    entries = [
        record.entry(r) | {"id": n, "at": at, "target": "t"} for n, at, r in (("a", 1e9, gap), ("b", 1.1e9, found))
    ]
    rid = "CODE-DPR-002"
    assert [e["results"][rid]["s"] for e in entries] == ["check", "found"]
    g = next(g for g in record.gaps(entries) if g["rule_id"] == rid)
    assert g["status"] == "found" and record.STATUS["found"] == "Control found, please confirm"
    after = record.changes(entries)["b"]
    assert after["now_found"] == [rid] and rid not in after["fixed"] and after["found"] == 1
    assert record.totals([g])["fixed"] == 0 and record.totals([g])["open"] == 0
    again = record.gaps([*entries, entries[0] | {"id": "c", "at": 1.2e9}])
    assert not any(x["times"] for x in again if x["rule_id"] == rid)  # not "came back after a fix"
