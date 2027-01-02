"""Vendors: one list of everybody who gets personal data from the organisation.

Vendors that somebody typed into the questionnaire are in the list as they are, with "Taken over, not looked at yet", until a
person saves them once. What they did not say stays open: no date, no country and no contract is made up. Every check reads
`into`, so a vendor means the same to it before and after that."""

from __future__ import annotations

import re
import time
import uuid
from datetime import date
from typing import Any

from . import declared, ownwords, records, register, storage

ROLES = {"handles": "Works for us", "own": "Decides on its own"}
CONTRACTS = {"signed": "Signed", "talks": "Being agreed", "none": "None"}
_OLD_CONTRACT = {"Signed": "signed", "In negotiation": "talks", "No contract": "none"}
TERMS = {
    "safeguards": "Asks for safeguards",
    "breach": "Tells us of a breach",
    "erase": "Deletes when we ask",
    "year": "Keeps data and logs for one year",
}
_OLD_TERMS = {"safeguards": "t_safeguards", "breach": "t_breach", "erase": "t_erase", "year": "t_year"}
SIZE = {"name": 120, "does": 160, "country": 60, "contact": 160, "page": 40}
ASKED = {
    "name": "Name is missing",
    "does": "What they do is missing",
    "gets": "Which data they get is missing",
    "country": "Country is missing",
    "role": "Works for us or decides on its own: not said",
}
_PLAIN = ("name", "does", "role", "country", "contract", "signed_on", "ends_on", "contact")
ENDS_SOON = 60  # days
NOT_OURS = ("We do not use it any more", "Only in test code", "It gets no personal data")  # why a service is no vendor


def _key(name: str, n: int) -> str:
    return "q" + storage.version(f"{' '.join(name.lower().split())}|{n}")[:11]


def _old(row: dict, n: int) -> dict:
    """A vendor as it stands in the questionnaire, in the shape of the list. What cannot be said for sure stays in words."""
    get = lambda k: str(row.get(k) or "").strip()
    ends = declared.read_date(get("expires"))
    said = {t: {"said": get(k).lower(), "page": ""} for t, k in _OLD_TERMS.items() if get(k) in ("Yes", "No")}
    words = {
        "gets": get("categories"),
        "ends_on": "" if ends or declared.is_nothing(get("expires")) else get("expires"),
    }
    words |= {k: get(k) for k in row if k.endswith(("_other", "_note", "_link")) and get(k)}
    return {
        "name": get("name"),
        "does": get("service"),
        "role": get("role") if get("role") in ROLES else "",
        "country": get("country"),
        "contract": _OLD_CONTRACT.get(get("contract"), ""),
        "signed_on": "",
        "ends_on": ends.isoformat() if ends else "",
        "contact": "",
        "gets": [],
        "terms": said,
        "words": {k: v for k, v in words.items() if v},
        "id": _key(get("name"), n),
        "came_from": "questionnaire",
        "looked_at": None,
        "updated_by": "",
        "updated_at": None,
    }


def named(name: str) -> dict:
    """A vendor of whom only the name is known."""
    return {**dict.fromkeys(_PLAIN, ""), "name": name, "gets": [], "terms": {}, "words": {}}


def said_only(v: dict) -> dict:
    """What a person said, without the ID and the times of the row. The mark is made of this."""
    return {k: v[k] for k in (*_PLAIN, "gets", "terms", "words")}


def _read(conn, org_id: str) -> list[dict]:
    out = []
    for r in conn.execute(
        "SELECT * FROM vendors WHERE org_id=? ORDER BY name COLLATE NOCASE, id", (org_id,)
    ).fetchall():
        v: dict[str, Any] = {k: r[k] or "" for k in _PLAIN}
        v |= {"gets": records.load(r["gets"], []), "terms": records.load(r["terms"], {}), "words": records.load(r["old_words"], {})}  # fmt: skip
        v |= {k: r[k] for k in ("id", "came_from", "looked_at", "updated_by", "updated_at")}
        out.append({**v, "mark": records.mark(said_only(v))})
    return out


def _moved(conn, org_id: str) -> set[str]:
    sql = "SELECT entry_id FROM register_moved WHERE org_id=? AND entry_id LIKE 'vendor:%'"
    return {r[0].removeprefix("vendor:") for r in conn.execute(sql, (org_id,)).fetchall()}


def _waiting(conn, org_id: str) -> list[dict]:
    row = conn.execute("SELECT value FROM policy_profile WHERE org_id=? AND section='processors'", (org_id,)).fetchone()
    found, gone = records.load(row[0], []) if row else [], _moved(conn, org_id)
    named = [v for v in found if isinstance(v, dict) and str(v.get("name") or "").strip()]
    times: dict[str, int] = {}  # the same name twice is two vendors; the place in the list says nothing
    out = []
    for v in named:
        name = " ".join(str(v["name"]).lower().split())
        times[name] = times.get(name, 0) + 1
        out.append(_old(v, times[name]) | {"old": v})
    return [{**v, "mark": records.mark(said_only(v))} for v in out if v["id"] not in gone]


def every(org_id: str = "default") -> list[dict]:
    """All vendors by name. looked_at None: taken over from the questionnaire, and nobody has looked at it yet."""
    with storage.together() as conn:
        out = _read(conn, org_id) + _waiting(conn, org_id)
    return sorted(out, key=lambda v: (v["name"].lower(), v["id"]))


def one(vid: str, org_id: str = "default") -> dict | None:
    return next((v for v in every(org_id) if v["id"] == vid), None)


def contract(v: dict, today: date | None = None) -> list[str]:
    """What is wrong or open about the contract of a vendor that works for us. Section 8(2) asks for a valid contract, and Rule
    6(1)(f) for safeguards in it. Empty only while a signed contract is running that somebody has read. Another Data Fiduciary
    decides on its own, and section 8(2) is not about it."""
    if v["role"] == "own":
        return []
    if v["contract"] != "signed":
        return [{"none": "No contract", "talks": "Contract not signed yet"}.get(v["contract"], "Contract is missing")]
    day, safe = declared.read_date(v["ends_on"]), (v["terms"].get("safeguards") or {}).get("said")
    left = (day - (today or date.today())).days if day else None
    out = []
    if left is not None and left < 0:
        out.append("Contract has ended")
    elif left is not None and left <= ENDS_SOON:
        out.append(f"Contract ends in {left} {'day' if left == 1 else 'days'}" if left else "Contract ends today")
    elif not day and v["words"].get("ends_on"):
        out.append("When the contract ends is not clear")
    if not v["signed_on"]:
        out.append("Signing date missing")
    if safe != "yes":
        out.append("Contract does not ask for safeguards" if safe == "no" else "Contract not read yet")
    return out


SERIOUS = ("No contract", "Contract has ended", "Contract does not ask for safeguards")


def missing(v: dict, today: date | None = None) -> list[str]:
    """Everything that is open about a vendor, the most important first: what is wrong about the contract, what is open about
    it, then the rest. Empty: complete."""
    has = {k: bool(v[k]) for k in ("gets", "role")}
    has |= {k: not declared.is_nothing(v[k]) for k in ("name", "does", "country")}
    return [
        *sorted(contract(v, today), key=lambda m: m not in SERIOUS),
        *(words for k, words in ASKED.items() if not has[k]),
    ]


def ends(v: dict, today: date | None = None) -> str:
    """ "over" or "soon" (within 60 days) for the end of a contract, else ""."""
    day = declared.read_date(v["ends_on"])
    if not day or v["contract"] != "signed":
        return ""
    left = (day - (today or date.today())).days
    return "over" if left < 0 else "soon" if left <= ENDS_SOON else ""


def told(v: dict, types: dict[str, str]) -> dict[str, str]:
    """A vendor in words, for its history."""
    from . import activity_form, dates

    day = lambda k: dates.day(v.get(k) or "") if v.get(k) else ""
    term = lambda t, x: f"{TERMS[t]}: {x['said']}" + (f", {x['page']}" if x.get("page") else "")
    return {
        "Name": v.get("name") or "",
        "What they do": v.get("does") or "",
        "Data they get": ", ".join(types.get(c, c) for c in activity_form.in_order(v.get("gets") or [])),
        "Country": v.get("country") or "",
        "Contract": CONTRACTS.get(v.get("contract") or "", ""),
        "Signed on": day("signed_on"),
        "Ends on": day("ends_on"),
        "What they are": ROLES.get(v.get("role") or "", ""),
        "What the contract says": "; ".join(term(t, x) for t, x in (v.get("terms") or {}).items() if t in TERMS),
        "Contact": v.get("contact") or "",
    }


# ---------------------------------------------------------------- what every check reads
def _as_old(v: dict, labels: dict[str, str]) -> dict:
    """A vendor of the list in the shape of the questionnaire."""
    words, back = v["words"], {new: old for old, new in _OLD_CONTRACT.items()}
    out = {"name": v["name"], "service": v["does"], "country": v["country"], "role": v["role"]}
    out |= {"contract": back.get(v["contract"], ""), "expires": v["ends_on"] or words.get("ends_on", "")}
    out["categories"] = ", ".join(labels.get(c, c) for c in v["gets"]) or words.get("gets", "")
    out |= {k: (v["terms"].get(t) or {}).get("said", "").capitalize() for t, k in _OLD_TERMS.items()}
    out |= {
        k: w
        for k, w in words.items()
        if k.endswith(("_note", "_link")) or (k.endswith("_other") and not out.get(k[:-6]))
    }
    return out


def into(sections: dict, org_id: str = "default") -> None:
    """Put the list into the answers as storage.policy_get gives them, where every check looks for the vendors. Nothing
    changes while nobody has saved a vendor."""
    with storage.together() as conn:
        mine, gone = _read(conn, org_id), _moved(conn, org_id)
        if not mine and not gone:
            return
        labels = {k: v for k, v, _ in register.options(storage._types(conn, org_id))}
        sections["processors"] = [v["old"] for v in _waiting(conn, org_id)] + [_as_old(v, labels) for v in mine]


# ---------------------------------------------------------------- saving
def put(conn, body: dict, actor: str, org_id: str = "default", vid: str = "", came_from: str = "") -> str:
    """Save one vendor inside storage.together() and return its ID. One that waits in the questionnaire gets its own row, and
    the links of activities to it stay."""
    was = next((v for v in _read(conn, org_id) if v["id"] == vid), None)
    old = None if was or not vid else next((v for v in _waiting(conn, org_id) if v["id"] == vid), None)
    if vid and not was and not old:
        raise storage.NotYours(vid)
    now, vid = time.time(), vid or uuid.uuid4().hex[:12]
    before = was or old
    row = {"id": vid, "org_id": org_id, **{k: str(body.get(k) or "").strip() for k in _PLAIN}}
    row |= {"gets": records.text(sorted(set(body.get("gets") or []))), "terms": records.text(body.get("terms") or {})}
    row |= {
        "old_words": records.text(body.get("words") or {}),
        "came_from": before["came_from"] if before else came_from,
    }
    records.write(conn, "vendors", row | {"looked_at": now, "updated_by": actor, "updated_at": now})
    if old:
        line = {"org_id": org_id, "entry_id": "vendor:" + vid, "activity_id": vid, "moved_by": actor, "moved_at": now}
        records.write(conn, "register_moved", line)
        from . import demo_data

        if any(x["item"] == "processors" and x["loaded"] for x in storage.demo_loads(conn, org_id)):
            demo_data.remember(conn, "vendor", vid, said_only(old), actor, org_id)
    new = next(v for v in _read(conn, org_id) if v["id"] == vid)
    if not was or was["mark"] != new["mark"]:
        records.changed(conn, "vendor", vid, before and said_only(before), said_only(new), actor, org_id)
    return vid


def save(body: dict, actor: str, org_id: str = "default", vid: str = "", seen: str | None = None) -> str:
    """seen: the mark of what the person had on the page; storage.Changed when it is something else by now."""
    with storage.together() as conn:
        both = [*_read(conn, org_id), *_waiting(conn, org_id)]
        if vid and seen is not None and any(v["id"] == vid and v["mark"] != seen for v in both):
            raise storage.Changed(vid)
        return put(conn, body, actor, org_id, vid)


def drop(conn, vid: str, actor: str, org_id: str = "default") -> None:
    """Take a vendor off the list, inside storage.together(), also off every activity. The history keeps it."""
    was = next((v for v in [*_read(conn, org_id), *_waiting(conn, org_id)] if v["id"] == vid), None)
    if not was:
        raise storage.NotYours(vid)
    conn.execute("DELETE FROM vendors WHERE org_id=? AND id=?", (org_id, vid))
    conn.execute("DELETE FROM activity_vendors WHERE org_id=? AND vendor_id=?", (org_id, vid))
    if "old" in was:
        line = {
            "org_id": org_id,
            "entry_id": "vendor:" + vid,
            "activity_id": "",
            "moved_by": actor,
            "moved_at": time.time(),
        }
        records.write(conn, "register_moved", line)
    records.changed(conn, "vendor", vid, said_only(was), None, actor, org_id)


def delete(vid: str, actor: str, org_id: str = "default") -> None:
    with storage.together() as conn:
        drop(conn, vid, actor, org_id)


def forget(conn, org_id: str = "default") -> None:
    """The vendors of the questionnaire were replaced as a whole (demo data comes or goes): one that somebody had deleted
    before may be in them again, and then it counts."""
    sql = "DELETE FROM register_moved WHERE org_id=? AND entry_id LIKE 'vendor:%' AND substr(entry_id, 8) NOT IN (SELECT id FROM vendors WHERE org_id=?)"
    conn.execute(sql, (org_id, org_id))


# ---------------------------------------------------------------- what a person sent
def read(form, now: dict, types: dict[str, str]) -> tuple[dict, dict[str, str]]:
    """(the vendor as the person wants it, {field: what to correct})."""
    wrong: dict[str, str] = {}
    one_ = lambda k: " ".join(x.split()) if isinstance(x := form.get(k), str) else ""
    v = {**now}
    for k in ("name", "does", "country", "contact"):
        v[k] = one_(k)
        # the contact is a place of work to write to, so an address may stand there; a number of a person may not
        if why := ownwords.text_fault(v[k], SIZE[k], strict=False):
            wrong[k], v[k] = why, "" if ownwords.holds_value(why) else v[k]
    if not v["name"] and "name" not in wrong:
        wrong["name"] = "Write the name of the vendor"
    v["role"] = x if (x := one_("role")) in ROLES else ""
    v["contract"] = x if (x := one_("contract")) in CONTRACTS else ""
    for k in ("signed_on", "ends_on"):
        v[k] = one_(k) if v["contract"] == "signed" else ""
        try:
            day = date.fromisoformat(v[k]) if v[k] else None
        except ValueError:
            wrong[k] = "Choose a date"
            continue
        if day and k == "signed_on" and day > date.today():
            wrong[k] = "Choose a date that is not in the future"
    if (
        v["signed_on"]
        and v["ends_on"]
        and not wrong.keys() & {"signed_on", "ends_on"}
        and v["ends_on"] < v["signed_on"]
    ):
        wrong["ends_on"] = "The contract ends before it was signed"
    v["gets"] = [c for c in types if c in form.getlist("gets")] + [c for c in now["gets"] if c not in types]
    v["terms"] = {}
    for t in TERMS:
        said, where = one_("t-" + t), one_("p-" + t)
        if why := ownwords.text_fault(where, SIZE["page"], strict=False):
            wrong["p-" + t], where = why, "" if ownwords.holds_value(why) else where
        if said in ("yes", "no"):
            v["terms"][t] = {"said": said, "page": where if said == "yes" else ""}
    words = dict(now["words"])
    if v["gets"]:
        words.pop("gets", None)  # the choice takes the place of the older text; the history keeps it
    if v["ends_on"] or v["contract"] != "signed":
        words.pop("ends_on", None)
    if v["contract"]:
        words.pop("contract_other", None)
    if v["role"]:
        words.pop("role_other", None)
    v["words"] = words
    return v, wrong


# ---------------------------------------------------------------- a name in a text, or a service that a scan saw
def called(words: str, among: list[dict]) -> dict | None:
    """The vendor of the list that a text names, or None. The same rule as for "is this service declared?": whole names, and
    "we stopped using Hotjar" names nobody."""
    return next((v for v in among if register.is_declared(v["name"], [{"shared_with": words}])), None)


def plain_name(service: str) -> str:
    """The name of a service as people know it: "Google Analytics", not "Google Analytics (react-ga)"."""
    return re.sub(r"\s*\([^)]*\)", "", service).strip() or service


def services(systems: list[dict]) -> dict[str, list[dict]]:
    """{plain name of a service: the systems in which the last scan saw it}. systems: activities.seen."""
    out: dict[str, list[dict]] = {}
    for s in systems:
        for name, where in s["services"].items():
            at = str(where[0] if isinstance(where, list) and where else where or "")
            line = {"id": s["id"], "name": s["name"], "code": at.lower().startswith("code")}
            if line not in out.setdefault(plain_name(name), []):
                out[plain_name(name)].append(line)
    return out


def _where(at: list[dict]) -> str:
    """ "in the code of Portal and Course app, on Website"."""
    some = lambda names: " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    code, web = ([x["name"] for x in at if x["code"] is c] for c in (True, False))
    return ", ".join([f"in the code of {some(code)}"] * bool(code) + [f"on {some(web)}"] * bool(web))


def aside(org_id: str = "default") -> dict[str, dict]:
    """{service: {"reason", "systems", "updated_by", "updated_at"}} that somebody said is no vendor of ours."""
    rows = storage._all("SELECT * FROM services_aside WHERE org_id=? ORDER BY service COLLATE NOCASE", (org_id,))
    return {r["service"]: {**dict(r), "systems": records.load(r["systems"], [])} for r in rows}


def unlisted(systems: list[dict], among: list[dict], put_aside: dict[str, dict]) -> list[dict]:
    """The services that scans saw and that are not in the list: [{"name", "where", "before"}]. One that was put aside stays
    away, until a scan sees it in another system; "before" then is the earlier answer."""
    names, out = [v["name"] for v in among], []
    for name, at in services(systems).items():
        said = put_aside.get(name)
        if register.is_declared(name, [], names) or (said and {x["id"] for x in at} <= set(said["systems"])):
            continue
        out.append({"name": name, "where": _where(at), "before": said})
    return sorted(out, key=lambda x: x["name"].lower())


def put_aside(name: str, reason: str, systems: list[dict], actor: str, org_id: str = "default") -> None:
    """Somebody says that a service is no vendor of ours, and why. It holds for the systems where it is seen today."""
    now = time.time()
    ids = sorted({x["id"] for x in services(systems).get(name, [])})
    with storage.together() as conn:
        was = conn.execute("SELECT * FROM services_aside WHERE org_id=? AND service=?", (org_id, name)).fetchone()
        row = {"org_id": org_id, "service": name, "reason": reason, "systems": records.text(ids)}
        records.write(conn, "services_aside", row | {"updated_by": actor, "updated_at": now})
        old = {"name": name, "reason": was["reason"]} if was else None
        records.changed(conn, "service", name, old, {"name": name, "reason": reason}, actor, org_id)


def take_back(name: str, actor: str, org_id: str = "default") -> None:
    with storage.together() as conn:
        was = conn.execute("SELECT * FROM services_aside WHERE org_id=? AND service=?", (org_id, name)).fetchone()
        if was:
            conn.execute("DELETE FROM services_aside WHERE org_id=? AND service=?", (org_id, name))
            records.changed(conn, "service", name, {"name": name, "reason": was["reason"]}, None, actor, org_id)
