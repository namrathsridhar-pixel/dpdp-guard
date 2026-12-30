"""Assessment model 4.0 (spec §9-§10, specs/06-points.md). One versioned scoring path for every output.

Compliance Score  = 100 * earned / points of the conclusive (Passed or Failed) controls in K, the known applicable
                    scored control instances. Withheld below 80% coverage ("Limited assessment"). On the
                    organisation's own saved sources K includes the data-register (REG) and policy (POL) checks;
                    a public check has DPDP Act and Rules only. Any failed check keeps the grade below A.
Assessment Coverage = share of K with a conclusive Passed or Failed outcome, reported independently.
Evidence Readiness  = a separate ledger for applicable manual duties. It never changes a source score.
Release Gate        = a decision for the tested technical scope, with its reason.

* One control, one weight, however many pages, files or clauses it touches. Weights: Blocker and Critical 10,
  Major 6, Minor 3. Passed earns the weight; Failed, Needs Review, Not Tested and Error earn zero.
* Needs Review, Not Tested, Error and reviewer dismissals stay outstanding: a review never becomes a failure and a
  dismissal never becomes a pass. Not Applicable and Informational are outside the denominator.
* Applicability unknown (U) is outside the points but visible; it withholds the final rating and a perfect score.
* Exact fractions decide thresholds; presentation rounds halves up and caps below-100 fractions at 99.
* No score for a legacy, partial, failed or cancelled run, an empty denominator or zero conclusive checks.
* Penalty amounts are never used. The score measures DPDP Guard's checks; it is not a certification.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from typing import Any

from . import rulepack

VERSION = "4.0"
NAME = "Compliance Score"
DISCLAIMER = "Based on the checks in this assessment. This is not a certification."
DISMISS_REASONS = (
    "Synthetic test data",
    "Incorrect detector match",
    "Verified equivalent control",
    "Outside this processing activity",
    "Checked by us: this control works",
)
PTS = {"BLOCKER": 10, "CRITICAL": 10, "MAJOR": 6, "MINOR": 3}
SEV_ORDER = [*PTS, "INFO"]
SEVERE = {"BLOCKER", "CRITICAL"}
COVERAGE_FOR_RATING = Fraction(80, 100)  # pilot policy (SCORE-03), needs customer validation
RATINGS = [(90, "Strong"), (75, "Good"), (60, "Needs improvement"), (40, "High risk"), (0, "Critical attention")]
CAP = "Needs improvement"  # highest rating while a Critical or Blocker failure is open
# Letter grades (SonarQube-style, specs/10-research.md §6): the same thresholds as the ratings, one glance for a director.
GRADE: dict[str | None, str] = {
    "Strong": "A",
    "Good": "B",
    "Needs improvement": "C",
    "High risk": "D",
    "Critical attention": "E",
}
LIMITED = "Limited assessment"
SECTIONS = {"website": "Website", "repo": "Repository", "database": "Database"}
SECNAME = {"website": "website", "repo": "code", "database": "database"}
MODES = ("quick", "standard", "deep")

# Engine outcome -> (state, in K). States drive the screens: done, fix, review, untested, excluded, unknown.
OUTCOME_STATE = {
    "Passed": "done",
    "Failed": "fix",
    "Needs Review": "review",
    "Not Tested": "untested",
    "Error": "untested",
    "Excluded": "untested",
    "Not Applicable": "excluded",
    "Informational": "excluded",
    "Applicability Unknown": "unknown",
}


def digest(value):
    """SHA-256 of a value's canonical JSON form."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def present(frac: Fraction | None) -> int | None:
    """Nearest integer with halves rounded up; a fraction below 100 never shows as 100."""
    if frac is None:
        return None
    n = int(frac + Fraction(1, 2))
    return 99 if n >= 100 and frac < 100 else n


def rating(score: Fraction) -> str:
    """Rating name for a score fraction."""
    return next(name for floor, name in RATINGS if score >= floor)


def pages_unread(report) -> int:
    """Pages within the page limit that the time limit left out."""
    return (((report.get("website") or {}).get("observations") or {}).get("scope") or {}).get("time_cut") or 0


def scope(report, technical):
    """Comparable-scope key. Only like-for-like scans may show a delta. No observed values in the key."""
    meta = report.get("meta", {})
    w = report.get("website") or {}
    obs = w.get("observations", {})
    pages = sorted(p["url"] for p in obs.get("pages", []) if p.get("ok"))
    resources = {k: s.get("scope_hash") for k, s in report.get("stats", {}).items()}
    if (
        not report.get("rulepack_version")
        or not meta.get("target_status")
        or ("website" in meta["target_status"] and (not pages or not w.get("versions", {}).get("dictionary")))
        or any("[redacted]" in u for u in pages)
        or any(not resources.get(k) for k in meta["target_status"] if k != "website")
    ):
        return None
    return digest(
        [
            VERSION,
            report["rulepack_version"],
            sorted(meta["target_status"]),
            mode_of(report),
            meta.get("site_url"),
            meta.get("repo_url"),
            *([meta["left_out"]] if meta.get("left_out") else []),
            meta.get("db_label"),
            resources,
            pages,
            obs.get("settings"),
            obs.get("limits"),
            w.get("versions", {}).get("dictionary"),
            sorted(i["rule_id"] for i in technical if i["in_k"]),
        ]
    )


def mode_of(report) -> str:
    """Scan mode recorded in a report, defaulting to 'standard'."""
    m = (report.get("meta") or {}).get("scan_mode") or "standard"
    return m if m in MODES else "standard"


# ---------------------------------------------------------------- technical controls
def control(
    rule_id,
    section,
    outcome,
    severity,
    *,
    title="",
    issue="",
    ref=(),
    remediation="",
    reason="",
    evidence=(),
    default_severity=None,
    gate_critical=False,
):
    """One scored control instance. Pure: the same inputs always give the same item."""
    state = OUTCOME_STATE.get(outcome, "untested")
    if severity == "INFO" or outcome == "Informational":
        state = "excluded"
    weight = PTS.get(severity, 0)
    in_k = state in ("done", "fix", "review", "untested") and weight > 0
    base = PTS.get(default_severity or severity, weight)
    return {
        "rule_id": rule_id,
        "section": section,
        "state": state,
        "outcome": outcome,
        "severity": severity,
        "points": weight if in_k else 0,
        "earned": weight if state == "done" else 0,
        "gain": base if state in ("fix", "review", "untested") and in_k else 0,
        "escalated": bool(default_severity and PTS.get(severity, 0) > PTS.get(default_severity, 0)),
        "in_k": in_k,
        "conclusive": state in ("done", "fix"),
        "gate_critical": gate_critical,
        "title": title or issue or rule_id,
        "issue": issue or title or rule_id,
        "ref": list(ref),
        "remediation": remediation,
        "reason": reason,
        "evidence": list(evidence),
        "dismissed": outcome == "Excluded",
    }


NOTICE_DEPENDENT = ("WEB-NOT-", "WEB-DPO-", "WEB-DPR-", "WEB-GRV-")


def _technical(report):
    rules = rulepack.load()["rules"]
    checks = report.get("checks") or {}
    # With no privacy notice at all, what the notice should say is missing too: that is a gap, not a gap in coverage.
    no_notice = (checks.get("WEB-NOT-001") or {}).get("outcome") == "Failed"
    # A reviewer who sets "no privacy notice" aside answers that one finding. What the notice says is then still unknown.
    unseen_notice = (checks.get("WEB-NOT-001") or {}).get("outcome") == "Excluded"
    left_out = set((report.get("meta") or {}).get("left_out") or ())
    for rid, check in checks.items():
        rule = rules.get(rid)
        if not rule:
            continue
        outcome = check["outcome"]
        evidence = check.get("evidence") or []
        if (
            no_notice
            and rid not in left_out
            and rid != "WEB-NOT-001"
            and rid.startswith(NOTICE_DEPENDENT)
            and outcome == "Not Tested"
        ):
            outcome, evidence = "Failed", ["No privacy notice was found, so this is not disclosed anywhere"]
        elif (
            unseen_notice
            and rid not in left_out
            and rid != "WEB-NOT-001"
            and rid.startswith(NOTICE_DEPENDENT)
            and outcome == "Not Tested"
        ):
            outcome = "Needs Review"
            evidence = ["The scan found no privacy notice and a reviewer disagreed, so a person must read the notice"]
        if outcome in ("Passed", "Failed") and not evidence:
            outcome = "Not Tested"  # missing evidence never passes and never fails
        item = control(
            rid,
            rule["target"],
            outcome,
            check.get("severity") or rule["severity"],
            title=check.get("title", ""),
            issue=rule["title"],
            ref=rule.get("ref", []),
            remediation=rule.get("remediation", ""),
            reason=rule.get("rationale", ""),
            evidence=evidence,
            default_severity=rule["severity"],
            gate_critical=bool(rule.get("gate_critical")),
        )
        if check.get("under_a_year") or check.get("several_uses"):
            from .findings import instead_of_deleting, told_apart

            item |= {told_apart([check]): True, "remediation": instead_of_deleting(rid, [check]) or item["remediation"]}
        if item["state"] == "done":
            item["how"] = "Passed on this scan"
        elif item["dismissed"]:
            item["how"] = "Set aside by a reviewer. It does not count as passed."
        elif check.get("nothing_to_ask"):  # it can only ask, and saw nothing to ask: no pass, no gap, not counted
            item |= {"state": "excluded", "in_k": False, "points": 0, "gain": 0, "how": "Nothing seen to ask about"}
        elif check.get("unproven"):
            item["how"], item["unproven"] = "Could not confirm", True
        elif check.get("weak"):
            item["weak"] = check["weak"]
            if check.get("found"):
                item["how"], item["found"] = "Found in the code: please confirm that it works", True
        yield item


def assess_controls(
    items,
    *,
    run_state="complete",
    legacy=False,
    mode="standard",
    unknown=0,
    new_major=False,
    comparable_baseline=None,
    stale=False,
    unread_pages=0,
):
    """The §10 arithmetic over control items. Deterministic for any order of items."""
    items = sorted(
        items, key=lambda i: (SEV_ORDER.index(i["severity"]) if i["severity"] in SEV_ORDER else 9, i["rule_id"])
    )
    K = [i for i in items if i["in_k"]]
    available = sum(i["points"] for i in K)
    earned = sum(i["earned"] for i in K)
    conclusive = [i for i in K if i["conclusive"]]
    failed = [i for i in K if i["state"] == "fix"]
    outstanding = [i for i in K if i["state"] in ("review", "untested")]
    severe = [i for i in failed if i["severity"] in SEVERE]
    reason = None
    if legacy:
        reason = "This scan used an older set of checks. Scan again for a current result."
    elif run_state in ("failed", "cancelled", "interrupted"):
        reason = f"The scan {run_state}. Rescan to get a score."
    elif run_state != "complete":
        reason = "The scan is only partly complete, so no score is given. Results so far are listed."
    elif not K:
        reason = "No applicable checks could be scored for this scope."
    elif not conclusive:
        reason = "No check gave a conclusive result. Resolve the reviews or rescan."
    cov = Fraction(len(conclusive), len(K)) if K else Fraction(0)
    # Owner decision 2: the score uses conclusive (Passed and Failed) controls only; coverage is reported separately.
    decided = sum(i["points"] for i in conclusive)
    frac = None if reason else Fraction(100 * earned, decided)
    limited = frac is not None and cov < COVERAGE_FOR_RATING
    note = None
    if limited:  # below 80% coverage the score is shown as Provisional, never hidden (owner decision, 19 Dec 2026)
        note = (
            f"Provisional: only {len(conclusive)} of {len(K)} checks gave a clear result ({present(cov * 100)}%). "
            "The score firms up once 80% of checks can run."
        )
    scope_pending = unknown > 0
    unresolved = scope_pending or bool(outstanding) or any(i["gate_critical"] and not i["conclusive"] for i in K)
    score = present(frac)
    if score == 100 and unresolved:
        score = 99  # never 100/100 while applicability or a required assessment is unresolved
    if frac is None:
        grade = None
    elif limited or scope_pending or mode == "quick":
        grade = LIMITED
    else:
        grade = rating(frac)
        if severe and RATINGS.index(next(r for r in RATINGS if r[1] == grade)) < RATINGS.index((60, CAP)):
            grade = CAP
        if failed and grade == RATINGS[0][1]:
            grade = RATINGS[1][1]  # A means every decided check passed: any failure shows at most B
    # Release gate (SCORE-04), in a fixed order.
    gate: tuple[str, str | None]
    if severe:
        gate = ("Fail", f"{len(severe)} confirmed Critical or Blocker failure{'s' if len(severe) != 1 else ''}.")
    elif mode == "quick":
        gate = ("Insufficient evidence", "Quick mode is a screening scan. Run Standard for a release decision.")
    elif new_major:
        gate = ("Fail", "A new confirmed Major failure since the comparable scan.")
    elif unread_pages:  # the result stands for the pages that were read; a release decision needs all of them
        gate = ("Insufficient evidence", f"{unread_pages} pages were not read within the time limit. Scan again.")
    elif frac is None or limited:
        gate = ("Insufficient evidence", reason or note)
    elif scope_pending:
        gate = ("Insufficient evidence", "Scope pending: answer the applicability questions first.")
    elif cov < COVERAGE_FOR_RATING:
        gate = ("Insufficient evidence", f"Only {len(conclusive)} of {len(K)} checks were conclusive (below 80%).")
    elif stale:
        gate = ("Insufficient evidence", "Required evidence is out of date. Rescan.")
    elif any(i["gate_critical"] and not i["conclusive"] for i in K):
        gate = ("Insufficient evidence", "A mandatory high-impact check was not assessed.")
    else:
        gate = (
            "Pass",
            "No confirmed Critical or Blocker failure in the assessed scope."
            + ("" if comparable_baseline else " No baseline for regression checks."),
        )
    counts = {
        k: sum(i["state"] == st for i in K)
        for k, st in (("passed", "done"), ("failed", "fix"), ("review", "review"), ("untested", "untested"))
    }
    return {
        "score": score,
        "exact": frac,
        "note": note,
        "rating": grade,
        "available": available,
        "earned": earned,
        "decided": decided,
        "counts": counts,
        "limited": limited,
        "lost": sum(i["points"] for i in failed),
        "outstanding": sum(i["points"] for i in outstanding),
        "coverage": present(cov * 100) if K else None,
        "conclusive": len(conclusive),
        "known": len(K),
        "unknown": unknown,
        "scope_pending": scope_pending,
        "provisional": score is not None and bool(outstanding),
        "capped": bool(severe) and frac is not None and not limited and grade == CAP and rating(frac) != CAP,
        "reason": reason,
        "gate": {"status": gate[0], "reason": gate[1]},
        "items": items,
        "failed": failed,
        "severe": severe,
    }


def explain(P: dict) -> dict:
    """How the score is presented and how it was built, from the same snapshot (brief §6.1, §6.3).

    Never a bare 0: the grade letter leads and the number always carries its points ("0 of 50 points"). A cap and a
    provisional score always say why. The steps rebuild the score from the stored control items exactly."""
    score = P.get("score")
    out: dict[str, Any] = {
        "grade": None,
        "label": None,
        "number": None,
        "points": None,
        "cap": None,
        "provisional": None,
        "range_only": False,
        "headline": None,
        "reason": P.get("reason"),
        "steps": [],
        "formula": None,
        "outstanding": [],
        "rules": [],
    }
    items = [i for i in P.get("checks") or [] if i.get("in_k")]
    conclusive = [i for i in items if i.get("conclusive")]
    out["steps"] = [
        {
            "rule_id": i["rule_id"],
            "title": i.get("title", ""),
            "severity": i["severity"],
            "points": i["points"],
            "earned": i["earned"],
            "result": "Passed" if i["state"] == "done" else "Failed",
        }
        for i in conclusive
    ]
    out["outstanding"] = [
        {
            "rule_id": i["rule_id"],
            "title": i.get("title", ""),
            "points": i["points"],
            "result": "Needs review" if i["state"] == "review" else "Not tested",
        }
        for i in items
        if not i.get("conclusive")
    ]
    out["rules"] = [
        "Each check counts once: Blocker and Critical 10 points, Major 6, Minor 3.",
        "Score = points earned by passed checks ÷ points of checks that passed or failed × 100.",
        "Checks that need review or could not run are left out of the score and lower the coverage.",
        "Below 80% coverage the score is Provisional and shows the range it could still move within.",
        "Below 50% coverage only the range is shown: one number would claim more than the scan saw.",
        "A Critical or Blocker failure caps the grade at C (Needs improvement); any other failure keeps it below A.",
        "On your organisation's own sources, data-register (REG) and policy (POL) checks count too, with the "
        "same weights. A public check uses DPDP Act and Rules only.",
        "The score is never 100 while anything is unresolved.",
    ]
    if score is None:
        return out
    decided, earned = P.get("decided") or 0, P.get("earned") or 0
    exact = P.get("exact")
    out["formula"] = f"{earned} ÷ {decided} × 100 = {float(exact):.1f}" if exact is not None else None
    if exact is not None and score != present(exact):
        out["formula"] += f" → shown as {score} (never 100 while anything is unresolved)"
    elif exact is not None:
        out["formula"] += f" → {score}"
    out["number"] = score
    out["points"] = f"{earned} of {decided} points"
    rating_now: str | None = P.get("rating") or P.get("level")
    if P.get("limited") or rating_now == LIMITED:
        pending = P.get("outstanding") or 0
        total = decided + pending
        low, high = (
            (present(Fraction(100 * earned, total)), present(Fraction(100 * (earned + pending), total)))
            if total
            else (score, score)
        )
        would = rating(exact) if exact is not None else None
        if would == RATINGS[0][1] and any(i["state"] == "fix" for i in conclusive):
            would = RATINGS[1][1]  # never A with a failed check
        out["grade"], out["label"] = GRADE[would] if would else None, "Provisional"
        out["provisional"] = {
            "low": low,
            "high": high,
            "text": (
                f"Provisional: only {P.get('conclusive')} of {P.get('known')} checks gave a clear result. "
                f"Once the rest are decided the score will land between {low} and {high}."
            ),
        }
        # Fewer than half the checks decided (owner rule, 20 Dec 2026): the headline is the range, never one big
        # number or letter. "A 99" on 2 of 15 checks (a real public website) read as a verdict it was not.
        if 2 * (P.get("conclusive") or 0) < (P.get("known") or 0):
            out["range_only"] = True
            out["headline"] = f"{low}–{high}" if low != high else f"{low}"
    else:
        out["grade"], out["label"] = GRADE.get(rating_now), rating_now
    severe = sum(1 for i in conclusive if i["state"] == "fix" and i["severity"] in SEVERE)
    if severe:
        would = rating(exact) if exact is not None else None
        n = f"{severe} critical failure{'s are' if severe != 1 else ' is'} open"
        if would and RATINGS.index(next(r for r in RATINGS if r[1] == would)) < RATINGS.index((60, CAP)):
            out["cap"] = f"Capped at C: {n}. Fix {'them' if severe != 1 else 'it'} to reach {GRADE[would]} ({would})."
        else:
            out["cap"] = (
                f"{n.capitalize()}. Fix {'them' if severe != 1 else 'it'} first: no release can pass while "
                f"{'they stay' if severe != 1 else 'it stays'} open."
            )
    else:
        failed = sum(1 for i in conclusive if i["state"] == "fix")
        if failed and exact is not None and rating(exact) == RATINGS[0][1]:
            out["cap"] = (
                f"Shown as B: {failed} check{'s' if failed != 1 else ''} failed. A needs every decided check to pass."
            )
    if score == 0:
        out["zero"] = (
            f"No check that ran has passed yet: {len(conclusive)} decided "
            f"check{'s' if len(conclusive) != 1 else ''}, all failed."
        )
    return out


# ---------------------------------------------------------------- evidence readiness
def _manual(report, assessment, guide):
    for duty in report.get("obligations", []):
        if duty.get("check") != "manual":
            continue
        oid = duty["id"]
        detail = (assessment or {}).get("duties", {}).get(oid, {})
        status = detail.get("status", "Applicability unknown")
        weight = duty.get("evidence_weight", 0)
        state = {
            "Not applicable": "excluded",
            "Applicability unknown": "unknown",
            "Proved (document)": "done",
            "Proved (system)": "done",
            "Attested": "attested",
            "Risk accepted": "risk",
        }.get(status, "pending" if detail.get("pending_review") else "todo")
        if state in ("excluded", "unknown"):
            weight = 0
        # Owner decision 8 (deferred): self-attestation is tracked but earns no numerical credit until a
        # duty-specific attestation policy is validated.
        earned = weight if state == "done" else 0
        g = guide.get(oid, {})
        yield {
            "section": "manual",
            "obligation_id": oid,
            "title": g.get("question") or duty["summary"],
            "area": duty.get("theme", ""),
            "state": state,
            "points": weight,
            "earned": earned,
            "remaining": weight - earned,
            "how": status,
            "ref": duty.get("ref", ""),
            "duty": duty["summary"],
            "status": status,
            "reason": duty.get("evidence_reason", ""),
            "pending": detail.get("pending_review", 0),
            "evidence_hint": g.get("suggested_evidence") or "A record demonstrating this duty",
            "action": {
                "todo": "Submit evidence for review",
                "risk": "Accepted risk earns zero. Submit evidence after remediation",
                "attested": "Submit a document for full credit",
                "pending": "Awaiting document review",
                "unknown": "Complete the organisation profile",
                "excluded": "Outside the organisation profile",
                "done": status,
            }[state],
        }


def readiness(items):
    """Evidence Readiness (SCORE-05): only applicable duties count; unknown and inapplicable stay outside."""
    applicable = [i for i in items if i["state"] not in ("excluded", "unknown")]
    total = sum(i["points"] for i in applicable)
    earned = sum(i["earned"] for i in applicable)
    frac = Fraction(100 * earned, total) if total else None
    done = [i for i in applicable if i["state"] == "done"]
    return {
        "score": present(frac),
        "earned": earned,
        "total": total,
        "done": len(done),
        "count": len(applicable),
        "attested": sum(i["state"] == "attested" for i in applicable),
        "unknown": sum(i["state"] == "unknown" for i in items),
        "excluded": sum(i["state"] == "excluded" for i in items),
        "message": "Complete profile" if not applicable and items else None,
    }


def as_scanned(report: dict, org: list[dict]) -> dict:
    """What an older report said on its day: its failed checks, and how many asked for a look or passed. The rules have
    changed since, so nothing is judged again, but "0 issues" would be untrue. Counted like a current report: without a
    privacy notice everything it should say is missing too, and information is no check. org: the register and policy checks."""
    items = [i for i in [*_technical(report), *org] if i.get("in_k")]
    found, known_rules = report.get("findings") or [], rulepack.load()["rules"]
    failed = [i for i in items if i["state"] == "fix"]
    gone = [  # a check that the rules no longer have still found something on that day
        {"rule_id": rid, "issue": c.get("title") or rid, "severity": c.get("severity") or "MINOR"}
        for rid, c in (report.get("checks") or {}).items()
        if rid not in known_rules and c.get("outcome") == "Failed"
    ]
    shown = [
        {
            "rule_id": i["rule_id"],
            "title": i.get("issue") or i.get("title") or i["rule_id"],
            "severity": i.get("severity") or "MINOR",
            "count": sum(1 for f in found if f.get("rule_id") == i["rule_id"]),
        }
        for i in failed + gone
    ]
    shown.sort(key=lambda x: (SEV_ORDER.index(x["severity"]) if x["severity"] in SEV_ORDER else 9, x["rule_id"]))
    return {
        "failed": shown,
        "review": sum(i["state"] == "review" for i in items),
        "clear": sum(bool(i["conclusive"]) for i in items) + len(gone),
        "known": len(items) + len(gone),
        "pack": report.get("rulepack_version"),
    }


# ---------------------------------------------------------------- the one entry point
def compute(report, assessment=None, guide=None, public=None):
    """Live assessment of one scan. Old reports are readable but never regraded."""
    from .assurance import assess

    meta = report.get("meta", {})
    legacy = report.get("model_version") != VERSION or report.get("rulepack_version") != rulepack.load()["version"]
    # A public check (any scan that is not of the organisation's own saved source) reads DPDP Act and Rules only: it says
    # nothing about this organisation's documents, register or policy.
    public = (meta.get("scan_type") == "public" or bool(meta.get("public_check"))) if public is None else public
    mode = mode_of(report)
    tech = [] if legacy else list(_technical(report))
    unknown = sum(1 for i in tech if i["state"] == "unknown")
    # Our organisation's own source: data-register and policy checks count in the score with their normal weights,
    # so the score and the verdict never contradict each other (owner rule, 20 Dec 2026: "100 · Strong" stood beside
    # "Not compliant in 3 of 9 areas"). A public check has none. Copies: the stored report is not changed.
    org = [] if public else [dict(i) for i in report.get("register_checks") or []]
    if not legacy:
        tech += org
    comp = report.get("comparison") or {}
    new_major = bool(comp.get("comparable")) and any(
        f.get("severity") == "MAJOR" and f.get("confidence") == "Confirmed" for f in comp.get("new", [])
    )
    A = assess_controls(
        tech,
        run_state=meta.get("run_state") or "complete",
        legacy=legacy,
        mode=mode,
        unknown=unknown,
        new_major=new_major,
        comparable_baseline=comp.get("comparable"),
        unread_pages=pages_unread(report),
    )
    if public:
        manual = []
    else:
        manual = (
            []
            if legacy
            else list(
                _manual(
                    report,
                    assessment if assessment is not None else (report.get("assessment") or assess(report)),
                    guide or {},
                )
            )
        )
    manual.sort(key=lambda i: (-i["remaining"], i["obligation_id"]))
    E = readiness(manual)
    items = A["items"]
    for i in items:
        i.setdefault("key", f"{i['section']}:{i['rule_id']}")
        i["section"] = SECNAME.get(i["section"], i["section"])
        i["decision"] = None
        i["count"] = sum(1 for f in report.get("findings", []) if f.get("rule_id") == i["rule_id"])
    rank = {"fix": 0, "review": 1, "untested": 2}
    todo = sorted(
        (i for i in items if i["state"] in rank and i["in_k"]),
        key=lambda i: (rank[i["state"]], -i["points"], SEV_ORDER.index(i["severity"]), i["rule_id"]),
    )
    passed = [i for i in items if i["state"] == "done"]
    sections = []
    for key, label in SECTIONS.items():
        group = [i for i in items if i["section"] == SECNAME[key]]
        if group:
            S = assess_controls(group, run_state=meta.get("run_state") or "complete", legacy=legacy, mode=mode)
            sections.append(
                {
                    "key": SECNAME[key],
                    "label": label,
                    "score": S["score"],
                    "earned": S["earned"],
                    "available": S["available"],
                    "coverage": S["coverage"],
                    "count": len(group),
                    "passed": len([i for i in group if i["state"] == "done"]),
                    "fix": sum(i["state"] == "fix" for i in group),
                    "review": sum(i["state"] == "review" for i in group),
                    "not_checked": sum(i["state"] == "untested" for i in group),
                }
            )
    from . import criteria as _criteria

    C = _criteria.build(list(items), manual, extra=(org if legacy else []))
    pdone = [i for i in manual if i["state"] == "done"]
    open_items = [i for i in manual if i["state"] not in ("done", "excluded", "unknown")]
    out = {
        "version": VERSION,
        "name": NAME,
        "disclaimer": DISCLAIMER,
        "legacy": legacy,
        "then": as_scanned(report, org) if legacy else None,
        "mode": mode,
        "public": public,
        "score": A["score"],
        "exact": A["exact"],
        "rating": A["rating"],
        "level": A["rating"],
        "reason": A["reason"],
        "earned": A["earned"],
        "possible": A["available"],
        "available": A["available"],
        "lost": A["lost"],
        "outstanding": A["outstanding"],
        "coverage": A["coverage"],
        "conclusive": A["conclusive"],
        "known": A["known"],
        "note": A["note"],
        "unknown": A["unknown"],
        "scope_pending": A["scope_pending"],
        "provisional": A["provisional"],
        "capped": A["capped"],
        "gate": A["gate"],
        "decided": A["decided"],
        "counts": A["counts"],
        "limited": A["limited"],
        "to_fix": sum(i["state"] == "fix" for i in todo),
        "to_review": sum(i["state"] == "review" for i in todo),
        "not_checked": sum(i["state"] == "untested" for i in todo),
        "gain": sum(i["gain"] for i in todo),
        "todo": todo,
        "passed": passed,
        "checks": items,
        "fixes": [i for i in todo if i["state"] == "fix"],
        "reviews": [i for i in todo if i["state"] == "review"],
        "untested": [i for i in todo if i["state"] == "untested"],
        "sections": sections,
        "evidence": E,
        "manual": manual,
        "criteria": C,
        "paperwork": {
            "items": manual,
            "done": len(pdone),
            "total": len([i for i in manual if i["state"] not in ("excluded",)]),
            "open": open_items,
            "finished": pdone,
        },
        "technical": {
            "score": A["score"],
            "level": A["rating"],
            "earned": A["earned"],
            "total": A["available"],
            "coverage": A["coverage"],
            "capped": A["capped"],
            "scope": scope(report, [i for i in items if i["section"] != "register"])
            if not legacy and A["known"] and (meta.get("run_state") or "complete") == "complete"
            else None,
        },
        "site": (meta.get("site_url") or ""),
    }
    out["explain"] = explain(out)
    return out


def snapshot(report, assessment=None):
    """Store the as-scanned assessment on the report. Historical snapshots keep their own model version."""
    p = compute(report, assessment)
    keep = (
        "version",
        "score",
        "rating",
        "coverage",
        "conclusive",
        "known",
        "available",
        "decided",
        "earned",
        "lost",
        "outstanding",
        "unknown",
        "scope_pending",
        "provisional",
        "limited",
        "counts",
        "gate",
        "mode",
    )
    report["assessment_snapshot"] = {k: p[k] for k in keep}
    report["readiness"] = {
        "version": VERSION,
        "technical": p["technical"],
        "gate": p["gate"],
        "evidence": {k: (float(v) if isinstance(v, Fraction) else v) for k, v in p["evidence"].items()},
    }
    report["score"] = p["score"]  # legacy alias: equal to the current Compliance Score only when available
    report["risk"] = (
        "INCOMPLETE"
        if (report.get("meta") or {}).get("run_state") != "complete"
        else "HIGH"
        if p["gate"]["status"] == "Fail"
        else "UNGRADED"
    )
    return report
