"""Criteria: the fixed way every result is presented (specs/08-criteria.md).

Ten criteria, each an area of the DPDP Act 2023 and Rules 2025 that compliance officers already use. Every check
(rule) belongs to exactly one criterion, through the theme of its first linked legal requirement. A criterion's
status on a scan comes only from its checks on that scan:

    Not met        at least one check failed
    Needs review   nothing failed, at least one check needs a person to decide
    Partly checked nothing failed or needs review, some checks passed, some could not run
    Met            every check that applies passed
    Not checked    no check for this criterion could run on this scan

The organisation's own answers count beside the checks (together()): an answer "No" makes an area Not met, an open answer
keeps it open, and a good answer never makes it Met. An area that no kind of scan can test is then Answered, keep your
documents ready.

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
        "Vendors under contract; transfers abroad only as permitted",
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
    "DB-INV-003": "inventory",
    "DB-INV-004": "inventory",
    "CODE-INV-002": "inventory",
    "WEB-INV-002": "inventory",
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
ANSWERED = "Answered, keep your documents ready"  # good answers in an area that no scan can test: never counted as Met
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


def is_answer(check: dict) -> bool:
    """A check of the DPDP questionnaire: what the organisation says, not what a scan saw."""
    return str(check["rule_id"]).startswith("POL-")


def said(answers) -> str | None:
    """What the organisation's answers say about an area: "no", "open" (missing or not sure), "good", or None."""
    if not answers:
        return None
    if any(a["state"] == "fix" for a in answers):
        return "no"
    return "good" if all(a.get("stated") or a["state"] == "done" for a in answers) else "open"


def together(tested: list[str], answers, scannable: bool) -> str | None:
    """The one result of an area, from the status in each scan that tests it and the organisation's answers.

    scans all passed + good answers -> Met               nothing to scan + good answers -> Answered, never Met
    scans all passed + open answers -> not proven yet    a problem, or an answer "No"   -> Not met
    """
    word = said(answers)
    if word == "no" or "Not met" in tested:
        return "Not met"
    if word == "open":
        return "Needs review"
    if tested:
        worst = min(tested, key=STATUS_ORDER.index)
        unsure = "Not checked" in tested and (worst == "Met" or word == "good")
        return "Partly checked" if unsure and worst != "Needs review" else worst
    if word == "good":
        return ANSWERED if not scannable and any(a.get("stated") for a in answers) else "Partly checked"
    return None


KIND_OF_PREFIX = {"WEB": "website", "CODE": "code", "DB": "database"}
NOT_COVERED = "Not covered by this scan type"


def scan_kinds() -> dict[str, tuple[str, ...]]:
    """For each area, the scan types that have automated checks for it, from the rule pack."""
    found: dict[str, set[str]] = {}
    for rid in rulepack.load()["rules"]:
        kind = KIND_OF_PREFIX.get(rid.split("-")[0])
        if kind:
            found.setdefault(criterion_of(rid), set()).add(kind)
    order = ("website", "code", "database")
    return {k: tuple(x for x in order if x in v) for k, v in found.items()}


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def area_state(c: dict, kinds: tuple[str, ...] = ()) -> tuple[str, str]:
    """The one state shown for an area (v3, no score) and the plain reason for it."""
    st = c.get("status")
    if st == "Met":
        return st, "No problem found in the checks we ran"
    if st == "Not met":
        return st, _plural(c["failed"], "check failed", "checks failed")
    if st == "Needs review":
        return st, _plural(c["review"], "check needs", "checks need") + " a person to decide"
    if st == ANSWERED:
        return st, "No scan can test this area. Your answers fit the law. They are no proof: keep a document for each"
    if st == "Partly checked" and not c["untested"]:  # only answers: another kind of scan has to test the area
        by = " or ".join(kinds) or "scan of your systems"
        return st, f"Your answers fit the law. A {by}{' scan' if kinds else ''} has to test this area"
    if st == "Partly checked":
        return st, f"{c['passed']} passed; {_plural(c['untested'], 'check', 'checks')} could not run on this scan"
    if st == "Not checked":  # its checks exist on this scan but none could run: never shown as met
        return st, "Its checks could not run on this scan. Rescan to check it"
    return NOT_COVERED, not_covered_reason(kinds, bool(c.get("docs")))


def present_kinds(meta: dict | None) -> tuple[str, ...]:
    """The scan types a report covered, from its stored meta (website, code, database)."""
    m = meta or {}
    return tuple(
        k
        for k, on in (("website", m.get("site_url")), ("code", m.get("repo_url")), ("database", m.get("db_label")))
        if on
    )


def not_covered_reason(kinds, docs: bool, public: bool = False, present=()) -> str:
    """Why an area has no result on this scan: the other scan types that check it, or the organisation's records.
    A public check never asks for documents (it does not read them)."""
    other = [k for k in kinds if k not in present]
    by = ""
    if other:
        by = "a " + (", ".join(other[:-1]) + " or " + other[-1] if len(other) > 1 else other[0]) + " scan"
    docs = docs and not public
    if by and docs:
        return f"Checked by {by}, or needs your documents"
    if by:
        return f"Checked by {by}"
    if docs:
        return "Needs your documents"
    if public:
        return "Covered by your organisation's own records, not by an external check"
    return "This scan type shows it for information only"


def shown_reason(c: dict, public: bool = False, present=()) -> str:
    """The reason as shown: a public check never asks for the organisation's documents (it does not read them)."""
    if c.get("status"):
        return c.get("reason") or ""
    return not_covered_reason(c.get("kinds") or (), bool(c.get("docs")), public, present)


def build(items, manual=(), extra=()):
    """Group scored check items (points.compute 'checks') and register checks into criteria.

    items  : control items from points.compute, only those in K (scored) or informational are used
    manual : evidence-readiness items (organisation documents), shown as "Needs your documents"
    extra  : additional check items (e.g. data-register comparisons) in the same shape as items
    """
    rp = rulepack.load()
    themes = {o["id"]: o for o in rp["obligations"]}
    kinds = scan_kinds()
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
        answers = [c for c in scored if is_answer(c)]
        seen = status([c for c in scored if not is_answer(c)])
        st = together([seen] if seen else [], answers, bool(kinds.get(key)))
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
                "review": sum(c["state"] == "review" and not c.get("stated") for c in scored),
                "stated": sum(bool(c.get("stated")) for c in scored),  # good answers: no proof, and nothing to do
                "untested": sum(c["state"] == "untested" for c in scored),
                "info": sum(c["state"] == "excluded" for c in checks),
                "docs": docs,
                "docs_done": sum(d["state"] == "done" for d in docs),
                "requirements": [themes[o] for o in reqs if o in themes],
            }
        )
    for c in out:
        c["kinds"] = kinds.get(c["key"], ())
        c["state"], c["reason"] = area_state(c, c["kinds"])
    assessed = [c for c in out if c["status"]]
    met = [c for c in assessed if c["status"] == "Met"]
    not_met = [c for c in assessed if c["status"] == "Not met"]
    review = [c for c in assessed if c["status"] in ("Needs review", "Partly checked")]
    unchecked = [c for c in assessed if c["status"] == "Not checked"]
    answered = [c for c in assessed if c["status"] == ANSWERED]
    if not assessed:
        verdict = ("none", "No criteria could be checked on this scan")
    elif not_met:
        verdict = ("bad", f"Not met in {len(not_met)} of the {len(assessed)} areas this scan tests")
    elif review or unchecked:
        k = len(review) + len(unchecked)
        verdict = (
            "warn",
            f"No failures found. {k} area{'s still need' if k != 1 else ' still needs'} a decision or a rescan",
        )
    elif answered:
        verdict = (
            "good" if met else "none",
            f"No problem found. {_plural(len(met), 'area', 'areas')} met, {len(answered)} answered",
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
        "answered": len(answered),
        "total": len(assessed),
        "documents_only": [c for c in out if not c["status"] and c["docs"]],
        "not_covered": [c for c in out if not c["status"] and not c["docs"]],
        "verdict": {"tone": verdict[0], "text": verdict[1], "label": vocab.VERDICT[verdict[0]]},
    }
