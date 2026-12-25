"""What we check (brief §7): every legal requirement in the rule pack, mapped to how DPDP Guard checks it.

Checked by is derived from the rules that link to a requirement (website, repository, database scans) plus
"Documents" when the requirement needs organisation evidence. A requirement nothing can test is "Not automatable"
and says so; the map never claims more than the rules do.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from . import criteria, rulepack

SOURCE = {"website": "Website scan", "repo": "Repository scan", "database": "Database scan"}
ORDER = ["Website scan", "Repository scan", "Database scan", "Documents", "Not automatable"]


def build(today: date | None = None) -> dict:
    """Coverage map: which obligations each rule checks, and which are evidence-only."""
    rp = rulepack.load()
    today = today or date.today()
    rules_for = defaultdict(list)
    for r in rp["rules"].values():
        for oid in r.get("obligations") or []:
            rules_for[oid].append(r)
    rows = []
    for o in rp["obligations"]:
        linked = sorted(rules_for[o["id"]], key=lambda r: r["id"])
        how = sorted({SOURCE[r["target"]] for r in linked}, key=ORDER.index)
        if "manual" in str(o.get("check", "")).split("+"):
            how.append("Documents")
        if not how:
            how = ["Not automatable"]
        eff = date.fromisoformat(str(o["effective"]))
        area = criteria.OBLIGATION_HOME.get(o["id"]) or criteria.THEME.get(o["theme"], "governance")
        rows.append(
            {
                "id": o["id"],
                "ref": o["ref"],
                "summary": o["summary"],
                "theme": o["theme"],
                "area": area,
                "area_label": {k: l for k, l, *_ in criteria.CRITERIA}[area],
                "checked_by": how,
                "rules": [
                    {"id": r["id"], "title": r["title"], "target": r["target"], "confidence": r["confidence"]}
                    for r in linked
                ],
                "effective": eff.isoformat(),
                "days_left": max(0, (eff - today).days),
                "in_force": eff <= today,
                "quote": o.get("quote", ""),
                "source": o.get("source", ""),
                "changed": o.get("changed"),
            }
        )
    totals = {k: sum(k in r["checked_by"] for r in rows) for k in ORDER}
    automated = sum(any(h in SOURCE.values() for h in r["checked_by"]) for r in rows)
    return {
        "rows": rows,
        "totals": totals,
        "automated": automated,
        "count": len(rows),
        "rules": len(rp["rules"]),
        "version": rp["version"],
    }
