"""DPDP layer: signals -> findings -> obligation status -> score, risk, summary (FR-4, FR-11)."""

import hashlib
from collections import defaultdict
from datetime import date
from urllib.parse import urlparse

from . import points, rulepack
from .scanners import website_rules

SEV_ORDER = points.SEV_ORDER
CONFIDENCE = ("Confirmed", "Likely", "Possible")  # only Confirmed can produce Failed
SAMPLE_REASON = (
    "Found in a test, mock, fixture, example or documentation file, where values are usually invented: "
    "confirm it is not real data. Not counted in the score."
)
STATUS = {
    "Passed": "PASS",
    "Failed": "FAIL",
    "Needs Review": "REVIEW",
    "Not Applicable": "NOT_APPLICABLE",
    "Excluded": "EXCLUDED",
    "Not Tested": "NOT_EVALUATED",
    "Error": "NOT_EVALUATED",
    "Informational": "NOT_EVALUATED",
}


def target_key(target: str, value: str | None) -> str:
    """Stable key for a scan target (normalised URL, repository or database label)."""
    if not value:
        return ""
    if target == "website":
        return (
            (urlparse(value if "://" in value else "https://" + value).hostname or value).lower().removeprefix("www.")
        )
    return value.lower().rstrip("/").removesuffix(".git")


def fingerprint(rule_id: str, tkey: str, ev: dict) -> str:
    """Stable fingerprint of a finding, so the same issue matches across rescans."""
    loc = ev.get("file") or urlparse(ev.get("url") or "").path or ev.get("url") or ""
    if "component" in ev:  # website V1: stable rule, location, component and journey; no transient text (WS-10.4)
        raw = "|".join(
            [rule_id, tkey, ev.get("url", loc), ev["component"], ev.get("journey", ""), ev.get("reason", "")]
        )
        return hashlib.sha1(raw.encode()).hexdigest()[:16]
    raw = "|".join([rule_id, tkey, loc, str(ev.get("line", "")), ev.get("column", ""), ev.get("snippet", "")])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _checks(results, rules, findings, muted):
    checks = {}
    for rid, rule in rules.items():
        res = results.get(rule["target"])
        if not res or rule["severity"] == "INFO":
            continue
        if (
            rule["target"] == "website"
            and (seen := res.get("website") or {}).get("from_files")
            and rid not in seen["rules"]
        ):
            continue  # a notice in a file: only the checks that read a notice
        title, severity = rule["title"], rule["severity"]
        if rule["target"] == "website":
            group = res.get("website", {}).get("rules", {}).get(rid, {})
            rows = group.get("instances", [])
            summary = website_rules.summarise(rows)
            outcome = summary["outcome"]
            if rows:
                title = rows[0]["expected"]
            severity = summary["severity"] or severity
            evidence = [i["observed"] for i in rows if i["outcome"] == outcome and i.get("evidence")]
            if rid in res.get("skipped", ()) and outcome in ("Passed", "Failed"):
                outcome, evidence = "Not Tested", []
            if outcome == "Passed" and len(evidence) != sum(i["outcome"] == "Passed" for i in rows):
                outcome = "Needs Review"
            if outcome in ("Passed", "Failed") and (
                not evidence
                or any(not i.get("evidence") or i.get("confidence") != "High" for i in rows if i["outcome"] == outcome)
            ):
                outcome = "Needs Review"
        else:
            matches = [f for f in findings if f["rule_id"] == rid]
            evidence = [f["evidence"].get("snippet") or f["evidence"].get("file") for f in matches]
            executed = res.get("executed", {}).get(rid)
            if matches:
                outcome = "Failed" if any(f["confidence"] == "Confirmed" for f in matches) else "Needs Review"
                decided = [f for f in matches if outcome != "Failed" or f["confidence"] == "Confirmed"]
                # A finding can be less serious than its rule (a readable PAN is major, a readable Aadhaar critical)
                severity = min((f["severity"] for f in decided), key=SEV_ORDER.index)
            elif any(f["rule_id"] == rid for f in muted):
                outcome = "Excluded"
            elif rid in res.get("skipped", ()):
                outcome = "Not Applicable" if rid in res.get("inapplicable", ()) else "Not Tested"
            elif executed:
                title = {
                    "CODE-SEC-001": "Identifier patterns in source",
                    "CODE-SEC-003": "Credentials in source",
                    "DB-SEC-001": "Readable identifiers in samples",
                    "DB-SEC-003": "Identifiers in log samples",
                }.get(rid, title)
                outcome, evidence = "Passed", [executed]
            else:
                outcome = "Not Tested"
            if outcome == "Not Applicable" and res.get("inapplicable_reasons", {}).get(rid):
                evidence = [res["inapplicable_reasons"][rid]]  # e.g. a library: consent and rights belong to its users
            if rid in res.get("unproven", {}) and outcome != "Failed" and not matches:
                # the scanner could not read or follow something: never a pass, whatever else it says
                outcome, evidence = "Not Tested", [res["unproven"][rid]]
            if rid in res.get("left_out", ()):
                outcome, evidence = "Not Tested", ["Left out by you before the scan. Not checked."]
            if not evidence:
                if rid == "CODE-SEC-003":
                    evidence = ["Gitleaks did not return a usable result."]
                elif outcome == "Not Applicable":
                    evidence = ["The rule prerequisite was absent from this scan."]
                elif outcome == "Not Tested":
                    evidence = ["No conclusive test evidence. Verify this control separately."]
        checks[rid] = {
            "title": title,
            "outcome": outcome,
            "status": STATUS[outcome],
            "severity": severity,
            "evidence": evidence,
        }
        if outcome == "Not Tested" and evidence == [res.get("unproven", {}).get(rid)]:
            checks[rid]["unproven"] = True
        if rule.get("asks_only") and outcome == "Not Tested" and rid not in res.get("left_out", ()):
            if rule["target"] == "website":
                if rows and all(i.get("applicability") == website_rules.QUIET for i in rows):
                    checks[rid] |= {"nothing_to_ask": True, "evidence": [rows[0]["observed"]]}
            elif rid in res.get("nothing_to_ask", ()):
                checks[rid]["nothing_to_ask"] = True
        if outcome == "Needs Review" and rule["target"] != "website" and matches:
            if all(f["evidence"].get("weak") for f in matches):  # a name or a keyword: a sign, not the control itself
                checks[rid]["weak"] = next((f["evidence"].get("reason") for f in matches), "") or True
                from .findings import told_apart

                if why := told_apart([f["evidence"] for f in matches]):
                    checks[rid][why] = True
                if all(f["evidence"].get("found") for f in matches):  # it is there; whether it works is for a person
                    checks[rid]["found"] = True
    return checks


def evaluate(results, targets=None, suppressed=None, today=None):
    """Turn scanner results into findings, obligation states and the report body."""
    rp = rulepack.load()
    from .findings import instead_of_deleting

    rules = rp["rules"]
    targets, suppressed = targets or {}, suppressed or {}
    findings, muted = [], []
    for target, res in results.items():
        tkey = target_key(target, targets.get(target))
        for signal in res["signals"]:
            rule = rules[signal["rule_id"]]
            ev = signal.get("evidence")
            if not ev or not any(ev.values()) or (target == "website" and rule["id"] in res.get("skipped", ())):
                continue
            fp = fingerprint(rule["id"], tkey, ev)
            finding = {
                k: rule[k] for k in ("title", "target", "ref", "obligations", "rationale", "remediation", "confidence")
            }
            if (
                signal.get("confidence") in CONFIDENCE
            ):  # e.g. an auto-detected link is Likely, a configured one Confirmed
                finding["confidence"] = signal["confidence"]
            finding.update(
                rule_id=rule["id"],
                severity=signal.get("severity") or rule["severity"],
                evidence=ev,
                fingerprint=fp,
                target_key=tkey,
            )
            # rows that Rule 8(3) or another use may ask to keep: never the advice to delete them
            finding["remediation"] = instead_of_deleting(rule["id"], [ev]) or finding["remediation"]
            finding["instance_id"] = signal.get("instance_id") or points.digest([target, rule["id"], ev, len(findings)])
            # Website decisions are made per observation, never through a site-wide suppression.
            hit = None if target == "website" else suppressed.get(fp) or suppressed.get(f"rule:{rule['id']}:{tkey}")
            if hit:
                muted.append(
                    {
                        **finding,
                        "suppression_reason": hit.get("reason", ""),
                        "suppression_scope": "rule"
                        if str(hit.get("fingerprint", "")).startswith("rule:")
                        else "finding",
                    }
                )
            else:
                findings.append(finding)
    checks = _checks(results, rules, findings, muted)
    # Test and sample data: never Confirmed, never Failed, never in the score. Listed as Needs review on their own.
    samples = []
    for target, res in results.items():
        tkey = target_key(target, targets.get(target))
        for signal in res.get("sample_signals", ()):
            rule, ev = rules[signal["rule_id"]], signal["evidence"]
            samples.append(
                {
                    **{k: rule[k] for k in ("title", "target", "ref", "obligations", "remediation")},
                    "rule_id": rule["id"],
                    "severity": rule["severity"],
                    "confidence": "Possible",
                    "outcome": "Needs Review",
                    "evidence": ev,
                    "fingerprint": fingerprint(rule["id"], tkey, ev),
                    "target_key": tkey,
                    "review_reason": ev.get("reason") if ev.get("example") or ev.get("apart") else SAMPLE_REASON,
                }
            )
    report = {
        "checks": checks,
        "findings": findings,
        "suppressed": muted,
        "sample_findings": samples,
        "rulepack_version": rp["version"],
        "model_version": points.VERSION,
        "legal_review": rp["legal_review"],
    }
    _summarise(report, today or date.today())
    return points.snapshot({**report, "meta": {"run_state": "complete" if results else "failed"}})


def _summarise(report, today):
    rp = rulepack.load()
    rules, findings, checks = rp["rules"], report["findings"], report["checks"]
    findings.sort(key=lambda f: (SEV_ORDER.index(f["severity"]), f["rule_id"]))
    rule_status = {rid: checks[rid]["status"] if rid in checks else "NOT_EVALUATED" for rid in rules}
    failed = {rid for rid, st in rule_status.items() if st == "FAIL"}
    evaluated = failed | {rid for rid, st in rule_status.items() if st == "PASS"}
    by_ob = defaultdict(list)
    for rid, r in rules.items():
        for o in r["obligations"]:
            by_ob[o].append(rid)

    obligations = []
    for o in rp["obligations"]:
        linked = by_ob.get(o["id"], [])
        ev = [r for r in linked if r in evaluated]
        if o["check"] == "manual":
            status = "MANUAL"
        elif not ev:
            status = "NOT_EVALUATED"
        elif any(r in failed for r in ev):
            status = "FAIL"
        elif any(rule_status[r] == "REVIEW" for r in linked):
            status = "NOT_EVALUATED"
        else:
            status = "PASS"
        # A clean scan is only proof when every linked check ran and each one observes behaviour directly
        # (rules marked proof: true). Keyword and pattern checks that find nothing are leads, not proof.
        system_proof = (
            status == "PASS" and bool(linked) and len(ev) == len(linked) and all(rules[r].get("proof") for r in linked)
        )
        obligations.append(
            {
                **o,
                "status": status,
                "rules": linked,
                "failed_rules": [r for r in ev if r in failed],
                "system_proof": system_proof,
            }
        )

    counts = defaultdict(int)
    for f in findings:
        if f["confidence"] == "Confirmed" or f["severity"] == "INFO":
            counts[f["severity"]] += 1
    status_counts = defaultdict(int)
    themes = defaultdict(lambda: defaultdict(int))
    for o in obligations:
        status_counts[o["status"]] += 1
        themes[o["theme"]][o["status"]] += 1
    sev = {k: counts.get(k, 0) for k in SEV_ORDER}

    # Top fixes: failing rules ranked by severity weight x occurrences (FR-11.3)
    grouped = defaultdict(list)
    for f in findings:
        if f["severity"] != "INFO" and f["confidence"] == "Confirmed":
            grouped[f["rule_id"]].append(f)
    top = sorted(grouped.values(), key=lambda fs: (SEV_ORDER.index(fs[0]["severity"]), -len(fs), fs[0]["rule_id"]))[:5]
    top_fixes = [
        {
            "rule_id": fs[0]["rule_id"],
            "title": fs[0]["title"],
            "severity": fs[0]["severity"],
            "count": len(fs),
            "remediation": fs[0]["remediation"],
            "obligations": fs[0]["obligations"],
            "ref": fs[0]["ref"],
        }
        for fs in top
    ]

    # Countdown (FR-11.4)
    eff = sorted({o.get("effective", "2027-05-13") for o in obligations})
    main_date = date.fromisoformat(max(eff, key=lambda d: sum(o.get("effective") == d for o in obligations)))
    days_left = (main_date - today).days

    summary = []
    hi = sev["BLOCKER"] + sev["CRITICAL"]
    if hi:
        summary.append(f"{hi} blocker/critical issue(s) need immediate attention.")
    if top_fixes:
        summary.append("Fix first: " + "; ".join(t["title"].lower() for t in top_fixes[:3]) + ".")
    summary.append(
        f"{status_counts.get('MANUAL', 0)} process obligations (contracts, procedures, appointments) need manual evidence — see checklist."
    )
    if days_left > 0:
        summary.append(f"Most obligations apply from {main_date:%d %b %Y} — {days_left} days from this scan.")
    else:
        summary.append(f"Most obligations have applied since {main_date:%d %b %Y}.")

    report.update(
        {
            "rule_status": rule_status,
            "summary": summary,
            "top_fixes": top_fixes,
            "findings": findings,
            "severity_counts": sev,
            "obligations": obligations,
            "obligation_counts": dict(status_counts),
            "themes": {k: dict(v) for k, v in themes.items()},
            "rulepack_version": rp["version"],
            "legal_review": rp["legal_review"],
            "effective": {"date": main_date.isoformat(), "days_left": days_left, "note": rp["effective_note"]},
        }
    )


def compare(current: dict, previous: dict | None) -> dict | None:
    """Re-scan comparison (FR-11.6)."""
    if not previous:
        return None
    cur = {f["fingerprint"]: f for f in current["findings"]}
    prev = {f["fingerprint"]: f for f in previous.get("findings", []) if "fingerprint" in f}

    def slim(f):
        return {k: f.get(k) for k in ("rule_id", "title", "severity", "confidence", "fingerprint")} | {
            "where": f["evidence"].get("file") or f["evidence"].get("url", "")
        }

    now = current.get("readiness", {}).get("technical", {})
    then = previous.get("readiness", {}).get("technical", {})

    def complete(report):
        meta = report.get("meta", {})
        targets = meta.get("target_status")
        return (
            meta.get("run_state") == "complete"
            and targets
            and all(result.get("state") == "complete" for result in targets.values())
        )

    comparable = bool(
        now.get("scope")
        and now["scope"] == then.get("scope")
        and current.get("rulepack_version") == previous.get("rulepack_version")
        and current.get("model_version") == previous.get("model_version")
        and complete(current)
        and complete(previous)
    )
    # Comparability depends on matching scope, not on whether a headline score is shown (owner decision 2).
    delta = (
        now["score"] - then["score"]
        if comparable and now.get("score") is not None and then.get("score") is not None
        else None
    )
    # Lost scope never counts as a fix: a finding is "fixed" only if the same target was scanned completely
    # this time and the same rule ran. Otherwise it is "not re-checked" (or "excluded" if someone excluded it).
    status = current.get("meta", {}).get("target_status", {})
    ran = current.get("rule_status", {})
    muted = {f["fingerprint"] for f in current.get("suppressed", [])}
    fixed, unchecked, excluded = [], [], []
    for k, f in prev.items():
        if k in cur:
            continue
        if k in muted:
            excluded.append(slim(f))
        elif (
            comparable
            and f.get("target") != "database"
            and status.get(f.get("target"), {}).get("state") == "complete"
            and current.get("rulepack_version") == previous.get("rulepack_version")
            and (ran.get(f["rule_id"]) == "PASS" or f.get("target") == "website")
            and _website_rechecked(current, f)
        ):
            fixed.append(slim(f))
        else:
            unchecked.append(slim(f))
    return {
        "comparable": comparable,
        "previous_id": previous.get("meta", {}).get("scan_id"),
        "previous_at": previous.get("meta", {}).get("scanned_at"),
        "previous_score": then.get("score") if comparable else None,
        "score_delta": delta,
        "fixed": fixed,
        "not_rechecked": unchecked,
        "excluded": excluded,
        "new": [slim(f) for k, f in cur.items() if k not in prev],
    }


def _website_rechecked(current: dict, f: dict) -> bool:
    """A website finding counts as fixed only if its page was inspected again and the rule now passes there
    (AC-17). Missing pages, changed rules or a narrower scope leave it unverified."""
    if f.get("target") != "website":
        return True
    if "website" not in current:
        return False
    web = current["website"]
    path = urlparse(f["evidence"].get("url") or "").path or "/"
    if path not in web.get("inspected_paths", []):
        return False
    rule = web.get("rules", {}).get(f["rule_id"], {})
    comp = f["evidence"].get("component")
    seen = [
        i
        for i in rule.get("instances", [])
        if i["page"] == f["evidence"].get("url") and i.get("journey", "none") == f["evidence"].get("journey", "none")
    ]
    same = [i for i in seen if not comp or i["component"] == comp]
    if not same and (comp or "").startswith("service:"):
        # A clean network observation reports zero services as one aggregate instance.
        return rule.get("summary", {}).get("outcome") == "Passed" and any(i["outcome"] == "Passed" for i in seen)
    return bool(same) and all(i["outcome"] == "Passed" for i in same)


def reviewable(report):
    """Review actions refer to one stored observation, including sibling matches of the same rule."""
    if report.get("model_version") != points.VERSION or report.get("rulepack_version") != rulepack.load()["version"]:
        return
    for rid, group in report.get("website", {}).get("rules", {}).items():
        for i in group["instances"]:
            if i["outcome"] in ("Failed", "Needs Review") and i["severity"] != "INFO":
                yield {
                    "id": i["instance_id"],
                    "rule_id": rid,
                    "target": "website",
                    "outcome": i["outcome"],
                    "where": i["page"],
                    "component": i["component"],
                    "journey": i["journey"],
                    "observed": i["observed"],
                }
    for f in report["findings"]:
        if f["target"] != "website" and f["severity"] != "INFO":
            ev = f["evidence"]
            yield {
                "id": f["instance_id"],
                "rule_id": f["rule_id"],
                "target": f["target"],
                "outcome": "Failed" if f["confidence"] == "Confirmed" else "Needs Review",
                "where": ev.get("file", ""),
                "component": ev.get("line", ""),
                "journey": "",
                "observed": ev.get("snippet", ""),
            }


def basis(item: dict) -> str:
    """Fingerprint of what a decision was made about. If the observation changes, the decision must be revalidated."""
    return points.digest(
        [item.get("rule_id"), item.get("where"), item.get("component"), item.get("journey"), item.get("observed")]
    )


def reviewed(report, decisions, resolutions=()):
    """Project the audited decisions on an in-memory copy. Never rewrite the scan snapshot.
    resolutions: approved, independently reviewed false-positive and Not Applicable decisions (owner decision 4)."""
    from copy import deepcopy

    items = list(reviewable(report))
    approved = [r for r in resolutions if r.get("state") == "approved"]
    if not items and not approved:
        return dict(report)
    out = deepcopy(report)
    by_id = {i["id"]: i for i in items}
    fp, stale = {}, []
    for r in approved:
        if r["kind"] != "false_positive":
            continue
        it = by_id.get(r["instance_id"])
        if it and basis(it) == r["basis"]:
            fp[r["instance_id"]] = r
        else:
            stale.append(r["id"])  # the observation changed or is gone: revalidate
    na = {}
    for r in approved:
        if r["kind"] == "not_applicable":
            if r["basis"] == points.digest(
                [r["rule_id"], (out.get("checks", {}).get(r["rule_id"]) or {}).get("title")]
            ):
                na[r["rule_id"]] = r
            else:
                stale.append(r["id"])
    out["stale_resolutions"] = stale
    out["review_items"] = [{**i, "decision": decisions.get(i["id"]), "resolution": fp.get(i["id"])} for i in items]
    if fp:
        decisions = {
            **decisions,
            **{
                k: {"decision": "false_positive", "reason": v["reason"], "ref": v["evidence_ref"]}
                for k, v in fp.items()
            },
        }
    if not decisions:
        _apply_na(out, na)
        return points.snapshot(out) if na else out
    groups = out.get("website", {}).get("rules", {})
    for group in groups.values():
        for i in group["instances"]:
            d = decisions.get(i["instance_id"])
            if not d:
                continue
            i["original_outcome"] = i["outcome"]
            if d["decision"] == "false_positive":  # agreed by a second person: it stops counting, and is never a pass
                i.update(outcome="Excluded", evidence=[f"Agreed to be a wrong finding, evidence: {d['ref']}"])
            elif d["decision"] == "not_issue":
                i["outcome"] = "Excluded"
            else:
                i.update(outcome="Failed", confidence="High")
                i["evidence"].append("Reviewer confirmed the observation")
        group["summary"] = website_rules.summarise(group["instances"])
    active = []
    for f in out["findings"]:
        if f["target"] == "website":
            continue
        d = decisions.get(f.get("instance_id"))
        if d and d["decision"] in ("not_issue", "false_positive"):
            continue
        if d:
            f["confidence"] = "Confirmed"
        active.append(f)
    if groups:
        w = out["website"]
        w["reviews"] = [i for g in groups.values() for i in g["instances"] if i["outcome"] == "Needs Review"]
        w["rule_counts"] = {
            o: sum(g["summary"]["outcome"] == o for g in groups.values()) for o in [*website_rules.OUTCOMES, "Excluded"]
        }
        signals, skipped = website_rules.to_engine(w, w["observations"])
        web = {"signals": signals, "skipped": skipped, "website": w}
        result = evaluate({"website": web}, {"website": out["meta"]["site_url"]})
        out["checks"].update(result["checks"])
        active.extend(result["findings"])
    out["findings"] = active
    for rid, check in out["checks"].items():
        matches = [f for f in active if f["rule_id"] == rid]
        if rid.startswith("WEB-") or not any(i["rule_id"] == rid and i["id"] in decisions for i in items):
            continue
        check.update(evidence=[f["evidence"]["snippet"] for f in matches])
        cleared = [
            i
            for i in items
            if i["rule_id"] == rid and (decisions.get(i["id"]) or {}).get("decision") == "false_positive"
        ]
        all_fp = cleared and all(
            (decisions.get(i["id"]) or {}).get("decision") == "false_positive" for i in items if i["rule_id"] == rid
        )
        if not matches and all_fp:
            outcome = "Excluded"
            check["evidence"] = [
                f"Agreed to be a wrong finding, evidence: {decisions[i['id']]['ref']}" for i in cleared
            ]
        else:
            outcome = (
                "Excluded"
                if not matches
                else ("Failed" if any(f["confidence"] == "Confirmed" for f in matches) else "Needs Review")
            )
        check.update(outcome=outcome, status=STATUS[outcome])
    _apply_na(out, na)
    _summarise(out, date.fromisoformat(out["meta"]["scan_date"]))
    return points.snapshot(out)


def _apply_na(out, na):
    """A justified, independently approved Not Applicable decision removes that control from the denominator."""
    for rid, r in na.items():
        if rid in out.get("checks", {}):
            out["checks"][rid].update(
                outcome="Not Applicable",
                status=STATUS["Not Applicable"],
                evidence=[f"Not applicable: {r['reason']}"],
                resolution=r["id"],
            )
