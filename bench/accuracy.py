"""Run the labelled corpus through the real engine and report accuracy (owner brief §8).

    python -m bench.accuracy [--split dev|heldout|all] [--json out.json]

Needs Review is never counted as a confirmed detection. A clean scenario that comes back Passed or Not Applicable is a
true negative; one that comes back Failed is a false positive. A Passed result for an ambiguous scenario is a false
pass. Every report is also searched for the raw identifier values that were planted in its input.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from bench.corpus import all_scenarios

CLEAN = {"Passed", "Not Applicable"}


def run_one(sc, mode="standard"):
    from dpdp_guard import report
    from dpdp_guard.scanners import website as web

    # On Windows the database engine may still hold s.db open when the folder is removed: leave it to the OS then.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        if sc.source == "website":
            obs = sc.build()
            raw = json.dumps(obs)
            orig = report.scan_website
            report.scan_website = lambda *a, **k: web.build_result(copy.deepcopy(obs), "bench")
            try:
                r = report.run_scan(site_url="https://acme.example/", mode=mode)
            finally:
                report.scan_website = orig
        elif sc.source == "repo":
            root = sc.build(tmp / "repo")
            raw = "\n".join(p.read_text() for p in root.rglob("*") if p.is_file())
            from dpdp_guard.scanners import repo as repo_mod

            orig = repo_mod.run_gitleaks
            repo_mod.run_gitleaks = (
                lambda scanned, **_: [  # as Gitleaks reports them: paths under the folder it scanned
                    {"File": str(Path(scanned) / f), "StartLine": 1, "RuleID": "generic-api-key"} for f in sc.gitleaks
                ]
            )
            try:
                r = report.run_scan(str(root), allow_local=True, mode=mode)
            finally:
                repo_mod.run_gitleaks = orig
        else:
            db = sc.build(tmp / "s.db")
            import sqlite3

            with sqlite3.connect(db) as c:
                raw = "\n".join(
                    str(v)
                    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
                    for row in c.execute(f"SELECT * FROM {t}")
                    for v in row
                )
            r = report.run_scan(db_url=f"sqlite:///{db}", mode=mode, db_policy=sc.policy)
    got = (r.get("checks", {}).get(sc.rule) or {}).get("outcome", "Not Tested")
    if sc.source == "website" and got == "Not Tested" and sc.rule not in r.get("checks", {}):
        got = (r["website"]["rules"].get(sc.rule) or {}).get("summary", {}).get("outcome", "Not Tested")
    blob = re.sub(r"\s", "", json.dumps(r, default=str))
    planted = {re.sub(r"\s", "", m) for m in re.findall(r"(?<!\d)(?:\d[ -]?){10,12}(?!\d)", raw)}
    if sc.source == "website":
        planted = set()  # observation fixtures carry no identifiers
    leaks = sorted(v for v in planted if len(v) >= 10 and v in blob)
    keys = [(f["rule_id"], json.dumps(f["evidence"], sort_keys=True)) for f in r.get("findings", [])]
    return {
        "id": sc.id,
        "source": sc.source,
        "sector": sc.sector,
        "split": sc.split,
        "rule": sc.rule,
        "mode": mode,
        "expected": sc.expected,
        "label": sc.label,
        "got": got,
        "leaks": leaks,
        "duplicates": len(keys) - len(set(keys)),
    }


def classify(row):
    e, g, lab = row["expected"], row["got"], row["label"]
    if lab == "positive":
        return "TP" if g == "Failed" else "FN"
    if lab == "negative":
        return "FP" if g == "Failed" else "TN"
    if g == "Failed":
        return "FP"
    return "TN" if g == e or (g in ("Needs Review", "Not Tested")) else "FALSE_PASS"


def wrongly_passed(row):
    """True when a problem was called fine. A planted problem that passed is missed (FN) and a false pass as well: until
    22 December 2026 only the first was counted."""
    fine = row["got"] in ("Passed", "Not Applicable")
    return classify(row) == "FALSE_PASS" or (row["label"] == "positive" and fine)


def metrics(rows):
    c = defaultdict(int)
    for r in rows:
        c[classify(r)] += 1
    tp, fp, fn, tn = c["TP"], c["FP"], c["FN"], c["TN"]
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    inconclusive = sum(r["got"] in ("Needs Review", "Not Tested", "Error") for r in rows)
    return {
        "n": len(rows),
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "TN": tn,
        "false_pass": sum(wrongly_passed(r) for r in rows),
        "precision": prec,
        "recall": rec,
        "f1": f1,
        "inconclusive_rate": inconclusive / len(rows) if rows else None,
        "leaks": sum(bool(r["leaks"]) for r in rows),
        "duplicates": sum(r["duplicates"] for r in rows),
    }


def run(split="all", modes=("standard",)):
    rows = []
    if split == "blind":
        from bench.blind import scenarios

        source = scenarios()
    else:
        source = all_scenarios()  # tuning and earlier held-out sectors; the blind set is never mixed in
    for sc in source:
        if split != "all" and sc.split != split:
            continue
        for m in modes:
            rows.append(run_one(sc, m))
    return rows


def summary(rows):
    out = {"overall": metrics(rows)}
    for key in ("source", "split", "mode", "rule"):
        groups = defaultdict(list)
        for r in rows:
            groups[r[key]].append(r)
        out[key] = {k: metrics(v) for k, v in sorted(groups.items())}
    out["errors"] = [r for r in rows if classify(r) in ("FP", "FN", "FALSE_PASS") or wrongly_passed(r) or r["leaks"]]
    return out


def published(s):
    """The accuracy report shown in the app ("How we test"). Deterministic: no timings, no scenario inputs."""
    from dpdp_guard import rulepack

    keep = (
        "n",
        "TP",
        "FP",
        "FN",
        "TN",
        "false_pass",
        "precision",
        "recall",
        "f1",
        "inconclusive_rate",
        "leaks",
        "duplicates",
    )
    slim = lambda m: {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items() if k in keep}
    return {
        "rulepack_version": rulepack.load()["version"],
        "overall": slim(s["overall"]),
        "source": {k: slim(v) for k, v in s["source"].items()},
        "split": {k: slim(v) for k, v in s["split"].items()},
        "rule": {k: slim(v) for k, v in s["rule"].items()},
        "misses": [{"id": e["id"], "rule": e["rule"], "expected": e["expected"], "got": e["got"]} for e in s["errors"]],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="all", choices=["dev", "heldout", "realworld", "entities", "all", "blind"])
    ap.add_argument("--modes", default="standard")
    ap.add_argument("--json")
    ap.add_argument("--publish", help="write the in-app accuracy report (src/dpdp_guard/accuracy.json)")
    ap.add_argument(
        "--publish-blind", help="add this blind run, as measured, to the in-app report (run once per release)"
    )
    a = ap.parse_args()
    t0 = time.time()
    rows = run(a.split, tuple(a.modes.split(",")))
    s = summary(rows)
    s["seconds"] = round(time.time() - t0, 1)
    fmt = lambda v: "—" if v is None else (f"{100 * v:.1f}%" if isinstance(v, float) else v)
    for k in ("overall",):
        print(k, {kk: fmt(vv) for kk, vv in s[k].items()})
    for k in ("source", "split", "mode"):
        for name, m in s[k].items():
            print(f"{k}={name}", {kk: fmt(vv) for kk, vv in m.items()})
    for e in s["errors"]:
        print("MISS", e["id"], e["mode"], "expected", e["expected"], "got", e["got"], "leaks", e["leaks"])
    if a.json:
        Path(a.json).write_text(json.dumps(s, indent=1, default=str))
    if a.publish:
        old = json.loads(Path(a.publish).read_text()) if Path(a.publish).exists() else {}
        out = published(s)
        if old.get("blind"):
            out["blind"] = old["blind"]  # a blind result is kept as measured; it is never recomputed silently
        Path(a.publish).write_text(json.dumps(out, indent=1) + "\n")
    if a.publish_blind:
        import datetime
        import subprocess

        doc = json.loads(Path(a.publish_blind).read_text())
        doc["blind"] = {
            **published(s),
            "measured_on": datetime.date.today().isoformat(),
            "commit": subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
            ).stdout.strip(),
            "note": "Six new sectors with new vocabulary; written and committed before this single run.",
        }
        Path(a.publish_blind).write_text(json.dumps(doc, indent=1) + "\n")


if __name__ == "__main__":
    main()
