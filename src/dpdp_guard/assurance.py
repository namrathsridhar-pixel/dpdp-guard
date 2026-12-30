"""Law and evidence model (Step 15).

Each duty gets one status, in this order of precedence:
  Not applicable          - an applicability answer rules it out (clause quoted)
  Applicability unknown   - an answer it depends on is missing
  Failing                 - a scan found an issue for this duty
  Proved (document)       - an accepted document
  Proved (system)         - every linked check ran and each directly observes behaviour (proof: true);
                            keyword/pattern checks that find nothing leave the duty at Needs evidence (scan_clean)
  Attested                - a named person confirmed it (not counted as proof)
  Risk accepted           - a named owner accepted the risk until a date (not counted as proof)
  Needs evidence          - the default
Upcoming is a flag on any of these: the duty's date is in the future, so it is not yet counted.

Coverage = due, applicable duties with accepted proof / all due, applicable duties.
The independent readiness ledgers live in points.py.
"""

from __future__ import annotations

from datetime import date

from . import rulepack

STATUSES = [
    "Failing",
    "Needs evidence",
    "Applicability unknown",
    "Risk accepted",
    "Attested",
    "Proved (system)",
    "Proved (document)",
    "Not applicable",
]
PROOF = {"Proved (system)", "Proved (document)"}


def questions(answers: dict | None = None):
    """Applicability questions from the rule pack, in display order. What concerns the own sector most comes first."""
    qs = rulepack.load()["applicability"]["questions"]
    return sorted(qs, key=lambda q: not (q.get("first_for") and _match(q["first_for"], answers or {})))


def _match(cond: dict, answers: dict):
    """True / False, or None when an answer it needs is missing."""
    for k, want in cond.items():
        got = answers.get(k)
        if got in (None, ""):
            return None
        want = want if isinstance(want, list) else [want]
        want = ["yes" if w is True else "no" if w is False else w for w in want]
        if got not in want:
            return False
    return True


def applicability(oid: str, answers: dict) -> dict:
    """{'state': applies|not_applicable|unknown, 'reason', 'ref', 'missing': [question ids]}."""
    ap = rulepack.load()["applicability"]
    security = set(ap.get("security_duties", []))
    missing = []
    for t in ap["triggers"]:
        duties = t["duties"]
        if duties == "ALL":
            covers = True
        elif duties == "ALL_EXCEPT_SECURITY":
            covers = oid not in security
        else:
            covers = oid in duties
        if not covers:
            continue
        conds = t.get("applies_if_any") or [t.get("applies_if", {})]
        results = [_match(c, answers) for c in conds]
        if any(r is True for r in results):
            continue
        if any(r is None for r in results):
            missing += sorted({k for c in conds for k in c if answers.get(k) in (None, "")})
            continue
        return {"state": "not_applicable", "reason": t["reason"], "ref": t["ref"], "trigger": t["id"], "missing": []}
    if missing:
        return {
            "state": "unknown",
            "reason": "Answer the profile questions this duty depends on.",
            "ref": "",
            "missing": sorted(set(missing)),
        }
    return {"state": "applies", "reason": "", "ref": "", "missing": []}


def _live(ev: dict, today: date) -> bool:
    exp = ev.get("expires_at")
    return not exp or exp >= today.isoformat()


def assess(report: dict, answers: dict | None = None, evidence: list | None = None, today: date | None = None) -> dict:
    """Return {'duties': {oid: {...}}, 'counts': {...}, 'coverage': {...}, 'contradictions': [...]}."""
    answers, evidence, today = answers or {}, evidence or [], today or date.today()
    by_ob: dict[str, list] = {}
    for e in evidence:
        by_ob.setdefault(e["obligation_id"], []).append(e)
    complete = report.get("meta", {}).get("run_state") == "complete"
    duties, counts = {}, dict.fromkeys(STATUSES, 0)
    due_applicable = proved = upcoming = applicable = proved_all = 0
    for o in report.get("obligations", []):
        oid = o["id"]
        ap = applicability(oid, answers)
        evs = [e for e in by_ob.get(oid, []) if _live(e, today)]
        accepted_docs = [e for e in evs if e["kind"] == "document" and e["status"] == "accepted"]
        attest = [e for e in evs if e["kind"] == "attestation" and e["status"] in ("accepted", "submitted")]
        risks = [e for e in evs if e["kind"] == "risk" and e["status"] in ("accepted", "submitted")]
        pending = [e for e in evs if e["status"] == "submitted" and e["kind"] == "document"]
        if ap["state"] == "not_applicable":
            st = "Not applicable"
        elif ap["state"] == "unknown":
            st = "Applicability unknown"
        elif o["status"] == "FAIL":
            st = "Failing"
        elif accepted_docs:
            st = "Proved (document)"
        elif o["status"] == "PASS" and complete and o.get("system_proof"):
            st = "Proved (system)"
        elif attest:
            st = "Attested"
        elif risks:
            st = "Risk accepted"
        else:
            st = "Needs evidence"
        is_upcoming = (o.get("effective") or "") > today.isoformat()
        counts[st] += 1
        if st not in ("Not applicable", "Applicability unknown"):
            applicable += 1
            proved_all += st in PROOF
            if is_upcoming:
                upcoming += 1
            else:
                due_applicable += 1
                proved += st in PROOF
        duties[oid] = {
            "status": st,
            "scan_clean": o["status"] == "PASS" and st == "Needs evidence",
            "upcoming": is_upcoming,
            "applicability": ap,
            "evidence": evs,
            "pending_review": len(pending),
        }
    contradictions = []
    if answers.get("children") == "no" and any(
        f["rule_id"] in ("CODE-CHD-001", "CODE-CHD-002", "DB-CHD-001") for f in report.get("findings", [])
    ):
        contradictions.append(
            "The profile says you do not process children's data, but the scan found age or child data. "
            "Children's duties stay in scope until this is resolved."
        )
        for oid in ("K1", "K3", "K4"):
            if oid in duties and duties[oid]["status"] == "Not applicable":
                counts["Not applicable"] -= 1
                duties[oid]["status"] = "Applicability unknown"
                duties[oid]["applicability"] = {
                    **duties[oid]["applicability"],
                    "state": "unknown",
                    "reason": "Contradicted by scan evidence.",
                }
                counts["Applicability unknown"] += 1
    if answers.get("processors") == "no" and any(f["rule_id"] == "CODE-TP-001" for f in report.get("findings", [])):
        contradictions.append("The profile says you use no vendors, but third-party SDKs were found in the code.")
    pct = round(100 * proved / due_applicable) if due_applicable else None
    return {
        "duties": duties,
        "counts": counts,
        "contradictions": contradictions,
        "coverage": {
            "proved": proved,
            "due_applicable": due_applicable,
            "percent": pct,
            "upcoming": upcoming,
            "applicable": applicable,
            "proved_all": proved_all,
            "profile_complete": all(
                answers.get(q["id"]) not in (None, "")
                for q in questions()
                if not q.get("first_for")
                or _match(q["first_for"], answers)  # a question for one sector is open there only
            ),
        },
    }
