"""Section 4 of the personal-data brief: no real value in any page or export, for both demo scenarios. The values in
the scenario databases are generated, so each one found outside the database would be a leak of the scanner's own."""

import io
import json
import re
import sqlite3
import zipfile

import pytest
from helpers import as_user, member
from pypdf import PdfReader

from dpdp_guard import app, policy, scenarios, storage

TOKENS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+|\d(?:[ -]?\d){8,17}|[A-Z]{5}\d{4}[A-Z]")
norm = lambda v: re.sub(r"[\s-]", "", v).lower()


def planted(path) -> set[str]:
    """Every identifier in the database: emails, phones, Aadhaar, cards, PAN, bank accounts, UPI IDs and tokens."""
    out: set[str] = set()
    with sqlite3.connect(path) as c:
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            for row in c.execute(f'SELECT * FROM "{t}"'):
                for v in row:
                    if isinstance(v, str) and len(v) > 8:
                        out |= {norm(m) for m in TOKENS.findall(v)}
                        if v.startswith("tok_"):
                            out.add(v)
    return {v for v in out if not re.fullmatch(r"20\d{6}", v)}  # dates


@pytest.mark.slow
@pytest.mark.parametrize("kind", ["positive", "negative"])
def test_no_value_in_any_page_or_export(env, tmp_path, kind):
    _, _, store = env
    member(store, "asha", [])
    path = scenarios.write_database(tmp_path / f"{kind}.db", kind)
    values = planted(path)
    assert len(values) > 150_000 and all(norm(m) in values for m in TOKENS.findall("learner7@example.in"))
    days = {r["category"]: policy.retention_days(r["retention"]) for r in scenarios.register_rows(kind)}
    pol = {"retention_days": {c: d for c, d in days.items() if d}, "consent_links": [scenarios.CONSENT_LINK]}
    sid = store.save_source(None, "database", kind, f"sqlite:///{kind}.db", {"db_kind": "sqlite"}, "asha")
    # In-depth, of an organisation source: it reads the most and is the only kind that keeps a list of rows to fix
    store.create_scan("s1", "", "", "db", db_label=f"{kind}.db", scan_mode="deep", scan_type="org", source_id=sid)
    app._work("s1", "", "", "", db_url=f"sqlite:///{path}", mode="deep", db_policy=pol)
    assert store.get_scan("s1")["status"] == "done", store.get_scan("s1")["error"]

    texts = {"app database": "\n".join(storage.db().iterdump())}
    people = {r: as_user(env, member(store, r[:4], [r])["id"]) for r in ("engineering_manager", "compliance_manager")}
    exports = ["", "/status", "/findings.csv", "/report.json", "/report.sarif", "/report.pdf", "/pack.zip"]
    if kind == "negative":
        exports.append("/fix-list.csv")

    def add(name, data):
        if name.endswith(".pdf"):
            texts[name] = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
        elif name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    add(f"{name}/{n}", z.read(n))
        else:
            texts[name] = data.decode("utf-8", "replace")

    for url in exports:
        role = "compliance_manager" if url == "/pack.zip" else "engineering_manager"
        res = people[role].get("/scan/s1" + url)
        assert res.status_code == 200, (url, res.status_code)
        add(url or "page", res.content)
    assert len(texts) >= len(exports) + 3  # the evidence pack holds several files
    for name, text in texts.items():
        found = {m for m in TOKENS.findall(text) if norm(m) in values} | set(re.findall(r"tok_[0-9a-f]{24}", text))
        assert not found, f"{name}: {len(found)} values"


@pytest.mark.slow
def test_the_negative_scenario_shows_each_new_kind_of_finding(tmp_path):
    from dpdp_guard.report import coverage_box, personal_data_view, render_html, run_scan

    r = run_scan(db_url=f"sqlite:///{scenarios.write_database(tmp_path / 'n.db', 'negative')}")
    view = personal_data_view(r)
    cols = {f"{t['name']}.{c['name']}": c for t in view["tables"] for c in t["columns"]}
    verdicts = {k: c["state"] for k, c in cols.items()}
    assert verdicts["learners.aadhaar_number"] == verdicts["payments.card_number"] == "readable"  # tier A
    assert verdicts["kyc_records.pan_number"] == verdicts["kyc_records.bank_account_no"] == "readable"  # tier B
    assert (
        verdicts["learners.mobile"] == "inventory" and verdicts["app_logs.message"] == "readable"
    )  # tier C: only in logs
    assert verdicts["enrolment_requests.payload"] == "readable" and any(
        "profile.refund.upi_id: UPI ID" in j for j in cols["enrolment_requests.payload"]["json"]
    )
    assert verdicts["kyc_records.id_scan"] == "review" and "JPEG image" in cols["kyc_records.id_scan"]["how"]
    assert (
        verdicts["support_tickets.description"] == "review" and "Name" in cols["support_tickets.description"]["label"]
    )
    assert cols["learners.aadhaar_number"]["how"] == "Checksum" and cols["kyc_records.pan_number"]["how"] == "Format"
    assert all(c["law"] for c in cols.values())
    for name, c in cols.items():  # a value that holds two types is one value: never "192 of 100"
        m = re.match(r"(\d+) of (\d+) sampled", c["rows"])
        assert not m or int(m[1]) <= int(m[2]), (name, c["rows"])
    seen = re.findall(r"([\d,]+) of ([\d,]+) sampled values matched", str(r["findings"]))
    assert seen and all(int(a.replace(",", "")) <= int(b.replace(",", "")) for a, b in seen)
    for name, c in cols.items():  # the row count and the label beside it must agree
        assert not ("none readable" in c["rows"] and c["protection"] == "Readable"), name
    tags = {(t["name"], i["rule_id"]): i["failed"] for t in view["tables"] for i in t["issues"]}
    assert tags["app_logs", "DB-SEC-003"] and not tags["legacy_contacts", "DB-RET-001"]  # red only for a failed check
    assert cols["kyc_records.id_scan"]["rows"] == "20 files recognised in the rows checked"
    box = {x["title"]: x for x in coverage_box(r)}
    assert (
        "Aadhaar number" in box["Checked by value"]["text"] and "Biometric" in box["Found by column name only"]["text"]
    )
    assert "never opened" in box["Stored files"]["text"] and "No AI" in box["Names and addresses in text"]["text"]
    html = render_html(r)
    assert "What this scan looked at and what it did not" in html
    quick = run_scan(db_url=f"sqlite:///{tmp_path / 'n.db'}", mode="quick")
    assert {x["title"]: x["state"] for x in coverage_box(quick)}["Checked by value"] == "no"
    assert json.dumps(coverage_box({"stats": {"database": {"tables_scanned": 1}}})) == "[]"  # an older report


def test_an_older_demo_database_is_built_again(tmp_path, monkeypatch):
    monkeypatch.setattr(scenarios, "db_file", lambda s: tmp_path / f"{s}.db")
    with sqlite3.connect(tmp_path / "positive.db") as c:
        c.execute("CREATE TABLE old (id INTEGER)")
    built = []
    monkeypatch.setattr(scenarios, "write_database", lambda p, s: built.append(s))
    scenarios.ensure_database("positive")
    assert built == ["positive"]
