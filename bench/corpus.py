"""Labelled, deterministic accuracy corpus (iteration 2, owner brief §8). Synthetic data only.

Each scenario: id, source, sector, split (dev | heldout), rule, expected outcome, severity, evidence hint, limitation,
and a `build` that returns what the engine needs. Labels:
  Failed                       a confirmed detection is required (positive)
  Passed / Not Applicable      the clean answer (negative)
  Needs Review / Not Tested    inconclusive is the correct answer (ambiguous)

Development sectors tune the engine; held-out sectors are only ever evaluated.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECTORS = {
    "dev": ["ecommerce", "health", "finance", "saas"],
    "heldout": ["education", "government", "recruitment", "children"],
    # bench/blind.py: written before it was run; never used for tuning
    "blind": ["insurance", "travel", "telecom", "logistics", "media", "agritech"],
    # patterns seen in public repositories (razorpay-python, frappe/hrms), added with the fix: not blind
    "realworld": ["opensource"],
    # each identifier type recognised by value, with its look-alikes (bench/entity_corpus.py)
    "entities": ["identifiers"],
}
SPLIT = {s: k for k, v in SECTORS.items() for s in v}
WORDS = {
    "ecommerce": ("shopper", "order"),
    "health": ("patient", "appointment"),
    "finance": ("customer", "loan"),
    "saas": ("account", "workspace"),
    "education": ("student", "course"),
    "government": ("citizen", "scheme"),
    "recruitment": ("candidate", "application"),
    "children": ("learner", "class"),
}


@dataclass
class Scenario:
    id: str
    source: str
    sector: str
    rule: str
    expected: str
    severity: str = ""
    evidence: str = ""
    limitation: str = ""
    build: object = field(default=None, repr=False)
    policy: dict | None = field(default=None, repr=False)  # database policy (retention, confirmed consent links)
    gitleaks: tuple = ()  # repository: files Gitleaks reports a secret in (the stub stands in for the tool)

    @property
    def split(self):
        return SPLIT[self.sector]

    @property
    def label(self):
        return (
            "positive"
            if self.expected == "Failed"
            else ("negative" if self.expected in ("Passed", "Not Applicable") else "ambiguous")
        )


# ---------------------------------------------------------------- synthetic identifiers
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


def aadhaar(rng: random.Random, valid=True) -> str:
    """A synthetic 12-digit number with a correct (or deliberately wrong) Verhoeff check digit."""
    body = [rng.randint(2, 9)] + [rng.randint(0, 9) for _ in range(10)]
    c = 0
    for i, d in enumerate(reversed(body)):
        c = _D[c][_P[(i + 1) % 8][d]]
    check = _INV[c] if valid else (_INV[c] + 1) % 10
    s = "".join(map(str, body)) + str(check)
    return f"{s[:4]} {s[4:8]} {s[8:]}"


def phone(rng):
    return f"{rng.choice('6789')}{rng.randint(100000000, 999999999)}"


def pan(rng):
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    return (
        "".join(rng.choice(letters) for _ in range(3))
        + "P"
        + rng.choice(letters)
        + f"{rng.randint(1000, 9999)}"
        + rng.choice(letters)
    )


# ---------------------------------------------------------------- website (observation level)
def _obs():
    return json.loads((ROOT / "tests/fixtures/website/obs_good.json").read_text())


def _svc(name="Google Analytics", category="analytics", phase="load", host="www.google-analytics.com"):
    return {
        "name": name,
        "host": host,
        "category": category,
        "phase": phase,
        "page": "https://acme.example/",
        "completed": True,
    }


def _web(mutate):
    def build():
        o = _obs()
        mutate(o)
        return o

    return build


WEB_POS = {  # rule -> mutation producing a directly observable, high-confidence failure
    "WEB-SEC-001": lambda o: o["pages"][3]["forms"][0].update(action_scheme="http"),
    "WEB-CON-001": lambda o: o["journeys"]["before_choice"].update(services=[_svc()]),
    "WEB-CON-003": lambda o: o["pages"][3]["forms"][0].update(
        checkboxes=[{"label": "I agree to receive marketing messages", "checked": True}]
    ),
    "WEB-CON-004": lambda o: o["journeys"]["reject"].update(services=[_svc(phase="reload")]),
    "WEB-CON-005": lambda o: (
        o["banner"].update(buttons=["accept all", "ok"]),  # no refusal route in any layer
        o["journeys"].update(
            reject={"state": "not_run", "reason": "Reject control not found"},
            preferences={"state": "not_run", "reason": "No preferences control"},
        ),
    ),
    "WEB-NOT-001": lambda o: o.update(notice_docs=[]),  # no privacy notice reachable
    "WEB-CON-002": lambda o: (
        o["banner"].update(found=False, buttons=[]),  # optional trackers, no consent banner
        o["journeys"]["before_choice"].update(services=[_svc()]),
    ),
}


def _drop(sentence_start):
    """Remove one paragraph of the notice: missing wording must be Needs review, never Failed (WS-07)."""

    def m(o):
        for d in o["notice_docs"]:
            d["text"] = "\n\n".join(p for p in d["text"].split("\n\n") if not p.startswith(sentence_start))
        for pg in o["pages"]:
            if pg.get("text"):
                pg["text"] = "\n\n".join(p for p in pg["text"].split("\n\n") if not p.startswith(sentence_start))

    return m


WEB_WORDING = {
    "WEB-NOT-002": "We collect your name",
    "WEB-NOT-003": "You can withdraw",
    "WEB-NOT-004": "You have the right",
    "WEB-NOT-005": "If you are not satisfied",
    "WEB-GRV-001": "Our Grievance Officer",
    "WEB-DPR-004": "You may nominate",
}


def _no_links(o):
    for pg in o["pages"]:
        pg["links"], pg["inline_notices"] = [], []


WEB_V2 = {  # v2 checks: (clean expected, ambiguous mutation, ambiguous expected); none of them can fail on its own
    "WEB-CON-007": (
        "Passed",
        lambda o: o["journeys"]["withdraw"].update(
            state="stopped",
            confirmed=False,
            reason="No visible control to change or withdraw consent was found on the page",
        ),
        "Needs Review",
    ),
    "WEB-CON-008": (
        "Passed",
        lambda o: o["journeys"]["before_choice"].update(
            services=[_svc("Hotjar", "analytics", host="static.hotjar.com")]
        ),
        "Needs Review",
    ),
    "WEB-NOT-013": ("Passed", _no_links, "Needs Review"),
}
WEB_AMBIG = {  # observations that must stay inconclusive
    "WEB-CON-001": (
        "Needs Review",
        lambda o: o["journeys"]["before_choice"].update(
            services=[_svc("Tag Manager", "unclassified", host="tags.example.net")]
        ),
    ),
    "WEB-CON-004": ("Needs Review", lambda o: o["journeys"]["reject"].update(confirmed=False)),
    "WEB-CON-003": (
        "Not Applicable",
        lambda o: o["pages"][3]["forms"][0].update(checkboxes=[{"label": "Remember me", "checked": True}]),
    ),
}


def _reword(start, text, lang=None):
    """Replace one paragraph of the notice with other words (or drop the page's language tag)."""

    def m(o):
        for d in [*o["notice_docs"], *o["pages"]]:
            if d.get("text"):
                d["text"] = "\n\n".join(text if p.startswith(start) else p for p in d["text"].split("\n\n"))
            if lang is not None:
                d["lang"] = lang

    return m


WEB_REWORDED = [  # (rule, name, mutation, expected): real notices say the same thing in other words
    (
        "WEB-NOT-004",
        "reworded",
        _reword(
            "You have the right",
            "Access to your personal data\nYou are entitled to review which information we handle about you. "
            "You can ask us to correct or delete your information.\n"
            "For any question about your personal data, write to privacy@acme.example.",
        ),
        "Passed",
    ),
    (
        "WEB-NOT-004",
        "denied",
        _reword(
            "You have the right",
            "You cannot request access to your personal data. We may ask you to correct your details. "
            "Our staff can access your personal data. We delete logs every night.",
        ),
        "Needs Review",
    ),
    (
        "WEB-NOT-002",
        "examples",
        _reword("We share order details", "These are examples of types of data that might be collected: name, email."),
        "Needs Review",
    ),
    ("WEB-NOT-002", "itemised", lambda o: None, "Passed"),
    ("WEB-NOT-006", "untagged-english", _reword("-", "", lang=""), "Passed"),
]


def website():
    out = []
    for sector in [*SECTORS["dev"], *SECTORS["heldout"]]:
        for rid, m in WEB_POS.items():
            out.append(
                Scenario(
                    f"web-{sector}-{rid}-pos",
                    "website",
                    sector,
                    rid,
                    "Failed",
                    "MAJOR",
                    "high-confidence observation",
                    build=_web(m),
                )
            )
            out.append(
                Scenario(
                    f"web-{sector}-{rid}-clean",
                    "website",
                    sector,
                    rid,
                    "Passed" if rid != "WEB-CON-003" else "Passed",
                    build=_web(lambda o: None),
                )
            )
        for rid, (exp, m) in WEB_AMBIG.items():
            out.append(
                Scenario(
                    f"web-{sector}-{rid}-ambig",
                    "website",
                    sector,
                    rid,
                    exp,
                    limitation="inconclusive by design",
                    build=_web(m),
                )
            )
        for rid, (clean, m, amb) in WEB_V2.items():
            out.append(Scenario(f"web-{sector}-{rid}-clean", "website", sector, rid, clean, build=_web(lambda o: None)))
            out.append(
                Scenario(
                    f"web-{sector}-{rid}-ambig",
                    "website",
                    sector,
                    rid,
                    amb,
                    limitation="reviewed by a person, never failed",
                    build=_web(m),
                )
            )
        for rid, name, m, exp in WEB_REWORDED:
            out.append(Scenario(f"web-{sector}-{rid}-{name}", "website", sector, rid, exp, build=_web(m)))
        for rid, start in WEB_WORDING.items():
            out.append(
                Scenario(
                    f"web-{sector}-{rid}-wording",
                    "website",
                    sector,
                    rid,
                    "Needs Review",
                    limitation="missing wording is reviewed, never failed",
                    build=_web(_drop(start)),
                )
            )
    return out


# ---------------------------------------------------------------- repository (files on disk)
def _repo(files):
    def build(root: Path):
        for name, text in files.items():
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return root

    return build


def repository():
    out = []
    for n, sector in enumerate([*SECTORS["dev"], *SECTORS["heldout"]]):
        who, thing = WORDS[sector]
        rng = random.Random(1000 + n)
        # positives: a validated identifier committed in source or configuration (CODE-SEC-001, Confirmed)
        pos = {
            "py": {f"app/{thing}.py": f'DEFAULT_{who.upper()}_AADHAAR = "{aadhaar(rng)}"\n'},
            "js": {f"web/{thing}.js": f"const seed{who.title()} = {{ aadhaar: '{aadhaar(rng)}' }};\n"},
            "ts": {f"src/{thing}.ts": f"export const {who}Contact = {{ mobile: '+91 {phone(rng)}' }};\n"},
            "json": {f"config/{thing}.json": json.dumps({who: {"pan": pan(rng), "aadhaar": aadhaar(rng)}}) + "\n"},
            "env": {".env.example": f"SUPPORT_AADHAAR={aadhaar(rng)}\n"},
        }
        for k, files in pos.items():
            out.append(
                Scenario(
                    f"repo-{sector}-sec001-{k}",
                    "repo",
                    sector,
                    "CODE-SEC-001",
                    "Failed",
                    "CRITICAL",
                    "validated identifier (masked)",
                    build=_repo(files),
                )
            )
        # negatives: things that look like identifiers but are not confirmed ones
        neg = {
            "badcheck": {f"app/{thing}.py": f'REF = "{aadhaar(rng, valid=False)}"\n'},
            "masked": {f"app/{thing}.py": f'MASKED_AADHAAR = "XXXX XXXX {rng.randint(1000, 9999)}"\n'},
            "orderno": {f"app/{thing}.py": f'{thing.upper()}_NUMBER_PREFIX = "ORD-{rng.randint(10**9, 10**10 - 1)}"\n'},
            "version": {
                f"app/{thing}.py": f'BUILD = "{rng.randint(1, 9)}.{rng.randint(0, 99)}.{rng.randint(1000, 9999)}"\n'
            },
        }
        for k, files in neg.items():
            out.append(
                Scenario(f"repo-{sector}-sec001-{k}", "repo", sector, "CODE-SEC-001", "Passed", build=_repo(files))
            )
        # heuristics that must stay reviews: personal data passed to a log call (CODE-SEC-002, Possible)
        out.append(
            Scenario(
                f"repo-{sector}-sec002-log",
                "repo",
                sector,
                "CODE-SEC-002",
                "Needs Review",
                "CRITICAL",
                limitation="heuristic: needs human verification",
                build=_repo(
                    {
                        f"svc/{thing}.py": f"import logging\nlogger = logging.getLogger(__name__)\n"
                        f"def notify({who}):\n    logger.info('sent %s', {who}.email)\n"
                    }
                ),
            )
        )
        out.append(
            Scenario(
                f"repo-{sector}-sec002-masked",
                "repo",
                sector,
                "CODE-SEC-002",
                "Passed",
                build=_repo(
                    {
                        f"svc/{thing}.py": f"import logging\nlogger = logging.getLogger(__name__)\n"
                        f"def notify({who}):\n    # logger.info({who}.email)\n"
                        f"    logger.info('sent %s', mask_email({who}.email))\n"
                    }
                ),
            )
        )
    return out


# ---------------------------------------------------------------- database (SQLite files)
def syntax_tree():
    """JS/TS, Java and Go read through tree-sitter (v2 phase 1): logs, weak hashing, flows and endpoints."""
    out = []
    for sector in [*SECTORS["dev"], *SECTORS["heldout"]]:
        who, thing = WORDS[sector]
        cases = [
            (
                "hash-js",
                "CODE-SEC-004",
                "Needs Review",
                {
                    f"web/{thing}Auth.js": f"const crypto = require('crypto');\n"
                    f"function store{who.title()}(password) {{\n  return crypto.createHash('md5').update(password).digest('hex');\n}}\n"
                },
            ),
            (
                "hash-go",
                "CODE-SEC-004",
                "Needs Review",
                {
                    f"internal/{thing}/auth.go": f'package {thing}\n\nimport "crypto/md5"\n\n'
                    f"func digest(password string) [16]byte {{\n\treturn md5.Sum([]byte(password))\n}}\n"
                },
            ),
            (
                "hash-etag",
                "CODE-SEC-004",
                "Passed",
                {
                    f"web/{thing}Cache.js": "const crypto = require('crypto');\n"
                    "function etag(fileBuffer) { return crypto.createHash('md5').update(fileBuffer).digest('hex'); }\n"
                },
            ),
            (
                "hash-comment",
                "CODE-SEC-004",
                "Passed",
                {
                    f"src/main/java/{thing.title()}Util.java": f'class {thing.title()}Util {{\n  // never use MessageDigest.getInstance("MD5") for a password\n  String label = "md5";\n}}\n'
                },
            ),
            (
                "log-js",
                "CODE-SEC-002",
                "Needs Review",
                {f"web/{thing}.js": f"function notify({who}) {{ logger.info(`sent to ${{{who}.email}}`); }}\n"},
            ),
            (
                "log-java",
                "CODE-SEC-002",
                "Needs Review",
                {
                    f"src/main/java/{thing.title()}Service.java": f'class {thing.title()}Service {{ void n(User u) {{ log.info("otp to {{}}", u.getMobileNumber()); }} }}\n'
                },
            ),
            (
                "log-go-masked",
                "CODE-SEC-002",
                "Passed",
                {
                    f"internal/{thing}/notify.go": f"package {thing}\n\n"
                    f'func n(phoneNumber string) {{ log.Printf("otp to %s", maskPhone(phoneNumber)) }}\n'
                },
            ),
            (
                "tp-js",
                "CODE-TP-002",
                "Needs Review",
                {
                    f"web/{thing}Track.js": f"function track({who}) {{ analytics.track('signup', {{ email: {who}.email }}); }}\n"
                },
            ),
            (
                "tp-js-pseudo",
                "CODE-TP-002",
                "Passed",
                {
                    f"web/{thing}Track.js": f"function track({who}) {{ analytics.track('signup', {{ ref: pseudonymousId({who}.id) }}); }}\n"
                },
            ),
        ]
        for k, rid, exp, files in cases:
            out.append(
                Scenario(
                    f"repo-{sector}-tree-{k}",
                    "repo",
                    sector,
                    rid,
                    exp,
                    limitation="" if exp != "Needs Review" else "syntax-tree signal: a person confirms",
                    build=_repo(files),
                )
            )
    return out


def _db(sql_rows):
    def build(path: Path):
        import sqlite3

        with sqlite3.connect(path) as c:
            for stmt, rows in sql_rows:
                c.execute(stmt)
                if rows:
                    ph = ",".join("?" * len(rows[0]))
                    table = stmt.split()[2]
                    c.executemany(f"INSERT INTO {table} VALUES ({ph})", rows)
        return path

    return build


def database():
    out = []
    for n, sector in enumerate([*SECTORS["dev"], *SECTORS["heldout"]]):
        who, thing = WORDS[sector]
        rng = random.Random(5000 + n)
        ts = "2026-01-01"
        pos = {
            "aadhaar": [
                (
                    f"CREATE TABLE {who}s (id INTEGER, aadhaar_no TEXT, created_at TEXT)",
                    [(i, aadhaar(rng), ts) for i in range(30)],
                )
            ],
            # Protection tiers (part A): a phone number is tier C. Readable in an application table it is allowed with
            # access controls, so "phone" moved from a required failure to a clean case; the same number in a log
            # table ("logs") or in a non-production copy ("testcopy") must still fail.
            "testcopy": [
                (
                    f"CREATE TABLE {who}_contacts (id INTEGER, mobile TEXT, created_at TEXT)",
                    [(i, phone(rng), ts) for i in range(30)],
                )
            ],
            "logs": [
                (
                    f"CREATE TABLE {thing}_audit_log (id INTEGER, message TEXT, created_at TEXT)",
                    [(i, f"{who} updated mobile to {phone(rng)}", ts) for i in range(30)],
                )
            ],
        }
        pos["pan"] = [
            (
                f"CREATE TABLE {who}_kyc_docs (id INTEGER, pan_number TEXT, created_at TEXT)",
                [(i, pan(rng), ts) for i in range(30)],
            )
        ]
        rules = {"aadhaar": "DB-SEC-001", "testcopy": "DB-SEC-004", "logs": "DB-SEC-003", "pan": "DB-SEC-001"}
        for k, spec in pos.items():
            out.append(
                Scenario(
                    f"db-{sector}-{k}",
                    "database",
                    sector,
                    rules[k],
                    "Failed",
                    "CRITICAL" if k in ("aadhaar", "logs") else "MAJOR",
                    "validated values in sample (count only)",
                    build=_db(spec),
                    policy={"non_production": True} if k == "testcopy" else None,
                )
            )
        neg = {
            "phone": pos["testcopy"],  # the same table in production
            "employee": [
                (
                    "CREATE TABLE staff (id INTEGER, employee_id TEXT, created_at TEXT)",
                    [(i, f"{rng.randint(10**11, 10**12 - 1)}", ts) for i in range(30)],
                )
            ],
            "orders": [
                (
                    f"CREATE TABLE {thing}_orders (id INTEGER, order_number TEXT, created_at TEXT)",
                    [(i, phone(rng), ts) for i in range(30)],
                )
            ],
            "masked": [
                (
                    f"CREATE TABLE {who}_masked (id INTEGER, aadhaar_masked TEXT, created_at TEXT)",
                    [(i, f"XXXX XXXX {rng.randint(1000, 9999)}", ts) for i in range(30)],
                )
            ],
            "empty": [(f"CREATE TABLE {who}_kyc (id INTEGER, aadhaar_no TEXT, created_at TEXT)", [])],
            "placeholder": [
                (
                    f"CREATE TABLE {who}_seed (id INTEGER, mobile TEXT, created_at TEXT)",
                    [(i, "9999999999", ts) for i in range(30)],
                )
            ],
        }
        for k, spec in neg.items():
            out.append(
                Scenario(
                    f"db-{sector}-{k}",
                    "database",
                    sector,
                    "DB-SEC-001",
                    "Not Tested" if k == "empty" else "Passed",
                    build=_db(spec),
                )
            )
        masked = f"XXXXXX{rng.randint(1000, 9999)}"
        digest = f"{rng.getrandbits(256):064x}"
        for k, rule, expected, policy, stmt, value in (
            # a test copy that was masked is clean
            (
                "testcopy-masked",
                "DB-SEC-004",
                "Passed",
                {"non_production": True},
                f"{who}_contacts (id INTEGER, mobile TEXT",
                masked,
            ),
            # "catalog" contains "log" but is not a log: whole words only
            ("catalog", "DB-SEC-003", "Not Tested", None, f"{thing}_catalog (id INTEGER, helpline TEXT", phone(rng)),
            # a phone number filling a cell of "<x>_events" may be an event contact: a person decides
            (
                "events",
                "DB-SEC-003",
                "Needs Review",
                None,
                f"{thing}_events (id INTEGER, contact_mobile TEXT",
                phone(rng),
            ),
            # tokenised identifiers are protected; a plain hash of a 12-digit number is not enough
            ("token", "DB-SEC-002", "Passed", None, f"{who}_ids (id INTEGER, aadhaar_ref TEXT", f"tok_{digest[:24]}1"),
            ("hash", "DB-SEC-002", "Needs Review", None, f"{who}_ids (id INTEGER, aadhaar_hash TEXT", digest),
        ):
            out.append(
                Scenario(
                    f"db-{sector}-{k}",
                    "database",
                    sector,
                    rule,
                    expected,
                    limitation="" if expected == "Passed" else "the scanner cannot decide this alone",
                    build=_db([(f"CREATE TABLE {stmt}, created_at TEXT)", [(i, value, ts) for i in range(30)])]),
                    policy=policy,
                )
            )
    return out


def lifecycle():
    """Consent withdrawal and retention (v2, DB-CON-001 / DB-RET-002). Counts only: no values are read."""
    from datetime import date, timedelta

    out = []
    old = (date.today() - timedelta(days=1500)).isoformat()
    fresh = (date.today() - timedelta(days=30)).isoformat()
    for _n, sector in enumerate([*SECTORS["dev"], *SECTORS["heldout"]]):
        who, thing = WORDS[sector]
        purpose = f"{thing.title()} offers"

        def consent_db(status="Queued", with_purpose=True, queue=f"{thing}_notifications", who=who, purpose=purpose):
            pc = "purpose TEXT, " if with_purpose else ""
            pv = (purpose,) if with_purpose else ()
            return _db(
                [
                    (
                        f"CREATE TABLE {who}_consents (id INTEGER, {who}_id INTEGER, {pc}decision TEXT, recorded_at TEXT, withdrawn_at TEXT)",
                        [
                            (
                                i,
                                i,
                                *pv,
                                "Withdrawn" if i < 7 else "Granted",
                                "2025-01-01",
                                "2025-02-01" if i < 7 else None,
                            )
                            for i in range(20)
                        ],
                    ),
                    (
                        f"CREATE TABLE {queue} (id INTEGER, {who}_id INTEGER, {pc}scheduled_at TEXT, status TEXT)",
                        [(i, i, *pv, "2025-03-01", status) for i in range(20)],
                    ),
                ]
            )

        link = [
            {
                "consent_table": f"{who}_consents",
                "subject": f"{who}_id",
                "withdrawn_at": "withdrawn_at",
                "processing_table": f"{thing}_notifications",
                "processing_time": "scheduled_at",
                "purpose": "purpose",
            }
        ]
        out += [
            Scenario(
                f"db-{sector}-con-confirmed",
                "database",
                sector,
                "DB-CON-001",
                "Failed",
                "MAJOR",
                "rows dated after withdrawal (count only)",
                build=consent_db(),
                policy={"consent_links": link},
            ),
            Scenario(
                f"db-{sector}-con-cancelled",
                "database",
                sector,
                "DB-CON-001",
                "Passed",
                build=consent_db(status="Cancelled"),
                policy={"consent_links": link},
            ),
            Scenario(
                f"db-{sector}-con-auto",
                "database",
                sector,
                "DB-CON-001",
                "Needs Review",
                limitation="an automatically detected link is Likely",
                build=consent_db(),
            ),
            Scenario(
                f"db-{sector}-con-nopurpose",
                "database",
                sector,
                "DB-CON-001",
                "Not Tested",
                limitation="no shared purpose: no link is inferred",
                build=consent_db(with_purpose=False),
            ),
        ]

        def aged(ts, who=who):
            return _db(
                [
                    (
                        f"CREATE TABLE {who}_profiles (id INTEGER, full_name TEXT, email TEXT, created_at TEXT)",
                        [(i, f"Name {i}", f"{who}{i}@example.org", ts) for i in range(20)],
                    )
                ]
            )

        out += [
            Scenario(
                f"db-{sector}-ret-overdue",
                "database",
                sector,
                "DB-RET-002",
                "Needs Review",
                limitation="the age column may not mark the end of the purpose",
                build=aged(old),
                policy={"retention_days": {"EMAIL": 365}},
            ),
            Scenario(
                f"db-{sector}-ret-within",
                "database",
                sector,
                "DB-RET-002",
                "Passed",
                build=aged(fresh),
                policy={"retention_days": {"EMAIL": 365}},
            ),
        ]
    return out


def realworld():
    """Patterns seen scanning public repositories (20 Dec 2026): razorpay-python (an SDK; 38 identifiers in tests/
    and tests/mocks/; Gitleaks keys in Markdown docs) and frappe/hrms (a Frappe service). Synthetic values only."""
    rng = random.Random(7000)
    sdk = {
        "setup.py": "from setuptools import setup\nsetup(name='acme', packages=['acme'])\n",
        "acme/customer.py": "class Customer:\n    def create(self, name, email, contact, date_of_birth):\n"
        "        return self.client.post('/customers', {'email': email, 'contact': contact})\n",
    }
    frappe = {
        "hrms/api/employee.py": "import frappe\n\n@frappe.whitelist()\ndef update_profile(employee, email, phone):\n"
        "    doc = frappe.get_doc('Employee', employee)\n    doc.personal_email = email\n    doc.save()\n"
    }
    cases = [  # (key, rule, expected, files, gitleaks)
        (
            "tests-aadhaar",
            "CODE-SEC-001",
            "Passed",
            {
                "acme/__init__.py": "VERSION = '1.0'\n",
                "tests/test_customer.py": f"def test_create():\n    assert create(aadhaar='{aadhaar(rng)}')\n",
            },
            (),
        ),
        (
            "mocks-json",
            "CODE-SEC-001",
            "Passed",
            {
                "acme/__init__.py": "VERSION = '1.0'\n",
                "tests/mocks/fake_customer.json": json.dumps({"contact": f"+91 {phone(rng)}", "pan": pan(rng)}) + "\n",
            },
            (),
        ),
        ("examples-aadhaar", "CODE-SEC-001", "Passed", {"examples/checkout.py": f"AADHAAR = '{aadhaar(rng)}'\n"}, ()),
        (
            "go-test-phone",
            "CODE-SEC-001",
            "Passed",
            {"pkg/customer_test.go": f'package pkg\n\nconst phone = "+91 {phone(rng)}"\n'},
            (),
        ),
        (
            "source-aadhaar",
            "CODE-SEC-001",
            "Failed",
            {**sdk, "acme/defaults.py": f"DEFAULT_AADHAAR = '{aadhaar(rng)}'\n"},
            (),
        ),
        (
            "docs-key",
            "CODE-SEC-003",
            "Passed",
            {
                "acme/__init__.py": "VERSION = '1.0'\n",
                "documents/order.md": "client = acme.Client(auth=('key_id', 'key_secret'))\n",
            },
            ("documents/order.md",),
        ),
        (
            "source-key",
            "CODE-SEC-003",
            "Failed",
            {"acme/settings.py": "API_KEY = 'redacted-in-corpus'\n"},
            ("acme/settings.py",),
        ),
        ("sdk-consent", "CODE-CON-001", "Not Applicable", sdk, ()),
        ("sdk-retention", "CODE-RET-001", "Not Applicable", sdk, ()),
        ("sdk-access", "CODE-DPR-001", "Not Applicable", sdk, ()),
        ("frappe-consent", "CODE-CON-001", "Needs Review", frappe, ()),
        ("frappe-access", "CODE-DPR-001", "Needs Review", frappe, ()),
    ]
    return [
        Scenario(
            f"repo-opensource-{k}",
            "repo",
            "opensource",
            rid,
            exp,
            limitation="" if exp != "Needs Review" else "absence in one service: a person confirms",
            build=_repo(files),
            gitleaks=leaks,
        )
        for k, rid, exp, files, leaks in cases
    ]


def entities():
    """One table set per type: true values must fail where the type needs protection, look-alikes must not.
    Types that may be readable in application tables (tier C) are tested in a non-production copy."""
    from bench.entity_corpus import cases, database

    out = []
    for name, spec in cases().items():
        if name == "IFSC code":  # names a bank branch, not a person: inventory only
            continue
        test_copy = spec["category"] in ("PHONE", "EMAIL", "DEVICE_ID", "LOCATION", "DOB")
        for side, expected in (("true", "Failed"), ("alike", "Passed")):
            out.append(
                Scenario(
                    f"db-entity-{name.lower().replace(' ', '-')}-{side}",
                    "database",
                    "identifiers",
                    "DB-SEC-004" if test_copy else "DB-SEC-001",
                    expected,
                    build=lambda path, tables=spec[side]: database(path, tables),
                    policy={"non_production": True} if test_copy else None,
                )
            )
    return out


def all_scenarios():
    from bench import cases_code, cases_database, cases_website  # they build on this module

    trust = cases_code.cases() + cases_database.cases() + cases_website.cases()
    return website() + repository() + database() + lifecycle() + syntax_tree() + realworld() + entities() + trust
