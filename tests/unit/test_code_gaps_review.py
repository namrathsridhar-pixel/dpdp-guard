"""Found in the review of feat/code-gaps: pointers to a secret are no secret, long lines, and a hostile .git folder."""

import subprocess
import time

import pytest

from dpdp_guard.scanners import repo

# Where a password is kept, not the password: the safe way to do it must never be reported as a password in the code.
POINTERS = """
arn:aws:secretsmanager:ap-south-1:123456789012:secret/db#7
arn:aws:ssm:ap-south-1:123456789012:parameter/prod/db/pass1,x
projects/123/secrets/db-access/versions/7
projects/shop-7/secrets/db;latest9
ssm:/prod/db/access#12ab
vault:secret/data/shop/db#value7
op://Prod/db9/credential#x1
sm://project-7/db-secret#latest
gcp-sm://projects/91/secrets/db,v2
kv/data/prod/db1#current
azure-kv:shop-vault-7/db-secret#a1
keyvault:shop7/secrets/db;version=3
file:/run/secrets/db1#main
secret:prod/mysql7/admin#key1
k8s:shop-7/db-credentials#data1
conjur:prod/db7/user#cred
""".split()
REAL = ["Zq8#vT2!mL9x", "gT5/hY8+kW2q", "a7:Kd9/pQ#2zW", "R7$gh!2kLq9w", "x/9Kd#72LmQp"]


@pytest.mark.parametrize("value", POINTERS)
@pytest.mark.parametrize("line", ['db_password = "{}"', "DB_PASSWORD={}", "password: '{}'"])
def test_a_pointer_to_a_secret_is_never_a_proven_password(value, line):
    assert repo._password_kind(line.format(value), True) != "Confirmed"


def test_a_long_encrypted_value_is_not_a_password():
    blob = "AQICAHhX/3k+" + "Zk9q/T7+" * 30 + "=="
    assert repo._password_kind(f"DB_PASSWORD={blob}", True) != "Confirmed"


@pytest.mark.parametrize("value", REAL)
def test_a_real_password_is_still_found(value):
    assert repo._password_kind(f'db_password = "{value}"', True) == "Confirmed"


def test_a_very_long_line_is_read_quickly_and_a_password_in_it_is_found():
    t0 = time.perf_counter()
    for part in ("password_", "a.b-", "server=a;b=c;", 'key="password'):
        repo._password_kind(part * (100_000 // len(part)), True)
    assert time.perf_counter() - t0 < 10
    line = "var a=1;" * 40_000 + ' db_password = "Zq8#vT2!mL9x"; ' + "var b=2;" * 40_000
    assert repo._password_kind(line, True) == "Confirmed"


def test_a_hostile_git_folder_cannot_start_a_program(tmp_path):
    """A folder that somebody sent may hold its own git settings: reading its history must not run what they name."""
    root, mark = tmp_path / "r", tmp_path / "started"
    root.mkdir()
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    for i in range(2):
        (root / "a.env").write_text(f"DB_PASSWORD=Zq8#vT2!mL9x{i}\n")
        (root / ".gitattributes").write_text("*.env diff=evil\n")
        git("add", "-A")
        git("commit", "-qm", f"c{i}")
    evil = tmp_path / "evil.sh"
    evil.write_text(f'#!/bin/sh\ntouch "{mark}"\ncat "$1" 2>/dev/null\n')
    evil.chmod(0o755)
    git("config", "diff.evil.textconv", str(evil))
    git("config", "diff.evil.command", str(evil))
    git("config", "log.showSignature", "true")
    git("config", "gpg.program", str(evil))
    git("config", "core.fsmonitor", str(evil))
    got = repo.read_history(root, 50, time.monotonic() + 30)
    assert got["commits_read"] == 2 and got["found"]
    assert not mark.exists()


# ---------------------------------------------------------------- what Gitleaks reports without proof
@pytest.mark.parametrize(
    "rule, text, secret",
    [
        # found in real public projects: the web address of a product, and code that puts a key together
        ("generic-api-key", '"url_key": "urban-slate-mens-grey-denim-jeans-28",', False),
        ("generic-api-key", '"sort_key": "price-low-to-high-2024",', False),
        ("generic-api-key", "'cache_key' => 'products.category.men.shoes.42',", False),
        ("generic-api-key", 'translation_key = "checkout_payment_method_title_1"', False),
        (
            "private-key",
            'return "-----BEGIN PRIVATE KEY-----\\n".chunk_split($body, 64)."-----END PRIVATE KEY-----";',
            False,
        ),
        ("generic-api-key", "apiKey: 'e9d7b5be73f29af4030535a726ec7196',", True),
        ("generic-api-key", '"Token": "6168DB8D-DC58-4094-AF24-483278923590"', True),
        ("generic-api-key", "last_fm_session_key: 12OcZD8_lsuGEFvxxY0k4lJihOYBZGWa", True),
        ("generic-api-key", 'secret_key = "kd93-fk20-qp7x-zz81-mm3v"', True),
        ("generic-api-key", 'api_secret = "wkqe-rtzu-mvnx-tyui"', True),
        ("private-key", "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7\n", True),
        ("aws-access-token", 'key = "AKIAIOSFODNN7ABCDEFG"', True),
    ],
)
def test_a_name_with_key_in_it_is_no_proof(tmp_path, rule, text, secret):
    (tmp_path / "a.txt").write_text("x\n" + text)
    assert repo.is_a_secret(tmp_path / "a.txt", {"RuleID": rule, "StartLine": 2}) is secret


def test_a_file_that_cannot_be_read_again_keeps_the_find(tmp_path):
    assert repo.is_a_secret(tmp_path / "gone.txt", {"RuleID": "generic-api-key", "StartLine": 2})
