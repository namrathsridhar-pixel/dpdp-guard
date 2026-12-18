"""Versioned website-only technical indicators. No legal duty or text keyword scoring."""
from hashlib import sha256
import json

VERSION = 2
CHECKS = {
    "WEB-SEC-001": ("Security", "HTTPS for landing page and form destinations"),
    "WEB-SEC-002": ("Security", "Security headers or equivalents"),
    "WEB-NOT-001": ("Discovery", "Privacy notice located"),
    "WEB-CON-001": ("Tracking", "Before-choice tracking check"),
    "WEB-CON-004": ("Tracking", "Tracking after Reject"),
    "WEB-CON-002": ("Consent", "Banner found with tracking indicators"),
    "WEB-CON-003": ("Consent", "No recognised preselected consent"),
    "WEB-CON-005": ("Consent", "Reject option detected"),
    "WEB-CON-006": ("Consent", "Consent preferences"),
}


def calculate(web, rules, weights, version, complete):
    """Only explicit observations receive points. No evidence is never a pass."""
    result = {"version": VERSION, "score": None, "reason": "", "checks": [], "groups": []}
    if not complete or not web or web.get("errors") or not web["inventory"].get("pages"):
        result["reason"] = "Incomplete scan. Resolve scan errors and retry."
        return result
    section = web.get("website") or {}
    observed = section.get("rules", {})
    if any(key not in observed or key not in rules for key in CHECKS):
        result["reason"] = "Missing website observations. Run a new scan."
        return result

    groups = {}
    scope = []
    critical = 0
    for rid, (category, label) in CHECKS.items():
        group = groups.setdefault(category, {"name": category, "earned": 0, "possible": 0})
        summary = observed[rid]["summary"]
        state = summary["outcome"]
        value = {"Passed": True, "Failed": False}.get(state)
        severity = summary.get("severity") or rules[rid]["severity"]
        weight = weights[severity]
        if rid in web["skipped"] or not isinstance(value, bool):
            value = None
        else:
            group["possible"] += weight
            group["earned"] += weight if value else 0
            scope.append((rid, weights[rules[rid]["severity"]]))
            if not value and severity in ("BLOCKER", "CRITICAL"):
                critical += 1
        result["checks"].append({"id": rid, "label": label, "passed": value, "weight": weight, "state": state})

    if not scope:
        result["reason"] = "No eligible checks ran."
        return result
    for group in groups.values():
        group["score"] = round(100 * group["earned"] / group["possible"]) if group["possible"] else None
    earned = sum(g["earned"] for g in groups.values())
    possible = sum(g["possible"] for g in groups.values())
    pages = sorted(page["url"] for page in web["inventory"]["pages"])
    settings = section.get("observations", {}).get("settings", {})
    dictionary = section.get("versions", {}).get("dictionary")
    fingerprint = sha256(json.dumps([VERSION, version, dictionary, scope, pages, settings],
                                    sort_keys=True).encode()).hexdigest()
    result.update(score=round(100 * earned / possible), groups=list(groups.values()), scope=fingerprint,
                  tested=len(scope), eligible=len(CHECKS), critical=critical, earned=earned, possible=possible)
    return result
