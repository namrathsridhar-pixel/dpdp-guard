"""Criteria: the fixed way every result is presented (specs/08-criteria.md).

Ten criteria, each an area of the DPDP Act 2023 and Rules 2025 that compliance officers already use. Every check
(rule) belongs to exactly one criterion, through the theme of its first linked legal requirement. A criterion's
status on a scan comes only from its checks on that scan:

    Not met        at least one check failed
    Needs review   nothing failed, at least one check needs a person to decide
    Partly checked nothing failed or needs review, some checks passed, some could not run
    Met            every check that applies passed
    Not checked    no check for this criterion could run on this scan

Criteria with no automated check in the scanned sources are listed as "Needs your documents" (organisation
evidence). They never count as failures of a scan.
"""

from __future__ import annotations

from typing import cast

from . import rulepack, vocab

CRITERIA = [
    (
        "inventory",
        "Personal data inventory",
        "What personal data you collect, where, why, and who receives it",
        "s.5, s.6(1)",
    ),
    (
        "notice",
        "Privacy notice",
        "A clear notice before or at collection, with purposes, rights and contacts",
        "s.5, Rule 3",
    ),
    (
        "consent",
        "Consent and lawful use",
        "Free, specific, informed consent that is as easy to refuse and withdraw",
        "s.6, s.7",
    ),
    (
        "security",
        "Security safeguards",
        "Reasonable safeguards: encryption, masking, access control and logs",
        "s.8(5), Rule 6",
    ),
    ("breach", "Breach response", "Inform the Board and affected people of a personal data breach", "s.8(6), Rule 7"),
    ("retention", "Retention and deletion", "Erase personal data once its purpose is served", "s.8(7), Rule 8"),
    (
        "rights",
        "User rights and grievance",
        "Access, correction, erasure, nomination and a grievance route",
        "s.8(9), s.11-14, Rule 14",
    ),
    (
        "children",
        "Children's data",
        "Verifiable parental consent; no tracking or targeted ads for children",
        "s.9, Rules 10-11",
    ),
    (
        "sharing",
        "Sharing, vendors and transfers",
        "Processors under contract; transfers abroad only as permitted",
        "s.8(2), s.16",
    ),
    (
        "governance",
        "Governance",
        "Accountability; extra duties for Significant Data Fiduciaries",
        "s.8(1), s.10, Rule 13",
    ),
]
THEME = {
    "Notice": "notice",
    "Consent": "consent",
    "Legitimate uses": "consent",
    "Security safeguards": "security",
    "Breach notification": "breach",
    "Retention & erasure": "retention",
    "Data principal rights": "rights",
    "Contact & grievance": "rights",
    "Children & guardians": "children",
    "Cross-border transfer": "sharing",
    "Accountability": "governance",
    "Significant Data Fiduciary": "governance",
}
# Checks with no linked requirement (informational inventories) still have a home.
RULE_HOME = {
    "WEB-INV-001": "inventory",
    "DB-INV-001": "inventory",
    "DB-INV-002": "inventory",
    "CODE-TP-001": "sharing",
    "WEB-NOT-007": "sharing",
    "WEB-NOT-010": "sharing",
    "WEB-NOT-008": "retention",
    "WEB-NOT-009": "security",
    "WEB-NOT-011": "children",
    "WEB-NOT-012": "notice",
    "WEB-SEC-002": "security",
    "WEB-NOT-014": "consent",
    "CODE-INV-001": "inventory",
}
OBLIGATION_HOME = {"G1": "sharing", "G2": "sharing"}  # processors are a sharing question for users
STATUS_ORDER = ["Not met", "Needs review", "Partly checked", "Met", "Not checked"]
STATE_TO_RESULT = {"done": "Passed", "fix": "Failed", "review": "Needs review", "untested": "Not checked"}


def criterion_of(rule_id: str) -> str:
    """The criterion a rule's findings count towards."""
    rp = rulepack.load()
    if rule_id in RULE_HOME:
        return RULE_HOME[rule_id]
    if rule_id.startswith("REG-"):
        return "inventory"
    if rule_id.startswith("POL-"):
        from .policy import CHECKS

        return cast(str, CHECKS[rule_id]["criterion"]) if rule_id in CHECKS else "governance"
    rule = rp["rules"].get(rule_id) or {}
    themes = {o["id"]: o["theme"] for o in rp["obligations"]}
    for oid in rule.get("obligations") or []:
        if themes.get(oid) in THEME:
            return THEME[themes[oid]]
    return "governance"


def _effective(key, rp):
    """The earliest date from which this criterion's legal requirements apply (brief §6.6)."""
    from collections import Counter

    dates = Counter(
        str(o.get("effective"))
        for o in rp["obligations"]
        if (OBLIGATION_HOME.get(o["id"]) or THEME.get(o.get("theme"))) == key and o.get("effective")
    )
    return min(dates, key=lambda d: (-dates[d], d)) if dates else None  # the date most of its duties apply from


def status(checks) -> str | None:
    """Overall state of a criterion from its checks, or None when nothing was decided."""
    states = [c["state"] for c in checks]
    if not states:
        return None
    if "fix" in states:
        return "Not met"
    if "review" in states:
        return "Needs review"
    if "done" in states:
        return "Met" if all(s == "done" for s in states) else "Partly checked"
    return "Not checked"


def build(items, manual=(), extra=()):
    """Group scored check items (points.compute 'checks') and register checks into criteria.

    items  : control items from points.compute, only those in K (scored) or informational are used
    manual : evidence-readiness items (organisation documents), shown as "Needs your documents"
    extra  : additional check items (e.g. data-register comparisons) in the same shape as items
    """
    rp = rulepack.load()
    themes = {o["id"]: o for o in rp["obligations"]}
    out = []
    for key, label, about, ref in CRITERIA:
        checks = []
        for i in list(items) + list(extra):
            if criterion_of(i["rule_id"]) != key:
                continue
            if not i.get("in_k") and i.get("state") != "excluded":
                continue
            checks.append({**i, "result": STATE_TO_RESULT.get(i["state"], "For information")})
        scored = [c for c in checks if c.get("in_k")]
        st = status(scored)
        decided = [c for c in scored if c["state"] in ("done", "fix")]
        d_pts = sum(c.get("points", 0) for c in decided)
        e_pts = sum(c.get("points", 0) for c in decided if c["state"] == "done")
        cscore = None
        if d_pts:  # the same arithmetic as the Compliance score, restricted to this criterion's checks
            from fractions import Fraction

            from .points import present

            cscore = present(Fraction(100 * e_pts, d_pts))
            if cscore == 100 and any(c["state"] in ("review", "untested") for c in scored):
                cscore = 99
        docs = [
            m
            for m in manual
            if OBLIGATION_HOME.get(m.get("obligation_id"), THEME.get(m.get("area"))) == key
            and m["state"] not in ("excluded",)
        ]
        rank = {"fix": 0, "review": 1, "untested": 2, "done": 3, "excluded": 4}
        checks.sort(key=lambda c: (rank.get(c["state"], 5), -c.get("points", 0), c["rule_id"]))
        reqs = sorted({oid for c in checks for oid in (rp["rules"].get(c["rule_id"], {}).get("obligations") or [])})
        out.append(
            {
                "key": key,
                "label": label,
                "about": about,
                "ref": ref,
                "status": st,
                "score": cscore,
                "earned": e_pts,
                "decided": d_pts,
                "effective": _effective(key, rp),
                "checks": checks,
                "scored": len(scored),
                "passed": sum(c["state"] == "done" for c in scored),
                "failed": sum(c["state"] == "fix" for c in scored),
                "review": sum(c["state"] == "review" for c in scored),
                "untested": sum(c["state"] == "untested" for c in scored),
                "info": sum(c["state"] == "excluded" for c in checks),
                "docs": docs,
                "docs_done": sum(d["state"] == "done" for d in docs),
                "requirements": [themes[o] for o in reqs if o in themes],
            }
        )
    assessed = [c for c in out if c["status"]]
    met = [c for c in assessed if c["status"] == "Met"]
    not_met = [c for c in assessed if c["status"] == "Not met"]
    review = [c for c in assessed if c["status"] in ("Needs review", "Partly checked")]
    unchecked = [c for c in assessed if c["status"] == "Not checked"]
    if not assessed:
        verdict = ("none", "No criteria could be checked on this scan")
    elif not_met:
        verdict = ("bad", f"Not compliant in {len(not_met)} of {len(assessed)} areas checked")
    elif review or unchecked:
        k = len(review) + len(unchecked)
        verdict = (
            "warn",
            f"No failures found. {k} area{'s still need' if k != 1 else ' still needs'} a decision or a rescan",
        )
    else:
        verdict = ("good", f"All {len(assessed)} areas checked meet the requirements")
    return {
        "criteria": out,
        "assessed": assessed,
        "met": len(met),
        "not_met": len(not_met),
        "review": len(review),
        "unchecked": len(unchecked),
        "total": len(assessed),
        "documents_only": [c for c in out if not c["status"] and c["docs"]],
        "not_covered": [c for c in out if not c["status"] and not c["docs"]],
        "verdict": {"tone": verdict[0], "text": verdict[1], "label": vocab.VERDICT[verdict[0]]},
    }
