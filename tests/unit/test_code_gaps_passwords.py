"""Part 1a of feat/code-gaps: a password with #, ; or // inside its value is found like the same password without
them (CODE-SEC-003), and a real comment after a value stays a comment. Made-up passwords only, built from parts so that
no file of this repository holds one."""

import shutil
from pathlib import Path

import pytest

from dpdp_guard import engine
from dpdp_guard.scanners import repo

PW = "Winter" + "#" + "2026xQ9"  # made up
PLAIN = PW.replace("#", "")


def found(tmp_path, files: dict):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    r = repo.scan_path(tmp_path)
    sigs = [s for s in r["signals"] if s["rule_id"] == "CODE-SEC-003"]
    outcome = engine.evaluate({"repo": r})["checks"]["CODE-SEC-003"]["outcome"]
    return sigs, outcome, r


FILES = {
    "settings.py": 'DB_PASSWORD = "{pw}"\n',
    "config.yml": 'db:\n  password: "{pw}"\n',
    "plain.yml": "db:\n  password: {pw}\n",
    ".env": "DB_PASSWORD={pw}\n",
    "quoted.env": 'DB_PASSWORD="{pw}"\n',
    "app.properties": "spring.datasource.password={pw}\n",
    "db.json": '{{"password": "{pw}"}}\n',
    "db.js": 'const password = "{pw}";\n',
    "settings.php": "<?php\n$db_password = '{pw}';\n",
    "obj.php": "<?php\nclass Db {{ function __construct() {{ $this->password = '{pw}'; }} }}\n",
    "config.rb": '@password = "{pw}"\n',
}


@pytest.mark.parametrize("name", sorted(FILES))
@pytest.mark.parametrize("sign", ["#", ";", "//"])
def test_a_password_with_a_sign_is_found_like_one_without(tmp_path, name, sign):
    pw = PW.replace("#", sign)
    sigs, outcome, _ = found(tmp_path / "a", {name: FILES[name].format(pw=pw)})
    assert any(s.get("confidence") == "Confirmed" for s in sigs), (name, sign, sigs)
    if shutil.which("gitleaks"):  # the same password without the sign, found by Gitleaks: the same answer
        _, plain, _ = found(tmp_path / "b", {name: FILES[name].format(pw=PLAIN)})
        assert outcome == plain == "Failed", (name, sign, outcome, plain)
    else:
        assert outcome == "Failed"


@pytest.mark.parametrize(
    "name,text",
    [
        (".env", "DB_PASSWORD= # set in the vault\n"),
        ("a.yml", "password: # set in the vault\n"),
        ("b.yml", "password: ${DB_PASS} # read from the environment\n"),
        ("c.py", 'DB_PASSWORD = os.environ["DB_PASSWORD"]  # was ' + PW + "\n"),
        ("d.ini", "password = ; asked at start\n"),
    ],
)
def test_a_comment_after_a_value_stays_a_comment(tmp_path, name, text):
    sigs, _, _ = found(tmp_path, {name: text})
    assert not [s for s in sigs if s.get("confidence") == "Confirmed"], sigs


def test_the_comment_is_not_part_of_the_value(tmp_path):
    # the value is Spring2026xQ; "#rotate;monthly" is a comment and must not make our own rule more certain
    sigs, _, _ = found(tmp_path, {".env": "DB_PASSWORD=Spring" + "2026xQ #rotate;monthly\n"})
    ours = [s for s in sigs if "value not kept" in s["evidence"]["snippet"]]
    assert ours and all(s.get("confidence") == "Possible" for s in ours)


# At least 50 look-alikes with #, ; or // that are not passwords: none may give a Confirmed finding (a Failed check)
LOOKALIKES = [
    *('PASSWORD_PATTERN = "^(?=.*\\d)(?=.*[#;]).{{8,}}$"', 'password_regex = "[A-Za-z0-9#;]{{10,}}"'),
    *(
        'PASSWORD_FIELD = "#id_password"',
        'password_selector = "#login-form-password"',
        'PASSWORD_INPUT = "input#pwd_field"',
    ),
    *(
        'password_reset_url = "https://acme.example/reset#token"',
        'PASSWORD_DOCS = "https://docs.example/auth#passwords"',
    ),
    *('password_help = "Use 8+ characters; mix #, ! and digits"', 'PASSWORD_HINT = "min-8;upper;lower;digit"'),
    *('password_policy = "length>=12;history=5;expiry=90"', 'PASSWORD_RULES = "len:12;sym:#!@;num:2"'),
    *('password_label = "Password #1"', 'PASSWORD_TITLE = "Choose a password // 8 or more"'),
    *('password_color = "#ff0000"', 'PASSWORD_BG = "#1e1e1e"', 'password_border = "#cccccc;"'),
    *('password_endpoint = "/api/v1//password/reset"', 'PASSWORD_ROUTE = "//auth/password"'),
    *('password_path = "./config//password.txt"', 'PASSWORD_FILE = "/run/secrets//db_password"'),
    *('password_env = "${{DB_PASSWORD}}"', 'PASSWORD = "%(DB_PASSWORD)s"', 'password = "{{{{ db_password }}}}"'),
    *('password = "<your-password#here>"', 'password = "changeme#123"', 'password = "example;password"'),
    *('PASSWORD_MASK = "########"', 'password_mask = "****;****"', 'PASSWORD_PLACEHOLDER = "Enter#password"'),
    *('password_column = "users.password_hash"', 'PASSWORD_KEY = "auth//password"', 'password_param = "pwd;user"'),
    *(
        'password_message = "Wrong password; try again"',
        'PASSWORD_ERROR = "#error-password"',
        'pwd_validation = "required;min:8"',
    ),
    *('password_strength = "weak;medium;strong"', 'PASSWORD_LENGTH = "12;16;20"', 'password_min = "8;"'),
    *(
        'password_prompt = "Password # "',
        'PASSWORD_TEXT = "Forgot password? // Reset it"',
        'password_note = "TODO#123"',
    ),
    *('password_sql = "SELECT password FROM users; --"', 'PASSWORD_QUERY = "UPDATE users SET password = ?;"'),
    *(
        'password_test_id = "login#password"',
        'PASSWORD_ARIA = "password;required"',
        'password_ref = "#/definitions/password"',
    ),
    *('PASSWORD_SCHEMA = "#/components/schemas/Password"', 'password_anchor = "#change-password"'),
    *('password_hash_algo = "argon2id;m=65536"', 'PASSWORD_HASHER = "django.contrib.auth.hashers#PBKDF2"'),
    *(
        'password_cookie = "pwd;Path=/;HttpOnly"',
        'PASSWORD_HEADER = "X-Password;required"',
        'password_doc = "see //wiki/passwords"',
    ),
    *('password = ""', "password = ''", 'password = "#"', 'password = ";"', 'password = "//"'),
    *('PASSWORD_EXAMPLE = "Pass#word1"', 'password_sample = "Test;1234"', 'PASSWORD_DUMMY = "dummy#pass"'),
]


def test_fifty_lookalikes_give_no_failed_check(tmp_path):
    assert len(LOOKALIKES) >= 50
    text = "".join(line.format() + "\n" for line in LOOKALIKES)
    sigs, outcome, _ = found(tmp_path, {"settings.py": text})
    confirmed = [s for s in sigs if s.get("confidence") == "Confirmed"]
    assert not confirmed, [(s["evidence"]["line"], LOOKALIKES[s["evidence"]["line"] - 1]) for s in confirmed]


def test_the_value_is_never_kept(tmp_path):
    _, _, r = found(tmp_path, {"a.py": f'DB_PASSWORD = "{PW}"\n'})
    assert "2026xQ9" not in str(r) and "Winter" not in str(r)


def test_twenty_runs_give_the_same_answer(tmp_path):
    first = None
    for i in range(20):
        sigs, outcome, _ = found(tmp_path / str(i), {"settings.py": f'DB_PASSWORD = "{PW}"\n'})
        got = (outcome, sorted(s.get("confidence") or "" for s in sigs))
        assert first is None or got == first
        first = got


assert Path(__file__).read_text().count(PW) == 0  # the made-up password is built at run time, never written here
