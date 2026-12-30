"""The journey of one kind of personal data through an organisation, and what is new since the scan before.

Both are worked out from the stored reports of the organisation's own sources, each time a page is opened. Nothing is
scanned, stored or judged here. Only names, places and counts are used, never a value.

A journey says where the same KIND of data was seen: in a form, in the code, in a log, at another company, in a
database, in files. It does not claim that one value travelled from one place to the next: no scan can see that.
A step that no scan has looked at is shown as "not looked at", and one that was only read in part says so: neither is empty.
"""

from __future__ import annotations

from . import datatypes, places_files, record, register
from . import places as listed

STEPS = {  # in the order in which data usually moves; "needs": the kind of source that can see it
    "form": {"title": "Collected", "what": "Forms on your website", "needs": "website"},
    "code": {"title": "Handled", "what": "Your code", "needs": "repo"},
    "log": {"title": "Written to logs", "what": "Log lines in your code", "needs": "repo"},
    "sent": {"title": "Sent out", "what": "Calls to other companies in your code", "needs": "repo"},
    "database": {"title": "Stored", "what": "Your databases", "needs": "database"},
    "files": {"title": "Copied to files", "what": "Excel, CSV and log files", "needs": "files"},
}
SINKS = {"log": "log", "third-party": "sent"}
LEADS = {"CODE-SEC-002": "log", "CODE-TP-002": "sent"}  # the step that an open place in the code belongs to
WORST = ("fix", "check", "seen", "ok")
SHOWN = 4  # places named in one step; the rest is counted


def kind_of(report: dict) -> set[str]:
    """The kinds of source a report read: website, repo, database or files."""
    inv = report.get("inventory") or {}
    out = {k for k in ("website", "repo") if inv.get(k)}
    if inv.get("database"):
        out.add("files" if places_files.of(report) else "database")
    return out


def _whole(report: dict) -> bool:
    """True when nothing was cut short: only then may a page say that something is not there."""
    e = record.entry(report)
    return e["state"] == "complete" and not e["short"] and e["mode"] != "quick"


def places(report: dict) -> list[dict]:
    """Every place where a report saw a kind of personal data: [{type, step, at, state, key, in}], each place once.

    What must be fixed or looked at comes from the same list as the result page (places.py), so that two pages never
    disagree. key: the name of the place on that list, or "" when nothing is open there. in: its name in the inventory."""
    inv: dict = report.get("inventory") or {}
    found: dict[tuple, dict] = {}
    todo = {p["key"]: p for b in listed.builds(report) for p in b["places"]} if report.get("findings") else {}

    def add(type_: str | None, step: str, at: str, key: str = "", state: str = "seen"):
        if not type_ or type_ in register.NOT_REGISTERED:
            return
        p = todo.get(key)
        if p and (not p["types"] or type_ in p["types"]):
            state = p["status"]
        old = found.get((type_, step, at))
        if old is None or WORST.index(state) < WORST.index(old["state"]):
            found[(type_, step, at)] = {"state": state, "key": key if state in ("fix", "check") else "", "in": key}

    for f in (inv.get("website") or {}).get("forms") or []:
        for t in f.get("types") or []:
            add(t, "form", register._short(f.get("url", "")))
    repo = inv.get("repo") or {}
    for f in repo.get("pii_fields") or []:
        for file in f.get("files") or []:
            add(f["category"], "code", file)
    for f in repo.get("flows") or []:
        if f.get("sink") in SINKS:
            at = f"{f['file']}:{f['line']}"
            add(f.get("category"), SINKS[f["sink"]], at, at)
    files = places_files.by_table(report)
    for t in (inv.get("database") or {}).get("tables") or []:
        for c in t.get("columns") or []:
            key = f"{t['name']}.{c['name']}"
            at, p = places_files.said_at(files, key) if files else key, c.get("protection") or {}
            for type_ in {c.get("category"), *(c.get("values") or {})}:
                fine = p.get("state") == "ok" and p.get("type") in (None, type_)
                add(type_, "files" if files else "database", at, key, "ok" if fine else "seen")
    # what is open on the list but was not listed as this type above, for example a column that somebody must confirm
    for key, p in todo.items():
        for type_ in p["types"]:
            if (type_, key) not in {(t, x["key"]) for (t, _s, _at), x in found.items()}:
                step = LEADS.get(p["lead"], "code") if p["kind"] == "code" else "files" if files else "database"
                add(type_, step, places_files.said_at(files, key) if files and p["kind"] != "code" else key, key)
    return [{"type": t, "step": s, "at": at, **x} for (t, s, at), x in found.items()]


def journeys(entries: list[dict], custom=()) -> dict:
    """entries: [{"source": {id, name}, "scan": {id}, "report": report}], the latest scan of each source.
    {"types": [{key, label, steps: [{key, title, what, state, stops, more}], fix, check, n}], "looked": {step: "all", "part" or ""}}"""
    looked = dict.fromkeys(STEPS, "")
    seen: dict[str, dict[str, list]] = {}
    for e in entries:
        kinds, how = kind_of(e["report"]), "all" if _whole(e["report"]) else "part"
        for k, s in STEPS.items():
            if s["needs"] in kinds and looked[k] != "all":
                looked[k] = how
        for p in places(e["report"]):
            stop = {
                "at": p["at"],
                "state": p["state"],
                "key": p["key"],
                "source": e["source"]["name"],
                "scan": e["scan"]["id"],
            }
            seen.setdefault(p["type"], {}).setdefault(p["step"], []).append(stop)
    labels = {k: v["label"] for k, v in datatypes.categories(custom).items()}
    recorded = {t["key"] for t in custom or () if not t.get("search", True)}  # only recorded: never called "not found"
    if entries:
        for key in recorded:
            seen.setdefault(key, {})
    out = []
    for key, by in seen.items():
        steps = []
        for k, s in STEPS.items():
            stops = sorted(by.get(k, []), key=lambda x: (WORST.index(x["state"]), x["source"], x["at"]))
            unseen = "off" if key in recorded else {"all": "none", "part": "part"}.get(looked[k], "unseen")
            state = stops[0]["state"] if stops else unseen
            steps.append({"key": k, **s, "state": state, "stops": stops[:SHOWN], "more": len(stops) - SHOWN})
        every = [x["state"] for v in by.values() for x in v]
        row = {"key": key, "label": labels.get(key, key.replace("_", " ").capitalize()), "steps": steps}
        out.append(row | {"fix": every.count("fix"), "check": every.count("check"), "n": len(every)})
    out.sort(
        key=lambda t: (
            -t["fix"],
            -t["check"],
            -sum(bool(s["stops"]) for s in t["steps"]),
            t["label"],
        )
    )
    return {"types": out, "looked": looked}


# ---------------------------------------------------------------- what is new
def comparable(before: dict, now: dict) -> str:
    """Why two scans cannot be compared place by place, or "". A scan that saw less must never look like good news."""
    a, b = record.entry(before), record.entry(now)
    if a["mode"] != b["mode"]:
        return "The two scans did not look equally deep."
    if any(e["state"] != "complete" or e["short"] for e in (a, b)):
        return "One of the two scans did not finish, or could not read everything."
    if a["pack"] != b["pack"]:
        return "Our checks were updated between the two scans."
    return ""


def services(report: dict) -> set[str]:
    """The other companies that a website or the code contacts."""
    return set(register.observed(report)[1])


def _columns(report: dict) -> set[str]:
    files, out = places_files.by_table(report), set()
    for c in ((report.get("inventory") or {}).get("database") or {}).get("columns") or []:
        at = f"{c['table']}.{c['column']}"
        out.add(places_files.said_at(files, at) if files else at)
    return out


def news(before: dict | None, now: dict, custom=()) -> dict:
    """What a scan saw that the scan before did not: {"first", "why_not", "new", "gone", "count"}, and, for two
    scans that can be compared, "unread": places that this scan did not read again, and "partly": places of which it read only some rows. Neither is gone. new, gone and unread hold
    {what, step, places, more}; left_out, for two scans that can be compared: added types that only one of the two scans searched for. A type found by its values in a column that was there before is marked "sample": a random
    sample can meet a rare value one day and miss it the next."""
    if not before:
        return {"first": True, "why_not": "", "new": [], "gone": [], "count": 0}
    why = comparable(before, now)
    if why:
        return {"first": False, "why_not": why, "new": [], "gone": [], "count": 0}
    labels = {k: v["label"] for k, v in datatypes.categories(custom).items()}
    both, left_out = datatypes.searched_by_both(before, now)
    a, b = ({(p["type"], p["step"], _place(p)) for p in places(r) if both(p["type"])} for r in (before, now))
    old_columns = _columns(before)

    def said(keys: set, new: bool) -> list[dict]:
        by: dict[tuple, list] = {}
        for t, step, at in sorted(keys):
            sample = step in ("database", "files") and new and at in old_columns
            by.setdefault((t, step, sample), []).append(at)
        rows = []
        for (t, step, sample), at in by.items():
            row = {"what": labels.get(t, t.replace("_", " ").capitalize()), "step": step, "title": STEPS[step]["title"]}
            rows.append(row | {"places": at[:SHOWN], "more": max(0, len(at) - SHOWN), "sample": sample})
        return rows

    kept = {(p["type"], p["step"], _place(p)): p["in"] for p in places(before) if p["step"] in ("database", "files")}
    state = {x: record.read_again(now, kept[x], x[0]) for x in a - b if x in kept}
    away, some = {x for x in state if state[x] in ("unread", "missing")}, {x for x in state if state[x] == "sampled"}
    new, gone, unread = said(b - a, True), said(a - b - away - some, False), said(away, False)
    for names, into in ((services(now) - services(before), new), (services(before) - services(now), gone)):
        for n in sorted(names):
            into.append(
                {
                    "what": n,
                    "step": "company",
                    "title": "Company that is contacted",
                    "places": [],
                    "more": 0,
                    "sample": False,
                }
            )
    seen = {"new": new, "gone": gone, "unread": unread, "partly": said(some, False)}
    return {"first": False, "why_not": "", **seen, "count": len(new), "left_out": left_out}


def _place(p: dict) -> str:
    """A place that stays the same while code moves: a file without its line."""
    return p["at"].rpartition(":")[0] if p["step"] in ("log", "sent") else p["at"]
