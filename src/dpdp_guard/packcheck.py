"""Rule-pack validation (spec LAW-03, T20). A pack that fails is rejected before it can grade anything.

Checks: unique IDs, required fields, allowed enums, backward references from rules to obligations, citation
format against the bundled Act and Rules, ISO effective dates, evidence weights, and honest legal-review status
(an "approved" mapping must name its reviewer: approval is never assumed).
"""

from __future__ import annotations

import re
from datetime import date

SEVERITIES = {"BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"}
TARGETS = {"website", "repo", "database"}
CONFIDENCE = {"Confirmed", "Likely", "Possible"}  # only Confirmed can produce Failed
CHECK_PARTS = {"website", "code", "database", "manual"}  # joined with "+", e.g. code+website
REVIEW = {"draft", "text-verified", "approved"}
RULE_FIELDS = ("id", "target", "title", "severity", "confidence", "ref", "rationale", "remediation", "obligations")
DUTY_FIELDS = ("id", "theme", "ref", "summary", "check", "effective")
CITE = re.compile(
    r"^(s\.\d+(\(\w+\))*(-\(\w+\))?|Rule \d+(\(\w+\))*(-\(\w+\))?|(First|Second|Third|Fourth|Fifth) Schedule.*)$"
)


class PackError(ValueError):
    """The rule pack is invalid. The message lists every problem found."""


def _refs(value) -> list[str]:
    parts = value if isinstance(value, list) else [x.strip() for x in str(value).split(",")]
    return [p.strip() for p in parts if p and p.strip()]


def validate(
    rules: list[dict],
    obligations: list[dict],
    legal_review: dict | None = None,
    website_rule_ids: set[str] | None = None,
) -> list[str]:
    """Return every problem found in the rules and obligations; an empty list means valid."""
    errors: list[str] = []
    seen = set()
    for o in obligations:
        oid = o.get("id")
        missing = [f for f in DUTY_FIELDS if not o.get(f)]
        if missing:
            errors.append(f"Duty {oid or '?'}: missing {', '.join(missing)}")
        if oid in seen:
            errors.append(f"Duty {oid}: duplicate ID")
        if any(not x.get(k) for x in o.get("further") or () for k in ("ref", "text", "quote")):
            errors.append(f"Duty {oid}: a further sentence needs ref, text and quote")
        seen.add(oid)
        if not o.get("check") or not set(str(o["check"]).split("+")) <= CHECK_PARTS:
            errors.append(f"Duty {oid}: unknown check type {o.get('check')!r}")
        try:
            date.fromisoformat(str(o.get("effective")))
        except ValueError:
            errors.append(f"Duty {oid}: effective date is not an ISO date")
        for c in _refs(o.get("ref", "")):
            if not CITE.match(c):
                errors.append(f"Duty {oid}: citation {c!r} is not a section, rule or schedule of the bundled texts")
        if o.get("check") == "manual":
            if o.get("evidence_weight") not in (10, 6, 4):
                errors.append(f"Duty {oid}: manual duties need an evidence weight of 10, 6 or 4")
            if o.get("attestation_credit") not in (None, "half", "none"):
                errors.append(f"Duty {oid}: attestation_credit must be half or none")
    duties = seen
    by_id = {o.get("id"): o for o in obligations}
    ids = set()
    for r in rules:
        rid = r.get("id")
        missing = [f for f in RULE_FIELDS if r.get(f) in (None, "") and f != "obligations"]
        if missing:
            errors.append(f"Rule {rid or '?'}: missing {', '.join(missing)}")
        if rid in ids:
            errors.append(f"Rule {rid}: duplicate ID")
        ids.add(rid)
        if r.get("severity") not in SEVERITIES:
            errors.append(f"Rule {rid}: unknown severity {r.get('severity')!r}")
        if r.get("target") not in TARGETS:
            errors.append(f"Rule {rid}: unknown target {r.get('target')!r}")
        if r.get("confidence") not in CONFIDENCE:
            errors.append(f"Rule {rid}: confidence must be Confirmed, Likely or Possible")
        if not isinstance(r.get("obligations", []), list):
            errors.append(f"Rule {rid}: obligations must be a list")
        for d in r.get("obligations") or []:
            if d not in duties:
                errors.append(f"Rule {rid}: refers to unknown duty {d}")
        for c in _refs(r.get("ref", [])):
            if not CITE.match(c):
                errors.append(f"Rule {rid}: citation {c!r} is not a section, rule or schedule of the bundled texts")
        # Cite both sources: when a linked duty is grounded in a Rule, the check must cite a Rule too (brief §7).
        duty_rules = {
            c
            for d in r.get("obligations") or []
            for c in _refs(by_id.get(d, {}).get("ref", ""))
            if c.startswith("Rule")
        }
        if duty_rules and not any(c.startswith("Rule") for c in _refs(r.get("ref", []))):
            errors.append(f"Rule {rid}: its duties cite {', '.join(sorted(duty_rules))} but the rule cites no Rule")
        if "gate_critical" in r and not isinstance(r["gate_critical"], bool):
            errors.append(f"Rule {rid}: gate_critical must be true or false")
        if r.get("severity") == "INFO" and r.get("gate_critical"):
            errors.append(f"Rule {rid}: an informational rule cannot block the release gate")
    if website_rule_ids is not None:
        declared = {r["id"] for r in rules if r.get("target") == "website"}
        for rid in sorted(declared - website_rule_ids):
            errors.append(f"Rule {rid}: no website evaluator implements it")
        for rid in sorted(website_rule_ids - declared):
            errors.append(f"Rule {rid}: evaluated by the website scanner but missing from the pack")
    lr = legal_review or {}
    if lr.get("status", "draft") not in REVIEW:
        errors.append(f"Legal review status {lr.get('status')!r} is not draft, text-verified or approved")
    if lr.get("status") == "approved" and not lr.get("reviewer"):
        errors.append("Legal review is marked approved without a named reviewer")
    return errors


def check(pack: dict, website_rule_ids: set[str] | None = None) -> None:
    """Raise PackError listing every problem if the loaded rule pack is invalid."""
    errors = validate(list(pack["rules"].values()), pack["obligations"], pack.get("legal_review"), website_rule_ids)
    if errors:
        raise PackError("Rule pack rejected:\n- " + "\n- ".join(errors))
