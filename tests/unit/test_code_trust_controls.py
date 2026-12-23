"""Stage A1, row 1 (specs/14-trustworthy-checks.md): a keyword, a name or a bare route is never proof of a control.

Each case is an attack from specs/probes/code_probes.py.txt (made-up code, no real data), plus look-alikes so the fix is
not tuned to one example. A keyword gives a Needs Review signal marked weak, with one plain sentence; a setting that
switches the control off, or keeps logs under a year, is a real warning sign; only a read value can pass."""

import pytest
from code_trust_helpers import findings, outcome, scan

pytestmark = pytest.mark.filterwarnings("ignore")


def weak(r, rule):
    return [f for f in findings(r, rule) if f["evidence"].get("weak")]


@pytest.mark.parametrize(
    "rule,files",
    [
        # CODE-CON-001: a translation string, a block comment, a package name, a docstring
        ("CODE-CON-001", {"locales/en.json": '{"consent_form_title":"Dental consent"}'}),
        ("CODE-CON-001", {"a.js": "/*\n TODO: we have no consent table yet\n*/\nconst x = 1;\n"}),
        ("CODE-CON-001", {"package.json": '{"private":true,"dependencies":{"react-cookie-consent":"1"}}'}),
        ("CODE-CON-001", {"b.py": 'def f():\n    """\n    Consent is handled elsewhere.\n    """\n    return 1\n'}),
        ("CODE-CON-001", {"c.ts": "/**\n * consent banner, later\n */\nexport const y = 2;\n"}),
        # CODE-CON-002: a route only in a comment, a market-data unsubscribe, a route that answers 501
        ("CODE-CON-002", {"r.py": '# TODO not built: @app.post("/withdraw-consent")\n'}),
        (
            "CODE-CON-002",
            {"r.py": 'from app import app\n@app.post("/market-data/unsubscribe")\ndef u(): return feed.stop()\n'},
        ),
        (
            "CODE-CON-002",
            {"r.py": 'from app import app\n@app.post("/withdraw-consent")\ndef u(): return "not implemented", 501\n'},
        ),
        # CODE-RET-001: a cache TTL, deleting carts, a log retention setting
        ("CODE-RET-001", {"c.py": "CACHE_TTL = 30\nttl = 60\n"}),
        ("CODE-RET-001", {"c.sql": "DELETE FROM cart_items WHERE qty = 0;\n"}),
        ("CODE-RET-001", {"m.tf": 'resource "aws_cloudwatch_log_group" "a" {\n  retention_in_days = 1\n}\n'}),
        # CODE-SEC-005: bcrypt for passwords only, an unused import, a redaction helper's name
        ("CODE-SEC-005", {"u.py": "import bcrypt\ndef setpw(p): return bcrypt.hashpw(p, bcrypt.gensalt())\n"}),
        ("CODE-SEC-005", {"u.py": "import vault_cli\n"}),
        ("CODE-SEC-005", {"h.py": "def login(password, u): return u.password == password\nimport redact_util\n"}),
        # CODE-SEC-006 and 007, CODE-CHD-001, rights routes
        ("CODE-SEC-006", {"audit.py": "access_log = []\n"}),
        (
            "CODE-CHD-001",
            {
                "k.py": "def reg(child_name, guardian_name): return store(child_name)\ndef rel(v): is_minor = v.endswith('.0'); return is_minor\n"
            },
        ),
        (
            "CODE-DPR-001",
            {"r.py": 'from app import app\n@app.get("/admin/sales/export-data")\ndef e(): return sales()\n'},
        ),
        ("CODE-DPR-002", {"r.py": 'from app import app\n@app.get("/quiz/correct-answers")\ndef e(): return []\n'}),
        ("CODE-DPR-002", {"r.py": 'from app import app\n@app.post("/coupons/deactivate")\ndef e(): return []\n'}),
        (
            "CODE-DPR-003",
            {"r.py": 'from app import app\n@app.get("/reports/complaints-by-product")\ndef e(): return []\n'},
        ),
        ("CODE-DPR-004", {"r.py": 'from app import app\n@app.get("/awards/nominations")\ndef e(): return []\n'}),
    ],
)
def test_a_word_or_a_bare_route_never_passes(rule, files):
    r = scan(files)
    assert outcome(r, rule) == "Needs Review", (rule, r["checks"][rule])


@pytest.mark.parametrize(
    "rule,files,word",
    [
        ("CODE-RET-001", {"c.py": "CACHE_TTL = 30\nttl = 60\n"}, "ttl"),
        ("CODE-SEC-005", {"u.py": "import vault_cli\n"}, "vault"),
        ("CODE-CON-001", {"m.py": "class User:\n    consent = True\n"}, "consent"),
        (
            "CODE-DPR-004",
            {"r.py": 'from app import app\n@app.get("/awards/nominations")\ndef e(): return []\n'},
            "nominat",
        ),
    ],
)
def test_a_keyword_gives_a_weak_signal_with_one_plain_sentence(rule, files, word):
    r = scan(files)
    w = weak(r, rule)
    assert w, r["checks"][rule]
    reason = w[0]["evidence"]["reason"]
    assert word in reason.lower() and reason.endswith(".") and len(reason) < 300


@pytest.mark.parametrize(
    "rule,files,said",
    [
        ("CODE-SEC-005", {"c.yml": "encrypt: false\n"}, "switched off"),
        ("CODE-SEC-005", {"main.tf": "storage_encrypted = false\n"}, "switched off"),
        ("CODE-SEC-006", {"nginx.conf": "server {\n  access_log off;\n}\n"}, "switched off"),
        ("CODE-SEC-006", {"settings.yml": "audit_log_enabled: false\n"}, "switched off"),
        ("CODE-SEC-007", {"m.tf": 'resource "aws_cloudwatch_log_group" "a" {\n  retention_in_days = 1\n}\n'}, "1 day"),
        ("CODE-SEC-007", {"l.conf": "/var/log/app.log {\n  daily\n  rotate 7\n}\n"}, "7 days"),
        ("CODE-SEC-007", {"l.conf": "/var/log/app.log {\n  weekly\n  rotate 4\n}\n"}, "28 days"),
        ("CODE-SEC-007", {"stack.yml": "LogGroup:\n  Properties:\n    RetentionInDays: 90\n"}, "90 days"),
    ],
)
def test_a_setting_that_weakens_the_control_is_a_real_warning(rule, files, said):
    r = scan(files)
    assert outcome(r, rule) == "Needs Review"
    sig = [f for f in findings(r, rule) if not f["evidence"].get("weak")]
    assert sig and said in sig[0]["evidence"]["reason"], findings(r, rule)


@pytest.mark.parametrize(
    "files,days",
    [
        ({"m.tf": 'resource "aws_cloudwatch_log_group" "a" {\n  retention_in_days = 400\n}\n'}, "400"),
        ({"l.conf": "/var/log/app.log {\n  weekly\n  rotate 53\n}\n"}, "371"),
        ({"stack.yml": "LogGroup:\n  Properties:\n    RetentionInDays: 365\n"}, "365"),
    ],
)
def test_logs_kept_a_year_or_more_pass_with_the_number_read(files, days):
    r = scan(files)
    assert outcome(r, "CODE-SEC-007") == "Passed", r["checks"]["CODE-SEC-007"]
    assert days in " ".join(r["checks"]["CODE-SEC-007"]["evidence"])


def test_one_short_retention_among_long_ones_is_still_a_warning():
    r = scan(
        {
            "a.tf": 'resource "aws_cloudwatch_log_group" "a" {\n  retention_in_days = 400\n}\n',
            "b.tf": 'resource "aws_cloudwatch_log_group" "b" {\n  retention_in_days = 30\n}\n',
        }
    )
    assert outcome(r, "CODE-SEC-007") == "Needs Review"


def test_no_control_at_all_still_says_so_and_is_not_weak():
    r = scan({})
    for rule in ("CODE-CON-001", "CODE-RET-001", "CODE-SEC-005", "CODE-SEC-006", "CODE-SEC-007"):
        assert outcome(r, rule) == "Needs Review"
        assert not weak(r, rule)


def test_school_app_with_birth_dates_is_not_switched_off():
    r = scan({"k.py": "def admit(kid_name, dob, grade, class_teacher): return store(kid_name, dob, grade)\n"})
    assert outcome(r, "CODE-CHD-001") == "Needs Review", r["checks"]["CODE-CHD-001"]
