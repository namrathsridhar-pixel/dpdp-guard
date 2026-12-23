"""Stage A1, row 2 (specs/14-trustworthy-checks.md): checks are never switched off by a wrong guess.

Names held in dictionary keys and SQL text are personal-data names. A repository is a library only with positive signs
and no sign of a service; when the guess is not sure it is treated as a service and every check runs (section 10.5).
Made-up code only (specs/probes/code_probes.py.txt #basekeys, code2.py.txt #svc_*)."""

from code_trust_helpers import outcome, scan

KEYS = """from flask import Flask, request
app = Flask(__name__)
@app.post("/kyc")
def kyc():
    d = request.json
    db.execute("INSERT INTO people (aadhaar_number, pan_number, email) VALUES (?,?,?)", (d["aadhaar_number"], d["pan_number"], d["email"]))
    return "ok"
"""
FASTAPI = """from fastapi import FastAPI
api = FastAPI()
@api.post("/signup")
def signup(email: str, phone_number: str, aadhaar_number: str): return store(email, phone_number, aadhaar_number)
"""
NEST = """import { Controller, Post, Body } from '@nestjs/common';
@Controller('users')
export class UsersController { @Post('signup') signup(@Body() b) { const email = b.email; const phoneNumber = b.phone; return this.svc.create(email, phoneNumber); } }
"""
LARAVEL = "<?php\nRoute::post('/signup', fn($r) => User::create(['email'=>$r->email]));\n$email = 1; $phone = 2;\n"
SDK = "class Customer:\n    def create(self, name, email, contact, date_of_birth):\n        return self.client.post('/customers', {'email': email})\n"
CONTROL_CHECKS = ("CODE-CON-001", "CODE-RET-001", "CODE-SEC-005", "CODE-SEC-006", "CODE-SEC-007")


def kind(r):
    return r["inventory"]["repo"]["kind"]


def test_names_in_dictionary_keys_and_sql_text_switch_the_checks_on():
    r = scan({"kyc.py": KEYS}, base={})
    found = {i["category"] for i in r["inventory"]["repo"]["pii_fields"]}
    assert {"AADHAAR", "PAN", "EMAIL"} <= found, found
    for rule in CONTROL_CHECKS:
        assert outcome(r, rule) != "Not Applicable", rule


def test_names_inside_sentences_are_not_names():
    r = scan({"a.py": 'print("Please enter your email address")\nmsg = "Your phone will ring"\n'}, base={})
    found = {i["category"] for i in r["inventory"]["repo"]["pii_fields"]}
    assert not found & {"EMAIL", "PHONE"}, found


def test_a_sql_string_also_names_columns_in_javascript():
    r = scan({"q.js": "db.query('SELECT full_name, pan_number FROM members WHERE id = $1', [id]);\n"}, base={})
    found = {i["category"] for i in r["inventory"]["repo"]["pii_fields"]}
    assert "PAN" in found, found


def test_fastapi_with_any_variable_name_and_a_pyproject_is_a_service():
    r = scan({"main.py": FASTAPI, "pyproject.toml": '[project]\nname = "kyc-backend"\n'}, base={})
    assert kind(r)["kind"] == "service"
    for rule in ("CODE-CON-001", "CODE-RET-001", "CODE-DPR-001"):
        assert outcome(r, rule) != "Not Applicable", rule


def test_nestjs_whose_package_json_has_main_is_a_service():
    r = scan({"src/users.controller.ts": NEST, "package.json": '{"name":"kyc-backend","main":"dist/main.js"}'}, base={})
    assert kind(r)["kind"] == "service"
    assert outcome(r, "CODE-CON-001") != "Not Applicable"


def test_laravel_named_client_portal_is_a_service():
    r = scan(
        {"routes/api.php": LARAVEL, "composer.json": '{"name":"acme/client-portal","type":"project"}'},
        base={},
        name="client-portal",
    )
    assert kind(r)["kind"] == "service"
    assert outcome(r, "CODE-RET-001") != "Not Applicable"


def test_a_package_with_a_dockerfile_is_a_service():
    r = scan(
        {"acme/customer.py": SDK, "setup.py": "setup(name='acme-python')\n", "Dockerfile": "FROM python:3.12\n"},
        base={},
    )
    assert kind(r)["kind"] == "service"
    assert outcome(r, "CODE-CON-001") != "Not Applicable"


def test_a_published_client_library_with_no_service_sign_is_still_not_applicable():
    r = scan({"acme/customer.py": SDK, "setup.py": "setup(name='acme-python', packages=['acme'])\n"}, base={})
    k = kind(r)
    assert k["kind"] == "library" and k["sure"] is True and k["reasons"]
    for rule in ("CODE-CON-001", "CODE-RET-001", "CODE-DPR-001"):
        assert outcome(r, rule) == "Not Applicable", rule


def test_a_package_that_is_not_surely_a_library_is_checked_as_a_service():
    r = scan({"acme/customer.py": SDK, "setup.py": "setup(name='acme', packages=['acme'])\n"}, base={})
    k = kind(r)
    assert k["kind"] == "library" and k["sure"] is False and k["reasons"]
    for rule in ("CODE-CON-001", "CODE-RET-001", "CODE-DPR-001"):
        assert outcome(r, rule) != "Not Applicable", rule
    assert r["stats"]["repo"]["repo_kind"]["kind"] == "service"  # the report never says "does not apply" here
