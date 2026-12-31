"""What a developer found in the pilot test (31 December 2026), each as a test. Made-up code and data only."""

import shutil
import subprocess

import pytest

from dpdp_guard import report
from dpdp_guard.report import run_scan

APP = "const express=require('express');const app=express();app.use(express.json());\n"
PW = "Tr0ub4dor-Horse-77"


def scan(tmp_path, files):
    for name, text in files.items():
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text + "\n", encoding="utf-8")
    return run_scan(repo_url=str(tmp_path), allow_local=True)


def of(r, rule, key="findings"):
    return [f for f in r[key] if f["rule_id"] == rule]


# ---------------------------------------------------------------- 4: a login that is logged never says "Passed"
LOGIN = "app.post('/login',(req,res)=>{%s;res.end()});"
LOGGED = {
    "own function": {"a.js": APP + "function log(m,d){console.log(m,d)}\n" + LOGIN % "log('login',req.body)"},
    "own arrow function": {
        "a.js": APP + "const note=(m,d)=>console.log(m,JSON.stringify(d));\n" + LOGIN % "note('x',req.body)"
    },
    "own function in another file": {
        "util/say.js": "exports.say=function say(event,data){logger.info(event,data)};",
        "a.js": APP + "const {say}=require('./util/say');\n" + LOGIN % "say('login',req.body)",
    },
    "own object": {"a.js": APP + "const audit=require('./audit');\n" + LOGIN % "audit.write('login',req.body)"},
    "own object in camel case": {"a.js": APP + LOGIN % "activityLog.add(req.body)"},
    "morgan token": {
        "a.js": APP
        + "morgan.token('body',req=>JSON.stringify(req.body));app.use(morgan(':url :body'));\n"
        + LOGIN % "x()"
    },
    "pino serializer": {
        "a.js": APP + "app.use(pinoHttp({serializers:{req(req){return {b:req.raw.body, c:req.body}}}}));"
    },
    "python function": {
        "a.py": "import logging\nfrom flask import Flask, request\napp = Flask(__name__)\n\n\ndef note(event, data):\n"
        "    logging.info('%s %s', event, data)\n\n\n@app.post('/login')\ndef login():\n    note('login', request.json)\n    return {}"
    },
    "python object": {
        "a.py": "from flask import Flask, request\napp = Flask(__name__)\n\n\n@app.post('/login')\ndef login():\n"
        "    audit.write('login', request.json)\n    return {}"
    },
}
QUIET = {  # a request goes to a function, but no log is written
    "saved": {"a.js": APP + "function save(m,d){return db.users.insertOne(d)}\n" + LOGIN % "save('login',req.body)"},
    "checked": {"a.js": APP + "function check(d){return schema.parse(d)}\n" + LOGIN % "check(req.body)"},
    "only the number is logged": {
        "a.js": APP + "function note(d){console.log('saved',d.id)}\n" + LOGIN % "note(req.body)"
    },
    "a blog": {"a.js": APP + LOGIN % "blog.save(req.body)"},
    "a dialog": {"a.js": APP + LOGIN % "dialog.open(req.body)"},
    "a catalogue": {"a.js": APP + LOGIN % "catalog.find(req.body)"},
    "two functions with one name": {
        "a.js": APP + "function put(d){console.log(d)}\n",
        "b.js": "function put(d){return db.save(d)}\nmodule.exports=(req)=>put(req.body);",
    },
}


@pytest.mark.parametrize("name", LOGGED)
def test_a_logged_login_never_passes(tmp_path, name):
    r = scan(tmp_path, LOGGED[name])
    assert r["rule_status"]["CODE-SEC-002"] == "REVIEW", r["rule_status"]["CODE-SEC-002"]
    assert of(r, "CODE-SEC-002")


@pytest.mark.parametrize("name", QUIET)
def test_a_request_that_is_not_logged_is_no_find(tmp_path, name):
    assert not of(scan(tmp_path, QUIET[name]), "CODE-SEC-002")


# ---------------------------------------------------------------- 7: "committed" only when Git holds the file
def git(root, *a):
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
        check=True,
        capture_output=True,
    )


def in_git(tmp_path, ignored="", tracked=(".gitignore", "a.js")):
    (tmp_path / ".gitignore").write_text(ignored)
    (tmp_path / "a.js").write_text("const x = 1;\n")
    (tmp_path / ".env").write_text(f"DB_PASSWORD={PW}\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-f", *tracked)
    git(tmp_path, "commit", "-qm", "one")
    return run_scan(repo_url=str(tmp_path), allow_local=True)


def test_a_password_that_git_ignores_is_not_called_committed(tmp_path):
    r = in_git(tmp_path, ".env\n")
    assert not of(r, "CODE-SEC-003")
    seen = of(r, "CODE-SEC-003", "sample_findings")
    assert seen and "Git ignores" in seen[0]["evidence"]["reason"] and PW not in str(r)


def test_a_password_that_the_next_commit_could_share_is_a_question(tmp_path):
    r = in_git(tmp_path)
    found = of(r, "CODE-SEC-003")
    assert found and r["rule_status"]["CODE-SEC-003"] == "REVIEW" and "next commit" in found[0]["evidence"]["reason"]


def judged_as_before(r):
    """Gitleaks proves a password: "Failed". Without that program only our own rule reads it, and that one asks. In both
    cases it is counted, and nothing about Git softens it."""
    found = of(r, "CODE-SEC-003")
    assert found and r["rule_status"]["CODE-SEC-003"] == ("FAIL" if shutil.which("gitleaks") else "REVIEW")
    assert not any("next commit" in f["evidence"].get("reason", "") for f in found)
    assert not [f for f in r["sample_findings"] if f["rule_id"] == "CODE-SEC-003"]


def test_a_password_in_git_is_found_as_before(tmp_path):
    r = in_git(tmp_path, ".env\n", (".gitignore", "a.js", ".env"))
    judged_as_before(r)


def test_without_git_a_password_is_found_as_before(tmp_path):
    judged_as_before(scan(tmp_path, {".env": f"DB_PASSWORD={PW}"}))


def test_the_settings_of_a_strange_repository_start_no_program(tmp_path):
    import sys

    if sys.platform == "win32":
        pytest.skip("the made-up program is a shell script")
    mark, prog = tmp_path / "started", tmp_path / "prog.sh"
    prog.write_text(f"#!/bin/sh\ntouch {mark}\n")
    prog.chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.js").write_text("const x = 1;\n")
    (repo / ".env").write_text(f"DB_PASSWORD={PW}\n")
    git(repo, "init", "-q")
    git(repo, "add", "a.js")
    git(repo, "commit", "-qm", "one")
    for k in ("core.fsmonitor", "core.sshCommand", "core.pager", "core.askPass"):
        git(repo, "config", k, str(prog))
    assert of(run_scan(repo_url=str(repo), allow_local=True), "CODE-SEC-003") and not mark.exists()


# ---------------------------------------------------------------- 6: the organisation's own number
@pytest.mark.parametrize(
    "line",
    [
        'export const BUSINESS_WHATSAPP = "+919812345670";',
        'export const companyWhatsapp = "919812345670";',
        'export const whatsappBusinessNumber = "9812345670";',
        'export const OFFICE_PHONE = "9812345670";',
    ],
)
def test_a_business_number_is_no_find(tmp_path, line):
    assert not of(scan(tmp_path, {"src/config.js": line}), "CODE-SEC-001")


@pytest.mark.parametrize(
    "file,line",
    [
        ("src/config.js", 'export const WHATSAPP_NUMBER = "919812345670";'),
        ("src/constants.ts", 'export const CONTACT_PHONE = "9812345670";'),
        (".env", "NEXT_PUBLIC_WHATSAPP=919812345670"),
        ("settings.py", 'CONTACT_NUMBER = "9812345670"'),
    ],
)
def test_a_number_in_the_settings_is_a_question_not_critical(tmp_path, file, line):
    r = scan(tmp_path, {file: line})
    assert (
        r["rule_status"]["CODE-SEC-001"] == "REVIEW" and "own number" in of(r, "CODE-SEC-001")[0]["evidence"]["reason"]
    )


@pytest.mark.parametrize(
    "file,line",
    [
        ("src/config.js", 'export const owner = { name: "Meena Iyer", phone: "9812345670" };'),
        ("src/users.js", 'const WHATSAPP_OF_MEENA = "9812345670"; // customer'),
    ],
)
def test_a_persons_number_is_found_as_before(tmp_path, file, line):
    assert scan(tmp_path, {file: line})["rule_status"]["CODE-SEC-001"] == "FAIL"


# ---------------------------------------------------------------- 10: an example only in the language of the project
def test_an_example_is_never_in_another_language(tmp_path):
    r = scan(
        tmp_path,
        {"package.json": "{}", "server.js": APP + "app.post('/x',(req,res)=>{const {email}=req.body;save(email)});"},
    )
    assert report.languages(r) == {"javascript"}
    for rid in ("CODE-CON-001", "CODE-RET-001", "CODE-SEC-006"):
        assert "python" not in report.examples_for(r, rid)
    assert "javascript" in report.examples_for(r, "CODE-CON-002")


def test_a_project_in_python_gets_python(tmp_path):
    r = scan(tmp_path, {"a.py": "email = input()\nsave(email)"})
    assert set(report.examples_for(r, "CODE-RET-001")) == {"python"}


# ---------------------------------------------------------------- 5: an address inside a network is refused in the form
@pytest.mark.parametrize(
    "url", ["10.0.0.5", "http://192.168.1.4/x", "http://intranet", "http://portal.internal/", "[::1]"]
)
def test_an_inside_address_is_known_without_asking_anybody(url):
    from dpdp_guard.scanners.website import inside_a_network, normalise, prepare_url

    try:
        assert inside_a_network(prepare_url(url))
    except ValueError:
        pass  # refused even earlier, as no address of a website
    with pytest.raises(ValueError) as e:
        normalise(url)
    assert "DPDP_" not in str(e.value)


@pytest.mark.parametrize("url", ["https://shop.example/", "https://example.in", "http://93.184.216.34/"])
def test_a_public_address_is_not_refused(url):
    from dpdp_guard.scanners.website import inside_a_network

    assert not inside_a_network(url)


def test_the_form_says_it_before_a_scan_starts(env, monkeypatch):
    from helpers import as_user, member

    import dpdp_guard.app as app_mod

    monkeypatch.setattr(app_mod.POOL, "submit", lambda *a, **k: None)
    _, _, storage = env
    c = as_user(env, member(storage, "asha", ["admin"])["id"])
    r = c.post("/scan", data={"mode": "website", "site_url": "10.0.0.5"}, follow_redirects=False)
    assert r.status_code == 400 and "inside a network" in r.text and not storage.list_scans(5)


# ---------------------------------------------------------------- 9 and 11
@pytest.mark.parametrize(
    "name", ["medicines", "current_medications", "treatment_plan", "family_history", "lab_results", "icd_code"]
)
def test_health_words_are_known(name):
    from dpdp_guard.datatypes import ColumnClassifier

    assert ColumnClassifier().classify(name) == "HEALTH"


@pytest.mark.parametrize(
    "name", ["medicine_price", "medicine_id", "drug_store_id", "surgery_slots", "lab_name", "treatment_fee"]
)
def test_words_about_a_shop_are_not_health(name):
    from dpdp_guard.datatypes import ColumnClassifier

    assert ColumnClassifier().classify(name) != "HEALTH"


def test_the_form_says_which_sectors_have_questions():
    from dpdp_guard import policy

    q = next(q for q in policy.questions("organisation") if q["id"] == "sectors")
    assert "Insurance" in q["help"] and "general duties" in q["help"]


HEALTH_LOOK_ALIKES = """
medicine_price medicine_id medicine_name medicine_category medicine_stock medicine_code medicine_brand
medicine_count medicine_shelf medicine_supplier medication_id medication_name medication_price medication_code
medication_type medication_form drug_store_id drug_name drug_price drug_code drug_license drug_category dosage_form
dosage_unit surgery_slots surgery_id surgery_room surgery_name surgery_address surgery_phone lab_name lab_id
lab_address lab_partner lab_fee lab_results_url lab_results_ready lab_results_count treatment_fee treatment_id
treatment_name treatment_room treatment_type treatment_duration treatment_plan_id treatment_plan_name
treatment_plan_price treatment_plant family_history_id family_plan family_name_history icd_version icd_code_id
icd_chapter icd_code_version vaccination_center vaccination_slots vaccination_camp vaccination_status_id
vaccine_name vaccine_stock medicines_available medicines_count
""".split()


def test_health_words_against_more_than_50_look_alikes():
    from dpdp_guard.datatypes import ColumnClassifier

    names = ColumnClassifier()
    assert len(HEALTH_LOOK_ALIKES) >= 50
    assert not [w for w in HEALTH_LOOK_ALIKES if names.classify(w) == "HEALTH"]


@pytest.mark.parametrize(
    "table, column, kind",
    [
        ("products", "medicines", None),
        ("icd_codes", "icd_code", None),
        ("packages", "treatment_plan", None),
        ("patients", "medicines", "HEALTH"),
        ("visits", "icd_code", "HEALTH"),
        ("patient_plans", "treatment_plan", "HEALTH"),  # about a person, whatever else the name says
    ],
)
def test_a_table_of_goods_or_codes_is_not_about_people(table, column, kind):
    from dpdp_guard.datatypes import ColumnClassifier

    assert ColumnClassifier().classify(column, table) == kind


# ---------------------------------------------------------------- the new pages say the same
def test_what_is_not_counted_is_listed_among_the_checks(tmp_path):
    from dpdp_guard import result
    from dpdp_guard.report import env

    r = in_git(tmp_path, ".env\n", (".gitignore", "a.js"))
    (one,) = result.apart(r)
    assert one["places"] == [".env, line 1"] and "Git ignores" in one["why"]
    assert not [x for x in result.rows(r) if x["rule"] == "CODE-SEC-003"]
    page = env.get_template("_checks.html").render(checks=result.checks(r))
    assert "Seen, but not counted" in page and ".env, line 1" in page and PW not in page


def test_the_quick_check_refuses_an_inside_address_in_its_form():
    from dpdp_guard.scanners.website import INSIDE
    from dpdp_guard.web import targets

    assert targets.website_url_error("http://10.0.0.5/") == INSIDE
    assert targets.website_url_error("http://intranet.example.internal/") == INSIDE
