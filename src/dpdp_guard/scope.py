"""What to check: the groups of checks a person can switch off before a scan (plain.yaml, `scope`).

A check that is switched off is reported as Not Tested, "left out by you". It can never pass, never fail and never
disappear: every screen and export still lists it.
"""

from __future__ import annotations

from . import criteria, datatypes, findings, rulepack

KINDS = {"website": ["website"], "repo": ["repo"], "database": ["database"], "both": ["website", "repo"]}
KINDS["files"] = ["database"]  # rows are rows: a file is checked with the checks of a database
REASON = "left_out"
TEXT = "Left out by you before the scan. Not checked."
# Without these the scan does not have to try the cookie choices at all, which saves about half of its time.
JOURNEYS = {"WEB-CON-004", "WEB-CON-005", "WEB-CON-006", "WEB-CON-007"}


def checks(kind: str) -> list[str]:
    """The checks a person can choose for one kind of scan. Informational ones always run and never count."""
    rules = rulepack.load()["rules"]
    return [rid for rid, r in rules.items() if r["target"] in KINDS.get(kind, []) and r["severity"] != "INFO"]


def groups(kind: str) -> list[dict]:
    """[{key, ask, checks: [{id, label}]}] for one kind, in the order the start screen shows them."""
    words = findings.words()
    by: dict[str, list] = {}
    for rid in checks(kind):
        by.setdefault(criteria.criterion_of(rid), []).append({"id": rid, "label": words["rules"][rid]["pick"]})
    asked = words["scope"][kind if kind != "files" else "database"]
    return [{"key": k, "ask": asked[k], "checks": by[k]} for k in asked if k in by]


def looked_for() -> list[dict]:
    """Every type of personal data the scans look for, always: [{rule, types}], by the protection it needs."""
    said = {
        "A": "Must never be readable",
        "B": "Must be protected",
        "C": "Fine in your app, a gap in logs, analytics and test copies",
    }
    every = datatypes.catalogue()
    return [{"rule": said[t], "types": [x["label"] for x in every if x["tier"] == t]} for t in said]


def information(kind: str) -> list[str]:
    """What else a scan of this kind lists, for information only."""
    rules = rulepack.load()["rules"]
    said = findings.words()["info"]
    return [said[rid] for rid, r in rules.items() if r["target"] in KINDS.get(kind, []) and r["severity"] == "INFO"]


def left_out(kind: str, chosen) -> list[str]:
    """The checks to leave out, given the ones that are ticked. ValueError when nothing is ticked."""
    every = checks(kind)
    keep = set(chosen or ()) & set(every)
    if every and not keep:
        raise ValueError("Switch on at least one group of checks")
    return [rid for rid in every if rid not in keep]


def parse(stored: str | None) -> list[str]:
    """The checks left out of a stored scan, from its row."""
    return [x for x in (stored or "").split(",") if x]


def apply(results: dict, off) -> None:
    """Take the left-out checks out of the scanner results, before anything is judged."""
    off = set(off or ())
    if not off:
        return
    rules = rulepack.load()["rules"]
    for target, res in results.items():
        mine = {rid for rid in off if rid in rules and rules[rid]["target"] == target}
        for key in ("signals", "sample_signals"):
            if key in res:
                res[key] = [s for s in res[key] if s["rule_id"] not in mine]
        res["left_out"] = sorted(mine)
        groups_ = (res.get("website") or {}).get("rules") or {}
        for rid in mine & set(groups_):
            groups_[rid] = _untested(rid, rules[rid], groups_[rid])


def _untested(rid, rule, group):
    from .scanners.website_rules import summarise

    first = (group.get("instances") or [{}])[0]
    row = {
        **first,
        "rule_id": rid,
        "rule_version": rulepack.load()["version"],
        "page": first.get("page", ""),
        "component": "scan",
        "journey": "none",
        "applicability": "unknown",
        "expected": first.get("expected") or rule["title"],
        "observed": TEXT,
        "evidence": [],
        "outcome": "Not Tested",
        "reason": REASON,
        "confidence": "Low",
        "severity": rule["severity"],
        "limitation": TEXT,
        "instance_id": f"{REASON}-{rid}",
    }
    return {**group, "instances": [row], "summary": summarise([row])}
