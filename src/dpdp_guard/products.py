"""Product and organisation readiness (brief §6.5): one view across a product's website, repository and databases.

Readiness is not another score. For each of the 10 criteria it takes the worst status seen in the latest completed
scan of each source together with the organisation's answers (criteria.together, the rule of every page), then counts
criteria Met out of criteria assessed. An area that only answers can speak for is counted apart, never as Met. The Compliance score of each source stays its
own. Failed checks are listed by severity so the top risks come first.
"""

from __future__ import annotations

from datetime import date

from . import criteria, points

DEADLINE = date(2027, 5, 13)


def rollup(entries, today: date | None = None) -> dict:
    """entries: [{"source": source dict, "scan": scan row, "P": points.compute result}] for one product or the org."""
    today = today or date.today()
    status, areas = {}, {}
    found: dict[str, list[str]] = {}
    said: dict[str, list[dict]] = {}
    own: dict[str, dict] = {}
    risks, scores = [], []
    listed: set[str] = set()
    for e in entries:
        P = e["P"]
        if P.get("score") is not None:
            scores.append(P["score"])
        for c in P["criteria"]["criteria"]:
            scored = [x for x in c["checks"] if x.get("in_k")]
            tested = criteria.status([x for x in scored if not criteria.is_answer(x)])
            if tested:  # a system is named only where a scan of it can test something
                found.setdefault(c["key"], []).append(tested)
                areas.setdefault(c["key"], []).append({"source": e["source"]["name"], "status": tested, "score": None})
            said.setdefault(c["key"], [x for x in scored if criteria.is_answer(x)])
            # every scan sees the same questionnaire and the same register, so the answers are counted once
            own.setdefault(c["key"], {}).update(
                {x["rule_id"]: x["explained"] for x in c["checks"] if x.get("explained")}
            )
        for i in P.get("fixes") or []:
            if i["rule_id"].startswith("POL-") and i["rule_id"] in listed:
                continue  # one answer is one issue, however many systems were scanned
            listed.add(i["rule_id"])
            risks.append(
                {
                    "rule_id": i["rule_id"],
                    "title": i.get("issue") or i.get("title"),
                    "severity": i["severity"],
                    "source": "Your DPDP questionnaire" if i["rule_id"].startswith("POL-") else e["source"]["name"],
                    "scan_id": e["scan"]["id"],
                }
            )
    kinds = criteria.scan_kinds()
    for key, *_ in criteria.CRITERIA:
        answers = said.get(key) or []
        # An answer is the organisation's word. It can show a gap, never prove that a duty is met.
        if word := {"no": "Not met", "open": "Needs review", "good": "Answered, not proven"}.get(
            criteria.said(answers)
        ):
            areas.setdefault(key, []).append({"source": "Your answers", "status": word, "score": None})
        if st := criteria.together(found.get(key, []), answers, bool(kinds.get(key))):
            status[key] = st
    risks.sort(
        key=lambda r: (points.SEV_ORDER.index(r["severity"]) if r["severity"] in points.SEV_ORDER else 9, r["rule_id"])
    )
    assessed = [k for k, v in status.items() if v != "Not checked"]
    met = [k for k in assessed if status[k] == "Met"]
    labels = {k: l for k, l, *_ in criteria.CRITERIA}
    return {
        "readiness": round(100 * len(met) / len(assessed)) if assessed else None,
        "met": len(met),
        "assessed": len(assessed),
        "answered": sum(status[k] == criteria.ANSWERED for k in assessed),
        "not_met": sum(status[k] == "Not met" for k in assessed),
        "review": sum(status[k] in ("Needs review", "Partly checked") for k in assessed),
        "areas": [
            {
                "key": k,
                "label": labels[k],
                "status": status.get(k),
                "by_source": areas.get(k, []),
                "explained": sum(own.get(k, {}).values()),  # answers in the person's own words: they stay open
                "explained_at": "/records/policies?step=review#explained"
                if any(r.startswith("POL-") for r in own.get(k, {}))
                else "/records/register#todo",
            }
            for k, *_ in criteria.CRITERIA
        ],
        "risks": risks,
        "top": risks[:3],
        "sources": len(entries),
        "lowest_score": min(scores) if scores else None,
        "days_left": max(0, (DEADLINE - today).days),
    }
