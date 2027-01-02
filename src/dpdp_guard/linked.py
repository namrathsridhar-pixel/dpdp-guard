"""Several repositories of one product (SPEC 5, point 1). Some checks ask for something that has to exist once: a record of
consent, a way to complain, the deletion of old data. A web app does not have them, because its API has them.

What counts is strict, because two services can hold two kinds of data. A control in another repository counts for this code
only when
  - this code calls that repository (an address here is answered there, and by no other one) and keeps no data itself, or
  - a person said that the other repository answers for this one.
Else it is a question. A repository that nobody scanned is "Not checked", never "Not found". A problem at one place, such as a
number in the code, always stays with its own repository."""

from __future__ import annotations

import time

from . import storage
from .scanners import calls

WHAT = {
    "CODE-CON-001": "a record of consent",
    "CODE-CON-002": "a way to withdraw consent",
    "CODE-RET-001": "the deletion of old data",
    "CODE-DPR-001": "a way for people to see their data",
    "CODE-DPR-002": "a way to correct or delete data",
    "CODE-DPR-003": "a way to complain",
    "CODE-DPR-004": "a way to nominate another person",
    "CODE-SEC-006": "a record of who looked at personal data",
    "CODE-SEC-007": "a setting for how long logs are kept",
}
OPEN = ("open", "unchecked")


# ---------------------------------------------------------------- what one scan says
def facts(report: dict) -> dict | None:
    """What the app keeps of a code scan for the other repositories of the product. {"api", "controls": {check: [state,
    where]}}. States: found, part (something is there, and it is not complete), missing, unread, na."""
    repo = (report.get("inventory") or {}).get("repo") or {}
    if "api" not in repo:
        return None
    whole = (report.get("meta") or {}).get("run_state") == "complete"
    places: dict[str, list[str]] = {}
    for f in report.get("findings") or []:
        e = f.get("evidence") or {}
        if f["rule_id"] in WHAT and e.get("file") and not e["file"].startswith("("):
            places.setdefault(f["rule_id"], []).append(e["file"] + (f":{e['line']}" if e.get("line") else ""))
    out = {}
    for rid in WHAT:
        c, at = (report.get("checks") or {}).get(rid) or {}, places.get(rid) or [""]
        said = c.get("outcome")
        if said == "Passed" or c.get("found"):
            state = "found"
        elif said in ("Failed", "Needs Review"):
            state = "part" if at[0] else "missing" if whole else "unread"
        else:
            state = "na" if said == "Not Applicable" else "unread"
        out[rid] = [state, at[0]]
    return {"api": repo["api"], "controls": out}


# ---------------------------------------------------------------- who calls whom
def matches(caller: dict, other: dict) -> list[dict]:
    """The calls of one code that the other one answers."""
    return [c for c in caller["api"]["calls"] if any(calls.answers(r, c) for r in other["api"]["routes"])]


def calls_it(caller: dict, sid: str, others: dict[str, dict]) -> list[dict]:
    """The calls that show for sure that the caller uses the system sid. others: {ID: facts} of the whole product. An address
    that every API has and one that two of them answer show nothing. A call to a named server was never kept."""
    return [
        c
        for c in matches(caller, others[sid])
        if calls.special(c["path"])
        and not any(matches({"api": {"calls": [c]}}, x) for k, x in others.items() if k != sid)
    ]


def unanswered(caller: dict, others: dict[str, dict]) -> list[str]:
    """Addresses that this code calls, and that no system of the product has, whatever the method."""
    left = [c["path"] for c in caller["api"]["calls"] if not any(matches({"api": {"calls": [{**c, "method": "ANY"}]}}, x) for x in others.values())]  # fmt: skip
    return sorted(dict.fromkeys(p for p in left if calls.special(p)))


def said(org: str) -> dict[tuple[str, str], str]:
    """What people said: {(this system, the other one): "yes" or "no"}."""
    rows = storage._all("SELECT caller, other, state FROM product_links WHERE org_id=?", (org,))
    return {(r["caller"], r["other"]): r["state"] for r in rows}


def say(org: str, caller: str, other: str, state: str, actor: str) -> None:
    """Does the other system answer for this one? "yes", "no", or "" to take the answer back."""
    with storage.together() as c:
        c.execute("DELETE FROM product_links WHERE org_id=? AND caller=? AND other=?", (org, caller, other))
        if state in ("yes", "no"):
            row = (org, caller, other, state, actor, time.time())
            c.execute(
                "INSERT INTO product_links(org_id, caller, other, state, said_by, said_at) VALUES(?,?,?,?,?,?)", row
            )
    storage.audit(actor, "product.link", caller, f"{other}: {state or 'taken back'}")


# ---------------------------------------------------------------- the product as a whole
def products(org: str) -> dict[str, list[dict]]:
    """{product: its repositories, each with "facts" of its last scan}. facts None: never scanned, or by an older version."""
    from . import issues

    out: dict[str, list[dict]] = {}
    for s in storage.list_sources(org):
        if s["kind"] != "repo" or not s.get("product_id") or not s.get("enabled", 1):
            continue
        last = next((r for r in storage.scans_for_source(s["id"], 20) if r["status"] == "done" and r.get("scan_type") != "public"), None)  # fmt: skip
        kept = issues.of_scan(last) if last else None
        out.setdefault(s["product_id"], []).append(
            {"id": s["id"], "name": s["name"], "scanned": bool(last), "facts": (kept or {}).get("linked")}
        )
    return out


def relation(me: dict, other: dict, group: list[dict], answers: dict) -> str:
    """Does the other system answer for this one? "yes" (sure, or a person said so), "no" (a person said so), "calls" (it is
    called, but this code keeps data itself) or "" (nobody knows)."""
    if state := answers.get((me["id"], other["id"])):
        return state
    known = {x["id"]: x["facts"] for x in group if x["facts"] and x["id"] != me["id"]}
    if not me["facts"] or other["id"] not in known or not calls_it(me["facts"], other["id"], known):
        return ""
    return "calls" if me["facts"]["api"]["stores"] or me["facts"]["api"]["routes"] else "yes"


def judge(rid: str, me: dict, group: list[dict], answers: dict) -> dict | None:
    """What the rest of the product says about something that this code does not have. None: nothing. Else {"how": "handled",
    "once", "ask" or "unread", "by": the other systems, "at": where}."""
    near = [(x, how) for x in group if x["id"] != me["id"] and (how := relation(me, x, group, answers)) != "no"]
    state = lambda x: x["facts"]["controls"].get(rid, ["unread", ""])[0] if x["facts"] else "unread"  # noqa: E731
    sure = [x for x, how in near if how == "yes"]
    for x in sure:
        if state(x) == "found":
            return {"how": "handled", "by": [x], "at": x["facts"]["controls"][rid][1]}
    if there := [x for x, _ in near if state(x) == "found"]:
        return {"how": "ask", "by": there, "at": there[0]["facts"]["controls"][rid][1]}
    if unread := [x for x in sure or [x for x, _ in near] if state(x) == "unread"]:
        return {"how": "unread", "by": unread, "at": ""}
    for x in sure:  # the same question twice: it stays once, at the system that answers for the other one
        if state(x) in ("missing", "part") and me["id"] not in _behind(x, group, answers):
            return {"how": "once", "by": [x], "at": x["facts"]["controls"][rid][1]}
    return None


def _behind(x: dict, group: list[dict], answers: dict) -> set[str]:
    """Every system that answers for this one, also through others. When the way leads back, each keeps its own question."""
    out: set[str] = set()
    ahead = [x]
    while ahead:
        now = ahead.pop()
        for y in group:
            if y["id"] != now["id"] and y["id"] not in out and relation(now, y, group, answers) == "yes":
                out.add(y["id"])
                ahead.append(y)
    return out


def settle(out: list[dict], org: str, may_see=lambda sid: True) -> None:
    """Look at the whole product before something counts as missing. Changes the open issues of the kind "not found" in
    place. Such an issue may name a file with a hint, for example the word "consent" on a page; it is no problem at this
    place. may_see: a system that this person may not see is not named."""
    from . import findings

    said_so = {rid: (findings.words()["rules"].get(rid) or {}).get("gap") for rid in WHAT}
    missing = lambda i: i["place"] == i["lead"] or i["title"] == said_so[i["lead"]]  # noqa: E731
    asked = [i for i in out if i["life"] in OPEN and i["lead"] in WHAT and i["source_id"] and missing(i)]
    if not asked:
        return
    groups, answers = products(org), said(org)
    of = {x["id"]: group for group in groups.values() for x in group}
    for i in asked:
        group = of.get(i["source_id"]) or []
        me = next((x for x in group if x["id"] == i["source_id"]), None)
        if not me or not (j := judge(i["lead"], me, group, answers)):
            continue
        if j["how"] == "once" and i["place"] != i["lead"]:
            continue  # the file with the hint is known only here
        what = WHAT[i["lead"]]
        seen = [x for x in j["by"] if may_see(x["id"])]
        name = " and ".join(x["name"] for x in seen) or "another system of this product"
        at = f", {j['at']}" if seen and j["at"] else ""
        i["linked"] = {"how": j["how"], "by": [{"id": x["id"], "name": x["name"]} for x in seen], "title": i["title"]}
        if j["how"] == "handled":
            i |= {"life": "elsewhere", "title": f"{name} has {what}"}
            i["linked"]["say"] = f"Handled in {name}{at}"
        elif j["how"] == "once":
            i["life"], i["linked"]["say"] = "elsewhere", f"Asked once for the whole product, at {name}"
        elif j["how"] == "ask":
            i |= {"result": "review", "title": f"{name} has {what}. Does it cover this code too?"}
            i["linked"]["say"] = f"Found in {name}{at}. Nothing shows for sure that it is meant for this code too."
        else:
            i |= {"result": "review", "title": f"Not checked: {name} may have {what}"}
            i["linked"]["say"] = (
                f"{name} belongs to the same product, and no complete scan has read it yet. Scan it first."
            )


def about(s: dict, org: str) -> dict | None:
    """The product of one system for its page: {"name", "members", "links", "calls"}. None: in no product."""
    every = storage.list_sources(org)
    groups = products(org)
    group = groups.get(s.get("product_id") or "", [])
    me = next((x for x in group if x["id"] == s["id"]), None)
    product = next((p for p in storage.products(org) if p["id"] == s.get("product_id")), None)
    out = {
        "name": (product or {}).get("name", ""),
        "members": [x for x in every if product and x.get("product_id") == product["id"] and x["id"] != s["id"]],
        "links": [],
        "calls": [],
        "repos": [x for x in every if x["kind"] == "repo" and x["id"] != s["id"]],
    }
    if me:
        answers = said(org)
        known = {x["id"]: x["facts"] for x in group if x["facts"] and x["id"] != me["id"]}
        for x in group:
            if x["id"] != me["id"]:
                shown = calls_it(me["facts"], x["id"], known) if me["facts"] and x["id"] in known else []
                how = relation(me, x, group, answers)
                out["links"].append({**x, "how": how, "person": (me["id"], x["id"]) in answers, "calls": [c["path"] for c in shown][:3]})  # fmt: skip
    if kept := (me or {}).get("facts") or _facts_of(s):
        others = {x["id"]: x["facts"] for x in group if x["facts"] and x["id"] != s["id"]}
        out["calls"] = unanswered(kept, others)[:5]
    return out


def _facts_of(s: dict) -> dict | None:
    from . import issues

    if s["kind"] != "repo":
        return None
    last = next((r for r in storage.scans_for_source(s["id"], 20) if r["status"] == "done" and r.get("scan_type") != "public"), None)  # fmt: skip
    return ((issues.of_scan(last) if last else None) or {}).get("linked")
