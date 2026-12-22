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
    return out
