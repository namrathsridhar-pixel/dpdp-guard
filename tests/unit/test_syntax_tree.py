"""Syntax-tree analysis beyond Python (brief §7, phase 1): JS/TS, Java and Go logs, weak hashing, routes and flows."""

import pytest

from dpdp_guard import rulepack
from dpdp_guard.report import render_html, run_scan
from dpdp_guard.scanners import repo as repo_mod
from dpdp_guard.scanners import syntax
from dpdp_guard.scanners.repo import Classifier

CLF = Classifier(rulepack.load()["pii"]).classify


def test_parsers_available_for_every_language():
    for suffix in (".js", ".ts", ".tsx", ".java", ".go"):
        assert syntax.supported(suffix), suffix


def test_javascript_logs_hashes_routes_and_flows():
    js = """// logger.info(user.email) only in a comment
const crypto = require('crypto');
app.post('/consent/withdraw', withdrawConsent);
function login(user) {
  logger.info(`login ${user.email}`);
  console.log("sent", maskPhone(user.phone));
  logger.info("plain text email address");
  const h = crypto.createHash('md5').update(user.password).digest('hex');
  axios.post('https://api.partner.example/x', {email: user.email});
  localStorage.setItem('mobile', user.mobile);
}"""
    r = syntax.analyse(".js", js, CLF)
    assert [x["line"] for x in r["logs"]] == [5]  # not the comment, not masked, not plain text
    assert r["hashes"] and r["hashes"][0]["direct"]
    assert any(x["text"].startswith("POST /consent/withdraw") for x in r["routes"])
    sinks = {(f["field"], f["sink"]) for f in r["flows"]}
    assert ("email", "third-party") in sinks and ("mobile", "storage") in sinks and ("email", "log") in sinks


def test_java_and_go():
    java = """class A { @PostMapping("/grievance") public void grievance() {}
  void f(User u) { log.info("user {}", u.getEmail()); restTemplate.postForObject(url, aadhaarNumber, String.class); } }"""
    r = syntax.analyse(".java", java, CLF)
    assert r["logs"] and any(x["text"].startswith("PostMapping /grievance") for x in r["routes"])
    assert any(f["sink"] == "third-party" and f["category"] == "AADHAAR" for f in r["flows"])
    go = """package main
func h() { http.HandleFunc("/me/data", summary); log.Printf("otp %s", phoneNumber); s := md5.Sum([]byte(password)) }"""
    r = syntax.analyse(".go", go, CLF)
    assert r["logs"] and r["hashes"][0]["direct"] and r["routes"][0]["text"].startswith("HANDLEFUNC /me/data")


@pytest.fixture()
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(repo_mod, "run_gitleaks", lambda root, **_: [])
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "auth.js").write_text(
        "const crypto = require('crypto');\nfunction save(password) { return crypto.createHash('md5').update(password).digest('hex'); }\n"
        "function track(user) { analytics.track('signup', { email: user.email }); }\n"
        "// app.post('/consent/withdraw') is planned\n"
    )
    return tmp_path


def test_repo_scan_uses_the_tree_and_shows_flows(project):
    r = run_scan(repo_url=str(project), allow_local=True)
    assert r["checks"]["CODE-SEC-004"]["outcome"] == "Needs Review"  # not promoted until a blind test proves it
    assert not syntax.PROMOTED
    assert r["checks"]["CODE-TP-002"]["outcome"] == "Needs Review"
    assert r["checks"]["CODE-CON-002"]["outcome"] != "Passed"  # a route in a comment proves nothing
    assert r["stats"]["repo"]["syntax_parsed"] == {"javascript": 1}
    html = render_html(r, printable=True)
    assert "Data flows in code" in html and "email → analytics.track" in html and "web/auth.js" in html
    live = render_html(r, scan_id="x")
    assert "Not known (analytics.track)" in live and "web/auth.js" in live
