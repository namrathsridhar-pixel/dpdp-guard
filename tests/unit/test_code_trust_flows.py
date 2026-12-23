"""Stage A1, row 8 (specs/14-trustworthy-checks.md): a limited search that finds nothing is not a pass.

Logging calls, calls to other companies and weak hashes are followed through imports, aliases, renamed variables,
dictionary arguments and whole objects; languages the scan does not read leave the check unproven, never Passed.
Made-up code only (specs/probes/code_probes.py.txt #log_*, #tp_*, #h_*)."""

import pytest
from code_trust_helpers import APP, JS_APP, outcome, raw, scan

PY_LOG = "import logging, sys\nlogger = logging.getLogger(__name__)\n"


@pytest.mark.parametrize(
    "line",
    [
        'logger.info({"email": user.email})',
        'logger.info("signup", extra={"email": user.email})',
        'logger.info("new user %s", user)',
        "logger.info(request.json)",
        'logger.info(user.email if user else "")',
        'logger.info(user.email or "none")',
        'logging.getLogger("a").info(user.email)',
        "sys.stdout.write(user.email)",
        "log_it = logger.info\nlog_it(user.email)",
        "e = user.email\nlogger.info(e)",
        "logger.info(rehash_table(user.email))",
        # look-alikes of the same shapes
        'logger.warning("x", extra={"phone": customer.phone_number})',
        "contact = member.mobile\nprint(contact)",
        'logging.error("failed for %s", patient)',
    ],
)
def test_personal_data_reaching_a_python_log_is_found(line):
    r = scan({"l.py": PY_LOG + line + "\n"})
    assert outcome(r, "CODE-SEC-002") == "Needs Review", r["checks"]["CODE-SEC-002"]


@pytest.mark.parametrize(
    "line",
    [
        'logger.info("signup ok")',
        'logger.info({"count": n})',
        'logger.info("sent %s", mask_email(user.email))',
        'logger.info("sent %s", hash_email(user.email))',
        'logger.info("user %s", user.id)',
    ],
)
def test_logs_without_personal_data_still_pass(line):
    r = scan({"l.py": PY_LOG + line + "\n"})
    assert outcome(r, "CODE-SEC-002") == "Passed", r["checks"]["CODE-SEC-002"]


@pytest.mark.parametrize(
    "files",
    [
        {"l.vue": "<template><p>x</p></template>\n<script>console.log(user.email)</script>\n"},
        {"l.mjs": "console.log(user.email)\n"},
        {"l.cjs": "console.log(member.mobile)\n"},
        {"l.js": "console.log(req.body); logger.info('u', user);\n"},
    ],
)
def test_personal_data_reaching_a_javascript_log_is_found(files):
    r = scan(files, base={"app.js": JS_APP})
    assert outcome(r, "CODE-SEC-002") == "Needs Review", r["checks"]["CODE-SEC-002"]


@pytest.mark.parametrize(
    "files",
    [
        {"l.php": "<?php\nLog::info($user->email);\nerror_log($email);\n"},
        {"l.cs": '_logger.LogInformation("signup {e}", user.Email);\n'},
    ],
)
def test_php_and_csharp_logs_are_read_since_feat_code_gaps(files):
    """These two were "not read" and Not Tested; with their parsers they are read, and the log is found."""
    r = scan(files)
    assert outcome(r, "CODE-SEC-002") == "Needs Review", r["checks"]["CODE-SEC-002"]
    res = raw(files)
    assert any(s["rule_id"] == "CODE-SEC-002" for s in res["signals"])
    assert not any(lang in " ".join(res["unproven"].values()) for lang in ("PHP", "C#"))


@pytest.mark.parametrize(
    "files,language",
    [
        ({"l.rb": 'Rails.logger.info "signup #{user.email}"\n'}, "Ruby"),
        ({"l.kt": 'Log.d("a", user.email)\nTimber.i(user.email)\n'}, "Kotlin"),
    ],
)
def test_languages_the_scan_does_not_read_are_never_passed(files, language):
    r = scan(files)
    assert outcome(r, "CODE-SEC-002") != "Passed"
    res = raw(files)
    for rule in ("CODE-SEC-002", "CODE-TP-002", "CODE-SEC-004"):
        if not any(s["rule_id"] == rule for s in res["signals"]):
            assert rule in res["unproven"] and rule not in res["executed"], rule
            assert language in res["unproven"][rule] and "1 " in res["unproven"][rule]


TP = {
    "var": ("t.js", "const payload = {email: user.email}; mixpanel.track('signup', payload);"),
    "obj": ("t.js", "mixpanel.identify(user);"),
    "api": (
        "t.js",
        "const api = axios.create({baseURL:'https://api.vendor.example'}); api.post('/c', {email: user.email});",
    ),
    "window": ("t.js", "window.gtag('event','x',{email:user.email}); window.fbq('init','1',{em:user.email});"),
    "mjs": ("t.mjs", "fetch('https://api.vendor.example',{body: user.email});"),
    "sess": (
        "t.py",
        "import requests\ns = requests.Session()\ns.post('https://api.vendor.example', json={'email': user.email})",
    ),
    "from": ("t.py", "from requests import post\npost('https://api.vendor.example', json={'email': user.email})"),
    "as": ("t.py", "import requests as rq\nrq.post('https://api.vendor.example', json={'email': user.email})"),
    "urllib": ("t.py", "import urllib.request\nurllib.request.urlopen('https://api.vendor.example/?e=' + user.email)"),
    "clevertap": ("t.js", "clevertap.onUserLogin.push({Site:{Email:user.email}});"),
    "todict": ("t.py", "import requests\nrequests.post('https://api.vendor.example', json=user.to_dict())"),
    "import": ("t.js", "import MoEngage from 'moengage-web-sdk';\nMoEngage.add_email(member.email);"),
    "require": ("t.js", "const mp = require('mixpanel');\nmp.people.set({ $email: customer.email });"),
}


@pytest.mark.parametrize("key", sorted(TP))
def test_personal_data_sent_to_another_company_is_found(key):
    fn, code = TP[key]
    base = {"app.js": JS_APP} if fn.endswith("js") else {"app.py": APP}
    r = scan({fn: code + "\n"}, base=base)
    assert outcome(r, "CODE-TP-002") == "Needs Review", r["checks"]["CODE-TP-002"]


@pytest.mark.parametrize(
    "fn,code",
    [
        ("t.js", "fetch('/api/profile',{method:'POST',body:JSON.stringify({email})});"),
        ("t.js", "fetch('./api/profile',{method:'POST',body:JSON.stringify({email})});"),
        ("t.py", "import requests\nrequests.post('https://api.vendor.example', json={'count': 1})"),
        ("t.js", "const api = axios.create({baseURL:'https://api.vendor.example'}); api.post('/c', {count: 1});"),
    ],
)
def test_calls_without_personal_data_or_to_the_app_itself_still_pass(fn, code):
    base = {"app.js": JS_APP} if fn.endswith("js") else {"app.py": APP}
    r = scan({fn: code + "\n"}, base=base)
    assert outcome(r, "CODE-TP-002") == "Passed", r["checks"]["CODE-TP-002"]


@pytest.mark.parametrize(
    "files",
    [
        {"h.py": "import hashlib\ndef make(pw): return hashlib.md5(pw.encode()).hexdigest()\n"},
        {
            "h.py": "import hashlib\ndef make(password):\n    h = hashlib.md5()\n    h.update(password.encode())\n    return h.hexdigest()\n"
        },
        {"h.js": "const ALG='md5'; crypto.createHash(ALG).update(password).digest('hex');\n"},
        {"h.py": "from hashlib import sha1\ndef make(passwd): return sha1(passwd.encode()).hexdigest()\n"},
        {"h.py": "import hashlib\ndef make(user_pin): return hashlib.new('md5', user_pin.encode()).hexdigest()\n"},
    ],
)
def test_a_password_hashed_with_md5_or_sha1_is_found(files):
    base = {"app.js": JS_APP} if next(iter(files)).endswith("js") else None
    r = scan(files, base=base)
    assert outcome(r, "CODE-SEC-004") == "Needs Review", r["checks"]["CODE-SEC-004"]


@pytest.mark.parametrize(
    "files",
    [
        {"h.py": "import hashlib\ndef etag(data): return hashlib.md5(data).hexdigest()\n"},
        {"h.js": "const ALG='sha256'; crypto.createHash(ALG).update(password).digest('hex');\n"},
        {"h.py": "import hashlib\ndef make(password): return hashlib.sha256(password.encode()).hexdigest()\n"},
    ],
)
def test_hashes_of_other_data_or_with_other_algorithms_still_pass(files):
    base = {"app.js": JS_APP} if next(iter(files)).endswith("js") else None
    r = scan(files, base=base)
    assert outcome(r, "CODE-SEC-004") == "Passed", r["checks"]["CODE-SEC-004"]


SENTRY = "import sentry_sdk\nsentry_sdk.init(dsn='https://k@o.ingest.example/1'{extra})\n"


@pytest.mark.parametrize(
    "pin,extra,expect",
    [
        ("sentry-sdk==3.0.1", "", "Needs Review"),  # version 3 collects more by default without data_collection
        ("sentry-sdk>=3.1", ", data_collection={'user_info': False}", "Passed"),
        ("sentry-sdk==2.19.0", ", send_default_pii=True", "Needs Review"),
        ("sentry-sdk==2.19.0", "", "Passed"),
        ("sentry-sdk[flask]~=2.5", ", send_default_pii=False", "Passed"),
    ],
)
def test_sentry_settings_are_read_with_the_sdk_version(pin, extra, expect):
    r = scan({"requirements.txt": pin + "\n", "obs.py": SENTRY.format(extra=extra)})
    assert outcome(r, "CODE-TP-002") == expect, r["checks"]["CODE-TP-002"]


def test_sentry_with_an_unknown_version_is_unproven():
    files = {"requirements.txt": "sentry-sdk\n", "obs.py": SENTRY.format(extra="")}
    res = raw(files)
    assert "CODE-TP-002" in res["unproven"] and "CODE-TP-002" not in res["executed"]
    assert "version" in res["unproven"]["CODE-TP-002"]
