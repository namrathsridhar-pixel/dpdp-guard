"""The five steps of an organisation (set up, record, scan, fix, prove), the one thing to do next, and what is due soon."""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any

from . import activities, auth, issues, notices, org_profile, places, policy, proof, storage, topics, vendors, waiting

SCAN_DAYS = 90  # a scan older than this no longer shows how a system is
SOON = 30  # days
MAIN_DAY = date(2027, 5, 13)  # most duties of the Act start then

DATES = (  # (section, field, what is done again after a year)
    ("security", "access_reviewed", "Check who has access"),
    ("security", "training_done", "Privacy and security training"),
    ("security", "restore_tested", "Test that a backup can be restored"),
    ("breach", "tested", "Test the plan for a breach"),
)


def _n(n: int, one: str, many: str = "") -> str:
    return f"{places.num(n)} {one if n == 1 else many or one + 's'}"


def systems(sources: list[dict], now: float | None = None) -> list[dict]:
    """Each system with its last finished scan. state: never, old, partly (something could not be read) or current."""
    now, out = now or time.time(), []
    for src in sources:
        rows = storage.scans_for_source(src["id"], 20)
        last = next((r for r in rows if r["status"] == "done"), None)
        if not last:
            state = "never"
        elif (last["created_at"] or 0) < now - SCAN_DAYS * 86400:
            state = "old"
        else:
            whole = (last.get("summary") or {}).get("run_state") or _run_state(last["id"])
            state = "current" if whole in (None, "complete") else "partly"
        out.append({**src, "last": last, "running": bool(rows and rows[0]["status"] == "running"), "scan_state": state})
    return out


def _run_state(scan_id: str) -> str | None:
    row = storage.get_scan(scan_id) or {}
    return ((row.get("report") or {}).get("meta") or {}).get("run_state")


def records(org: str, sections: dict) -> dict[str, Any]:
    """How much of the records is complete: the data register, the vendors, the notices, and each topic of the policies that
    applies."""
    rows = activities.every(org)
    register = bool(rows) and not any(map(activities.missing, rows)) and not activities.waiting(org)
    if register:
        found, no = activities.seen(storage.list_sources(org)), vendors.aside(org)
        register = not any(activities.against(a, found, rows, no) for a in rows)
    everybody, texts = vendors.every(org), notices.every(org)
    nobody = not everybody and org_profile.vendors(sections) == org_profile.NO
    listed = bool(everybody) and not any(vendors.missing(v) or not v["looked_at"] for v in everybody)
    read = bool(texts) and not any(notices.missing(n) for n in texts) and not any(
        notices.counted(n)["missing"] + notices.counted(n)["review"] for n in notices.valid(org) or texts
    )  # fmt: skip
    parts = [
        {"key": "register", "title": "Data register", "done": register, "link": topics.REGISTER},
        {"key": "vendors", "title": "Vendors", "done": listed or nobody, "link": topics.VENDOR},
        {"key": "notices", "title": "Notices", "done": read, "link": topics.NOTICE},
    ]
    for t in topics.overview(org, sections):
        if t["applies"] != "no":
            link = f"/records/policies?topic={t['key']}#t-{t['key']}"
            parts.append({"key": t["key"], "title": t["title"], "done": t["done"], "link": link})
    return {"parts": parts, "done": sum(p["done"] for p in parts), "all": len(parts)}


def due_soon(org: str, user: dict, sections: dict, today: date | None = None) -> list[dict]:
    """What has a date and comes up: [{what, why, day, late, link}], the first date first."""
    today, out = today or date.today(), []

    def add(what, why, day, link, always=False):
        if day and (always or day <= today + timedelta(days=SOON)):
            out.append({"what": what, "why": why, "day": day.isoformat(), "late": day < today, "link": link})

    if auth.can(user, "case.manage") or auth.can(user, "audit.view"):
        from .app import _case_types

        for c in storage.list_cases(True, org):
            if c.get("due_at"):
                kind = _case_types().get(c["type"]) or {}
                why = {"law": "Set by law", "policy": "Your target"}.get((kind.get("clock") or {}).get("basis"), "")
                add(c["title"], why, date.fromtimestamp(c["due_at"]), f"/requests/{c['id']}", always=True)
    if auth.can(user, "register.view"):
        for section, field, what in DATES:
            data = sections.get(section)
            if last := _day((data if isinstance(data, dict) else {}).get(field)):
                add(what, f"Last done on {_words(last)}", _year_later(last), topics.place(section, field)[1])
        for what, why, day in topics.due(org, sections):
            add(what, why, _day(day), topics.place("sdf", "dpia")[1], always=True)
        for v in vendors.every(org):
            if vendors.ends(v, today):
                add(f"Contract with {v['name']} ends", "Section 8(2) asks for a contract", _day(v["ends_on"]),
                    f"/records/vendors/{v['id']}", always=True)  # fmt: skip
        if at := ((sections.get("_meta") or {}).get("profile") or {}).get("at"):
            add("Look at your profile again", "Once a year", _year_later(date.fromtimestamp(at)), "/profile")
    if any(auth.can(user, p) for p in ("evidence.submit", "evidence.review", "audit.view")):
        for e in storage.list_evidence():
            if e["status"] in ("accepted", "submitted") and (end := _day(e.get("expires_at"))):
                add(f"Proof ends: {e['title']}", f"Duty {e['obligation_id']}", end, f"/prove#{e['obligation_id']}")
    return sorted(out, key=lambda x: x["day"])


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _year_later(day: date) -> date:
    return day + timedelta(days=365)


def _words(day: date) -> str:
    from . import dates

    return dates.day(day.isoformat())


def of(user: dict, sources: list[dict]) -> dict[str, Any]:
    """Everything the page of the organisation shows, read once."""
    org = user.get("org_id", "default")
    sections = policy.upgraded(storage.policy_get(org))
    prof = org_profile.progress(org_profile.of(sections))
    every = issues.every(org, user)
    n, mine = issues.count(every), [i for i in every if i["open"] and i["owner_id"] == issues.member_id(user)]
    seen = systems(sources)
    rec = records(org, sections)
    current = sum(s["scan_state"] == "current" for s in seen)
    duty = proof.count(duties(org, sections, every, seen))
    due = due_soon(org, user, sections)
    owned = sum(bool(i["open"] and i["owner"]) for i in every)
    again = sum(i["state"] in ("checked", "accepted") for i in every)
    steps = [
        _step("Set up", "/profile", prof["done"], f"{prof['answered']} of {prof['asked']} questions answered"),
        _step("Record", "/records/register", rec["done"] == rec["all"], f"{rec['done']} of {rec['all']} parts complete"),
        _step(
            "Scan",
            "/systems",
            bool(seen) and current == len(seen),
            f"{current} of {_n(len(seen), 'system')} scanned in the last {SCAN_DAYS} days" if seen else "No system yet",
        ),
        _step("Fix", "/issues", bool(current) and not n["open"], _n(n["open"], "open issue") if seen or n["open"] else "Nothing scanned yet"),
        _step("Prove", "/prove", duty["proof"] == duty["applies"], f"{duty['proof']} of {duty['applies']} duties with proof"),
    ]  # fmt: skip
    for k, s in enumerate(steps, 1):
        s["n"] = k
    return {
        "name": name_of(org, sections),
        "scanned": bool(current) or any(s["last"] for s in seen) or bool(n["open"]),
        "steps": steps,
        "next": (do := _next(user, sections, prof, every, seen, rec, due, duty)),
        "at": _step_of(do["link"]),
        "issues": n,
        "owned": owned,
        "again": again,
        "waiting": waiting.for_me(every, user),
        "mine": mine,
        "due": due,
        "systems": seen,
        "days": (MAIN_DAY - date.today()).days,
        "main_day": MAIN_DAY.isoformat(),
    }


def name_of(org: str, sections: dict | None = None) -> str:
    """The name that the profile gives, else the one from the installation."""
    said = org_profile.of(sections if sections is not None else policy.upgraded(storage.policy_get(org))).get("name")
    return said or storage.org_name(org) or "My organisation"


def _step_of(link: str) -> int:
    """The step that a page belongs to. 0: none, such as a request from a person."""
    places_ = {"/profile": 1, "/records": 2, "/systems": 3, "/issues": 4, "/prove": 5}
    return next((n for start, n in places_.items() if link.startswith(start)), 0)


def duties(org: str, sections: dict, every: list[dict], seen: list[dict]) -> list[dict]:
    """The state of every duty, from the profile, the documents, the last scan of each system and the open issues."""
    broken: dict[str, int] = {}
    for i in every:
        if i["open"]:
            for rid in i["rules"]:
                broken[rid] = broken.get(rid, 0) + 1
    reports = [r["report"] for s in seen if s["last"] and (r := storage.get_scan(s["last"]["id"])) and r.get("report")]
    return proof.duties(sections, storage.list_evidence(), reports, broken)


def _step(name: str, link: str, done: bool, said: str) -> dict:
    return {"name": name, "link": link, "done": done, "said": said}


def _next(user, sections, prof, every, seen, rec, due, duty) -> dict:
    """The one thing to do next: {what, why, link, button}. The order is fixed: profile, first scan, a late request, the
    most serious open issue without an owner, an incomplete record, a duty without proof."""
    say = lambda what, why, link, button: {"what": what, "why": why, "link": link, "button": button}
    if not prof["may_scan"]:
        left = prof["asked"] - prof["answered"] - len(prof["unsure"])
        return say(
            f"Answer {_n(left, 'question')} about your organisation",
            "The answers decide which duties apply.",
            "/profile",
            "Open the profile",
        )
    if not any(s["last"] for s in seen):
        if running := next((s for s in seen if s["running"]), None):
            return say(f"The first scan of {running['name']} is running", "", f"/systems/{running['id']}", "Watch it")
        if seen:
            return say(
                f"Scan {seen[0]['name']}", "It was never scanned.", f"/systems/{seen[0]['id']}", "Open the system"
            )
        return say(
            "Connect your first system",
            "A website, a code repository, a database or a folder with files.",
            "/systems/new",
            "Connect a system",
        )
    if late := next((d for d in due if d["late"] and d["link"].startswith("/requests/")), None):
        return say(
            f"Answer: {late['what']}",
            f"It was due on {_words(date.fromisoformat(late['day']))}.",
            late["link"],
            "Open the request",
        )
    if first := next((i for i in every if i["open"] and not i["owner"]), None):
        where = (
            first["system"]
            if first["where"].lower().startswith("the whole")
            else f"{first['system']}, {first['where']}"
        )
        return say(first["title"], f"{where}. Nobody owns this issue yet.", f"/issues/{first['id']}", "Open the issue")
    if not prof["done"]:
        n = len(prof["unsure"])
        why = f"{_n(n, 'question')} answered with “I do not know”." if n else "One answer has two versions."
        return say("Finish your profile", why, "/profile", "Open the profile")
    if part := next((p for p in rec["parts"] if not p["done"]), None):
        return say(
            f"Complete: {part['title']}",
            f"{rec['done']} of {rec['all']} parts of your records are complete.",
            part["link"],
            "Continue",
        )
    if duty["proof"] < duty["applies"]:
        n = duty["applies"] - duty["proof"]
        return say(
            f"Add proof for {_n(n, 'duty', 'duties')}",
            "Start with the ones you have only declared.",
            "/prove",
            "Open the duties",
        )
    if n := sum(i["open"] for i in every):
        return say(f"{_n(n, 'open issue')} to close", "Each one has an owner.", "/issues", "Open the issues")
    return say("Nothing is open today", "Scan your systems again within 90 days.", "/systems", "Open the systems")
