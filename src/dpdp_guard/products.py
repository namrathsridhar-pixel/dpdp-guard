"""Product and organisation readiness (brief §6.5): one view across a product's website, repository and databases.

Readiness is not another score. For each of the 10 criteria it takes the worst status seen in the latest completed
scan of each source, then counts criteria Met out of criteria assessed. The Compliance score of each source stays its
own. Failed checks are listed by severity so the top risks come first.
"""

from __future__ import annotations

from datetime import date

from . import criteria, points

WORST = ["Not met", "Needs review", "Partly checked", "Met", "Not checked"]
DEADLINE = date(2027, 5, 13)


def rollup(entries, today: date | None = None) -> dict:
    """entries: [{"source": source dict, "scan": scan row, "P": points.compute result}] for one product or the org."""
    today = today or date.today()
    status, areas = {}, {}
    risks, scores = [], []
    for e in entries:
        P = e["P"]
        if P.get("score") is not None:
            scores.append(P["score"])
        for c in P["criteria"]["criteria"]:
            if not c["status"]:
                continue
            cur = status.get(c["key"])
            if cur is None or WORST.index(c["status"]) < WORST.index(cur):
                status[c["key"]] = c["status"]
            areas.setdefault(c["key"], []).append(
                {"source": e["source"]["name"], "status": c["status"], "score": c["score"]}
            )
        for i in P.get("fixes") or []:
            risks.append(
                {
                    "rule_id": i["rule_id"],
                    "title": i.get("issue") or i.get("title"),
                    "severity": i["severity"],
                    "source": e["source"]["name"],
                    "scan_id": e["scan"]["id"],
                }
            )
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
        "not_met": sum(status[k] == "Not met" for k in assessed),
        "review": sum(status[k] in ("Needs review", "Partly checked") for k in assessed),
        "areas": [
            {"key": k, "label": labels[k], "status": status.get(k), "by_source": areas.get(k, [])}
            for k, *_ in criteria.CRITERIA
        ],
        "risks": risks,
        "top": risks[:3],
        "sources": len(entries),
        "lowest_score": min(scores) if scores else None,
        "days_left": max(0, (DEADLINE - today).days),
    }
