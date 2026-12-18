"""Readiness points: an ATS-style score that rises as checks pass, issues are fixed or cleared, and manual checks
are completed with evidence.

Every check is worth points (Critical 10, Major 6, Minor 3; each manual check 4). The score is earned / available,
out of 100. Items that could not be tested are not available yet, so they neither earn nor lose points; they are
listed with what they would be worth. Points are earned only by evidence:

  * an automated check that passed on the latest scan;
  * an issue an authorised reviewer marked "not an issue" with a reason (website checks; recorded and audited);
  * a manual check with an accepted document or a confirmation (attestation) from an authorised person.

A fix in code or on the website earns its points when a rescan sees it. Accepting a risk does not earn points.
The score measures progress on DPDP Guard's checks; it is not a statement of compliance.
"""
from __future__ import annotations

from . import rulepack

PTS = {"BLOCKER": 10, "CRITICAL": 10, "MAJOR": 6, "MINOR": 3}
MANUAL_PTS = 4
SEV_ORDER = ["BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"]
LEVELS = [(80, "Strong"), (60, "Fair"), (0, "Needs work")]
DONE_MANUAL = {"Proved (document)", "Attested", "Proved (system)"}


def level(score):
    return None if score is None else next(name for floor, name in LEVELS if score >= floor)


def _site_key(report: dict) -> str:
    from urllib.parse import urlparse
    return (urlparse(report.get("meta", {}).get("site_url") or "").hostname or "").lower()


def _website_items(report, decisions):
    w = report.get("website") or {}
    if not w.get("rules") or w.get("run_state") == "Failed":
        return []
    rules, out = rulepack.load()["rules"], []
    for rid, x in w["rules"].items():
        s = x["summary"]
        sev = s.get("severity") if s["outcome"] == "Failed" and s.get("severity") else rules[rid]["severity"]
        pts = PTS.get(sev, 0)
        if not pts or s["outcome"] in ("Not Applicable", "Informational"):
            continue
        d = decisions.get(rid) or {}
        item = {"key": "web:" + rid, "section": "website", "rule_id": rid, "severity": sev, "points": pts, "earned": 0,
                "title": (x["instances"][0]["expected"] if x["instances"] else rules[rid]["title"]),
                "issue": rules[rid]["title"], "remediation": rules[rid].get("remediation", ""), "outcome": s["outcome"],
                "decision": d or None}
        if s["outcome"] == "Passed":
            item.update(state="done", earned=pts, how="Passed on the latest scan")
        elif s["outcome"] in ("Failed", "Needs Review") and d.get("decision") == "not_issue":
            item.update(state="cleared", earned=pts, how=f"Marked not an issue by {d.get('by')}: {d.get('reason')}")
        elif s["outcome"] == "Failed" or d.get("decision") == "confirmed":
            item.update(state="fix", action="Fix it, then rescan to earn the points")
        elif s["outcome"] == "Needs Review":
            item.update(state="review", action="Review the evidence: confirm it as an issue or mark it not an issue")
        else:  # Not Tested / Error: not available yet
            item.update(state="untested", action="Not tested on this scan. Rescan, or check the reason in Website checks")
        out.append(item)
    return out


def _code_items(report):
    rules, out = rulepack.load()["rules"], []
    for rid, st in (report.get("rule_status") or {}).items():
        r = rules.get(rid)
        if not r or r.get("target") == "website" or st not in ("PASS", "FAIL"):
            continue
        pts = PTS.get(r["severity"], 0)
        if not pts:
            continue
        n = sum(f["rule_id"] == rid for f in report.get("findings", []))
        out.append({"key": "code:" + rid, "section": "database" if r.get("target") == "database" else "code", "rule_id": rid,
                    "severity": r["severity"], "points": pts, "earned": pts if st == "PASS" else 0,
                    "state": "done" if st == "PASS" else "fix", "title": r["title"], "issue": r["title"],
                    "remediation": r.get("remediation", ""), "count": n,
                    "how": "Passed on the latest scan" if st == "PASS" else "",
                    "action": "" if st == "PASS" else f"Fix {n} place{'s' if n != 1 else ''}, then rescan to earn the points"})
    return out


def _manual_items(report, assessment, guide):
    duties = (assessment or {}).get("duties", {})
    out = []
    for o in report.get("obligations", []):
        if o.get("status") != "MANUAL":
            continue
        d = duties.get(o["id"], {})
        st = d.get("status", "Needs evidence")
        if st == "Not applicable":
            continue
        if st == "Applicability unknown":  # evidence still counts before the profile question is answered
            evs = d.get("evidence", [])
            if any(e["kind"] == "document" and e["status"] == "accepted" for e in evs):
                st = "Proved (document)"
            elif any(e["kind"] == "attestation" and e["status"] in ("accepted", "submitted") for e in evs):
                st = "Attested"
            elif any(e["kind"] == "risk" for e in evs):
                st = "Risk accepted"
        g = guide.get(o["id"], {})
        item = {"key": "manual:" + o["id"], "section": "manual", "obligation_id": o["id"], "points": MANUAL_PTS,
                "earned": 0, "title": g.get("question") or o.get("summary", o["id"]), "area": o.get("theme", ""),
                "evidence_hint": g.get("suggested_evidence") or "A document or record showing this duty is met",
                "duty": o.get("summary", ""), "status": st, "pending": d.get("pending_review", 0)}
        if st in DONE_MANUAL:
            item.update(state="done", earned=MANUAL_PTS, how=st)
        elif d.get("pending_review"):
            item.update(state="pending", action="Evidence submitted: a Compliance Manager must accept it")
        elif st == "Risk accepted":
            item.update(state="risk", action="Risk accepted: earns no points. Add evidence when the gap is closed")
        else:
            item.update(state="todo", action="Upload evidence or confirm it is in place")
        out.append(item)
    return out


SECTIONS = [("website", "Website checks"), ("code", "Code checks"), ("database", "Database checks"), ("manual", "Manual checks")]


def compute(report: dict, assessment: dict | None = None, decisions: dict | None = None, guide: dict | None = None) -> dict:
    items = _website_items(report, decisions or {}) + _code_items(report) + _manual_items(report, assessment, guide or {})
    avail = [i for i in items if i["state"] != "untested"]
    total, earned = sum(i["points"] for i in avail), sum(i["earned"] for i in avail)
    failed_run = report.get("meta", {}).get("run_state") == "failed"
    score = round(100 * earned / total) if total and not failed_run else None
    sections = []
    for key, label in SECTIONS:
        xs = [i for i in items if i["section"] == key]
        if not xs:
            continue
        av = [i for i in xs if i["state"] != "untested"]
        t, e = sum(i["points"] for i in av), sum(i["earned"] for i in av)
        sections.append({"key": key, "label": label, "total": t, "earned": e, "score": round(100 * e / t) if t else None,
                         "open": sum(i["state"] in ("fix", "review", "todo", "pending", "risk") for i in xs),
                         "done": sum(i["earned"] > 0 for i in xs), "untested": sum(i["state"] == "untested" for i in xs),
                         "count": len(xs)})
    rank = {"fix": 0, "review": 1, "todo": 2, "pending": 3, "risk": 4, "untested": 5}
    todo = sorted((i for i in items if i["state"] in rank),
                  key=lambda i: (rank[i["state"]] if i["section"] != "manual" else 2, -i["points"],
                                 SEV_ORDER.index(i.get("severity") or "INFO") if i.get("severity") in SEV_ORDER else 9))
    return {"score": score, "level": level(score), "earned": earned, "total": total, "sections": sections,
            "todo": todo, "done": [i for i in items if i["earned"] > 0], "untested_points": sum(i["points"] for i in items if i["state"] == "untested"),
            "site": _site_key(report),
            "method": "Each check is worth points: Critical 10, Major 6, Minor 3, manual check 4. Score = points earned / "
                      "points available. Untested checks are not counted until a scan can test them."}
