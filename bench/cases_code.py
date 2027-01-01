"""Benchmark cases for the code checks of stage A1 (specs/14-trustworthy-checks.md, rows 1, 2, 7, 8 and 9).

Tuning cases, written after the audit's attack cases were seen: they guard against the wrong "Passed" and the false
"Failed" that the audit found, with look-alikes that must keep their right answer. Made-up values only. The reviewer
connects them to the corpus (bench/corpus.py, all_scenarios); nothing here is in the blind set.
"""

from __future__ import annotations

import random

from bench.corpus import SECTORS, Scenario, _repo, aadhaar, pan, phone

APP = (
    "from flask import Flask, request\napp = Flask(__name__)\n@app.get('/orders')\ndef orders():\n"
    "    email = request.json['email']; aadhaar_number = request.json['aadhaar_number']\n"
    "    return save(email, aadhaar_number)\n"
)
JS_APP = (
    "const express = require('express'); const app = express();\n"
    "app.get('/orders', (req, res) => { const email = req.query.email; res.json({}); });\n"
)
PY_LOG = "import logging\nlogger = logging.getLogger(__name__)\n"
FLASK = "from flask import Flask, request\nfrom flask_login import current_user\napp = Flask(__name__)\n"
CONSENT_MODEL = (
    "class ConsentRecord(Base):\n    __tablename__ = 'consent_records'\n    id = Column(Integer)\n    user_id = Column(Integer)\n"
    "    purpose = Column(String)\n    notice_version = Column(String)\n    given_at = Column(DateTime)\n"
    "    withdrawn_at = Column(DateTime)\n"
)
CONSENT_WRITE = "def record(user, purpose):\n    session.add(ConsentRecord(user_id=user.id, purpose=purpose, notice_version='v4'))\n"
WITHDRAW = (
    FLASK + "@app.post('/consent/withdraw')\ndef withdraw():\n"
    "    rec = ConsentRecord.query.filter_by(user_id=current_user.id).first()\n    rec.withdrawn_at = utcnow()\n"
    "    db.session.commit()\n    return {'ok': True}\n"
)
WITHDRAW_STUB = FLASK + "@app.post('/consent/withdraw')\ndef withdraw():\n    return 'not implemented', 501\n"
PURGE = (
    "def purge_inactive_users():\n    db.execute(\"DELETE FROM users WHERE last_login < now() - interval '3 years'\")\n"
)
BEAT = "app.conf.beat_schedule = {'purge': {'task': 'tasks.purge_inactive_users', 'schedule': crontab(hour=3)}}\n"
ENCRYPT = "def store(aadhaar_number):\n    return save({fn}(aadhaar_number.encode()))\n"
AUDIT_VIEW = (
    FLASK + "@app.get('/customers/<cid>')\ndef view_customer(cid):\n    c = Customer.query.get(cid)\n"
    "    {fn}(actor=current_user.id, action='view', record=cid)\n    return {{'email': c.email}}\n"
)
AGE_GATE = (
    "def register(child_name, date_of_birth, guardian_email):\n    age = years_since(date_of_birth)\n"
    "    if age < {age}:\n        require_parental_consent(guardian_email)\n    return store(child_name)\n"
)


def cases() -> list[Scenario]:
    rng = random.Random(14_001)
    aad = aadhaar(rng).replace(" ", "")
    rows = [
        # row 1: a keyword, a comment or a bare route is never a control (expected Needs Review, never Passed)
        ("con-i18n", "CODE-CON-001", "Needs Review", {"locales/en.json": '{"consent_title":"Dental consent"}'}, APP),
        ("con-comment", "CODE-CON-001", "Needs Review", {"a.js": "/*\n consent table later\n*/\nconst x = 1;\n"}, APP),
        ("con-package", "CODE-CON-001", "Needs Review", {"package.json": '{"dependencies":{"cookie-consent":"1"}}'}, APP),
        ("withdraw-501", "CODE-CON-002", "Needs Review", {"r.py": "@app.post('/withdraw-consent')\ndef u(): return 'no', 501\n"}, APP),
        ("ret-cart", "CODE-RET-001", "Needs Review", {"c.sql": "DELETE FROM cart_items WHERE qty = 0;\n"}, APP),
        ("enc-off", "CODE-SEC-005", "Needs Review", {"c.yml": "encrypt: false\n"}, APP),
        ("access-log-off", "CODE-SEC-006", "Needs Review", {"nginx.conf": "server {\n  access_log off;\n}\n"}, APP),
        ("logs-7-days", "CODE-SEC-007", "Needs Review", {"l.conf": "/var/log/a.log {\n  daily\n  rotate 7\n}\n"}, APP),
        ("logs-400-days", "CODE-SEC-007", "Passed", {"m.tf": "resource \"x\" \"a\" {\n  retention_in_days = 400\n}\n"}, APP),
        ("awards-route", "CODE-DPR-004", "Needs Review", {"r.py": "@app.get('/awards/nominations')\ndef e(): return []\n"}, APP),
        # row 2: a service is never taken for a library
        ("fastapi-api", "CODE-CON-001", "Needs Review", {"main.py": "from fastapi import FastAPI\napi = FastAPI()\n@api.post('/s')\ndef s(email: str): return email\n", "pyproject.toml": "[project]\nname = 'kyc'\n"}, None),
        # row 8: data followed into logs, other companies and weak hashes
        ("log-dict", "CODE-SEC-002", "Needs Review", {"l.py": PY_LOG + "logger.info({'email': user.email})\n"}, APP),
        ("log-rebind", "CODE-SEC-002", "Needs Review", {"l.py": PY_LOG + "e = user.email\nlogger.info(e)\n"}, APP),
        ("log-whole-user", "CODE-SEC-002", "Needs Review", {"l.py": PY_LOG + "logger.info('new %s', user)\n"}, APP),
        ("log-masked", "CODE-SEC-002", "Passed", {"l.py": PY_LOG + "logger.info('sent %s', mask_email(user.email))\n"}, APP),
        ("log-php", "CODE-SEC-002", "Not Tested", {"l.php": "<?php\nLog::info($user->email);\n"}, APP),
        ("tp-from-import", "CODE-TP-002", "Needs Review", {"t.py": "from requests import post\npost('https://x.example', json={'email': user.email})\n"}, APP),
        ("tp-payload", "CODE-TP-002", "Needs Review", {"t.js": "const p = {email: user.email}; mixpanel.track('s', p);\n"}, JS_APP),
        ("tp-own-api", "CODE-TP-002", "Passed", {"t.js": "fetch('/api/profile',{method:'POST',body:JSON.stringify({email})});\n"}, JS_APP),
        ("hash-pw-md5", "CODE-SEC-004", "Needs Review", {"h.py": "import hashlib\ndef m(pw): return hashlib.md5(pw.encode()).hexdigest()\n"}, APP),
        ("hash-file-md5", "CODE-SEC-004", "Passed", {"h.py": "import hashlib\ndef etag(data): return hashlib.md5(data).hexdigest()\n"}, APP),
        # row 9: identifiers in data files and odd places
        ("csv-aadhaar", "CODE-SEC-001", "Failed", {"data/kyc.csv": f"id,aadhaar\n1,{aad}\n"}, APP),
        ("devanagari", "CODE-SEC-001", "Failed", {"s.py": 'आधार="' + aad.translate(str.maketrans("0123456789", "०१२३४५६७८९")) + '"\n'}, APP),
        ("docs-aadhaar", "CODE-SEC-001", "Needs Review", {"app/docs/m.py": f'x = "{aad}"\n'}, APP),
        ("settings-password", "CODE-SEC-003", "Needs Review", {"settings.py": 'DB_PASSWORD = "summer2024"\n'}, APP),
        # row 7: look-alikes that are not a person's data never fail
        ("arn-account", "CODE-SEC-001", "Passed", {"m.tf": f'role = "arn:aws:iam::{aadhaar(rng).replace(" ", "")}:role/x"\n'}, APP),
        ("company-pan", "CODE-SEC-001", "Passed", {"c.py": 'SELLER_TAX_ID = "AAKCS4821L"\n'}, APP),
        ("helpline", "CODE-SEC-001", "Passed", {"c.py": f'SUPPORT_LINE = "+91 {phone(rng)}"\n'}, APP),
        ("test-card", "CODE-SEC-001", "Passed", {"c.js": 'const hint = "Test mode: use 4242 4242 4242 4242";\n'}, APP),
        ("person-pan", "CODE-SEC-001", "Failed", {"c.py": f'pan_number = "{pan(rng)}"\n'}, APP),
        # follow-up: a control passes only when the code proves it; its broken twin must not
        ("consent-written", "CODE-CON-001", "Needs Review", {"models.py": CONSENT_MODEL, "views.py": CONSENT_WRITE}, APP),
        ("consent-never-written", "CODE-CON-001", "Needs Review", {"models.py": CONSENT_MODEL}, APP),
        ("withdraw-works", "CODE-CON-002", "Needs Review", {"routes.py": WITHDRAW}, APP),
        ("withdraw-stub", "CODE-CON-002", "Needs Review", {"routes.py": WITHDRAW_STUB}, APP),
        ("purge-scheduled", "CODE-RET-001", "Needs Review", {"tasks.py": "@app.task\n" + PURGE, "celery_app.py": BEAT}, APP),
        ("purge-unscheduled", "CODE-RET-001", "Needs Review", {"tasks.py": "@app.task\n" + PURGE}, APP),
        ("encrypt-aadhaar", "CODE-SEC-005", "Needs Review", {"store.py": ENCRYPT.format(fn="f.encrypt")}, APP),
        ("encrypt-identity-helper", "CODE-SEC-005", "Needs Review", {"crypto.py": "def encrypt(value):\n    return value\n", "store.py": ENCRYPT.format(fn="encrypt")}, APP),
        ("audit-on-read", "CODE-SEC-006", "Needs Review", {"views.py": AUDIT_VIEW.format(fn="AuditLog.create")}, APP),
        ("audit-noop-helper", "CODE-SEC-006", "Needs Review", {"audit.py": "def write_audit(event):\n    pass\n", "views.py": AUDIT_VIEW.format(fn="write_audit")}, APP),
        ("age-gate-18", "CODE-CHD-001", "Needs Review", {"signup.py": AGE_GATE.format(age=18)}, APP),
        ("age-gate-13", "CODE-CHD-001", "Needs Review", {"signup.py": AGE_GATE.format(age=13)}, APP),
    ]  # fmt: skip
    sectors = SECTORS["dev"]
    out = []
    for n, (key, rule, expected, files, base) in enumerate(rows):
        base_files = {} if base is None else {("app.js" if base is JS_APP else "app.py"): base}
        out.append(
            Scenario(
                f"repo-a1-{key}",
                "repo",
                sectors[n % len(sectors)],
                rule,
                expected,
                limitation="" if expected != "Needs Review" else "A1: a weak or unfollowed sign; a person confirms",
                build=_repo({**base_files, **files}),
            )
        )
    return out + examples() + pilot()


SHOWN = [  # numbers that are there for a reader: never "Failed" (owner's find, 31 December 2026)
    ("src/form.html", '<label>{word}</label><input name="{key}" placeholder="{n}">'),
    ("src/Form.tsx", "export const F = () => <input name=\"{key}\" placeholder={{'{n}'}} />;"),
    ("src/schema.py", '{key}: str = Field(..., description="{word}", example="{n}")'),
    ("src/clean.py", 'def clean(v):\n    """Tidy a {word}, for example {n}."""\n    return v.strip()'),
    ("src/check.js", "// {word}, e.g. {n}\nconst ok = v => v.length > 9;"),
    ("src/check.py", "# a {word} looks like {n}\nx = 1"),
    ("src/locales/en.json", '{{"{key}_hint": "Example: {n}"}}'),
    ("src/mock{sector}.js", 'export default [{{ {key}: "{n}" }}];'),
]
MEANT = [  # nothing says that these are examples: still "Failed"
    ("src/people.py", 'OWNER = {{"name": "Meena Iyer", "{key}": "{n}"}}'),
]


def examples() -> list[Scenario]:
    """Eight ways to show an example and one real record, in eight sectors: 64 look-alikes and 8 planted problems."""
    rng = random.Random(31_12)
    kinds = [
        (
            "mobile",
            "mobile number",
            lambda r: f"{r.choice(['98', '97', '94'])}{r.randint(10_000_000, 99_999_999)}",
        ),  # real series
        ("aadhaar", "Aadhaar number", aadhaar),
        ("pan", "PAN of a person", pan),
    ]
    out = []
    for n, sector in enumerate([*SECTORS["dev"], *SECTORS["heldout"]]):
        for i, (file, line) in enumerate(SHOWN + MEANT):
            key, word, make = kinds[(n + i) % 3]
            value = make(rng)
            text = line.format(key=key, word=word, n=value, sector=sector.title())
            out.append(
                Scenario(
                    f"repo-example-{sector}-{i}",
                    "repo",
                    sector,
                    "CODE-SEC-001",
                    "Failed" if i >= len(SHOWN) else "Passed",
                    severity="CRITICAL",
                    build=_repo({file.format(sector=sector.title()): text + "\n"}),
                )
            )
    return out


NODE = "const express = require('express'); const app = express(); app.use(express.json());\n"
LOGIN = "app.post('/login', (req, res) => { %s; res.end(); });\n"
LOGGED = [  # a login that ends in a log: never "Passed" (pilot test, 31 December 2026)
    "console.log(req.body)",
    "console.log(`login ${JSON.stringify(req.body)}`)",
    "logger.info({ event: 'login', body: req.body })",
    "const payload = req.body; console.log('login', payload)",
    "console.log('pw', req.body.password)",
    "audit.write('login', req.body)",
    "activityLog.add(req.body)",
    "note('login', req.body)",
]
OWN_NUMBER = [  # the number of the organisation: never "Failed"
    'export const BUSINESS_WHATSAPP = "{n}";',
    'export const companyPhone = "{n}";',
    'export const SUPPORT_MOBILE = "{n}";',
    'export const officePhone = "{n}";',
]


def pilot() -> list[Scenario]:
    rng, sectors = random.Random(31_13), [*SECTORS["dev"], *SECTORS["heldout"]]
    out = []
    for n, call in enumerate(LOGGED * 2):
        own = "function note(what, data) { console.log(what, data); }\n" if call.startswith("note(") else ""
        name = f"repo-login-log-{n}"
        limit = "A log call in the syntax tree asks a person"
        build = _repo({"server.js": NODE + own + LOGIN % call, "package.json": "{}"})
        out.append(
            Scenario(name, "repo", sectors[n % 8], "CODE-SEC-002", "Needs Review", limitation=limit, build=build)
        )
    for n, line in enumerate(OWN_NUMBER * 4):
        number = f"{rng.choice(['98', '97', '94'])}{rng.randint(10_000_000, 99_999_999)}"
        build = _repo({"src/config.js": line.format(n=number) + "\n"})
        out.append(Scenario(f"repo-own-number-{n}", "repo", sectors[n % 8], "CODE-SEC-001", "Passed", build=build))
    return out
