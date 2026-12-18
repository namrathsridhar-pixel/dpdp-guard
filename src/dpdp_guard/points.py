"""Single readiness model. The evidence and technical ledgers never share a denominator."""
from __future__ import annotations

import hashlib
import json

from . import rulepack

VERSION = "3.0"
DISMISS_REASONS = ("Synthetic test data", "Incorrect detector match", "Verified equivalent control", "Outside this processing activity")
PTS = {"BLOCKER": 10, "CRITICAL": 10, "MAJOR": 6, "MINOR": 3}
SEV_ORDER = [*PTS, "INFO"]
SECTIONS = {"website": "Website", "repo": "Repository", "database": "Database"}
STATES = {"PASS": "done", "FAIL": "fix", "REVIEW": "review", "EXCLUDED": "excluded",
          "NOT_EVALUATED": "untested", "NOT_APPLICABLE": "excluded"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def scope(report, technical):
    """Only comparable coverage may produce a trend. No observed values in the key."""
    meta = report.get("meta", {})
    w = report.get("website") or {}
    obs = w.get("observations", {})
    pages = sorted(p["url"] for p in obs.get("pages", []) if p.get("ok"))
    resources = {k: s.get("scope_hash") for k, s in report.get("stats", {}).items()}
    if (not report.get("rulepack_version") or not meta.get("target_status")
            or ("website" in meta["target_status"] and (not pages or not w.get("versions", {}).get("dictionary")))
            or any("[redacted]" in u for u in pages)
            or any(not resources.get(k) for k in meta["target_status"] if k != "website")):
        return None
    return digest([VERSION, report["rulepack_version"], sorted(meta["target_status"]),
                   meta.get("site_url"), meta.get("repo_url"), meta.get("db_label"), resources,
                   pages, obs.get("settings"), obs.get("limits"), w.get("versions", {}).get("dictionary"),
                   sorted(i["rule_id"] for i in technical if i["state"] in ("done", "fix"))])


def _technical(report):
    rules = rulepack.load()["rules"]
    observed = report.get("checks", {})
    for rid, check in observed.items():
        rule = rules.get(rid)
        if not rule or rule["severity"] == "INFO" or check["outcome"] == "Informational":
            continue
        state = STATES[check["status"]]
        severity = check["severity"]
        evidence = check["evidence"]
        if state in ("done", "fix") and not evidence:
            state = "untested"
        weight = PTS[severity] if state in ("done", "fix") else 0
        yield {"rule_id": rid, "section": rule["target"], "state": state, "title": check["title"],
               "issue": rule["title"], "severity": severity, "points": weight,
               "earned": weight if state == "done" else 0,
               "gain": PTS[rule["severity"]] if state == "fix" else 0, "ref": rule["ref"], "reason": rule["rationale"],
               "evidence": evidence, "remediation": rule["remediation"], "outcome": check["outcome"]}


def _manual(report, assessment, guide):
    for duty in report.get("obligations", []):
        if duty.get("check") != "manual":
            continue
        oid = duty["id"]
        detail = assessment.get("duties", {}).get(oid, {})
        status = detail.get("status", "Applicability unknown")
        weight = duty.get("evidence_weight", 0)
        state = {"Not applicable": "excluded", "Applicability unknown": "unknown",
                 "Proved (document)": "done", "Proved (system)": "done", "Attested": "attested",
                 "Risk accepted": "risk"}.get(status, "pending" if detail.get("pending_review") else "todo")
        if state in ("excluded", "unknown"):
            weight = 0
        earned = weight if state == "done" else weight // 2 if state == "attested" else 0
        g = guide.get(oid, {})
        yield {"section": "manual", "obligation_id": oid, "title": g.get("question") or duty["summary"],
               "area": duty["theme"], "state": state, "points": weight, "earned": earned,
               "remaining": weight - earned, "how": status, "ref": duty["ref"], "duty": duty["summary"],
               "reason": duty.get("evidence_reason", ""), "pending": detail.get("pending_review", 0),
               "evidence_ids": [e["id"] for e in detail.get("evidence", []) if e.get("id") and
                                ((state == "done" and e["kind"] == "document" and e["status"] == "accepted")
                                 or (state == "attested" and e["kind"] == "attestation"
                                     and e["status"] in ("submitted", "accepted")))],
               "evidence_hint": g.get("suggested_evidence") or "A record demonstrating this duty",
               "action": {"todo": "Submit evidence for review", "risk": "Accepted risk earns zero. Submit evidence after remediation",
                          "attested": "Submit a document for full credit", "pending": "Awaiting document review",
                          "unknown": "Complete the organisation profile", "excluded": "Outside the organisation profile",
                          "done": status}[state]}


def _ledger(items, complete):
    earned = sum(i["earned"] for i in items)
    total = sum(i["points"] for i in items)
    score = round(100 * earned / total) if total and complete else None
    level = None if score is None else "Strong" if score >= 80 else "Fair" if score >= 60 else "Needs work"
    return {"score": score, "level": level, "earned": earned, "total": total,
            "done": sum(i["state"] == "done" for i in items), "count": sum(bool(i["points"]) for i in items),
            "open": sum(i["points"] > i["earned"] for i in items),
            "unknown": sum(i["state"] == "unknown" for i in items),
            "excluded": sum(i["state"] == "excluded" for i in items)}


def release_gate(technical, failures, comparison=None, active=()):
    if technical["score"] is None:
        return {"status": "Unavailable", "reason": "A complete scan with conclusive checks is required."}
    severe = sum(i["severity"] in ("BLOCKER", "CRITICAL") for i in failures)
    if severe:
        return {"status": "Fail", "reason": f"{severe} failed at Critical or Blocker severity."}
    if comparison and comparison.get("comparable"):
        new = {f.get("fingerprint") for f in comparison["new"] if f["severity"] == "MAJOR"}
        if any(f.get("fingerprint") in new and f["confidence"] == "Confirmed" for f in active):
            return {"status": "Fail", "reason": "New confirmed Major finding since the comparable scan."}
        return {"status": "Pass", "reason": "No Critical, Blocker or new Major failures."}
    return {"status": "Pass", "reason": "No Critical or Blocker failures. No comparable baseline for new Major findings."}


def compute(report, assessment=None, guide=None):
    """Use only explicit check records. Old reports are readable but never regraded."""
    from .assurance import assess
    legacy = report.get("model_version") != VERSION or report.get("rulepack_version") != rulepack.load()["version"]
    complete = report.get("meta", {}).get("run_state") == "complete" and not legacy
    tech = [] if legacy else list(_technical(report))
    manual = [] if legacy else list(_manual(report, assessment or report.get("assessment") or assess(report), guide or {}))
    manual.sort(key=lambda i: (-i["remaining"], i["obligation_id"]))
    tech.sort(key=lambda i: (SEV_ORDER.index(i["severity"]), i["rule_id"]))
    technical, evidence = _ledger(tech, complete), _ledger(manual, complete)
    fixes = [i for i in tech if i["state"] == "fix"]
    technical["capped"] = complete and any(i["severity"] in ("CRITICAL", "BLOCKER") for i in fixes)
    if technical["capped"]:
        technical["level"] = "Needs work"
    technical["scope"] = scope(report, tech) if complete else None
    review_ids = {i["rule_id"] for i in report.get("review_items", [])
                  if i["outcome"] == "Needs Review" and not i["decision"]}
    return {"version": VERSION, "legacy": legacy, "technical": technical, "evidence": evidence,
            "gate": release_gate(technical, fixes, report.get("comparison"), report.get("findings", [])),
            "checks": tech, "manual": manual, "fixes": fixes,
            "reviews": [i for i in tech if i["state"] == "review" or i["rule_id"] in review_ids],
            "untested": [i for i in tech if i["state"] == "untested"],
            "sections": [dict(key=k, label=label, **_ledger(group, complete)) for k, label in SECTIONS.items()
                         if (group := [i for i in tech if i["section"] == k])]}


def snapshot(report, assessment=None):
    p = compute(report, assessment)
    report["readiness"] = {k: p[k] for k in ("version", "technical", "evidence", "gate")}
    report["score"] = p["technical"]["score"]  # Backwards-compatible alias, never a blended score.
    report["risk"] = ("INCOMPLETE" if report.get("meta", {}).get("run_state") != "complete"
                      else "HIGH" if p["technical"]["capped"] else "UNGRADED")
    return report
