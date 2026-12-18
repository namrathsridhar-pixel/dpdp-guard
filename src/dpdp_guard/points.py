"""Scoring, as in specs/06-points.md (plain-language spec).

* One score out of 100 for the automated checks (website, code, database). Each check is worth points by
  severity: Critical/Blocker 10, Major 6, Minor 3. Score = points earned / points possible.
* Passed earns the points. To fix earns 0. To review earns 0 until a person decides: "Not an issue" earns the
  points, "Yes, it's a problem" moves it to To fix. Not checked and not applicable are left out, but the number
  not checked is always shown, and if more than a quarter of the points could not be checked there is no score.
* 100 is only possible with nothing to fix and nothing to review. Any open Critical/Blocker caps the label at
  "Needs work". Labels: Good 80+, Fair 60-79, Needs work below 60.
* The paperwork checklist (own organisation only) is "x of y done". It never changes the score.
* The release check fails on any open Critical/Blocker. It is separate from the score.
The score measures DPDP Guard's checks; it is not a statement of compliance.
"""
from __future__ import annotations

from . import rulepack

PTS = {"BLOCKER": 10, "CRITICAL": 10, "MAJOR": 6, "MINOR": 3}
SEV_ORDER = ["BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"]
LEVELS = [(80, "Good"), (60, "Fair"), (0, "Needs work")]
CRITICAL = {"BLOCKER", "CRITICAL"}
NOTICE_GROUPS = {"NOT", "DPO", "DPR", "GRV"}
INCOMPLETE_SHARE = 0.25  # more than this share of points not checked: no score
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
    no_notice = (w["rules"].get("WEB-NOT-001") or {}).get("summary", {}).get("outcome") == "Failed" and \
        all((w["rules"].get(r) or {}).get("summary", {}).get("outcome") == "Not Tested" for r in ("WEB-NOT-003", "WEB-NOT-004"))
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
            if x["instances"] and x["instances"][0].get("observed"):
                item["title"] = x["instances"][0]["observed"]
            item.update(state="review", action="Review the evidence: confirm it as an issue or mark it not an issue")
        elif s["outcome"] == "Not Tested" and no_notice and rid.split("-")[1] in NOTICE_GROUPS:
            # Not checkable only because there is no notice at all: that is a gap, not a gap in our coverage.
            item.update(state="fix", outcome="Failed", title=item["title"] + " (no privacy notice published)",
                        action="Publish a privacy notice that covers this, then rescan to earn the points")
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
        item = {"key": "manual:" + o["id"], "section": "manual", "obligation_id": o["id"], "title": g.get("question") or o.get("summary", o["id"]), "area": o.get("theme", ""),
                "evidence_hint": g.get("suggested_evidence") or "A document or record showing this duty is met",
                "duty": o.get("summary", ""), "status": st, "pending": d.get("pending_review", 0)}
        if st in DONE_MANUAL:
            item.update(state="done", how="Proved" if st.startswith("Proved") else "Confirmed")
        elif d.get("pending_review"):
            item.update(state="pending", action="Document uploaded: waiting for a Compliance Manager to accept it")
        elif st == "Risk accepted":
            item.update(state="risk", action="Risk accepted. Still open: add proof when the gap is closed")
        else:
            item.update(state="todo", action="Upload a document or confirm it is in place")
        out.append(item)
    return out


SECTIONS = [("website", "Website checks"), ("code", "Code checks"), ("database", "Database checks")]
RANK = {"fix": 0, "review": 1, "untested": 2}


def compute(report: dict, assessment: dict | None = None, decisions: dict | None = None, guide: dict | None = None,
            public: bool = False) -> dict:
    public = public or report.get("meta", {}).get("scan_type") == "public"
    checks = _website_items(report, decisions or {}) + _code_items(report)
    counted = [i for i in checks if i["state"] != "untested"]
    possible, earned = sum(i["points"] for i in counted), sum(i["earned"] for i in counted)
    unchecked = sum(i["points"] for i in checks if i["state"] == "untested")
    to_fix = [i for i in checks if i["state"] == "fix"]
    to_review = [i for i in checks if i["state"] == "review"]
    not_checked = [i for i in checks if i["state"] == "untested"]
    critical_open = [i for i in to_fix if i.get("severity") in CRITICAL]
    failed_run = report.get("meta", {}).get("run_state") == "failed"
    reason = None
    if failed_run:
        reason = "The scan failed. Fix the problem shown and rescan."
    elif not possible:
        reason = "Nothing could be checked. Rescan."
    elif unchecked > INCOMPLETE_SHARE * (possible + unchecked):
        reason = "Too many checks could not run. Rescan to get a score."
    score = None if reason else round(100 * earned / possible)
    if score == 100 and (to_fix or to_review):  # 100 means nothing left to do
        score = 99
    lvl = None if score is None else ("Needs work" if critical_open else level(score))
    sections = []
    for key, label in SECTIONS:
        xs = [i for i in checks if i["section"] == key]
        if xs:
            av = [i for i in xs if i["state"] != "untested"]
            sections.append({"key": key, "label": label, "possible": sum(i["points"] for i in av),
                             "earned": sum(i["earned"] for i in av), "passed": sum(i["earned"] > 0 for i in xs),
                             "fix": sum(i["state"] == "fix" for i in xs), "review": sum(i["state"] == "review" for i in xs),
                             "not_checked": sum(i["state"] == "untested" for i in xs), "count": len(xs)})
    keys = [s["key"] for s in sections]
    name = "Compliance score"
    todo = sorted((i for i in checks if i["state"] in RANK),
                  key=lambda i: (RANK[i["state"]], -i["points"], SEV_ORDER.index(i["severity"]) if i.get("severity") in SEV_ORDER else 9))
    paper = [] if public else _manual_items(report, assessment, guide or {})
    pdone = [i for i in paper if i["state"] == "done"]
    gate = None if reason else ("Fails" if critical_open else "Passes")
    return {"score": score, "level": lvl, "name": name, "reason": reason, "earned": earned, "possible": possible,
            "capped": bool(critical_open) and score is not None and level(score) != "Needs work",
            "to_fix": len(to_fix), "to_review": len(to_review), "not_checked": len(not_checked),
            "gain": sum(i["points"] for i in to_fix + to_review), "sections": sections, "todo": todo,
            "passed": [i for i in checks if i["earned"] > 0], "gate": gate,
            "gate_reason": (f"{len(critical_open)} Critical issue{'s' if len(critical_open) != 1 else ''} to fix" if critical_open
                            else "No Critical issues in what was checked") if gate else None,
            "paperwork": {"items": paper, "done": len(pdone), "total": len(paper),
                          "open": [i for i in paper if i["state"] != "done"], "finished": pdone},
            "public": public, "site": _site_key(report),
            "method": "Each check is worth points: Critical 10, Major 6, Minor 3. Score = points earned / points possible. "
                      "Checks that could not run are left out but always shown. 100 means nothing left to fix or review."}
