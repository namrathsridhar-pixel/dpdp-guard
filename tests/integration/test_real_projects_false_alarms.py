"""Results of the code scan that were wrong on real public projects, each repeated with a made-up twin. A wrong "Failed"
sends people to change a key that is no secret, or a number that is not of a person."""

import random
import string

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo, worded

R = random.Random(12)
APP = {"app/src/main/java/in/demo/Shop.kt": "package in.demo\n\nclass Shop {\n  fun open(): Boolean = true\n}\n"}
APP_KEY = "AIza" + "".join(R.choice(string.ascii_letters + string.digits + "-_") for _ in range(35))
SITE_KEY = "6L" + "".join(R.choice(string.ascii_letters + string.digits) for _ in range(38))
SECRET = "".join(R.choice(string.ascii_letters + string.digits) for _ in range(40))
PHONE = "98451" + "37206"


def scan(tmp_path, files, check):
    """(outcome, the findings of this check that count, the ones in test and sample data)"""
    root = tmp_path / "shop"
    for name, text in (APP | files).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    r = engine.evaluate({"repo": repo.scan_path(root)}, {"repo": "x"})
    mine = lambda k: [f for f in r[k] if f["rule_id"] == check]
    return r["checks"][check]["outcome"], mine("findings"), mine("sample_findings")


# ---------------------------------------------------------------- folders with tests that have another name than "test"
@pytest.mark.parametrize(
    "path",
    [
        "app/src/androidTest/java/in/demo/TestData.kt",
        "app/src/integrationTest/kotlin/in/demo/Data.kt",
        "shared/src/commonTest/kotlin/Data.kt",
        "core/src/testFixtures/java/in/demo/Data.java",
        "api-test/src/main/resources/create.yml",
        "integration-tests/data/person.json",
        "e2e_tests/data/person.json",
    ],
)
def test_values_in_a_test_folder_never_fail(tmp_path, path):
    assert repo.is_sample(path)
    outcome, counted, sample = scan(tmp_path, {path: f'user_phone_number: "{PHONE}"\n'}, "CODE-SEC-001")
    assert outcome != "Failed" and not counted and sample  # still listed, in the group for test data


@pytest.mark.parametrize(
    "path",
    [
        "src/labTest/Booking.java",
        "src/bloodTest/java2/Booking.java",
        "lab-test/src/booking.py",
        "covid-tests/booking.py",
        "src/contest/java/Entry.java",
        "src/latest/java/Entry.java",
        "test-booking/app.py",
        "stress-test/patient.py",  # an examination of the heart
        "api/tester.py",
    ],
)
def test_a_product_that_books_tests_is_no_test_folder(path):
    assert not repo.is_sample(path)


# ---------------------------------------------------------------- a part of a UUID is no passport number
UUIDS = ["b3456789-ba75-4c1d-9f0e-35b3e7adc0b2", "a1234567-e0c8-4ae1-b0fd-47b1c2e2bc8f"]


@pytest.mark.parametrize("value", UUIDS)
def test_a_part_of_a_uuid_is_no_passport_number(tmp_path, value):
    line = f'    bpPassportUuid = UUID.fromString("{value}"),\n'
    assert not [x for x in worded.find(line) if x[0] == "PASSPORT"]
    outcome, counted, _ = scan(tmp_path, {"app/src/main/java/in/demo/Ids.kt": line}, "CODE-SEC-001")
    assert outcome == "Passed" and not counted


@pytest.mark.parametrize(
    "line", ['passport_no = "M8234567"', "passport no. M8234567-ba75 issued", "Passport: M8234567"]
)
def test_a_passport_number_is_still_found(line):
    assert [x[0] for x in worded.find(line)][:1] == ["PASSPORT"]


# ---------------------------------------------------------------- what is no secret
@pytest.mark.parametrize("keys", ["shift+arrowLeft", "ctrl+shift+enter", "cmd+backspace", "Ctrl+Alt+PageDown"])
def test_a_key_of_the_keyboard_is_no_secret(keys):
    leak = {"RuleID": "generic-api-key", "StartLine": 1}
    assert repo.secret_doubt([f'{{ "key": "{keys}", "action": "go-back" }},'], leak, False) == "no"


PUBLIC = [
    ("gcp-api-key", "app/google-services.json", f'          "current_key": "{APP_KEY}"'),
    ("gcp-api-key", "ios/App/GoogleService-Info.plist", f"<key>API_KEY</key><string>{APP_KEY}</string>"),
    ("generic-api-key", ".env", f"APP_RECAPTCHA_SITE_KEY={SITE_KEY}"),
    ("generic-api-key", "src/application.properties", f"shop.captcha.sitekey={SITE_KEY}"),
]


@pytest.mark.parametrize(("rule", "path", "line"), PUBLIC)
def test_a_key_that_every_visitor_gets_is_a_question(rule, path, line):
    """The key of a Firebase app stands in every copy of the app, the site key of a captcha in every page."""
    assert "every" in repo.secret_doubt([line], {"RuleID": rule, "StartLine": 1}, False, path)


@pytest.mark.parametrize(
    ("rule", "path", "line"),
    [
        ("gcp-api-key", "src/maps.py", f'KEY = "{APP_KEY}"'),  # a server may use it: it can cost money
        ("generic-api-key", ".env", f"APP_RECAPTCHA_SECRET_KEY={SECRET}"),
        ("generic-api-key", ".env", f"SITE_SECRET_KEY={SECRET}"),
        ("generic-api-key", "src/application.properties", f"shop.captcha.secretkey={SECRET}"),
        ("generic-api-key", "app/google-services.json", f'"client_secret": "{SECRET}"'),
    ],
)
def test_a_real_secret_stays_proven(rule, path, line):
    assert repo.secret_doubt([line], {"RuleID": rule, "StartLine": 1}, False, path) == ""


@pytest.mark.parametrize(
    "line",
    [
        '"url_key": "ab-riverstone-sandals-3-5y",',
        '"url_key": "kids-raincoat-2t-4t-blue",',
        "slug: 'summer-kurta-xl-2pc-set',",
        '"permalink" = "winter-shawl-90x200cm-red"',
    ],
)
def test_the_web_address_of_a_product_is_no_secret(line):
    """url_key holds the last part of the address of a page; every visitor sees it."""
    leak = {"RuleID": "generic-api-key", "StartLine": 1, "Match": ""}
    assert repo.secret_doubt([line], leak, path="data/products.json") == "no"


@pytest.mark.parametrize(
    "line",
    [
        '"url_key": "9f3kQz-77Lmx2-Vb81Tn-c0Pw5e",',
        '"api_key": "ab-riverstone-sandals-3-5y",',
        '"url_signing_key": "ab-riverstone-sandals-3-5y",',
        '"slug_secret": "summer-kurta-xl-2pc-set",',
    ],
)
def test_a_random_value_or_another_key_stays(line):
    leak = {"RuleID": "generic-api-key", "StartLine": 1, "Match": ""}
    assert repo.secret_doubt([line], leak, path="data/products.json") != "no"
