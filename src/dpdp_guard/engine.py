"""DPDP layer: signals -> findings -> obligation status -> score, risk, summary (FR-4, FR-11)."""
import hashlib
from collections import defaultdict
from datetime import date
from urllib.parse import urlparse

from . import rulepack

WEIGHT = {"BLOCKER": 10, "CRITICAL": 8, "MAJOR": 5, "MINOR": 2, "INFO": 0}
SEV_ORDER = list(WEIGHT)


def target_key(target: str, value: str | None) -> str:
    if not value:
        return ""
    if target == "website":
        return (urlparse(value if "://" in value else "https://" + value).hostname or value).lower().removeprefix("www.")
    return value.lower().rstrip("/").removesuffix(".git")


def fingerprint(rule_id: str, tkey: str, ev: dict) -> str:
    loc = ev.get("file") or urlparse(ev.get("url") or "").path or ev.get("url") or ""
    if "component" in ev:  # website V1: stable rule, location, component and journey; no transient text (WS-10.4)
        raw = "|".join([rule_id, tkey, loc, ev["component"], ev.get("journey", "")])
        return hashlib.sha1(raw.encode()).hexdigest()[:16]
    raw = "|".join([rule_id, tkey, loc, ev.get("snippet", "")])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def risk_band(score, counts) -> str:
    if score is None:
        return "UNKNOWN"
    if score < 40:
        return "CRITICAL"
    if score < 60 or counts.get("BLOCKER"):
        return "HIGH"
    if score < 80:
        return "MODERATE"
    return "LOW"


def evaluate(results: dict, targets: dict | None = None, suppressed: dict | None = None, today: date | None = None) -> dict:
    """results: {target: {"signals": [...], "skipped": set(rule_ids)}}; targets: {target: url}; suppressed: {fp: row}."""
    rp = rulepack.load()
    rules = rp["rules"]
    targets = targets or {}
    suppressed = suppressed or {}
    today = today or date.today()

    findings, muted, failed, evaluated = [], [], set(), set()
    for target, res in results.items():
        tkey = target_key(target, targets.get(target))
        for rid, r in rules.items():
            if r["target"] == target and rid not in res.get("skipped", set()):
                evaluated.add(rid)
        for s in res["signals"]:
            r = rules[s["rule_id"]]
            ev = s.get("evidence", {})
            fp = fingerprint(r["id"], tkey, ev)
            f = {"rule_id": r["id"], "title": r["title"], "severity": s.get("severity") or r["severity"], "target": r["target"],
                 "ref": r["ref"], "obligations": r["obligations"], "rationale": r["rationale"],
                 "remediation": r["remediation"], "evidence": ev, "fingerprint": fp, "target_key": tkey,
                 "confidence": r.get("confidence", "Possible")}
            hit = suppressed.get(fp) or suppressed.get(f"rule:{r['id']}:{tkey}")
            if hit:
                muted.append({**f, "suppression_reason": hit.get("reason", ""),
                              "suppression_scope": "rule" if str(hit.get("fingerprint", "")).startswith("rule:") else "finding"})
                continue
            findings.append(f)
            if f["severity"] != "INFO":
                failed.add(r["id"])
    findings.sort(key=lambda f: (SEV_ORDER.index(f["severity"]), f["rule_id"]))

    by_ob = defaultdict(list)
    for rid, r in rules.items():
        for o in r["obligations"]:
            by_ob[o].append(rid)

    obligations, num, den = [], 0, 0
    for o in rp["obligations"]:
        linked = by_ob.get(o["id"], [])
        ev = [r for r in linked if r in evaluated]
        if o["check"] == "manual":
            status = "MANUAL"
        elif not ev:
            status = "NOT_EVALUATED"
        elif any(r in failed for r in ev):
            status = "FAIL"
        else:
            status = "PASS"
        w = max((WEIGHT[rules[r]["severity"]] for r in linked), default=0)
        if status in ("PASS", "FAIL"):
            den += w
            num += w if status == "PASS" else 0
        # A clean scan is only proof when every linked check ran and each one observes behaviour directly
        # (rules marked proof: true). Keyword and pattern checks that find nothing are leads, not proof.
        system_proof = status == "PASS" and bool(linked) and len(ev) == len(linked) and all(rules[r].get("proof") for r in linked)
        obligations.append({**o, "status": status, "rules": linked, "failed_rules": [r for r in ev if r in failed],
                            "system_proof": system_proof})

    counts = defaultdict(int)
    for f in findings:
        counts[f["severity"]] += 1
    status_counts = defaultdict(int)
    themes = defaultdict(lambda: defaultdict(int))
    for o in obligations:
        status_counts[o["status"]] += 1
        themes[o["theme"]][o["status"]] += 1
    score = round(100 * num / den) if den else None
    sev = {k: counts.get(k, 0) for k in SEV_ORDER}

    # Top fixes: failing rules ranked by severity weight x occurrences (FR-11.3)
    grouped = defaultdict(list)
    for f in findings:
        if f["severity"] != "INFO":
            grouped[f["rule_id"]].append(f)
    top = sorted(grouped.values(), key=lambda fs: (-WEIGHT[fs[0]["severity"]], -len(fs), fs[0]["rule_id"]))[:5]
    top_fixes = [{"rule_id": fs[0]["rule_id"], "title": fs[0]["title"], "severity": fs[0]["severity"],
                  "count": len(fs), "remediation": fs[0]["remediation"], "obligations": fs[0]["obligations"],
                  "ref": fs[0]["ref"]} for fs in top]

    # Countdown (FR-11.4)
    eff = sorted({o.get("effective", "2027-05-13") for o in obligations})
    main_date = date.fromisoformat(max(eff, key=lambda d: sum(o.get("effective") == d for o in obligations)))
    days_left = (main_date - today).days

    risk = risk_band(score, sev)
    evaluated_n = status_counts.get("PASS", 0) + status_counts.get("FAIL", 0)
    summary = []
    if score is None:
        summary.append("No obligations could be evaluated automatically for this scan.")
    else:
        summary.append(f"Readiness score {score}/100 ({risk.lower()} risk): {status_counts.get('PASS', 0)} of "
                       f"{evaluated_n} automatically checked DPDP obligations pass.")
    hi = sev["BLOCKER"] + sev["CRITICAL"]
    if hi:
        summary.append(f"{hi} blocker/critical issue(s) need immediate attention.")
    if top_fixes:
        summary.append("Fix first: " + "; ".join(t["title"].lower() for t in top_fixes[:3]) + ".")
    summary.append(f"{status_counts.get('MANUAL', 0)} process obligations (contracts, procedures, appointments) need manual evidence — see checklist.")
    if days_left > 0:
        summary.append(f"Most obligations apply from {main_date:%d %b %Y} — {days_left} days from this scan.")
    else:
        summary.append(f"Most obligations have applied since {main_date:%d %b %Y}.")

    rule_status = {rid: ("FAIL" if rid in failed else "PASS") if rid in evaluated else "NOT_EVALUATED" for rid in rules}
    return {
        "rule_status": rule_status,
        "score": score, "risk": risk, "summary": summary, "top_fixes": top_fixes,
        "findings": findings, "suppressed": muted, "severity_counts": sev,
        "obligations": obligations, "obligation_counts": dict(status_counts),
        "themes": {k: dict(v) for k, v in themes.items()},
        "rulepack_version": rp["version"], "legal_review": rp["legal_review"],
        "effective": {"date": main_date.isoformat(), "days_left": days_left, "note": rp["effective_note"]},
    }


def compare(current: dict, previous: dict | None) -> dict | None:
    """Re-scan comparison (FR-11.6)."""
    if not previous:
        return None
    cur = {f["fingerprint"]: f for f in current["findings"]}
    prev = {f["fingerprint"]: f for f in previous.get("findings", []) if "fingerprint" in f}
    slim = lambda f: {k: f[k] for k in ("rule_id", "title", "severity")} | {"where": f["evidence"].get("file") or f["evidence"].get("url", "")}
    delta = None
    if current["score"] is not None and previous.get("score") is not None:
        delta = current["score"] - previous["score"]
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
        elif status.get(f.get("target"), {}).get("state", "complete" if not status else "missing") == "complete" \
                and ran.get(f["rule_id"], "PASS") != "NOT_EVALUATED" and _website_rechecked(current, f):
            fixed.append(slim(f))
        else:
            unchecked.append(slim(f))
    web = current.get("website_readiness", {})
    prior = previous.get("website_readiness", {})
    change = None
    if (web.get("score") is not None and prior.get("score") is not None
            and web.get("scope") and web["scope"] == prior.get("scope")):
        change = web["score"] - prior["score"]
    return {"website_score_delta": change, "previous_id": previous.get("meta", {}).get("scan_id"), "previous_at": previous.get("meta", {}).get("scanned_at"),
            "previous_score": previous.get("score"), "score_delta": delta,
            "fixed": fixed, "not_rechecked": unchecked, "excluded": excluded,
            "new": [slim(f) for k, f in cur.items() if k not in prev]}


def _website_rechecked(current: dict, f: dict) -> bool:
    """A website finding counts as fixed only if its page was inspected again and the rule now passes there
    (AC-17). Missing pages, changed rules or a narrower scope leave it unverified."""
    if f.get("target") != "website" or "website" not in current:
        return True
    web = current["website"]
    path = urlparse(f["evidence"].get("url") or "").path or "/"
    if path not in web.get("inspected_paths", []):
        return False
    rule = web.get("rules", {}).get(f["rule_id"], {})
    comp = f["evidence"].get("component")
    same = [i for i in rule.get("instances", []) if urlparse(i["page"]).path == path and (not comp or i["component"] == comp)]
    return any(i["outcome"] == "Passed" for i in same) or (rule.get("summary", {}).get("outcome") == "Passed")
