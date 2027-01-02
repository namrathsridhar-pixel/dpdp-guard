"""The form of one activity: what it offers to choose from, and what a person sent."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from . import activities, declared, org_profile, ownwords, register, vendors

USUAL = (
    "NAME",
    "EMAIL",
    "PHONE",
    "ADDRESS",
    "DOB",
    "GENDER",
    "BANK",
    "UPI",
    "PAN",
    "ISSUED_ID",
)  # most forms ask for these
NAMES = {  # the facts of an activity by their question in the Excel file, for its history
    **{"name": "What you do", "purpose": "Why you need it", "people": "Whose data", "data": "Which data"},
    **{"basis": "Why it is allowed", "keep": "How long", "own": "Another period", "vendors": "Who else gets it"},
    **{"systems": "Systems", "notice": "Notice", "agree_at": "Where people agree", "longer": "Longer because of a law"},
    **{"longer_keep": "How long the law asks for", "hold": "Legal hold"},
    **{
        "allowed_by": "Who checked that no law forbids it",
        "withdraw_at": "Where they can take it back",
        "decides": "What else it is used for",
    },
    **{"exempt": "Exemption for children's data", "owner_id": "Who looks after it"},
}
LONG = 3 * 365  # days: a longer period on consent alone is a question
DECIDES = {
    "decide": "To decide something about a person",
    "pass": "Passed on to somebody who decides on its own",
    "both": "Both",
    "no": "Neither",
}
MORE = (
    "systems",
    "allowed_by",
    "notice",
    "agree_at",
    "longer",
    "hold",
    "decides",
    "exempt",
    "owner_id",
    "looked_at",
)  # "More details: 3 of 10"
WHERE = 200  # characters of "where people agree" and "where they can take it back"


@lru_cache(maxsize=1)
def words() -> dict:
    return yaml.safe_load((Path(__file__).parent / "records.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- why it is allowed
def basis_key(a: dict) -> str:
    """The choice of the form for a basis as it is stored. An older basis that can be several clauses is "old:..."."""
    if not a["basis"]:
        return ""
    fits = [
        k
        for k, b in words()["basis"].items()
        if b["old"] == a["basis"] and (not a["clause"] or b["clause"] == a["clause"])
    ]
    return fits[0] if len(fits) == 1 else "old:" + a["basis"]


def basis_said(a: dict) -> dict:
    """{"text", "clause", "law"} of the basis of an activity, for a page. text "": nothing was chosen."""
    key = basis_key(a)
    if key.startswith("old:"):
        return {
            "text": a["basis"],
            "clause": "which clause is not said yet",
            "law": "s.7" if "7" in a["basis"] else "s.17(1)",
        }
    b = words()["basis"].get(key)
    return {"text": b["text"], "clause": b["clause"], "law": b["law"]} if b else {"text": "", "clause": "", "law": ""}


def basis_choices() -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list] = {}
    for k, b in words()["basis"].items():
        out.setdefault(b["group"], []).append((k, b["text"] + (f", {b['clause']}" if b["clause"] else "")))
    return out


# ---------------------------------------------------------------- typical activities of a sector
def typical(sectors: list[str]) -> list[dict]:
    """Typical activities of these sectors, as suggestions: [{"key", "name", "purpose", "people", "data"}]. The short
    general list when there is none of their own."""
    lists = words()["typical"]
    own = [s for s in sectors if s in lists] or ["general"]
    out: dict[str, dict] = {}
    for s in own:
        for n, a in enumerate(lists[s]):
            out.setdefault(a["name"], {"key": f"{s}-{n}", **a})
    return list(out.values())


def typical_of(sectors: list[str]) -> str:
    """ "an online shop": whose typical activities these are."""
    return words()["of"][next((s for s in sectors if s in words()["typical"]), "general")]


def empty(**given: Any) -> dict:
    """An activity that nobody has filled in yet."""
    none = {"name": "", "purpose": "", "people": [], "basis": "", "clause": "", "basis_note": "", "owner_id": ""}
    keep = activities.period("")
    return {**none, "keep": keep, "nobody": False, "data": [], "vendors": [], "systems": [], **given}


def from_typical(key: str) -> dict | None:
    """Name, purpose, people and data of a typical activity. Why it is allowed and how long stay empty: a person says it."""
    s, _, n = key.rpartition("-")
    found = words()["typical"].get(s) or []
    if not n.isdigit() or int(n) >= len(found):
        return None
    a = found[int(n)]
    return empty(name=a["name"], purpose=a["purpose"], people=list(a["people"]), data=[item(c) for c in a["data"]])


def told(a: dict, x: dict) -> dict[str, str]:
    """An activity in words, for its history. x: what the forms choose from."""
    from . import activity_file

    a = {**empty(), **a, "data": sorted(a.get("data") or [], key=lambda d: in_order([d["category"]]))}
    ids = {v["id"] for v in x["vendors"]}
    words_ = {NAMES[k]: t for k, t in zip(activity_file.HEADS, activity_file.cells(a, x), strict=True)}
    gone = sum(v["id"] not in ids for v in a["vendors"])
    if gone:
        words_[NAMES["vendors"]] = "; ".join(t for t in (words_[NAMES["vendors"]], "a vendor that was deleted") if t)
    words_["Why delicate data is needed"] = "; ".join(
        f"{register.name_of(d['category'], x['types'])}: {d['why']}" for d in a["data"] if d.get("why")
    )
    words_["Not part of it"] = "; ".join(apart_name(k, x["types"]) for k in a.get("apart") or {})
    return {k: v.replace("; ", ", ") for k, v in words_.items()}


def apart_name(key: str, types: dict[str, str]) -> str:
    return (
        "Children" if key == "people" else key.removeprefix("service:") if ":" in key else register.name_of(key, types)
    )


def asks_for_a_law(a: dict) -> bool:
    """A long period, and the only reason is that people agreed: then a law may be behind it. Only a question."""
    periods = [a["keep"], *(d["keep"] for d in a["data"] if d["keep"])]
    longest = max((declared.period_days(activities.said(k)) or 0 for k in periods), default=0)
    return a["basis"] == register.BASES[0] and longest > LONG and not a.get("longer")


def is_research(a: dict) -> bool:
    return a["basis"] == register.BASES[5]


def decides_in_research(a: dict) -> bool:
    """Research is exempt only while it makes no decision about a person (section 17(2)(b)). This entry says that it does."""
    return is_research(a) and a.get("decides") in ("decide", "both")


def item(category: str, **given: Any) -> dict:
    return {
        "category": category,
        "keep": None,
        "why": "",
        "collected_at": "",
        "shared_words": "",
        "old_id": "",
        **given,
    }


# ---------------------------------------------------------------- what a person sent
def _one(form, name: str) -> str:
    v = form.get(name)
    return " ".join(v.split()) if isinstance(v, str) else ""


def _keep(n: str, unit: str, start: str, words_: str = "") -> tuple[dict, str]:
    """(period, what is wrong with it)."""
    wrong = ownwords.text_fault(start, activities.SIZE["keep_from"], strict=False)
    start = "" if ownwords.holds_value(wrong) else start
    if not n:
        keep = {**activities.period(""), "start": start, "words": words_}
        return keep, wrong or ("Write the number, for example 3" if start and not words_ else "")
    if not n.isascii() or not n.isdigit() or not 1 <= int(n) <= 9999:
        return {**activities.period(""), "start": start}, "Write a whole number from 1 to 9999"
    return {"n": int(n), "unit": unit if unit in activities.UNITS else "year", "start": start, "words": ""}, wrong


def read(form, now: dict, known: dict) -> tuple[dict, dict[str, str]]:
    """(the activity as the person wants it, {field: what to correct}). now: the activity or the proposal that the page
    showed; what the form does not show is taken from it. known: {"types", "vendors", "systems", "notices", "people_ids"}."""
    wrong: dict[str, str] = {}

    def text(name: str, size: int, strict=False) -> str:
        v = _one(form, name)
        if v != " ".join(str(now.get(name) or "").split()) and (why := ownwords.text_fault(v, size, strict)):
            wrong[name] = why
            return "" if ownwords.holds_value(why) else v
        return v

    a = {**now, "name": text("name", activities.SIZE["name"]), "purpose": text("purpose", activities.SIZE["purpose"])}
    if not a["name"] and "name" not in wrong:
        wrong["name"] = "Write what you do, for example: Enrol learners"
    a["people"] = [p for p in org_profile.PEOPLE if p in form.getlist("people")]
    _basis(a, form, now, wrong)
    a["keep"], why = _keep(
        _one(form, "keep_n"), _one(form, "keep_unit"), _one(form, "keep_start"), now["keep"]["words"]
    )
    if why:
        wrong["keep"] = why
    a["data"] = _data(form, now, known["types"], wrong)
    _others(a, form, now, known, wrong)
    a["systems"] = [s for s in known["systems"] if s in form.getlist("systems")]
    a["nowhere"] = _one(form, "nowhere") == "1"
    if a["nowhere"] and a["systems"]:
        wrong["systems"] = "Choose the systems, or None of these, but not both"
    a["notice"] = n if (n := _one(form, "notice")) in known["notices"] else ""
    for k in ("agree_at", "withdraw_at"):
        a[k] = text(k, WHERE)
    a["allowed_by"] = text("allowed_by", activities.SIZE["keep_from"])
    a["longer"] = text("longer", activities.SIZE["why"])
    a["longer_keep"], why = _keep(_one(form, "law_n"), _one(form, "law_unit"), _one(form, "law_start"))
    if why or a["longer_keep"]["n"] and not a["longer"] and "longer" not in wrong:
        wrong["longer"] = why or "Write which law asks for it"
    a["longer_keep"] = a["longer_keep"] if a["longer_keep"]["n"] else {}
    _hold(a, form, now, wrong)
    a["decides"] = d if (d := _one(form, "decides")) in DECIDES else ""
    a["exempt"] = x if (x := _one(form, "exempt")) in words()["children"] else ""
    a["owner_id"] = o if (o := _one(form, "owner_id")) in known["people_ids"] else ""
    _apart(a, form, now)
    return a, wrong


def _hold(a: dict, form, now: dict, wrong: dict) -> None:
    """An order or a legal claim that keeps the data: since when, until when and who said it. An end nobody knows stays open."""
    a["hold"] = {}
    if (why := _one(form, "hold")) not in activities.HOLDS:
        return
    was, who = now.get("hold") or {}, _one(form, "hold_who")
    if who != (was.get("who") or "") and (fault := ownwords.text_fault(who, activities.SIZE["keep_from"])):
        wrong["hold"], who = fault, "" if ownwords.holds_value(fault) else who
    since, until = (_day(form, k, wrong) for k in ("hold_since", "hold_until"))
    if since and until and until < since:
        wrong["hold"] = "The end is before the start"
    a["hold"] = {k: v for k, v in {"why": why, "since": since, "until": until, "who": who}.items() if v}


def _day(form, name: str, wrong: dict) -> str:
    if not (v := _one(form, name)):
        return ""
    day = declared.read_date(v)
    if not day or not 1990 <= day.year <= 2100:
        wrong["hold"] = "Write a day, for example 3 March 2027"
        return ""
    return day.isoformat()


def _apart(a: dict, form, now: dict) -> None:
    """What a scan saw and the person says is no part of this activity. Who said it, and when, is added when it is saved."""
    said = dict(now.get("apart") or {})
    for k in [*form.getlist("apart"), *(["people"] if _one(form, "apart-people") == "1" else [])]:
        said.setdefault(str(k)[:130], {})
    here = {d["category"] for d in a["data"]} | set(form.getlist("apart-back"))
    here |= {"people"} if {"children", "guardian"} & set(a["people"]) else set()
    a["apart"] = {k: v for k, v in said.items() if k not in here and (a["nobody"] or not k.startswith("service:"))}


def _basis(a: dict, form, now: dict, wrong: dict) -> None:
    key = _one(form, "basis")
    if key == basis_key(now) and key:
        a["basis"], a["clause"], a["basis_note"] = now["basis"], now["clause"], now["basis_note"]
    elif b := words()["basis"].get(key):
        a["basis"], a["clause"], a["basis_note"] = b["old"], b["clause"], ""
    else:  # nothing chosen: the own words of an older entry stay, and keep the question open
        a["basis"], a["clause"], a["basis_note"] = "", "", now["basis_note"]
        if key:
            wrong["basis"] = "Choose a reason from the list"


def _data(form, now: dict, types: dict[str, str], wrong: dict) -> list[dict]:
    """The chosen types of data, each with what an older entry said about it, and with its own period where it has one."""
    had = {d["category"]: d for d in now["data"]}
    chosen = [c for c in form.getlist("data") if c in types or c in had]
    own: dict[str, dict] = {}
    part = lambda k, i: " ".join(v[i].split()) if i < len(v := form.getlist(k)) else ""
    for i, c in enumerate(form.getlist("own_cat")):
        if c not in chosen or not (part("own_n", i) or part("own_start", i)):
            continue
        before = (had.get(c) or {}).get("keep") or {}
        own[c], why = _keep(part("own_n", i), part("own_unit", i), part("own_start", i), before.get("words") or "")
        if why:
            wrong["own"] = f"{types.get(c, c)}: {why}"
    out = []
    for c in dict.fromkeys(chosen):
        before = had.get(c) or item(c)
        keep = own.get(c)
        if not keep and c in form.getlist("own_cat"):  # its line was left empty: what an older entry said stays open
            keep = before["keep"] if before["keep"] and not before["keep"]["n"] else None
        why = " ".join(v.split()) if isinstance(v := form.get(f"why-{c}"), str) else before["why"]
        if why != before["why"] and (fault := ownwords.text_fault(why, activities.SIZE["why"], strict=False)):
            wrong[f"why-{c}"], why = fault, "" if ownwords.holds_value(fault) else why
        out.append({**before, "keep": keep, "why": why})
    return out


def _others(a: dict, form, now: dict, known: dict, wrong: dict) -> None:
    """Who else gets the data: vendors of the list, or nobody. What an older entry said in words is settled here, one name
    at a time: an existing vendor, a new one, or not a vendor. a["new_vendors"]: the names to add when this is saved."""
    links = {v["id"]: v for v in now["vendors"]}
    picked = [v for v in form.getlist("vendors") if v in known["vendors"]]
    a["nobody"] = _one(form, "nobody") == "1"
    a["new_vendors"] = []

    def add(name: str, gets: list[str]) -> None:
        """A new name, or the vendor of the list that has exactly this name already."""
        same = lambda n: " ".join(n.lower().split()) == " ".join(name.lower().split())
        if vid := next((i for i, n in known["vendors"].items() if same(n)), ""):
            picked.append(vid)
            links.setdefault(vid, {"id": vid, "gets": gets})
        elif not any(same(v["name"]) for v in a["new_vendors"]):
            a["new_vendors"].append({"name": name, "gets": gets})

    if name := _one(form, "new_vendor"):
        if why := ownwords.text_fault(name, vendors.SIZE["name"], strict=False):
            wrong["new_vendor"] = why
        else:
            add(name, [])
    left: dict[str, list[str]] = {d["category"]: names_in(d["shared_words"]) for d in a["data"]}
    for i, name in enumerate(form.getlist("old_name")):
        said = (form.getlist("old_is") + [""] * 99)[i] if i < 99 else ""
        gets = [c for c, names in left.items() if name in names]
        if not gets or said == "":
            continue
        for c in gets:
            left[c] = [x for x in left[c] if x != name]
        every = len(gets) == len(a["data"])
        if said == "new":
            add(name[: vendors.SIZE["name"]], [] if every else gets)
        elif said in known["vendors"]:
            picked.append(said)
            links.setdefault(said, {"id": said, "gets": [] if every else gets})
    for d in a["data"]:
        d["shared_words"] = ", ".join(left[d["category"]])
    a["vendors"] = [links.get(v, {"id": v, "gets": []}) for v in dict.fromkeys(picked)]
    if a["nobody"] and (a["vendors"] or a["new_vendors"]):
        wrong["others"] = "Choose the vendors, or Nobody, but not both"


def names_in(words_: str) -> list[str]:
    """The names in an older "Shared with" text, as somebody separated them: "Parcel Co, CloudHost India"."""
    import re

    return list(dict.fromkeys(x for p in re.split(r"[,;\n]| and ", words_ or "") if (x := p.strip())))


def old_names(a: dict, among: list[dict]) -> list[dict]:
    """The names that an older entry gave and nobody settled yet: [{"name", "types", "is": ID of the vendor that the name
    means for certain, or ""}]."""
    out: dict[str, list[str]] = {}
    for d in a["data"]:
        for n in names_in(d["shared_words"]):
            out.setdefault(n, []).append(d["category"])
    return [{"name": n, "types": c, "is": (vendors.called(n, among) or {}).get("id", "")} for n, c in out.items()]


def filled(a: dict) -> int:
    """How many of the further details are filled in."""
    return sum(bool(a.get(k) or k == "systems" and a.get("nowhere")) for k in MORE)


def in_order(categories) -> list[str]:
    """Types of data as people list them: name, e-mail and phone before the rare ones."""
    place = {c: n for n, c in enumerate(USUAL)}
    return sorted(categories, key=lambda c: (place.get(c, len(USUAL)), c))


def split(types: dict, first) -> tuple[list[str], list[str]]:
    """(the types that stand first in a form, all others): those of `first`, then the usual ones."""
    near = list(dict.fromkeys([*in_order(first), *USUAL]))
    near = [c for c in near if c in types]
    return near, [c for c in types if c not in near]


def labels(custom=()) -> dict[str, str]:
    return {k: v for k, v, _ in register.options(custom)}
