"""One list of issues: the only source of every number on a page, in an export and in an alert (SPEC 4, section 4).

One issue is one problem at one location: one column, one line of code, one part of a website, one entry of your records.
points.py, record.py and places.py still decide each result. This module only says which results are the same issue over
several scans, and counts them.

A location is known by its name, never by what stands there: the table and column, or the file, the check and the name of
the function or field. No line of code, no value and no hash of one is kept for it.

Only a scan can say "Fixed". It must be complete, as deep as the scan that saw the issue, and have read the same table or
file again. In every other case the issue is "Not checked again" and still counts as open."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from . import auth, linked, places, places_site, record, result, storage, work

VERSION = 2  # 2: how many people, and the name that a phone number in the code is written under
MOST = 5_000  # locations of one scan that are kept; the numbers still count all of them
OPEN = ("open", "unchecked")  # the life of an issue while it may still be there
ENDED = ("fixed", "changed", "gone", "found")
SEVERITIES = ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO")
RECORDS = "Your records"
ALONE = "Not checked by a second person"
STATES = {
    "found": "Found",
    "assigned": "Assigned",
    "repaired": "Repaired",
    "checked": "Checked again",
    "accepted": "Accepted",
    "unchecked": "Not checked again",
    "gone": "Not there any more",
    "confirm": "Found in the code, please confirm",
    "not_issue": "Not an issue",
    "risk": "Risk accepted",
    "elsewhere": "In another system of the product",
    "ours": "Closed: our business number",
}
OURS, PERSON = "ours", "person"  # the two answers to "Whose number is this?"


TRACK = ("Found", "Assigned", "Repaired", "Checked again", "Accepted")


class Refused(Exception):
    """Why a step was not taken, in words for the page."""


# ---------------------------------------------------------------- the locations of one scan
def locations(report: dict) -> dict:
    """What the app keeps of a scan for the list of issues: every open result at its location (result.found), and what a
    later scan needs to compare with it."""
    from . import register

    out = result.found(report)
    types, services = register.observed(report)
    body = {"v": VERSION, "at": out[:MOST], "n": len(out), "types": types, "services": services}
    if beside := ((report.get("inventory") or {}).get("website") or {}).get("published"):
        body["published"] = beside  # what the notice says beside the records (joined.py)
    if about := linked.facts(report):
        body["linked"] = about  # what the other repositories of the product need to know (linked.py)
    if looked := ((report.get("inventory") or {}).get("repo") or {}).get("looked"):
        body["files"] = looked
    return body


def of_scan(row: dict) -> dict | None:
    """The kept locations of a finished scan. A scan from before they were kept gets them once, from its stored report."""
    kept = storage.scan_places([row["id"]]).get(row["id"])
    if kept and kept.get("v") == VERSION:
        return kept
    full = row if isinstance(row.get("report"), dict) else storage.get_scan(row["id"])
    if not full or full.get("status") != "done" or not isinstance(full.get("report"), dict):
        return kept
    storage.scan_places_save(row["id"], body := locations(full["report"]))
    return body


# ---------------------------------------------------------------- the life of an issue over the scans of one system
def _id(*parts) -> str:
    """The address of an issue. Made of names only (system, location, check), never of a value."""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:14]


def lives(target: str, history: list[dict], where: dict[str, dict]) -> list[dict]:
    """Every issue that the scans of one system saw, open or not. history: record.entries, oldest first. where: {scan id:
    locations}."""
    history = [e for e in history if e["id"] in where]
    out = _lines(target, history, where)
    known: dict[tuple, list] = {}
    for e in history:
        for x in where[e["id"]]["at"]:
            if x["kind"] != "code":
                known.setdefault(("all", x["k"]) if x.get("all") else _pair(e, x), []).append((e, x))
    for key, seen in known.items():
        out.append(_column(target, key, seen, history))
    went = [g for g in record.gaps(history) if g.get("moved")] if any(i["life"] == "fixed" for i in out) else []
    for i in out:
        if i["life"] == "fixed":  # the same type of data, at another location since the scan that did not find it here
            i["moved"] = [
                to
                for g in went
                if g["rule_id"] in i["rules"] and any(".".join(filter(None, p)) == i["place"] for p in g["types"])
                for to in g["moved"]
            ]
    return out


def _pair(e: dict, x: dict) -> tuple[str, str]:
    """The table and column of a location, with a file under its own path."""
    looked = e.get("looked")
    return (looked and record._names(looked).get(x["k"])) or (x["g"], x["n"])


def _column(target: str, key: tuple, seen: list, history: list[dict]) -> dict:
    """One column, one table or one check about the whole system. Its life is that of its checks there: the same rules as for
    the whole check (record.gaps), asked about this location alone."""
    at = {e["id"]: x for e, x in seen}
    whole, parts = key[0] == "all", {}
    for rid in dict.fromkeys(r for _e, x in seen for r in x["r"]):
        alone = [_alone(e, rid, None if whole else key, at.get(e["id"])) for e in history]
        if lived := record.gaps(alone):
            parts[rid] = lived
    now = {rid: p[0] for rid, p in parts.items()}  # the newest part of the life of each check
    said = {g["status"] for g in now.values()}
    status = next((s for s in ("open", "unchecked", "found", "fixed", "changed", "gone") if s in said), "unchecked")
    still = [r for r, g in now.items() if g["status"] in OPEN]
    last = max(seen, key=lambda s: s[0]["at"])
    if still:  # a failure that no scan has closed stays a failure, also when a later scan could only ask
        mine = [next(s for s in reversed(seen) if r in s[1]["r"]) for r in still]
        last = max(mine, key=lambda s: (s[1]["s"] == "fix", s[0]["at"]))
        status = "open" if last[0] is history[-1] else "unchecked"
        rules = [r for r in dict.fromkeys([*last[1]["r"], *still]) if r in still]
        last = (last[0], last[1] | {"r": rules, "l": last[1]["l"] if last[1]["l"] in rules else rules[0]})
    ends = [g["end"] for g in now.values() if g.get("end")]
    return _issue(
        target,
        _id(target, *key),
        last,
        status=status,
        first=min((g["first"] for p in parts.values() for g in p), key=lambda e: e["at"], default=seen[0][0]),
        end=max(ends, key=lambda e: e["at"]) if ends and status in ENDED else None,
        times=max((len(p) - 1 for p in parts.values()), default=0),
        gaps=[g | {"asked": history[-1]["id"]} for g in now.values()],
    )


def _alone(e: dict, rid: str, pair: tuple | None, x: dict | None) -> dict:
    """The entry of a scan as if this check had looked at this location only."""
    had = e["results"].get(rid)
    if had is None:
        return e | {"results": {}}
    if x and rid in x["r"]:
        mine: dict[str, Any] = {"s": x["s"], "v": x["v"], "n": 1, "w": [x["where"]]}
        if pair:
            types = {tuple(p): t for p, t in zip(had.get("p") or [], had.get("t") or [], strict=False)}
            mine |= {"p": [list(pair)], "t": [types.get(pair) or {}]}
        elif "p" in had:
            mine |= {k: had[k] for k in ("p", "t", "more") if k in had}
        return e | {"results": {rid: mine}}
    if had["s"] not in record.OPEN:
        return e | {"results": {rid: had}}
    # open at another location: fine here only when record._here can say so
    return e | {"results": {rid: {"s": "pass" if pair is None else "unsure" if had.get("more") else "untested"}}}


def _lines(target: str, history: list[dict], where: dict[str, dict]) -> list[dict]:
    """The issues in code. A line has no name that lasts, so an issue is found again by its file, its check and its function
    or field, and then by the order of what is left in the same file with the same check. So the number of issues in a file
    never gets smaller only because lines moved."""
    alive: list[dict] = []
    used: dict[str, int] = {}
    for e in history:
        here = [x for x in where[e["id"]]["at"] if x["kind"] == "code"]
        free = [i for i in alive if i["status"] != "gone"]
        for same in (_by_name, _by_order):
            for x in list(here):
                if i := next((i for i in free if same(i, x)), None):
                    here.remove(x)
                    free.remove(i)
                    _saw(i, e, x)
        files = where[e["id"]].get("files")
        for i in free:
            if i["status"] in OPEN:
                how = _line_ended(i, e, files)
                i |= {"status": how or "unchecked"} | ({"end": e} if how else {})
        for x in here:
            mark = (x["m"] or [[x["l"], ""]])[0]
            name = _id(target, x["g"], *mark)
            used[name] = used.get(name, 0) + 1
            new = {"id": name if used[name] == 1 else _id(name, used[name]), "first": e, "times": 0, "depth": 0}
            _saw(new, e, x)
            alive.append(new)
    return [
        _issue(target, i["id"], i["last"], status=i["status"], first=i["first"], end=i.get("end"), times=i["times"])
        for i in alive
    ]


def _saw(i: dict, e: dict, x: dict) -> None:
    if i.get("status") in ENDED:
        i["times"] += 1
        i.pop("end", None)
    i |= {"status": "open", "last": (e, x), "depth": max(i["depth"], record.DEPTH.get(e["mode"], 1))}


def _by_name(i: dict, x: dict) -> bool:
    old = i["last"][1]
    if old["g"] != x["g"]:
        return False
    return bool({tuple(m) for m in old["m"]} & {tuple(m) for m in x["m"]})


def _by_order(i: dict, x: dict) -> bool:
    """The same check in the same file under another name. Only for an issue that was open: a repaired one does not come
    back as something else."""
    old = i["last"][1]
    return i["status"] in OPEN and old["g"] == x["g"] and bool(set(old["r"]) & set(x["r"]))


def _line_ended(i: dict, e: dict, files: dict | None) -> str:
    """How an issue in code ended with this scan, or "" while nobody can say."""
    x = i["last"][1]
    results = [(e["results"].get(r) or {"s": "untested"})["s"] for r in x["r"]]
    if e["state"] != "complete" or e["short"] or record.DEPTH.get(e["mode"], 1) < i["depth"]:
        return ""
    if x["g"] in (files or {}).get("read", ()):
        if "untested" in results:
            return ""
    elif files and files["all"] and x["g"] not in files["unread"]:
        return "gone"  # the file is not there any more: no repair
    elif files or any(s not in ("pass", "na", "found") for s in results):
        return ""  # not known which files were read: only a check that passed for the whole code says it
    return "changed" if e["pack"] != i["last"][0]["pack"] else "fixed"


def _issue(target: str, key: str, last: tuple, status, first, end, times, gaps=()) -> dict:
    e, x = last
    return {
        "id": key,
        "target": target,
        "kind": x["kind"],
        "place": x["k"],
        "group": x["g"],
        "where": x["where"],
        "title": x["t"],
        "also": x["a"],
        "rules": x["r"],
        "lead": x["l"],
        "types": x["types"],
        "severity": x["v"],
        "result": "fix" if x["s"] == "fix" else "review",
        "life": status,
        "first": first["at"],
        "last": e["at"],
        "scan": e["id"],
        "end": end["at"] if end else None,
        "end_scan": end["id"] if end else "",
        "times": times,
        "gaps": list(gaps),
        "phone": x.get("phone"),
        "answer": "",
        **work.about(x["l"], (), bool(x.get("in_file")), x.get("people") or 0),
    }


# ---------------------------------------------------------------- your own records
def of_records(
    rows: list[dict], profile: dict, custom=(), seen=(), names_of: dict[str, str] | None = None, aside=()
) -> list[dict]:
    """The issues in the register and in the answers, each of them once, however many scans there are. seen: (system, its
    locations) of the latest scan of each system; with its ID in "source_id", a type must be recorded for this system. A
    topic without any answer is not an issue: it is a step that is open."""
    from . import joined, policy, register

    names_of = names_of or {}  # {ID of a system: its name}
    out: list[dict] = []

    def add(item, key, text, result, where="", at=(), **more):
        out.append(
            {
                **{"id": _id("records", item["rule_id"], key), "target": "records", "kind": "records", "place": key},
                **{"group": "", "where": where or RECORDS, "title": text, "also": [], "rules": [item["rule_id"]]},
                **{
                    "lead": item["rule_id"],
                    "types": [],
                    "severity": item["severity"],
                    "result": result,
                    "life": "open",
                },
                **{"first": None, "last": None, "scan": "", "end": None, "end_scan": "", "times": 0, "gaps": []},
                **{"source_id": "", "system": RECORDS, "seen_in": list(at), "refs": item.get("ref") or []},
                **{"phone": None, "answer": "", **work.about(item["rule_id"], item.get("ref") or [])},
                **more,
            }
        )

    types: dict[str, list[int]] = {}  # the systems by their place in `seen`: two of them may have the same name
    services: dict[str, list] = {}
    for n, (system, x) in enumerate(seen):
        for kind in x.get("types") or {}:
            types.setdefault(kind, []).append(n)
        for name in x.get("services") or {}:
            services.setdefault(name, []).append(system)
    labels = {k: v for k, v, _ in register.options(custom)}
    called = lambda at: list(dict.fromkeys(seen[n][0] for n in at))  # noqa: E731
    check = lambda rid: {"rule_id": rid, **(register.CHECKS.get(rid) or joined.CHECKS[rid])}  # noqa: E731
    if rows:  # an empty register was not compared: that is a step, and no issue
        unsaid: dict[int, dict[str, list]] = {}
        for kind, at in sorted(types.items()):
            said = type_name(kind, labels)
            state = {n: register.recorded(kind, rows, seen[n][1].get("source_id") or "") for n in at}
            if "no" in state.values():
                text = f"{said} was found, but it is not in your records"
                add(check("REG-001"), kind, text, "fix", at=called(at))
                continue
            if "which" in state.values():
                add(check("REG-001"), kind, f"{said}: your records do not say which ones", "review", at=called(at))
                continue
            if other := called(n for n in at if state[n] == "elsewhere"):  # the same type: it stays the same issue
                text = f"{said} is in your records, but not for {' and '.join(other)}"
                add(check("REG-001"), kind, text, "review", at=other, say=_for_others(kind, rows, names_of, other))
            for n in at:
                if state[n] == "open":
                    unsaid.setdefault(n, {})[kind] = []
        asked: dict[str, dict] = {}
        for n, kinds in unsaid.items():
            for key, q in register.asks_where(kinds, rows, {k: type_name(k, labels) for k in kinds}).items():
                x = asked.setdefault(key, {"text": q["text"], "at": [], "types": []})
                x["at"].append(n)
                x["types"] += [t for t in q["types"] if t not in x["types"]]
        for key, x in asked.items():  # one question for each activity, however many types of data it holds
            link = f"/records/register/{key}#q-systems" if key != register.OLDER else "/records/register/older"
            at, kinds_said = called(x["at"]), ", ".join(x["types"])
            say = f"{kinds_said}: found in {' and '.join(at)}. Your records do not say whether it belongs there."
            add(check("REG-001"), f"systems:{key}", x["text"], "review", at=at, say=say, link=link)
        for name, at in sorted(services.items()):
            if not register.is_declared(name, rows, policy.processor_names(profile)):
                add(check("REG-003"), name, f"{name} receives data, but it is not in your records", "fix", at=at)
        for item in register.compare({}, rows, (), custom):
            if item["rule_id"] == "REG-002" and item["outcome"] in ("Failed", "Needs Review"):
                for line in item["evidence"]:
                    missing = ": missing " in line
                    add(item, _key(line), line, "fix" if missing else "review", line.split(":")[0])
    for system, x in seen:
        for rid, key, text in joined.notice_lines(x.get("published") or {}, profile):
            add(check(rid), f"{system}: {key}", text, "review", at=[system])
    for rid, key, text in joined.vendor_lines(services, rows, profile, aside):
        add(
            check(rid), key, text, "review", at=services.get(key) or sorted({s for at in services.values() for s in at})
        )
    for item in policy.checks(profile):
        if item["outcome"] not in ("Failed", "Needs Review") or item.get("stated") or not started(item, profile):
            continue
        for n, line in enumerate(item["evidence"]):
            if isinstance(line, policy.Unanswered):
                for name in line.names:
                    add(item, _key(name), f"{name}: not answered", "review")
            else:
                sure = item["outcome"] == "Failed" and n < item.get("wrong", 0)
                at = joined.seen_in(line, services) if item["rule_id"] == "POL-005" else ()
                add(item, _key(line), _answer(line), "fix" if sure else "review", at=at)
    return list({i["id"]: i for i in out}.values())


def _for_others(kind: str, rows: list[dict], names_of: dict[str, str], at: list[str]) -> str:
    """ "Found in Website. Your records name it for: Enrol learners (Course app)." """
    out = []
    for r in rows:
        if r["category"] in kind.split("|"):
            where = " and ".join(names_of[s] for s in r.get("systems") or () if s in names_of)
            out.append(f"{r.get('activity_name') or r['purpose']} ({where or 'no connected system'})")
    return f"Found in {' and '.join(at)}. Your records name it for: {', '.join(dict.fromkeys(out))}."


def type_name(kind: str, labels: dict) -> str:
    """A type of data as people say it. kind: "PHONE", or "PAN|GOV_ID" when it is one of the two."""
    one = lambda k: labels.get(k) or places._labels([k], {})  # noqa: E731
    return labels.get(kind) or " or ".join(one(k) for k in sorted(kind.split("|")))


def _answer(line: str) -> str:
    """A line of a check of your answers, as a headline."""
    if line.startswith("No: "):
        return f"{line[4:]}: your answer is No"
    return line.removeprefix("Please look: ")


def started(item: dict, profile: dict) -> bool:
    """Whether somebody answered anything about the topic of this check."""
    from . import policy

    return policy.topic_started(item["rule_id"], profile)


def _key(line: str) -> str:
    """A line of a check without its numbers, so that "120 days" and "100 days" are the same issue."""
    return re.sub(r"\d+", "#", line)


# ---------------------------------------------------------------- the path: owner, repaired, accepted
def _path(i: dict, note: dict, today: str) -> dict:
    """Where an issue is on its path, from its life and from what people did."""
    risk = note.get("decision") == "risk" and (note.get("until") or "") >= today
    repaired = note.get("repaired_at") or 0
    if i["life"] in OPEN and i["answer"] == OURS:
        state = "ours"
    elif i["life"] == "decided" or (note.get("decision") == "not_issue" and i["result"] == "review"):
        state = "not_issue"
    elif i["life"] in OPEN and risk:
        state = "risk"
    elif i["life"] in OPEN and repaired > (i["last"] or 0):
        state = "repaired"  # said by a person, and no scan has looked since
    elif i["life"] == "unchecked":
        state = "unchecked"
    elif i["life"] == "open":
        state = "assigned" if note.get("owner") else "found"
    elif i["life"] == "gone":
        state = "gone"
    elif i["life"] == "found":
        state = "confirm"
    elif i["life"] == "elsewhere":
        state = "elsewhere"
    else:
        state = "accepted" if (note.get("accepted_at") or 0) >= (i["end"] or 0) > 0 else "checked"
    return {
        "state": state,
        "state_words": STATES[state],
        "open": i["life"] in OPEN and state not in ("not_issue", "risk", "ours"),
        "owner": note.get("owner") or "",
        "owner_id": note.get("owner_id") or "",
        "due": note.get("due") or "",
        "alone": state == "accepted" and bool(note.get("alone")),
        "found_again": i["life"] == "open" and 0 < repaired <= (i["last"] or 0),
        "note": note,
    }


def reached(i: dict) -> int:
    """How many of the five steps (TRACK) are done."""
    done = {"accepted": 5, "checked": 4, "repaired": 3}.get(i["state"])
    return done or (2 if i["owner"] else 1)


def history(i: dict, org: str) -> list[dict]:
    """What happened to an issue, the newest first: [{at, who, what, more}]. From the scans and from what people did."""
    words = {"assigned": "Assigned", "repaired": "Marked as repaired", "accepted": "Accepted", "risk": "Risk accepted"}
    words |= {
        "not_issue": "Closed: not an issue",
        "confirmed": "Confirmed: needs fixing",
        "back": "Decision taken back",
        "ours": "Closed: our business number",
        "person": "A person's number: needs fixing",
    }
    out = [
        {"at": e["at"], "who": e["who"], "what": words.get(e["what"], e["what"]), "more": e["detail"]}
        for e in storage.issue_events(i["id"], org)
    ]
    add = lambda at, what: out.append({"at": at, "who": "", "what": what, "more": ""})  # noqa: E731
    if i["first"]:
        add(i["first"], "Shown for the first time" if i["kind"] == "records" else "Found by a scan")
    if i["last"] and i["last"] != i["first"]:
        add(i["last"], "Seen again by a scan")
    if i["end"] and i["life"] == "fixed":
        add(i["end"], "A scan did not find it any more")
    return sorted(out, key=lambda x: -x["at"])


def member_id(user: dict | None) -> str:
    """Who did something: always an ID, never a name. Without a sign-in there is one person."""
    return str((user or {}).get("id") or "local")


def members(org: str) -> list[dict]:
    return [u for u in storage.list_users(org) if u.get("status", "active") == "active"]


def alone(org: str) -> bool:
    """One person uses this installation, so nobody else can check a repair."""
    if auth.demo_roles():
        return sum(u["sub"] in auth.DEMO_PEOPLE.values() for u in members(org)) < 2
    return auth.mode() != "oidc" or len(members(org)) < 2


def same_person(user: dict, by_id: str | None, by_name: str | None) -> bool:
    """Did this person do it? By the ID. An older entry has only a name: then the same name counts as the same person,
    which is the stricter way."""
    if by_id:
        return by_id == member_id(user)
    return bool(by_name) and " ".join(str(by_name).lower().split()) == " ".join(
        str(user.get("name") or "").lower().split()
    )


def needs_another(user: dict, by_id: str | None, by_name: str | None) -> bool:
    """True when somebody else must approve this. False when it was somebody else's, or when nobody else is there."""
    return same_person(user, by_id, by_name) and not alone(user.get("org_id", "default"))


def assign(i: dict, user: dict, owner_id: str, due: str = "") -> None:
    org = user.get("org_id", "default")
    names = {member_id(u): u["name"] for u in members(org)} | ({} if auth.mode() == "oidc" else {"local": user["name"]})
    if owner_id and owner_id not in names:
        raise Refused("Choose a person of this organisation")
    storage.issue_note(
        i, member_id(user), user["name"], "assigned", org, owner_id=owner_id, due=due, owner=names.get(owner_id, "")
    )


def repaired(i: dict, user: dict) -> None:
    if not i["open"]:
        raise Refused("This issue is not open")
    org = user.get("org_id", "default")
    storage.issue_note(i, member_id(user), user["name"], "repaired", org, repaired_by=member_id(user), accepted_by="")


def accept(i: dict, user: dict) -> None:
    """A second person accepts what a scan confirmed. Whoever repaired it may not, unless nobody else is there."""
    org = user.get("org_id", "default")
    if i["state"] != "checked":
        raise Refused("Only an issue that a scan found fixed can be accepted")
    by, only = i["note"].get("repaired_by") or "", alone(org)
    if by == member_id(user) and not only:
        raise Refused("You repaired this issue, so another person must accept it")
    storage.issue_note(i, member_id(user), user["name"], "accepted", org, accepted_by=member_id(user), alone=only)


def accept_risk(i: dict, user: dict, reason: str, until: str) -> None:
    if not i["open"] or not reason.strip() or not until:
        raise Refused("Give a reason and an end date")
    org = user.get("org_id", "default")
    storage.issue_note(
        i, member_id(user), user["name"], "risk", org, decision="risk", reason=reason.strip()[:500], until=until
    )


def decided(i: dict, user: dict, what: str, reason: str = "") -> None:
    """A line in the history for "not an issue", "it needs fixing" and for taking a decision back. The decision about a
    result itself is kept beside its scan (storage.save_review)."""
    org = user.get("org_id", "default")
    storage.issue_note(i, member_id(user), user["name"], what, org, decision="", reason=reason, until="")


def whose(i: dict, user: dict, answer: str) -> None:
    """The answer to "Whose number is this?". It holds for this file and this name, as long as the same masked number stands
    there. The number itself is never kept, and no hash of it."""
    if not i["phone"] or i["life"] not in OPEN or answer not in (OURS, PERSON):
        raise Refused("This question is about a phone number in the code")
    org = user.get("org_id", "default")
    about = json.dumps({"scan": i["scan"], "phone": i["phone"]})
    storage.issue_note(i, member_id(user), user["name"], answer, org, decision=answer, about=about, reason="", until="")


def _answered(i: dict, note: dict) -> str:
    """The answer that somebody gave about this number, or "". A number without a name is asked about again by every scan,
    because nothing says that it is still the same one."""
    if not i["phone"] or note.get("decision") not in (OURS, PERSON):
        return ""
    said = json.loads(note.get("about") or "{}")
    same = said.get("phone") == i["phone"] and (i["phone"][0] or said.get("scan") == i["scan"])
    return note["decision"] if same else ""


# ---------------------------------------------------------------- the list
def of_system(rows: list[dict], upto: str = "") -> list[dict]:
    """The issues of the scans of one system (rows: any order). upto: as they were after this scan."""
    done = [r for r in rows if r.get("status") == "done"]
    if upto:
        at = next((r["created_at"] or 0 for r in done if r["id"] == upto), None)
        done = [r for r in done if at is not None and (r["created_at"] or 0) <= at]
    if not done:
        return []
    kept = storage.scan_places([r["id"] for r in done])
    where = {r["id"]: x if (x := kept.get(r["id"])) and x.get("v") == VERSION else of_scan(r) for r in done}
    history = record.entries(done)
    out = lives(record.target(done[0]), history, {k: v for k, v in where.items() if v})
    if out:
        _decided(max(done, key=lambda r: r["created_at"] or 0), out)
    return out


def _decided(row: dict, issues: list[dict]) -> None:
    """What reviewers decided about the results of the latest scan. A decision stands beside the scan and never in it."""
    from . import engine

    org = row.get("org_id", "default")
    reviews, agreed = storage.reviews(row["id"], org), storage.resolutions(row["id"], org)
    if not reviews and not agreed:
        return
    report = engine.reviewed(storage.get_scan(row["id"])["report"], reviews, agreed)
    now = {(x["kind"], x["k"]): x for x in locations(report)["at"]}
    for i in issues:
        if i["life"] == "open" and i["scan"] == row["id"]:
            x = now.get((i["kind"], i["place"]))
            if not x:
                i["life"] = "decided"
            else:
                i |= {"result": "fix" if x["s"] == "fix" else "review", "title": x["t"], "also": x["a"]}
                i |= {"rules": x["r"], "lead": x["l"], "severity": x["v"]}
                i |= work.about(x["l"], (), bool(x.get("in_file")), x.get("people") or 0)


def every(org: str = "default", user: dict | None = None) -> list[dict]:
    """Every issue of the organisation, open or not, the most serious first. user: only what this person may see: the
    issues of the systems that are open to them, and the single issues that somebody gave to them. Quick checks never
    count."""
    from datetime import date

    from . import dashboard, vendors

    may = lambda s: user is None or auth.can_view_scan(user, s)  # noqa: E731
    systems: dict[str, list] = {}
    closed: set[str] = set()  # systems that this person does not see: of these only what they own
    given = storage.issues_owned(member_id(user), org) if user and user.get("id") else set()
    for s in storage.list_scans(1_000_000):
        if s.get("scan_type") == "public" or s.get("status") != "done":
            continue
        if may(s):
            systems.setdefault(record.target(s), []).append(s)
        elif given:
            closed.add(record.target(s))
    for s in storage.list_scans(1_000_000) if closed else ():
        if s.get("scan_type") != "public" and s.get("status") == "done" and record.target(s) in closed - set(systems):
            systems.setdefault("\n" + record.target(s), []).append(s)
    names = {s["id"]: s["name"] for s in storage.list_sources(org)}
    out, latest = [], []
    for key, rows in systems.items():
        rows.sort(key=lambda r: r["created_at"] or 0)
        name = names.get(rows[-1].get("source_id") or "") or dashboard.name(rows[-1])
        for i in (mine := of_system(rows)):
            i |= {"system": name, "source_id": rows[-1].get("source_id") or "", "seen_in": [name], "refs": []}
        if key.startswith("\n"):
            out += [i for i in mine if i["id"] in given]
            continue
        out += mine
        if rows[-1].get("source_id") in names and (x := of_scan(rows[-1])):
            latest.append((name, {**x, "source_id": rows[-1]["source_id"]}))
    mine = None if user is None else auth.source_ids(user, "source.view")
    linked.settle(out, org, lambda sid: mine is None or sid in mine)
    if user is None or auth.can(user, "register.view"):
        out += of_records(
            storage.register_rows(org),
            storage.policy_get(org),
            storage.custom_types(org),
            latest,
            names,
            vendors.aside(org),
        )
    notes, today = storage.issue_notes(out, org), date.today().isoformat()
    plans = {t: storage.work_list(t, org) for t in (k.strip("\n") for k in systems)}
    for i in out:
        note = dict(notes.get(i["id"]) or {})
        group = i["group"] or places_site.part_of(i["lead"])
        if note.get("owner") is None and (old := plans.get(i["target"], {}).get(group)):
            note |= {"owner": old["owner"], "due": note.get("due") or old["due"]}  # said for the whole table or file
        i["first"] = i["first"] or note.get("first_seen")
        if answer := _answered(i, note):
            i |= {"answer": answer} | ({"result": "fix"} if answer == PERSON else {})
        i |= _path(i, note, today)
    return sorted(out, key=order)


def order(i: dict) -> tuple:
    """To fix before to review, the most serious first, then more people, then less work (SPEC 5, point 12)."""
    return (
        not i["open"],
        i["result"] != "fix",
        _rank(i["severity"]),
        *work.weight(i),
        i["system"].lower(),
        i["where"],
    )


def _rank(severity: str) -> int:
    return SEVERITIES.index(severity) if severity in SEVERITIES else len(SEVERITIES)


def open_issues(org: str = "default", user: dict | None = None) -> dict:
    """{"open", "fix", "review", "words"} for the whole organisation."""
    return count(every(org, user))


def count(issues: list[dict]) -> dict:
    """The numbers of a list of issues. Both kinds are always said together."""
    still = [i for i in issues if i["open"]]
    fix = sum(i["result"] == "fix" for i in still)
    return _numbers(fix, len(still) - fix)


def _numbers(fix: int, review: int) -> dict:
    n = fix + review
    words = (
        f"{places.num(n)} open {'issue' if n == 1 else 'issues'}: {places.num(fix)} to fix, "
        f"{places.num(review)} {'needs' if review == 1 else 'need'} review"
        if n
        else "No open issue"
    )
    return {"open": n, "fix": fix, "review": review, "words": words}


def in_report(report: dict) -> dict:
    """The numbers of one report by itself, for the command line and for a scan that is not kept."""
    at = locations(report)["at"]
    fix = sum(x["s"] == "fix" for x in at)
    return _numbers(fix, len(at) - fix)
