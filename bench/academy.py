"""Academy learning-platform dataset (dpdp-guard-test-datasets, release v1.0.0): accuracy, sampling, performance and
remediation checks against the dataset's own expected findings (README section 4 and checks.sql).

    python -m bench.academy /path/to/Academy.db /path/to/remediation.sql [--repeat 3] [--json out.json]

The original file is never written: it is scanned read-only and its SHA-256 is compared before and after.
Remediation runs on a temporary copy. Nothing from the dataset is stored in the product repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Expected results for the tested scanner (README section 4). "review" = Needs Review is the right answer.
EXPECTED = [
    {
        "case": "Readable test-card pattern in training claims",
        "rule": "DB-SEC-001",
        "table": "training_claims",
        "before": "detect",
        "after": "absent",
    },
    {
        "case": "Same test pattern in claim audit logs",
        "rule": "DB-SEC-003",
        "table": "claim_audit_logs",
        "before": "detect",
        "after": "absent",
    },
    {
        "case": "Rare pattern in import_errors (1 row)",
        "rule": "DB-SEC-001",
        "table": "import_errors",
        "before": "may miss",
        "after": "absent",
    },
    {
        "case": "Old newsletter contacts with no time fields",
        "rule": "DB-RET-001",
        "table": "legacy_contacts",
        "before": "review",
        "after": "review",
    },
    {
        "case": "Legacy otp field with a disabled marker",
        "rule": "DB-SEC-002",
        "table": "",
        "before": "review",
        "after": "review",
    },
    {
        "case": "Optional recommendations queued after withdrawal",
        "rule": None,
        "table": "notification_queue",
        "before": "not supported",
        "after": "not supported",
    },
]


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def child(path, mode):
    import sqlalchemy

    from dpdp_guard import report

    n = {"q": 0, "writes": 0}
    real = sqlalchemy.engine.Connection.execute

    def counted(self, stmt, *a, **k):
        n["q"] += 1
        if str(stmt).strip().split()[0].upper() in ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "REPLACE"):
            n["writes"] += 1
        return real(self, stmt, *a, **k)

    sqlalchemy.engine.Connection.execute = counted
    t0, c0 = time.time(), time.process_time()
    r = report.run_scan(db_url=f"sqlite:///{path}", mode=mode)
    st = r["stats"].get("database", {})
    snap = r.get("assessment_snapshot", {})
    print(
        json.dumps(
            {
                "seconds": round(time.time() - t0, 2),
                "cpu_seconds": round(time.process_time() - c0, 2),
                "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                "queries": n["q"],
                "write_statements": n["writes"],
                "run_state": r["meta"]["run_state"],
                "tables": st.get("tables_scanned"),
                "values_sampled": st.get("values_sampled"),
                "sampling": st.get("sampling"),
                "outcomes": {k: v["outcome"] for k, v in r.get("checks", {}).items()},
                "findings": sorted({(f["rule_id"], f["evidence"].get("table", "")) for f in r.get("findings", [])}),
                "score": snap.get("score"),
                "coverage": snap.get("coverage"),
                "gate": (snap.get("gate") or {}).get("status"),
                "blob_has_raw_card": "4111111111111111" in json.dumps(r).replace(" ", ""),
            }
        )
    )


def scan(path, mode):
    out = subprocess.run(
        [sys.executable, "-m", "bench.academy", "_child", str(path), mode],
        capture_output=True,
        text=True,
        timeout=3600,
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
    )
    line = [l for l in out.stdout.splitlines() if l.startswith("{")]
    return json.loads(line[-1]) if line else {"error": out.stderr[-500:]}


def judge(res, when):
    rows = []
    for e in EXPECTED:
        exp = e[when]
        if e["rule"] is None:
            rows.append({**e, "expected": exp, "actual": "not supported (manual check in checks.sql)", "ok": True})
            continue
        hit = [t for r_, t in res.get("findings", []) if r_ == e["rule"] and (not e["table"] or e["table"] in t)]
        outcome = res.get("outcomes", {}).get(e["rule"], "Not Tested")
        actual = "detected in " + ", ".join(hit) if hit else "not detected"
        if exp == "detect":
            ok = bool(hit)
        elif exp == "absent":
            ok = not hit
        elif exp == "review":
            ok = bool(hit) and outcome in ("Needs Review", "Failed")
        else:  # may miss: either is acceptable and reported
            ok = True
        rows.append({**e, "expected": exp, "actual": actual, "rule_outcome": outcome, "ok": ok})
    return rows


def main():
    if sys.argv[1] == "_child":
        return child(sys.argv[2], sys.argv[3])
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("remediation")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--json")
    a = ap.parse_args()
    before_sha = sha(a.db)
    with sqlite3.connect(f"file:{a.db}?mode=ro", uri=True) as c:
        total = sum(
            c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        )
    result = {"dataset_rows": total, "sha256": before_sha, "modes": {}, "remediation": {}}
    for mode in ("quick", "standard", "deep"):
        runs = [scan(a.db, mode) for _ in range(a.repeat)]
        ok = [r for r in runs if "seconds" in r]
        secs = sorted(r["seconds"] for r in ok)
        result["modes"][mode] = {
            "median_s": secs[len(secs) // 2] if secs else None,
            "max_s": max(secs) if secs else None,
            "last": runs[-1],
            "judgement": judge(runs[-1], "before") if mode != "quick" else None,
        }
        print(mode, json.dumps({k: v for k, v in result["modes"][mode].items() if k != "judgement"})[:900])
    result["original_unchanged"] = sha(a.db) == before_sha
    with tempfile.TemporaryDirectory() as tmp:
        fixed = Path(tmp) / "Academy-fixed.db"
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        dest = sqlite3.connect(fixed)
        src.backup(dest)
        dest.executescript(Path(a.remediation).read_text())
        dest.close()
        src.close()
        for mode in ("standard", "deep"):
            res = scan(fixed, mode)
            result["remediation"][mode] = {"last": res, "judgement": judge(res, "after")}
    result["original_unchanged_after_remediation"] = sha(a.db) == before_sha
    for mode in ("standard", "deep"):
        for row in result["modes"][mode]["judgement"]:
            print(
                "BEFORE", mode, "OK " if row["ok"] else "MISS", row["case"], "|", row["expected"], "->", row["actual"]
            )
        for row in result["remediation"][mode]["judgement"]:
            print(
                "AFTER ", mode, "OK " if row["ok"] else "MISS", row["case"], "|", row["expected"], "->", row["actual"]
            )
    print("original unchanged:", result["original_unchanged"], result["original_unchanged_after_remediation"])
    if a.json:
        Path(a.json).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
