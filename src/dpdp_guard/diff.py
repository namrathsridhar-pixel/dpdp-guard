"""What changed since the last scan of the same source (brief §8): plain sentences from two stored reports.

Only inventory facts and check results are compared: table and column names, categories, service names, page
counts. Never values. A change in scan mode or rule pack is stated, because it can explain a difference.
"""

from __future__ import annotations

from . import datatypes, rulepack, vocab


def _db_columns(report):
    out = {}
    for t in ((report.get("inventory") or {}).get("database") or {}).get("tables") or []:
        for c in t.get("columns") or []:
            for cat in ([c["category"]] if c.get("category") else []) + sorted(c.get("values") or {}):
                out.setdefault(cat, set()).add(f"{t['name']}.{c['name']}")
    return out


def _services(report):
    inv = report.get("inventory") or {}
    web = {t["name"] for t in (inv.get("website") or {}).get("trackers") or []}
    sdk = {s["name"] for s in (inv.get("repo") or {}).get("sdks") or []}
    return web | sdk


def _forms(report):
    return {
        (f.get("url") or "").split("?")[0]
        for f in ((report.get("inventory") or {}).get("website") or {}).get("forms") or []
    }


def _results(report):
    return {rid: c.get("outcome") for rid, c in (report.get("checks") or {}).items()}


def changes(current: dict, previous: dict | None) -> dict:
    """Plain-language lines on what got better or worse since the previous comparable scan."""
    if not previous:
        return {"first": True, "lines": [], "better": [], "worse": []}
    labels = {k: v["label"] for k, v in rulepack.load()["pii"]["categories"].items()}
    labels |= {k: v for r in (previous, current) for k, v in ((r.get("meta") or {}).get("own_types") or {}).items()}
    lines, better, worse = [], [], []
    both, left_out = datatypes.searched_by_both(previous, current)
    if left_out:
        lines.append(f"Not compared, because only one of the two scans searched for it: {', '.join(left_out)}")
    a, b = _db_columns(previous), _db_columns(current)
    for cat in sorted(filter(both, set(a) | set(b))):
        new, gone = b.get(cat, set()) - a.get(cat, set()), a.get(cat, set()) - b.get(cat, set())
        name = labels.get(cat, cat.title()).lower()
        if new:
            worse.append(
                f"{len(new)} new column{'s' if len(new) != 1 else ''} holding {name}: {', '.join(sorted(new)[:4])}"
            )
        if gone:
            better.append(
                f"{len(gone)} column{'s' if len(gone) != 1 else ''} no longer holding {name}: {', '.join(sorted(gone)[:4])}"
            )
    sa, sb = _services(previous), _services(current)
    if sb - sa:
        worse.append("New third-party services: " + ", ".join(sorted(sb - sa)[:6]))
    if sa - sb:
        better.append("Third-party services no longer seen: " + ", ".join(sorted(sa - sb)[:6]))
    fa, fb = _forms(previous), _forms(current)
    if fb - fa:
        lines.append(f"{len(fb - fa)} new form{'s' if len(fb - fa) != 1 else ''} collecting personal data")
    ra, rb = _results(previous), _results(current)
    rules = rulepack.load()["rules"]
    for rid in sorted(set(ra) & set(rb)):
        if ra[rid] == rb[rid]:
            continue
        title = rules.get(rid, {}).get("title", rid)
        msg = f"{rid} {title}: {vocab.result(ra[rid])} → {vocab.result(rb[rid])}"
        if rb[rid] == "Passed" or (ra[rid] == "Failed" and rb[rid] != "Failed"):
            (lines if left_out else better).append(msg)  # a type that nobody searches for any more is no good news
        elif rb[rid] == "Failed" or ra[rid] == "Passed":
            worse.append(msg)
        else:
            lines.append(msg)
    pm, cm = (
        (previous.get("assessment_snapshot") or {}).get("mode"),
        (current.get("assessment_snapshot") or {}).get("mode"),
    )
    if pm and cm and pm != cm:
        lines.append(f"Scan mode changed from {pm} to {cm}: some differences come from reading more or less")
    if previous.get("rulepack_version") != current.get("rulepack_version"):
        lines.append(f"Rule pack changed from {previous.get('rulepack_version')} to {current.get('rulepack_version')}")
    ps, cs = previous.get("score"), current.get("score")
    return {
        "first": False,
        "lines": lines,
        "better": better,
        "worse": worse,
        "score": (ps, cs) if isinstance(ps, int) and isinstance(cs, int) else None,
    }
