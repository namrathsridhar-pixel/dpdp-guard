"""Faults of the code scan that were found on real public projects and repeated by a second reader: usual code that was
called a secret or a card number, and usual ways to send personal data away that were called "passed". Made-up values."""

import base64
import json
import random
import shutil
import string

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo
from dpdp_guard.validators import detect_all

R = random.Random(5)
LIVE = "sk_live_" + "".join(R.choice(string.ascii_letters + string.digits) for _ in range(24))
APP = {"src/app.js": "const express = require('express');\nconst app = express();\n"}
gitleaks = pytest.mark.skipif(not shutil.which("gitleaks"), reason="Gitleaks is not installed")


def scan(tmp_path, files, check):
    """(outcome, the findings of this check)"""
    root = tmp_path / "shop"
    for name, text in (APP | files).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    r = engine.evaluate({"repo": repo.scan_path(root)}, {"repo": "x"})
    return r["checks"][check]["outcome"], [f for f in r["findings"] if f["rule_id"] == check]


# ---------------------------------------------------------------- what is no password, key, card or phone number
@pytest.mark.parametrize(
    "line",
    [
        "'password' => 'required|min:8|confirmed',",
        "'password' => 'required|string|between:8,72',",
        "password: 'nullable|min:6|confirmed',",
        '"password": "पासवर्ड#1 दर्ज करें",',
        'newPassword: "கடவுச்சொல்-2",',
    ],
)
def test_rules_and_labels_are_no_passwords(line):
    assert repo._password_kind(line, False) is None


@pytest.mark.parametrize("value", ["Mumbai#2024kP", "Summer@2024xQ9", "abc|Def#12345z"])
def test_real_looking_passwords_stay(value):
    assert repo._password_kind(f'password = "{value}"', False) == "Confirmed"


@pytest.mark.parametrize(
    "text",
    [
        "color: 0.3137254901960784,",
        "correlation: 45012319-6961-4475-9a1d-1b2c3d4e5f60",
        'd="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285"',
        "x = 4.5395787636214861e+15",
    ],
)
def test_digits_of_something_longer_are_no_number_of_a_person(text):
    assert not [h for h in detect_all(text) if h[0] in ("CARD", "PHONE", "AADHAAR")]


@pytest.mark.parametrize(
    "text,kind",
    [
        ("call +91.98765.01234 now", "PHONE"),
        ("9876501234-Ravi", "PHONE"),
        ("Ring 9876501234. Then wait", "PHONE"),
        ("4539 5787 6362 1486-HDFC", "CARD"),
    ],
)
def test_the_usual_ways_to_write_a_number_are_still_read(text, kind):
    assert kind in [h[0] for h in detect_all(text)]


@pytest.mark.parametrize(
    "rule,line,code,doubt",
    [
        ("generic-api-key", 'filter(object_model="DailyRound", value__has_key="ventilator_fi02")', True, "no"),
        ("generic-api-key", 'PrivateKeyRegeneration = "pm-13632-private-key-regeneration";', True, "no"),
        ("generic-api-key", "var p = new P { EncryptionKey = organizationKeyB64 };", True, "no"),
        ("generic-api-key", "encryption_key: Zk3vQ9xT7mLw2RbN8cYh", False, ""),  # settings are written without quotes
        ("generic-api-key", 'api_key = "blue-Monday-42"', True, ""),  # people do choose secrets made of words
        ("stripe-access-token", f'require("stripe")("{LIVE}")', True, ""),
    ],
)
def test_a_name_beside_the_word_key_is_no_secret(rule, line, code, doubt):
    leak = {"RuleID": rule, "StartLine": 1}
    if "has_key" in line:
        leak["Match"] = 'has_key="REDACTED"'
    assert repo.secret_doubt([line], leak, code) == doubt


OPENAPI = "openapi: 3.0.0\ncomponents:\n  schemas:\n    Login:\n      example:\n        email: a@example.com\n        password: StrongPass123!x\n"


@pytest.mark.parametrize(
    "files",
    [
        {"spec.yaml": OPENAPI},
        {"api-docs/login.yaml": "Login:\n  password: StrongPass123!x\n"},
        {"src/a.js": "/**\n * @example\n * login({ password: 'StrongPass123!x' });\n */\nfunction login() {}\n"},
    ],
    ids=["description of an API", "folder api-docs", "comment that documents a call"],
)
def test_an_example_for_readers_is_a_question(tmp_path, files):
    outcome, found = scan(tmp_path, files, "CODE-SEC-003")
    assert outcome == "Needs Review" and found


@pytest.mark.parametrize(
    "line", ["const db = { password: 'StrongPass123!x' };", "// const db = { password: 'StrongPass123!x' };"]
)
def test_the_same_password_in_code_or_switched_off_code_is_a_fix(tmp_path, line):
    assert scan(tmp_path, {"src/a.js": line + "\n"}, "CODE-SEC-003")[0] == "Failed"


@gitleaks
def test_a_live_key_is_never_pushed_out_of_the_list(tmp_path):
    """Fifty possible finds filled the list, and the real key disappeared without a word."""
    weak = {f"conf/s{i}.properties": f"db.password=Winter{i}now\n" for i in range(60)}
    outcome, found = scan(tmp_path, weak | {"src/pay.js": f"require('stripe')('{LIVE}');\n"}, "CODE-SEC-003")
    assert outcome == "Failed" and "src/pay.js" in [f["evidence"]["file"] for f in found] and LIVE not in str(found)


@pytest.mark.parametrize(
    "path,shown",
    [
        ("src/pay/PaymentGatewayConfigurationService.js", "src/pay/PaymentGatewayConfigurationService.js"),
        ("tests/test_customer_can_change_the_address_after_payment.py",) * 2,
        ("up/9f86d081884c7d659a2feaa0c55ad015a3bf4f1b.js", "up/[redacted].js"),
        ("up/kX9vQ2mT7wLb4RzN8cYh3JpF6sGd1AeU.txt", "up/[redacted].txt"),
        ("a?token=1", "[redacted]"),
    ],
)
def test_a_long_file_name_is_shown_and_a_token_is_not(path, shown):
    assert repo._location(path) == shown


# ---------------------------------------------------------------- what may not be called "passed"
WEAK = {
    "a.cs": "public class A { byte[] F(string password) { return SHA1.HashData(Encoding.UTF8.GetBytes(password)); } }",
    "b.cs": "public class A { byte[] F(string password) { using var md5 = MD5.Create(); return md5.ComputeHash(B(password)); } }",
    "A.java": "public class A { String f(String password) { return DigestUtils.md5Hex(password); } }",
    "B.java": "public class B { String f(String password) { return DigestUtils.md5DigestAsHex(password.getBytes()); } }",
    "a.php": "<?php function f($password) { return hash('md5', $password); }",
    "a.py": "import hashlib\ndef digest(value):\n    return hashlib.md5(value.encode()).hexdigest()\ndef save(u, password):\n    u.p = digest(password)\n",
    "h.js": "const h = (data) => crypto.createHash('md5').update(data).digest('hex');\nconst hashIt = (x) => crypto.createHash('md5').update(x).digest('hex');\nuser.p = hashIt(password);\n",
}


@pytest.mark.parametrize("name", WEAK)
def test_a_password_with_a_weak_hash_is_never_passed(tmp_path, name):
    assert scan(tmp_path, {name: WEAK[name]}, "CODE-SEC-004")[0] == "Needs Review"


def test_a_weak_hash_of_something_else_is_no_find(tmp_path):
    files = {
        "m.go": "package a\nfunc f(password string) { a := smtp.CRAMMD5Auth(user, password)\n use(a) }\n",
        "t.cs": "public class T { byte[] F(byte[] secret) { var h = new HMACSHA1(secret); return h.Hash; } }",
        "e.js": "const etag = (body) => crypto.createHash('md5').update(body).digest('hex');\nres.set('ETag', etag(html));\n",
    }
    assert scan(tmp_path, files, "CODE-SEC-004")[0] == "Passed"


LOGS = {
    "A.java": 'public class A { void f(User u) { String to = u.getPhone(); log.info("SMS sent to {}", to); } }',
    "B.java": 'public class B { void f(LoginRequest loginRequest) { log.info("login {}", loginRequest); } }',
    "C.java": 'public class C { void f(Patient p) { log.info("Patient found {}", p.getName()); } }',
    "D.java": 'public class D { void f(String token) { log.info("bad JWT: {}", token); } }',
    "a.go": 'package a\nfunc f(u User) {\n\tto := u.Phone\n\tlog.Printf("SMS sent to %s", to)\n}\n',
    "a.php": "<?php function f($user) { $data = ['phone' => $user->phone]; Log::info('sent', $data); }",
    "b.php": "<?php function f($request) { Log::info('signup', $request->all()); }",
    "a.cs": 'public class A { void F(User u) { var to = u.Phone; _logger.LogInformation("SMS sent to {To}", to); } }',
    "b.cs": 'public class B { void F(RegisterRequest request) { _logger.LogInformation("New {@R}", request); } }',
}


@pytest.mark.parametrize("name", LOGS)
def test_personal_data_in_a_log_is_never_passed(tmp_path, name):
    assert scan(tmp_path, {name: LOGS[name]}, "CODE-SEC-002")[0] == "Needs Review"


NO_LOG = {
    "A.java": 'public class A { void f(User u) { String id = u.getId(); log.info("saved {}", id); } }',
    "B.java": 'public class B { void a(User u) { String to = u.getPhone(); } void b(String to) { log.info("go {}", to); } }',
    "a.js": "async function f(email) { const user = await db.user.create({ email }); logger.info({ id: user.id }); }",
    "a.php": "<?php function f($order) { $n = $order->count(); Log::info('orders', ['n' => $n]); }",
    "a.go": 'package a\nfunc f(user User) {\n\terr := save(user)\n\tlog.Printf("could not save: %v", err)\n}\n',
    "p.py": "def f(token):\n    logger.info('unexpected word %s in line', token)\n",
}


@pytest.mark.parametrize("name", NO_LOG)
def test_an_id_a_count_or_another_function_is_no_find(tmp_path, name):
    assert scan(tmp_path, {name: NO_LOG[name]}, "CODE-SEC-002")[0] == "Passed"


URL = "https://api.crm-vendor.example/leads"
SENT = {
    "sms.py": "import boto3\nsns = boto3.client('sns')\ndef f(p):\n    phone_number = p.phone_number\n    sns.publish(PhoneNumber=phone_number, Message='x')\n",
    "pay.py": "import razorpay\nclient = razorpay.Client(auth=(K, S))\ndef f(user):\n    client.customer.create({'email': user.email})\n",
    "st.py": "import stripe\ndef f(user):\n    stripe.Customer.create(email=user.email)\n",
    "A.java": f'public class A {{ void f(User u) {{ Map<String,Object> body = new HashMap<>(); body.put("email", u.getEmail()); restTemplate.postForObject("{URL}", body, String.class); }} }}',
    "a.go": f'package a\nfunc f(u User) {{\n\tpayload := map[string]string{{"email": u.Email}}\n\tb, _ := json.Marshal(payload)\n\thttp.Post("{URL}", "application/json", bytes.NewReader(b))\n}}\n',
    "a.cs": f'public class A {{ async Task F(User u) {{ var json = JsonSerializer.Serialize(new {{ email = u.Email }}); var content = new StringContent(json); await _httpClient.PostAsync("{URL}", content); }} }}',
    "a.php": f"<?php function f($user) {{ $payload = ['email' => $user->email]; Http::post('{URL}', $payload); }}",
    "pay.js": "const stripe = require('stripe')(process.env.KEY);\nasync function f(user) { await stripe.customers.create({ email: user.email }); }\n",
}


@pytest.mark.parametrize("name", SENT)
def test_personal_data_for_another_company_is_never_passed(tmp_path, name):
    assert scan(tmp_path, {name: SENT[name]}, "CODE-TP-002")[0] == "Needs Review"


def test_what_the_scan_cannot_see_is_no_pass(tmp_path):
    """The payload comes from somewhere else: the scan does not know what is in it, and says so with the place."""
    files = {"a.php": f"<?php function f($payload) {{ Http::post('{URL}', $payload); }}"}
    outcome, _ = scan(tmp_path, files, "CODE-TP-002")
    assert outcome == "Not Tested"


def test_a_number_only_for_another_company_still_passes(tmp_path):
    files = {"a.php": f"<?php function f($order) {{ Http::post('{URL}', ['total' => $order->total]); }}"}
    assert scan(tmp_path, files, "CODE-TP-002")[0] == "Passed"


def token(end):
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
    return (
        part({"alg": "HS256", "typ": "JWT"})
        + "."
        + part({"sub": "made-up", **end})
        + "."
        + "x9Kq2LmT7wRb4ZsN8cYh3JpF6vGd1AeU"
    )


@pytest.mark.parametrize(
    "end,doubt",
    [({"exp": 1589300724}, repo.EXPIRED), ({"exp": 4102444800}, ""), ({}, "")],
    ids=["expired", "still works", "says nothing"],
)
def test_a_saved_sign_in_token_is_a_question_only_when_it_has_expired(end, doubt):
    line = f'"value": "Bearer {token(end)}"'
    assert repo.secret_doubt([line], {"RuleID": "jwt", "StartLine": 1}) == doubt
    assert not repo.in_example("document/postman/shop.postman_collection.json", [line], 1)


@pytest.mark.parametrize("ends,sure", [(1_600_000_000, False), (4_000_000_000, True)])
def test_a_token_in_an_old_version_is_judged_like_one_in_the_files(tmp_path, monkeypatch, ends, sure):
    """A sign-in token that ended years ago was "please check" in the files of today and a Fix in an old version."""
    import base64
    import json
    import subprocess

    part = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip("=")  # noqa: E731
    token = f"{part({'alg': 'HS256', 'typ': 'JWT'})}.{part({'sub': 'made-up', 'exp': ends})}.{'c2lnbmF0dXJl' * 3}"
    git = lambda *a: subprocess.run(  # noqa: E731
        ["git", "-C", str(tmp_path), "-c", "user.name=x", "-c", "user.email=x@example.com", *a],
        check=True,
        capture_output=True,
    )
    (tmp_path / "auth.js").write_text(f"const t = '{token}';\n")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "one")
    (tmp_path / "auth.js").write_text("const t = process.env.TOKEN;\n")
    git("commit", "-qam", "two")
    leak = {"RuleID": "jwt", "File": "auth.js", "StartLine": 1, "Date": "2026-01-01", "Match": "REDACTED"}
    first = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-list", "--reverse", "HEAD"], capture_output=True, text=True
    ).stdout.split()[0]
    monkeypatch.setattr(repo, "_history_gitleaks", lambda *a: [{**leak, "Commit": first}])
    monkeypatch.setattr(repo, "run_gitleaks", lambda root, **_: [])
    r = repo.scan_path(tmp_path, history_commits=10)
    got = [s for s in r["signals"] if s["rule_id"] == "CODE-SEC-003"]
    assert len(got) == 1 and (got[0].get("confidence") != "Possible") is sure
    assert ("has expired" in got[0]["evidence"]["reason"]) is not sure
