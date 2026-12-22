"""v3 (brief 2.6): no 0-100 score, grade, points, cap or provisional range on any screen or export. Results are the
10 DPDP areas in their fixed order, each with one state and a reason, and the issues to fix. Local fixtures only."""

import csv
import io
import json
import re
from pathlib import Path

import pytest
from helpers import as_user, member

from dpdp_guard import criteria, report
from dpdp_guard.report import SCORE_KEYS, pr_summary, public_json, render_html, run_scan, to_sarif

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "src" / "dpdp_guard" / "templates"
SCORE_TEXT = re.compile(r"(?i)/100|compliance score|\bgrades?\b|\b\d+ points\b|\bprovisional\b")
# Visible text only: style rules, scripts, Jinja comments, tags and expressions and class names are not text.
HIDDEN = re.compile(r'(?s)<style.*?</style>|<script.*?</script>|\{#.*?#\}|class="[^"]*"|\{%.*?%\}|\{\{.*?\}\}')
VISIBLE_SCORE_WORDS = re.compile(r"(?i)/100|compliance score|\bgrades?\b|\bpoints\b|\bscored?\b")


@pytest.fixture(scope="module")
def sample():
    r = run_scan(repo_url=str(ROOT / "demo/sample-app"), allow_local=True)
    r["meta"]["scan_type"] = "org"
    return r


def test_templates_carry_no_score_text():
    """Every template except the switched-off _legacy_ partials (DPDP_SHOW_SCORE=1) is free of score words."""
    found = []
    for p in sorted(TEMPLATES.glob("*.html")):
        if p.name.startswith("_legacy_"):
            continue
        text = HIDDEN.sub("", p.read_text(encoding="utf-8"))
        found += [f"{p.name}: {m.group(0)}" for m in VISIBLE_SCORE_WORDS.finditer(text)]
    assert not found


def _visible(html):
    return re.sub(r"(?s)<style.*?</style>|<script.*?</script>|<[^>]+>", " ", html)


def test_report_and_pdf_page_show_areas_and_issues_not_a_score(sample):
    for html in (render_html(sample, scan_id="x"), render_html(sample, printable=True)):
        text = _visible(html)
        assert not SCORE_TEXT.search(text), SCORE_TEXT.search(text).group(0)
        assert re.search(r"\d+ of \d+\s*</b>\s*areas met|\d+ of \d+ areas met", html) or "areas met" in text
        assert re.search(r"\d+ issues? to fix: \d+ critical, \d+ major, \d+ minor", text)
        assert re.search(r"\d+ of \d+ checks gave a clear result", text)
        assert "Based on the checks in this assessment. This is not a certification." in text
        assert "DPDP readiness report" in html and "Compliance report" not in html  # web page and PDF page


def test_all_ten_areas_in_fixed_order_with_a_state_and_reason(sample):
    # v4: the areas this scan tests are listed in the fixed order with a state; the rest are named under
    # "Outside this scan" with where they are tested.
    html = render_html(sample, scan_id="x")
    C = report.points.compute(sample)["criteria"]
    order = [k for k, *_ in criteria.CRITERIA]
    ids = re.findall(r'id="c-([a-z]+)"', html)
    tested = [k for k in ids if k in {c["key"] for c in C["assessed"]}]
    assert tested == [k for k in order if k in tested] and len(tested) == C["total"]
    assert {c["key"] for c in C["not_covered"]} <= set(ids) and "Outside this scan" in html
    states = re.findall(r'crit-pill">([^<]+)<', html)
    assert len(states) == C["total"]
    allowed = {"Met", "Not met", "Needs review", "Partly checked", "Not checked", criteria.NOT_COVERED}
    assert set(states) <= allowed
    assert "Checked by a website" in html or "Checked by a database scan" in html


def test_verdict_counts_areas_not_met_out_of_ten(sample):
    c = report.points.compute(sample)["criteria"]
    if c["not_met"]:
        assert c["verdict"]["text"] == f"Not met in {c['not_met']} of the {c['total']} areas this scan tests"
    assert "ompliant" not in c["verdict"]["text"] and "ompliant" not in c["verdict"]["label"]


def test_area_state_reasons():
    st, why = criteria.area_state({"status": None, "docs": []}, ("database",))
    assert (st, why) == (criteria.NOT_COVERED, "Checked by a database scan")
    st, why = criteria.area_state({"status": None, "docs": [{"x": 1}]}, ())
    assert (st, why) == (criteria.NOT_COVERED, "Needs your documents")
    assert criteria.area_state({"status": "Not met", "failed": 2})[1] == "2 checks failed"


def _keys(data):
    if isinstance(data, dict):
        return set(data) | {k for v in data.values() for k in _keys(v)}
    if isinstance(data, list):
        return {k for v in data for k in _keys(v)}
    return set()


def test_json_sarif_and_pr_summary_have_no_score(sample):
    j = public_json(sample)
    assert not (_keys(j) & SCORE_KEYS)
    assert [a["key"] for a in j["areas"]["list"]] == [k for k, *_ in criteria.CRITERIA]
    assert j["areas"]["scope"] == 10 and "certification" in j["areas"]["disclaimer"]
    assert j["areas"]["total"] == report.points.compute(sample)["criteria"]["total"]  # areas this scan tests
    sarif = to_sarif(sample)
    assert not (_keys(sarif["runs"][0]["properties"]) & SCORE_KEYS)
    md = pr_summary(sample)
    assert not SCORE_TEXT.search(md) and "Areas met:" in md and "Release gate:" in md


def test_csv_has_no_points_columns(env, sample):
    _, _, storage = env
    admin = member(storage, "asha", [])
    storage.create_scan("n1", str(ROOT / "demo/sample-app"), "", "sample", scan_type="org")
    storage.update_scan("n1", status="done", report=sample, score=sample.get("score"))
    res = as_user(env, admin["id"]).get("/scan/n1/findings.csv")
    head = next(csv.reader(io.StringIO(res.content.decode("utf-8-sig"))))
    assert "Points" not in head and "Points earned" not in head


def test_cli_prints_release_gate_and_areas(tmp_path, monkeypatch, capsys):
    from dpdp_guard import cli

    monkeypatch.setattr(
        "sys.argv", ["dpdp-guard", "scan", "--repo", str(ROOT / "demo/sample-app"), "--out", str(tmp_path), "--no-pdf"]
    )
    with pytest.raises(SystemExit):
        cli.main()
    out = capsys.readouterr().out
    assert re.search(r"Areas met: \d+ of \d+", out) and re.search(r"Release gate: (Pass|Fail|Insufficient)", out)
    assert not SCORE_TEXT.search(out)
    assert "This is not a certification." in out


def test_show_score_setting_brings_the_old_display_back(sample, monkeypatch):
    monkeypatch.setitem(report.env.globals, "show_score", True)
    assert "/100" in render_html(sample, scan_id="x")
    monkeypatch.setattr(report, "SHOW_SCORE", True)
    assert "score" in json.dumps(public_json(sample))


def test_release_gate_reason_never_mentions_the_score(monkeypatch):
    """points.py words the low-coverage gate reason in terms of the score; v3 shows it without (same gate)."""
    raw = "Provisional: only 4 of 13 checks gave a clear result (31%). The score firms up once 80% of checks can run."
    assert report.gate_reason(raw) == "Only 4 of 13 checks gave a clear result (31%); a release decision needs 80%."
    assert "scored" not in report.gate_reason("No applicable checks could be scored for this scope.")
    assert "In-depth" in report.gate_reason("Quick mode is a screening scan. Run Standard for a release decision.")
    monkeypatch.setattr(report, "SHOW_SCORE", True)
    assert report.gate_reason(raw) == raw
