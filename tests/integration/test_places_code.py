"""A code result shown as places: one line once, the lines around it with every value hidden, a fix for exactly that line,
one checklist for what the law expects, and who receives which data."""

import json

import pytest
from helpers import as_user, member

from dpdp_guard import engine, places, places_code, points
from dpdp_guard.report import public_json, run_scan, to_sarif

MAIN = """import hashlib, logging, requests
from fastapi import FastAPI
app = FastAPI()
log = logging.getLogger("portal")
DB_PASSWORD = "Pr0d-Xq92kTzLmv"

@app.post("/learners")
def register(full_name: str, email: str, mobile_no: str, aadhaar_number: str):
    # ask Ravi Kumar before you change this
    log.info(f"Registering Ravi {full_name} aadhaar={aadhaar_number} mobile={mobile_no}")
    hashed = hashlib.md5(password.encode()).hexdigest()
    requests.post("https://crm.example.com/ravi", json={"email": email, "mobile": mobile_no})
    return {"ok": True}
"""
SIGNUP = """const app = require("express")();
app.post("/signup", (req, res) => {
  const { email, phone } = req.body;
  console.log("new signup of Ravi", email, phone);
  analytics.track("Signed up", { email, phone });
});
"""
HIDDEN = ("Pr0d", "Xq92", "Ravi", "Kumar", "crm.example", "kT9x")


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    root = tmp_path_factory.mktemp("portal")
    for path, text in {
        "app/main.py": MAIN,
        "web/signup.js": SIGNUP,
        ".env": "SMTP_PASSWORD=kT9x-Lmv83-qwPz\n",
        "package.json": '{"dependencies":{"express":"4.0.0","react-ga":"3.0.0","@segment/analytics-node":"1.0.0"}}',
        ".github/CODEOWNERS": "* @acme/platform\n/app/ @acme/portal-team\n/web/ ravi@acme.example @ravi-kumar\n",
    }.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    r = run_scan(str(root), allow_local=True)
    r["meta"].update(repo_url="https://github.com/acme/portal", repo_commit="a" * 40)
    return r


def test_one_place_for_each_line_and_the_same_status_as_the_checks(report):
    r = engine.reviewed(report, {})
    built = places.build(r)
    keys = [p["key"] for p in built["places"]]
    assert len(keys) == len(set(keys)) and built["fix"] + built["check"] == len(keys)
    for i in points.compute(r)["todo"]:
        mine = [p for p in built["places"] if i["rule_id"] in p["rules"]]
        lines = [f for f in r["findings"] if f["rule_id"] == i["rule_id"] and f["evidence"].get("line")]
        if i["rule_id"].startswith("CODE-") and i["state"] in ("fix", "review") and lines:
            assert mine and (i["state"] != "fix" or any(p["status"] == "fix" for p in mine))
    said = {p["key"]: p["title"] for p in built["places"]}
    assert said["app/main.py:10"] == "An Aadhaar number, a name and a phone number go into a log"
    assert said[".env:1"] == "A password is written here"


def test_no_secret_and_no_text_of_the_code_is_kept(report):
    everything = json.dumps(report, default=str) + json.dumps(public_json(report), default=str)
    everything += json.dumps(to_sarif(report))
    assert not [w for w in HIDDEN if w in everything]


def test_a_fix_for_exactly_this_line(report):
    fix = {p["key"]: p["line_fix"] for p in places.build(report)["places"]}
    assert fix["app/main.py:10"]["after"] == 'log.info("register, id=%s", record_id)'
    if "app/main.py:5" in fix:  # found by Gitleaks, when it is installed
        assert fix["app/main.py:5"]["after"] == 'DB_PASSWORD = os.environ["DB_PASSWORD"]'
    assert fix["app/main.py:11"]["after"].startswith("hashed = bcrypt.hashpw(")
    assert "id: record.id" in fix["web/signup.js:4"]["after"]
    assert fix[".env:1"] is None  # no line of code to write there


@pytest.mark.parametrize(
    "rid, file, code, facts",
    [
        ("CODE-SEC-002", "a.py", "if x: log.info(name)", {"call": "log.info"}),
        ("CODE-SEC-002", "a.py", "log.info(", {"call": "log.info"}),
        ("CODE-SEC-003", "a.py", 'connect(host="…", password="…")', {}),
        ("CODE-SEC-003", "a.rb", 'PASS = "…"', {}),
        ("CODE-SEC-004", "a.py", "h = hashlib.md5(mobile.encode())", {"names": ["mobile"]}),
    ],
)
def test_no_line_is_suggested_when_it_could_be_wrong(rid, file, code, facts):
    assert places_code.line_fix(rid, file, 3, {**facts, "code": [{"n": 3, "text": code}]}) is None


def test_owners_are_teams_only(report):
    owners = places.build(report)["owners"]
    assert owners["app/main.py"] == "@acme/portal-team" and owners[".env"] == "@acme/platform"
    assert "web/signup.js" not in owners, "a person's address or user name is not kept"


def test_a_company_is_named_only_when_its_name_is_in_the_call(report):
    m = places.build(report)["map"]
    to = {k["what"]: k["outside"] for k in m["kinds"]}
    assert "Not known (analytics.track)" in to["Email"] and not any("Google" in x for x in to["Email"])
    assert {"Segment", "Google Analytics (react-ga)"} <= {c["name"] for c in m["companies"]}
    repo = {"sdks": [{"name": "Mixpanel", "match": "mixpanel"}, {"name": "Segment", "match": "@segment/"}]}
    assert places_code._company("mixpanel.track", repo) == "Mixpanel"


def test_the_pages(report, env):
    storage = env[2]
    c = as_user(env, member(storage, "asha", [])["id"])
    sid = storage.save_source(None, "repo", "Portal", "https://github.com/acme/portal", {}, "asha")
    sid = sid if isinstance(sid, str) else sid["id"]
    storage.create_scan("c1", "https://github.com/acme/portal", "", "Portal", scan_type="org", source_id=sid)
    report["meta"]["scan_id"] = "c1"
    storage.update_scan("c1", status="done", report=report)
    page = c.get("/scan/c1").text
    for words in (
        "What the law expects in this code",
        "Consent is recorded",
        "Fix list",
        "Data map",
        "from CODEOWNERS",
    ):
        assert words in page
    built = places.build(report)
    assert page.count('class="pl-row" data-s=') == len(built["places"]) + min(4, len(built["places"]))
    place = c.get("/scan/c1/place/app/main.py%3A10").text
    assert "How the data gets there" in place and "POST /learners" in place and "<mark>aadhaar_number</mark>" in place
    assert "/blob/" + "a" * 40 + "/app/main.py#L10" in place and "Check this table again" not in place
    assert "Scan the code again" in place and not [w for w in HIDDEN if w in page + place]
    r = c.post("/scan/c1/place/work", data={"group": "app/main.py", "owner": "@acme/portal-team", "due": "2027-02-01"})
    assert r.status_code == 200 and "1 Feb 2027" in r.text
    assert "Kind of data" in c.get("/scan/c1/columns.csv").text and "app/main.py:10" in c.get("/scan/c1/plan.csv").text


@pytest.mark.parametrize(
    "rule, yes, no",
    [
        ("/app/", ["app/a.py", "app/b/c.py"], ["web/app/a.py", "app.py"]),
        ("*.py", ["a.py", "x/y/a.py"], ["a.pyc"]),
        ("docs/*", ["docs/a.md"], ["docs/a/b.md", "x/docs/a.md"]),
        ("api", ["api/x.go", "src/api/x.go"], ["apis/x.go"]),
        ("/src/**/test", ["src/test/a", "src/a/b/test/c"], ["lib/test/a"]),
        ("*", ["a", "b/c"], []),
    ],
)
def test_the_patterns_of_codeowners(rule, yes, no):
    from dpdp_guard.scanners.repo import _owner_rule

    rx = _owner_rule(rule)
    assert all(rx.match(f) for f in yes) and not any(rx.match(f) for f in no)
