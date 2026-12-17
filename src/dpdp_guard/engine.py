"""DPDP layer: signals -> findings -> obligation status -> score (FR-4)."""
from collections import defaultdict
from . import rulepack

WEIGHT = {"BLOCKER": 10, "CRITICAL": 8, "MAJOR": 5, "MINOR": 2, "INFO": 0}
SEV_ORDER = list(WEIGHT)


def evaluate(results: dict) -> dict:
    """results: {target: {"signals": [...], "skipped": set(rule_ids)}} for each scanned target."""
    rp = rulepack.load()
    rules = rp["rules"]
    findings, failed = [], set()
    evaluated = set()
    for target, res in results.items():
        for rid, r in rules.items():
            if r["target"] == target and rid not in res.get("skipped", set()):
                evaluated.add(rid)
        for s in res["signals"]:
            r = rules[s["rule_id"]]
            findings.append({
                "rule_id": r["id"], "title": r["title"], "severity": r["severity"],
                "target": r["target"], "ref": r["ref"], "obligations": r["obligations"],
                "rationale": r["rationale"], "remediation": r["remediation"],
                "evidence": s.get("evidence", {}),
            })
            if r["severity"] != "INFO":
                failed.add(r["id"])
    findings.sort(key=lambda f: (SEV_ORDER.index(f["severity"]), f["rule_id"]))

    by_ob = defaultdict(list)
    for rid, r in rules.items():
        for o in r["obligations"]:
            by_ob[o].append(rid)

    obligations, num, den = [], 0, 0
    for o in rp["obligations"]:
        linked = by_ob.get(o["id"], [])
        ev = [r for r in linked if r in evaluated]
        if o["check"] == "manual":
            status = "MANUAL"
        elif not ev:
            status = "NOT_EVALUATED"
        elif any(r in failed for r in ev):
            status = "FAIL"
        else:
            status = "PASS"
        w = max((WEIGHT[rules[r]["severity"]] for r in linked), default=0)
        if status in ("PASS", "FAIL"):
            den += w
            num += w if status == "PASS" else 0
        obligations.append({**o, "status": status, "rules": linked,
                            "failed_rules": [r for r in ev if r in failed]})

    counts = defaultdict(int)
    for f in findings:
        counts[f["severity"]] += 1
    status_counts = defaultdict(int)
    for o in obligations:
        status_counts[o["status"]] += 1
    themes = defaultdict(lambda: defaultdict(int))
    for o in obligations:
        themes[o["theme"]][o["status"]] += 1
    return {
        "score": round(100 * num / den) if den else None,
        "findings": findings,
        "severity_counts": {k: counts.get(k, 0) for k in SEV_ORDER},
        "obligations": obligations,
        "obligation_counts": dict(status_counts),
        "themes": {k: dict(v) for k, v in themes.items()},
        "rulepack_version": rp["version"],
    }
