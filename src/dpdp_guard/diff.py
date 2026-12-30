"""What changed since the last scan of the same source (brief §8): plain sentences from two stored reports.

Only inventory facts and check results are compared: table and column names, categories, service names, page
counts. Never values. A change in scan mode or rule pack is stated, because it can explain a difference.
"""

from __future__ import annotations

from . import datatypes, record, rulepack, vocab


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


def _repaired(current: dict, previous: dict) -> set | None:
    """The checks of a database or of files that this scan really closed, by the rule of History (record.gaps). None
    when the result is from before scans kept what they read: then the results are compared as they stand."""
    if record.looked_at(current) is None:
        return None
    two = [record.entry(r) | {"id": str(n), "at": n} for n, r in enumerate((previous, current))]
    return {g["rule_id"] for g in record.gaps(two) if g["status"] in ("fixed", "changed")}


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
        state = {c: record.read_again(current, c, cat) for c in gone}
        clean, some = ({c for c in gone if state[c] == x} for x in ("read", "sampled"))
        if clean:
            better.append(
                f"{len(clean)} column{'s' if len(clean) != 1 else ''} no longer holding {name}: {', '.join(sorted(clean)[:4])}"
            )
        if some:
            lines.append(
                f"{len(some)} column{'s' if len(some) != 1 else ''}: no {name} in the rows that we read, but not every row "
                f"was searched for it: {', '.join(sorted(some)[:4])}. That does not prove a repair"
            )
        if left := gone - clean - some:  # deleted, hidden from this account, or not read: no good news
            lines.append(
                f"{len(left)} column{'s' if len(left) != 1 else ''} with {name} {'were' if len(left) != 1 else 'was'} not "
                f"read again: {', '.join(sorted(left)[:4])}. That is not a repair"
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
    rules, closed = rulepack.load()["rules"], _repaired(current, previous)
    for rid in sorted(set(ra) & set(rb)):
        if ra[rid] == rb[rid]:
            continue
        title = rules.get(rid, {}).get("title", rid)
        msg = f"{rid} {title}: {vocab.result(ra[rid])} → {vocab.result(rb[rid])}"
        if rb[rid] == "Not Tested" and record.bound(rid) and rid in (closed or ()):
            better.append(
                f"{title}: fixed where it was open. The check is not passed, because something else was not read completely"
            )
        elif ra[rid] in ("Failed", "Needs Review") and (
            rb[rid] in ("Not Tested", "Error")  # nobody looked: not better, and not worse
            or (closed is not None and record.bound(rid) and rb[rid] != "Needs Review" and rid not in closed)
            and rb[rid] != "Failed"
        ):
            lines.append(f"{msg}. It was not checked again everywhere, so it is not counted as fixed")
        elif rb[rid] == "Passed" or (ra[rid] == "Failed" and rb[rid] != "Failed"):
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
