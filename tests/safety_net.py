"""The safety net of the new structure (SPEC 4, task A0): the result of every check for the demo scans.

Only the pages and the counting are rebuilt. So the result of each check must stay the same, and test_safety_net.py compares
it with tests/fixtures/safety_net.json. A difference that is wanted is saved with

    python tests/safety_net.py save

and named in the report, one line each. Made-up data only, and never a value: check, result, severity and location."""

from __future__ import annotations

import json
import sys
from pathlib import Path

SAVED = Path(__file__).parent / "fixtures" / "safety_net.json"
FAST = ("database with issues", "database without issues", "code, demo", "code, sample app", "files")
WEBSITES = ("website before", "website after")


def files(folder: Path) -> Path:
    """A folder with made-up files of each kind that can be read."""
    import random

    from openpyxl import Workbook

    from dpdp_guard import scenarios

    r = random.Random(11)
    folder.mkdir(parents=True, exist_ok=True)
    people = [
        ("Asha Rao", scenarios.aadhaar_like(r), scenarios.pan_like(r), f"2012-04-0{i % 9 + 1}") for i in range(60)
    ]
    lines = ["full_name,aadhaar_number,pan,date_of_birth"] + [",".join(p) for p in people]
    (folder / "customers.csv").write_text("\n".join(lines), encoding="utf-8")
    book = Workbook()
    for row in [("order_id", "city", "ordered_on"), *((f"ORD{i:06}", "Pune", "2026-11-02") for i in range(60))]:
        book.active.append(row)
    book.save(folder / "orders.xlsx")
    log = [f"2026-11-02 10:00:{i % 60:02} INFO login of phone 98{r.randrange(10**7, 10**8)} ok" for i in range(60)]
    (folder / "app.log").write_text("\n".join(log), encoding="utf-8")
    said = [json.dumps({"id": i, "email": f"person{i}@example.in", "note": "ok"}) for i in range(60)]
    (folder / "events.jsonl").write_text("\n".join(said), encoding="utf-8")
    return folder


def scan(name: str, folder: Path, site: str = "") -> dict:
    """One demo scan, with the made-up records of the demo organisation compared as on a page. Without Gitleaks, because
    not every computer has it; it is there again afterwards, or later tests about passwords would run without it."""
    from dpdp_guard.scanners import repo

    kept = repo.run_gitleaks
    repo.run_gitleaks = lambda *_a, **_k: None
    try:
        return _scan(name, folder, site)
    finally:
        repo.run_gitleaks = kept


def _scan(name: str, folder: Path, site: str) -> dict:
    from dpdp_guard import demo, policy, scenarios
    from dpdp_guard.report import run_scan

    root = Path(__file__).parents[1]
    folder.mkdir(parents=True, exist_ok=True)
    kind = "positive" if name in ("database without issues", "website after") else "negative"
    if name.startswith("database"):
        path = scenarios.write_database(folder / "academy.db", kind)
        rows = scenarios.register_rows(kind)
        rules = {
            "retention_uses": policy.uses_with_limits(rows),
            "retention_days": policy.declared_retention(rows),
            "consent_links": [scenarios.CONSENT_LINK],
            "declared": sorted({r["category"] for r in rows}),
            "protection": policy.stricter_tiers(scenarios.POLICY[kind], []),
            "column_answers": [],
        }
        report = run_scan(db_url=f"sqlite:///{path}", mode="standard", db_policy=rules)
    elif name == "code, demo":
        report = run_scan(repo_url=str(demo.write_repo(folder / "portal", 3)), mode="standard", allow_local=True)
    elif name == "code, sample app":
        report = run_scan(repo_url=str(root / "demo" / "sample-app"), mode="standard", allow_local=True)
    elif name == "files":
        report = run_scan(files=(str(files(folder / "files")), "files"), mode="standard")
    else:
        address = f"{site}/{name.removeprefix('website ')}/"
        report = run_scan(site_url=address, mode="standard", site_settings={"accept_journey": True})
    return report | {"_kind": kind}


def results(report: dict) -> dict:
    """{"checks": {check: result and severity}, "records": the same for the register and the answers, "locations": {location:
    result and checks}}."""
    from dpdp_guard import places, points, policy, register, scenarios

    kind = report.pop("_kind")
    said = lambda i: f"{i['outcome']}, {i['severity']}"  # noqa: E731
    profile = scenarios.POLICY[kind]
    own = register.compare(report, scenarios.register_rows(kind), policy.processor_names(profile), [])
    return {
        "checks": {i["rule_id"]: said(i) for i in sorted(points._technical(report), key=lambda i: i["rule_id"])},
        "records": {i["rule_id"]: said(i) for i in sorted([*own, *policy.checks(profile)], key=lambda i: i["rule_id"])},
        "locations": {
            p["key"]: f"{p['status']}: {', '.join(sorted(p['rules']))}"
            for b in places.builds(report)
            for p in sorted(b["places"], key=lambda p: p["key"])
        },
    }


def differences(name: str, now: dict) -> list[str]:
    """What is not as saved, one line each."""
    before = json.loads(SAVED.read_text(encoding="utf-8"))[name]
    out = []
    for part in ("checks", "records", "locations"):
        a, b = before[part], now[part]
        for key in sorted({*a, *b}):
            if a.get(key) != b.get(key):
                out.append(f"{name}, {key}: {a.get(key, 'not there')} -> {b.get(key, 'not there')}")
    return out


def served(folder: Path):
    """The demo website on this computer: (its address, how to stop it)."""
    import os
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    os.environ |= {"DPDP_DEMO_SITE": "1", "DPDP_DEMO_PORT": str(port), "DPDP_SCHEDULER": "0"}
    os.environ["DPDP_DB"] = str(folder / "net.db")
    import importlib

    import dpdp_guard.app as app_mod
    import dpdp_guard.storage as storage

    importlib.reload(storage)
    importlib.reload(app_mod)
    from dpdp_guard import demo

    server = demo._serve_demo_site(port)
    return f"http://127.0.0.1:{port}/demo-site", lambda: setattr(server, "should_exit", True)


if __name__ == "__main__":
    import tempfile

    sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        address, stop = served(Path(tmp))
        now = {n: results(scan(n, Path(tmp) / str(i), address)) for i, n in enumerate((*FAST, *WEBSITES))}
        stop()
    if sys.argv[1:] == ["save"]:
        SAVED.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Saved", {n: [len(v) for v in r.values()] for n, r in now.items()})
    else:
        print("\n".join(x for n, r in now.items() for x in differences(n, r)) or "No difference")
