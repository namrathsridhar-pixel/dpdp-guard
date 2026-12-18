"""Versioned website-only technical indicators. No legal duty or text keyword scoring."""
from hashlib import sha256
import json

VERSION = 1
CHECKS = {
    "WEB-SEC-001": ("Security", "HTTPS on the landing page"),
    "WEB-SEC-002": ("Security", "Configured headers present"),
    "WEB-NOT-001": ("Discovery", "Privacy page found"),
    "WEB-CON-001": ("Tracking", "No known tracker request before choice"),
    "WEB-CON-004": ("Tracking", "No known tracker request on reload after Reject"),
    "WEB-CON-002": ("Consent", "Banner found with tracking indicators"),
    "WEB-CON-003": ("Consent", "No recognised preselected consent"),
    "WEB-CON-005": ("Consent", "Reject option detected"),
    "WEB-CON-006": ("Consent", "Preference control detected"),
}


def calculate(web, rules, weights, version, complete):
    """Only explicit observations receive points. No evidence is never a pass."""
    result = {"version": VERSION, "score": None, "reason": "", "checks": [], "groups": []}
    if not complete or not web or web.get("errors") or not web["inventory"].get("pages"):
        result["reason"] = "Incomplete scan. Resolve scan errors and retry."
        return result
    observed = web.get("observations", {})
    if any(key not in observed or key not in rules for key in CHECKS):
        result["reason"] = "Missing website observations. Run a new scan."
        return result

    groups = {}
    scope = []
    critical = 0
    for rid, (category, label) in CHECKS.items():
        group = groups.setdefault(category, {"name": category, "earned": 0, "possible": 0})
        value = observed[rid]
        severity = rules[rid]["severity"]
        weight = weights[severity]
        if rid in web["skipped"] or not isinstance(value, bool):
            value = None
        else:
            group["possible"] += weight
            group["earned"] += weight if value else 0
            scope.append((rid, weight))
            if not value and severity in ("BLOCKER", "CRITICAL"):
                critical += 1
        result["checks"].append({"id": rid, "label": label, "passed": value, "weight": weight})

    if not scope:
        result["reason"] = "No eligible checks ran."
        return result
    for group in groups.values():
        group["score"] = round(100 * group["earned"] / group["possible"]) if group["possible"] else None
    earned = sum(g["earned"] for g in groups.values())
    possible = sum(g["possible"] for g in groups.values())
    pages = sorted(page["url"] for page in web["inventory"]["pages"])
    fingerprint = sha256(json.dumps([VERSION, version, scope, pages]).encode()).hexdigest()
    result.update(score=round(100 * earned / possible), groups=list(groups.values()), scope=fingerprint,
                  tested=len(scope), eligible=len(CHECKS), critical=critical, earned=earned, possible=possible)
    return result
