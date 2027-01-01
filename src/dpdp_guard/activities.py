"""The data register: what the organisation does with personal data ("Enrol learners"), one entry for each activity.

An activity has a purpose, the people and the data it is about, why it is allowed, how long the data is kept, who else gets
it, and the systems it happens in. The Act does not ask for a register by this name. It asks for the facts in it.

Older entries were one line for each type of data. They are never converted by themselves: `proposals` shows what an activity
made of them would be, and a person confirms, changes, splits or joins it. Until then an older entry counts as before, and
the proposal counts for nothing. Every check reads `rows`: the older entries that wait, and one line for each type of data of
each activity, in the shape of an older entry. So confirming a proposal without a change changes no result.

Only types of data, names and dates are kept here, never a value of a person."""

from __future__ import annotations

import re
import time
import uuid
from collections import Counter
from datetime import date
from typing import Any

from . import dates, declared, records, register, storage, vendors
from .datatypes import CUSTOM, TEXT

ASKED = {  # the seven facts that make an entry complete, in the order of the form, and what is said when one is missing
    "name": "What you do is missing",
    "purpose": "Why you need the data is missing",
    "people": "Whose data is missing",
    "data": "Which data is missing",
    "basis": "Why it is allowed is missing",
    "keep": "How long is missing",
    "others": "Who else gets it is missing",
}
OPEN = "open"  # the unit of a period that an older entry did not have: it stays open beside the others of its activity
UNITS = {"day": "days", "week": "weeks", "month": "months", "year": "years"}
SIZE = {"name": 120, "purpose": 300, "basis_note": 300, "keep_from": 120, "why": 300}
MORE = (
    "allowed_by",
    "notice",
    "agree_at",
    "withdraw_at",
    "nowhere",
    "longer",
    "longer_keep",
    "hold",
    "decides",
    "exempt",
    "lawful",
    "apart",
)
_PLAIN = ("name", "purpose", "basis", "clause", "basis_note", "owner_id")
_KEEP = ("keep_n", "keep_unit", "keep_from", "keep_words")


# ---------------------------------------------------------------- a period: a number, a unit and a start
_START = re.compile(r"\s*(?:after|from|since|counted from|starting (?:with|from))\s+(.+)", re.I | re.S)
_SAID = re.compile(r"(?:kept |keep |stored )?(?:for )?(\d{1,4})\s*[- ]?\s*(day|week|month|year)s?\b(.*)", re.I | re.S)


def period(words: str | None) -> dict:
    """{"n", "unit", "start", "words"} of a period as somebody wrote it. "3 years after the last order" is 3, year, "the last
    order". Where the text does not say the start, the start stays empty and the page asks. A text that is not one number and
    one unit, or that says more than we understand, stays as words: nobody makes a number of it."""
    t = " ".join(str(words or "").split())
    out: dict[str, Any] = {"n": None, "unit": "", "start": "", "words": ""}
    if declared.is_nothing(t):
        return out
    m = _SAID.fullmatch(t.rstrip("."))
    rest = m[3] if m else ""
    start = _START.fullmatch(rest) if rest.strip() else None
    if not m or not declared.period_days(t) or (rest.strip() and not start):
        return {**out, "words": t}
    return {**out, "n": int(m[1]), "unit": m[2].lower(), "start": start[1].strip() if start else ""}


def said(keep: dict) -> str:
    """A period in words: "3 years after the last order"."""
    if not keep.get("n"):
        return str(keep.get("words") or "")
    n, unit = int(keep["n"]), str(keep["unit"])
    return f"{n} {unit if n == 1 else UNITS[unit]}" + (f" after {keep['start']}" if keep.get("start") else "")


def _keep_of(row) -> dict:
    return {"n": row["keep_n"], "unit": row["keep_unit"] or "", "start": row["keep_from"] or "", "words": row["keep_words"] or ""}  # fmt: skip


def _keep_columns(keep: dict | None) -> dict:
    k = keep or {}
    n = int(k["n"]) if k.get("n") else None
    words = "" if n else str(k.get("words") or "")
    unit = (k.get("unit") or "") if n or k.get("unit") == OPEN else ""
    return dict(zip(_KEEP, (n, unit, str(k.get("start") or ""), words), strict=True))


# ---------------------------------------------------------------- a reason to keep the data longer, for that reason only
HOLDS = {"order": "An order of a court or an authority", "claim": "A legal claim"}


def held(hold: dict | None, today: date | None = None) -> str:
    """ "now", "later", "over" or "" of a legal hold {"why", "since", "until", "who"}. Without an end it goes on."""
    if not hold or hold.get("why") not in HOLDS:
        return ""
    now = (today or date.today()).isoformat()
    if hold.get("until") and hold["until"] < now:
        return "over"
    return "later" if hold.get("since") and hold["since"] > now else "now"


def hold_said(hold: dict | None) -> str:
    """ "A legal claim, since 3 March 2026, until 3 March 2028, Head of legal" """
    if not hold or hold.get("why") not in HOLDS:
        return ""
    when = [f"{k} {dates.day(hold[k])}" for k in ("since", "until") if hold.get(k)]
    return ", ".join([HOLDS[hold["why"]], *when, *([hold["who"]] if hold.get("who") else [])])


# ---------------------------------------------------------------- reading
def _content(a, data, vendors, systems) -> dict:
    """An activity as one value: what a form shows, what the history keeps and what the mark is made of."""
    more = records.load(a["more"], {})
    out: dict[str, Any] = {k: a[k] or "" for k in _PLAIN}
    out |= {"people": records.load(a["people"], []), "keep": _keep_of(a), "nobody": bool(a["nobody"])}
    out["data"] = [
        {
            "category": d["category"],
            "keep": k if any((k := _keep_of(d)).values()) else None,  # None: the period of the activity
            "why": d["why"] or "",
            "collected_at": d["collected_at"] or "",
            "shared_words": d["shared_words"] or "",
            "old_id": d["old_id"] or "",
        }
        for d in data
    ]
    out["vendors"] = [{"id": v["vendor_id"], "gets": records.load(v["gets"], [])} for v in vendors]
    out["systems"] = [s["source_id"] for s in systems]
    out["data"].sort(key=lambda d: d["category"])  # the order says nothing: another order is no change
    out["vendors"].sort(key=lambda v: v["id"])
    out["systems"].sort()
    return out | {k: more[k] for k in MORE if more.get(k)}


def _read(conn, org_id: str, aid: str = "") -> list[dict]:
    """Every activity of the organisation, or one, inside storage.together()."""
    one, args = (" AND id=?", (org_id, aid)) if aid else ("", (org_id,))
    rows = conn.execute(
        f"SELECT * FROM activities WHERE org_id=?{one} ORDER BY name COLLATE NOCASE, id", args
    ).fetchall()
    one = " AND activity_id=?" if aid else ""
    of: dict[str, dict[str, list]] = {}
    for table in ("activity_data", "activity_vendors", "activity_systems"):
        for r in conn.execute(f"SELECT * FROM {table} WHERE org_id=?{one} ORDER BY rowid", args).fetchall():
            of.setdefault(r["activity_id"], {}).setdefault(table, []).append(r)
    out = []
    for a in rows:
        part = of.get(a["id"], {})
        body = _content(*(a, *(part.get(t, []) for t in ("activity_data", "activity_vendors", "activity_systems"))))
        about = {k: a[k] for k in ("id", "came_from", "looked_at", "made_at", "updated_by", "updated_at")}
        out.append({**body, **about, "mark": records.mark(body)})
    return out


def every(org_id: str = "default") -> list[dict]:
    """The activities of the organisation by name."""
    with storage.together() as conn:
        return _read(conn, org_id)


def one(aid: str, org_id: str = "default") -> dict | None:
    with storage.together() as conn:
        return next(iter(_read(conn, org_id, aid)), None)


def title(a: dict) -> str:
    """What a list shows for an activity: its name. One without a name, from an older file, is shown by its purpose."""
    return a["name"] or a["purpose"] or "No name yet"


def missing(a: dict) -> list[str]:
    """What is still to be said about an activity, in the order of the form. Empty: complete."""
    open_shares = [d for d in a["data"] if d["shared_words"]]
    has = {
        "name": not declared.is_nothing(a["name"]),
        "purpose": not declared.is_nothing(a["purpose"]),
        "people": bool(a["people"]),
        "data": bool(a["data"]),
        "basis": bool(a["basis"]),
        "keep": bool(a["keep"]["n"] or a["data"]) and all((d["keep"] or a["keep"])["n"] for d in a["data"]),
        "others": (a["nobody"] or bool(a["vendors"])) and not open_shares,
    }
    return [words for k, words in ASKED.items() if not has[k]]


def by_consent(a: dict) -> bool:
    """The reason is that people agreed (section 6)."""
    return a["basis"] == register.BASES[0]


def to_explain(a: dict, own=()) -> list[str]:
    """The delicate types of data of an activity without a sentence on why they are needed (section 6(1)). own: the types
    that the organisation added."""
    return [d["category"] for d in a["data"] if delicate(d["category"], own) and declared.is_nothing(d["why"])]


def delicate(category: str, own=()) -> bool:
    """A type with stricter rules for how it is stored: a number of the Government, health, money, caste, religion."""
    from . import protection

    if mine := next((t for t in own if t["key"] == category), None):
        return bool(mine.get("sensitive"))
    return category in protection.types() and protection.default_tier(category) != protection.TIERS[0]


# ---------------------------------------------------------------- does a scan say something else?
def seen(sources: list[dict]) -> list[dict]:
    """What the last scan of each system found: [{"id", "name", "kind", "types": {type: [where]}, "services": {name: where}}].
    Types of data and names of services only."""
    from . import activity_form, issues, steps

    out, known = [], activity_form.labels(storage.custom_types(sources[0]["org_id"])) if sources else {}
    for s in steps.systems(sources):
        x = (issues.of_scan(s["last"]) if s["last"] else None) or {}
        types: dict[str, list] = {}
        for k, at in (x.get("types") or {}).items():
            for c in k.split("|"):
                if c in known:
                    types.setdefault(c, []).extend(at if isinstance(at, list) else [])
        out.append(
            {"id": s["id"], "name": s["name"], "kind": s["kind"], "types": types, "services": x.get("services") or {}}
        )
    return out


def against(a: dict, systems: list[dict], others: list[dict], put_aside=()) -> list[dict]:
    """Where a scan of its own systems says something else than an activity: [{"key", "about": data | people | service, "what",
    "where"}]. Data that another activity of the same system holds is no contradiction, and neither is what a person said is
    no part of this one (a["apart"]). systems: seen(); others: every activity; put_aside: services that are no vendors."""
    mine = [s for s in systems if s["id"] in a["systems"]]
    here, apart, out = {d["category"] for d in a["data"]}, a.get("apart") or {}, []
    elsewhere = {
        (s, d["category"]) for o in others if o.get("id") != a.get("id") for s in o["systems"] for d in o["data"]
    }
    found: dict[str, list[str]] = {}
    for s in mine:
        for c in s["types"]:
            if c not in here and c not in apart and (s["id"], c) not in elsewhere:
                found.setdefault(c, []).append(s["name"])
    out += [{"key": c, "about": "data", "what": c, "where": " and ".join(at)} for c, at in found.items()]
    young = [s["name"] for s in mine if "CHILD" in s["types"]]
    if young and "people" not in apart and not {"children", "guardian"} & set(a["people"]):
        out.append({"key": "people", "about": "people", "what": "", "where": " and ".join(young)})
    if a["nobody"]:
        for name, at in vendors.services(mine).items():
            if f"service:{name}" not in apart and name not in put_aside:
                where = " and ".join(x["name"] for x in at)
                out.append({"key": f"service:{name}", "about": "service", "what": name, "where": where})
    return out


# ---------------------------------------------------------------- what every check reads
def rows(old: list[dict], org_id: str = "default") -> list[dict]:
    """The register in the shape of the older entries: those that wait for a person, and the confirmed activities with one
    line for each type of data. old: every older entry."""
    with storage.together() as conn:
        gone = _moved(conn, org_id)
        now = _read(conn, org_id)
        there = {r["id"] for r in conn.execute("SELECT id FROM sources WHERE org_id=?", (org_id,)).fetchall()}
        names = (
            {v["id"]: v["name"] for v in [*vendors._read(conn, org_id), *vendors._waiting(conn, org_id)]} if now else {}
        )
    if not gone and not now:
        return old
    out = [r for r in old if r["id"] not in gone] + [x for a in now for x in as_entries(a, names, org_id, there)]
    return sorted(out, key=lambda r: (r["category"], _nocase(r["purpose"] or ""), r["id"]))


def _nocase(t: str) -> str:
    """The order of COLLATE NOCASE: only the letters A to Z are the same in both sizes."""
    return re.sub(r"[A-Z]", lambda m: m[0].lower(), t)


def as_entries(a: dict, named: dict[str, str], org_id: str = "default", there: set[str] | None = None) -> list[dict]:
    """One line for each type of data of an activity. named: {ID of a vendor: its name}. there: the systems that are still
    connected; an activity whose systems are all gone does not say any more where it happens."""
    out = []
    about = {
        "activity": a["id"],
        "activity_name": title(a),
        "systems": [s for s in a["systems"] if there is None or s in there],
        "nowhere": bool(a.get("nowhere")),
        "law": a.get("longer") or "",
        "law_keep": said(a.get("longer_keep") or {}),
        "hold": a.get("hold") or {},
    }
    for d in a["data"]:
        who = [
            named[v["id"]] for v in a["vendors"] if v["id"] in named and (not v["gets"] or d["category"] in v["gets"])
        ]
        out.append(
            {
                "id": d["old_id"] or f"{a['id']}-{d['category']}",
                "org_id": org_id,
                "category": d["category"],
                "purpose": a["purpose"] or a["name"],
                "basis": a["basis"],
                "basis_note": a["basis_note"],
                "retention": said(d["keep"] or a["keep"]),
                "shared_with": ", ".join([*who, *([d["shared_words"]] if d["shared_words"] else [])]),
                "collected_at": d["collected_at"],
                "updated_by": a["updated_by"],
                "updated_at": a["updated_at"],
                **about,
            }
        )
    return out


# ---------------------------------------------------------------- saving
def _write(conn, org_id: str, aid: str, body: dict, about: dict, actor: str, now: float) -> None:
    who = {"updated_by": actor, "updated_at": now}
    records.write(
        conn,
        "activities",
        {
            "id": aid,
            "org_id": org_id,
            **{k: str(body.get(k) or "") for k in _PLAIN},
            "people": records.text(body.get("people") or []),
            **_keep_columns(body.get("keep")),
            "nobody": int(bool(body.get("nobody"))),
            "more": records.text({k: body[k] for k in MORE if body.get(k)}),
            **about,
            **who,
        },
    )
    for table in ("activity_data", "activity_vendors", "activity_systems"):
        conn.execute(f"DELETE FROM {table} WHERE org_id=? AND activity_id=?", (org_id, aid))
    at = {"org_id": org_id, "activity_id": aid}
    for d in body.get("data") or []:
        rest = {k: str(d.get(k) or "") for k in ("why", "collected_at", "shared_words", "old_id")}
        records.write(
            conn, "activity_data", {**at, "category": d["category"], **_keep_columns(d.get("keep")), **rest, **who}
        )
    for v in body.get("vendors") or []:
        records.write(
            conn, "activity_vendors", {**at, "vendor_id": v["id"], "gets": records.text(v.get("gets") or []), **who}
        )
    for s in dict.fromkeys(body.get("systems") or []):
        records.write(conn, "activity_systems", {**at, "source_id": s, **who})


def put(conn, body: dict, actor: str, org_id: str = "default", aid: str = "", came_from="") -> str:
    """Save one activity inside storage.together() and return its ID. A save that changes nothing leaves no trace."""
    was = next(iter(_read(conn, org_id, aid)), None) if aid else None
    if aid and not was:
        raise storage.NotYours(aid)
    links = list(body.get("vendors") or [])
    for v in body.get("new_vendors") or []:  # a name that the person gave here: the rest of it is asked on its own page
        links.append({"id": vendors.put(conn, vendors.named(v["name"]), actor, org_id), "gets": v.get("gets") or []})
    body = {**body, "vendors": links}
    body["apart"] = {k: v or {"by": actor, "at": time.time()} for k, v in (body.get("apart") or {}).items()}
    now = time.time()
    about = {
        "came_from": was["came_from"] if was else came_from,
        "looked_at": now,
        "made_at": was["made_at"] if was else now,
    }
    aid = aid or uuid.uuid4().hex[:12]
    _write(conn, org_id, aid, body, about, actor, now)
    (new,) = _read(conn, org_id, aid)
    if not was or was["mark"] != new["mark"]:
        records.changed(conn, "activity", aid, was and said_only(was), said_only(new), actor, org_id)
    return aid


NOT_SAID = ("id", "mark", "came_from", "looked_at", "made_at", "updated_by", "updated_at")


def said_only(a: dict) -> dict:
    """What a person said, without the ID and the times of the row. The mark is made of this."""
    return {k: v for k, v in a.items() if k not in NOT_SAID}


def save(body: dict, actor: str, org_id: str = "default", aid: str = "", seen: str | None = None) -> str:
    """seen: the mark of what the person had on the page; storage.Changed when it is something else by now."""
    with storage.together() as conn:
        if aid and seen is not None and (now := next(iter(_read(conn, org_id, aid)), None)) and now["mark"] != seen:
            raise storage.Changed(aid)
        return put(conn, body, actor, org_id, aid)


def drop(conn, aid: str, actor: str, org_id: str = "default") -> None:
    """Delete an activity inside storage.together(). Its last version stays in the history. The older entries it was made of
    stay readable and do not count again: whoever wants them back takes the confirmation back."""
    was = next(iter(_read(conn, org_id, aid)), None)
    if not was:
        raise storage.NotYours(aid)
    conn.execute("DELETE FROM activities WHERE org_id=? AND id=?", (org_id, aid))
    for table in ("activity_data", "activity_vendors", "activity_systems"):
        conn.execute(f"DELETE FROM {table} WHERE org_id=? AND activity_id=?", (org_id, aid))
    records.changed(conn, "activity", aid, said_only(was), None, actor, org_id)


def delete(aid: str, actor: str, org_id: str = "default") -> None:
    with storage.together() as conn:
        drop(conn, aid, actor, org_id)


# ---------------------------------------------------------------- older entries become activities
def _moved(conn, org_id: str) -> dict[str, dict]:
    found = conn.execute("SELECT * FROM register_moved WHERE org_id=?", (org_id,)).fetchall()
    return {r["entry_id"]: dict(r) for r in found}


def moved(org_id: str = "default") -> dict[str, dict]:
    """{ID of an older entry: the activity it was put into, by whom and when}."""
    with storage.together() as conn:
        return _moved(conn, org_id)


def waiting(org_id: str = "default") -> list[dict]:
    """The older entries that nobody has confirmed yet."""
    gone = moved(org_id)
    return [r for r in storage.register_rows(org_id, old=True) if r["id"] not in gone]


def proposals(old: list[dict]) -> list[dict]:
    """What the older entries would be as activities: entries with the same purpose and the same legal basis are one. An
    entry without a purpose stays alone, because nothing says what it belongs to. Nothing is saved, and nothing counts.

    Each: {"ids": the older entries, "old": these entries, and the activity itself as activities.one gives it}."""
    groups: list[tuple[tuple, list[dict]]] = []
    for r in old:
        why, note = register.plain(r.get("purpose")), register.plain(register.basis_explained(r))
        key = (why, r.get("basis") or "", note)
        fits = lambda g: g[0] == key and all(x["category"] != r["category"] for x in g[1])  # noqa: B023, E731
        group = None if declared.is_nothing(why) else next((g for g in groups if fits(g)), None)
        if group:
            group[1].append(r)
        else:
            groups.append((key, [r]))
    return [proposal(rows_) for _, rows_ in groups]


def proposal(old: list[dict]) -> dict:
    """One activity made of these older entries, for a person to look at. Joining two proposals is this with all their
    entries; splitting one is this with some of them. Where the entries differ, the first purpose and no basis is taken."""
    words = Counter(str(r.get("retention") or "").strip() for r in old if not declared.is_nothing(r.get("retention")))
    usual = words.most_common(1)[0][0] if words else ""
    texts = [str(r.get("purpose") or "").strip() for r in old]
    why = next(
        (t for t in texts if not declared.is_nothing(t)), texts[0]
    )  # "tbd" stays as it was written, and is missing
    bases = {(r.get("basis") or "", register.basis_explained(r)) for r in old}
    basis, note = next(iter(bases)) if len(bases) == 1 else ("", "")
    data: dict[str, dict] = {}
    for r in old:
        own = str(r.get("retention") or "").strip()
        item = {
            "category": r["category"],
            "keep": None
            if own == usual or not usual
            else period(own)
            if not declared.is_nothing(own)
            else {**period(""), "unit": OPEN},  # fmt: skip
            "why": "",
            "collected_at": str(r.get("collected_at") or "").strip(),
            "shared_words": "" if declared.is_nothing(r.get("shared_with")) else str(r["shared_with"]).strip(),
            "old_id": r["id"],
        }
        if r["category"] in data:  # two entries of one type were joined: both are named, the first one counts
            first = data[r["category"]]
            both = [first["shared_words"], item["shared_words"]]
            first["shared_words"] = ", ".join(dict.fromkeys(x for x in both if x))
        else:
            data[r["category"]] = item
    return {
        "ids": [r["id"] for r in old],
        "old": old,
        "name": "",  # nobody but a person names it
        "purpose": why,
        "people": [],
        "basis": basis,
        "clause": "",
        "basis_note": note,
        "owner_id": "",
        "keep": period(usual),
        "nobody": False,
        "data": list(data.values()),
        "vendors": [],
        "systems": [],
        "differ": len(bases) > 1,
    }


def confirm(ids: list[str], body: dict, actor: str, org_id: str = "default") -> str:
    """A person looked at a proposal. From now on the activity counts, and the older entries behind it do not. ids: the
    entries the person kept in it; storage.Changed when one of them is gone or was confirmed meanwhile."""
    with storage.together() as conn:
        there = {r["id"] for r in storage.as_it_stands(conn, "data_register", org_id)} - set(_moved(conn, org_id))
        if not ids or not set(ids) <= there:
            raise storage.Changed("register")
        aid = put(conn, body, actor, org_id, came_from="older")
        for rid in ids:
            line = {"org_id": org_id, "entry_id": rid, "activity_id": aid, "moved_by": actor, "moved_at": time.time()}
            records.write(conn, "register_moved", line)
        _demo(conn, ids, aid, body, actor, org_id)
        return aid


def _demo(conn, ids: list[str], aid: str, body: dict, actor: str, org_id: str) -> None:
    """An activity made only of demo entries is demo data as well, so "Remove demo data" finds it. When the person wrote
    something of their own into it, it counts as changed, and the page asks before it goes."""
    from . import demo_data

    loads = {x["item"] for x in storage.demo_loads(conn, org_id) if x["kind"] == "register" and x["loaded"]}
    if set(ids) <= loads:
        old = [r for r in storage.as_it_stands(conn, "data_register", org_id) if r["id"] in set(ids)]
        demo_data.remember(conn, "activity", aid, _only_old(proposal(old)), actor, org_id)


def _only_old(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in ("ids", "old", "differ")}


def take_back(aid: str, actor: str, org_id: str = "default") -> int:
    """Undo a confirmation: the activity goes, and its older entries wait and count again. Returns how many."""
    with storage.together() as conn:
        ids = [k for k, m in _moved(conn, org_id).items() if m["activity_id"] == aid]
        drop(conn, aid, actor, org_id)
        conn.execute("DELETE FROM register_moved WHERE org_id=? AND activity_id=?", (org_id, aid))
        return len(ids)


# ---------------------------------------------------------------- the organisation's own types of data
def rename_type(conn, was: str, now: str, actor: str, org_id: str = "default") -> None:
    """An own type was removed but its entries stay as text, or it came back: the activities follow, like the entries."""
    for a in _read(conn, org_id):
        if any(d["category"].lower() == was.lower() for d in a["data"]):
            swap = lambda c: now if c.lower() == was.lower() else c  # noqa: E731
            data = [{**d, "category": swap(d["category"])} for d in a["data"]]
            vendors = [{**v, "gets": [swap(c) for c in v["gets"]]} for v in a["vendors"]]
            put(conn, {**a, "data": data, "vendors": vendors}, actor, org_id, a["id"])


def without_type(conn, key: str, actor: str, org_id: str = "default") -> None:
    """An own type was removed with its entries."""
    for a in _read(conn, org_id):
        if any(d["category"] == key for d in a["data"]):
            left = [d for d in a["data"] if d["category"] != key]
            put(conn, {**a, "data": left}, actor, org_id, a["id"])


def is_text(category: str) -> bool:
    """A type that is kept only as a name: no scan looks for it."""
    return category.startswith(TEXT) and not category.startswith(CUSTOM)
