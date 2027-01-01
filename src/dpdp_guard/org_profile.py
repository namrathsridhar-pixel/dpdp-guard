"""The organisation profile: every fact about the organisation is asked once, here (SPEC 4, A2; FORMS.md section 1).

The duties (assurance.py) and the checks of our own answers (policy.py) read these facts and no others. Until somebody saves
the profile, it is made from the two older forms: where both said the same, or only one said something, that answer moves by
itself. Where they said different things nothing is chosen: the fact stays open, and the page shows both answers.

Whether vendors handle data is not asked here. The vendor list says it, and until it does, both duties apply."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from . import ownwords, rulepack

YES, NO, UNSURE = "yes", "no", "unsure"
YN = {YES: "Yes", NO: "No", UNSURE: "I do not know"}
SAID = {"Yes": YES, "No": NO, "Not sure": UNSURE}  # the words of the questionnaire
SAYS = {YES: "Yes", NO: "No", UNSURE: "Not sure", "": ""}
PEOPLE = {
    "customers": "Customers or users",
    "employees": "Employees",
    "applicants": "Job applicants",
    "contacts": "Business contacts",
    "children": "Children under 18",
    "guardian": "People with a lawful guardian",
    "others": "Others",
}
USERS = {
    "under_50_lakh": "Under 50 lakh",
    "50_lakh_to_2_crore": "50 lakh or more, under 2 crore",
    "over_2_crore": "2 crore or more",  # the Third Schedule says "not less than two crore": exactly two crore counts
    UNSURE: "I do not know",
}
BODY = {
    NO: "No",
    "state": "Yes, a Government body",
    "notified": "Yes, a start-up named under section 17(3)",
    UNSURE: "I do not know",
}
LARGE = {
    "shop": "over_2_crore",
    "social": "over_2_crore",
    "games": "50_lakh_to_2_crore",
}  # Third Schedule: from how many
CLASS = {"shop": "ecommerce", "social": "social_media", "games": "online_gaming"}  # their names in applicability.yaml
OLD_SECTOR = {
    "childcare_or_transport": "childcare",
    "ecommerce": "shop",
    "online_gaming": "games",
    "social_media": "social",
    "banking_fintech": "banking",
    "securities": "other",
}

# id, question, the law, kind, more: {answer: [follow-up fields]}. "special" questions stand under one line on the page.
QUESTIONS: list[dict[str, Any]] = [
    {"id": "name", "text": "What is the name of your organisation?", "ref": "", "kind": "text"},
    {"id": "sectors", "text": "What kind of organisation is it?", "ref": "Third and Fourth Schedules", "kind": "many",
     "help": "One or more. If you only sell on somebody else's marketplace, you are not an online shop here."},
    {"id": "people", "text": "Whose personal data do you hold?", "ref": "s.9, Rule 10, Rule 11", "kind": "many",
     "options": PEOPLE, "help": "One or more."},
    {"id": "users", "text": "How many registered users do you have in India?", "ref": "Rule 8, Third Schedule", "kind": "one",
     "options": USERS, "more": {"users_on": ("date", "Counted on")}},
    {"id": "abroad", "text": "Is personal data stored or opened outside India, by you or by a vendor?", "ref": "s.16, Rule 15",
     "kind": "one", "options": YN, "more": {"countries": ("text", "Which countries")}, "when": YES},
    {"id": "sdf", "text": "Has the Government named you a Significant Data Fiduciary?", "ref": "s.10, Rule 13", "kind": "one",
     "options": YN, "more": {"sdf_on": ("date", "Named on")}, "when": YES},
    {"id": "body", "text": "Are you a Government body, or a start-up named under section 17(3)?", "ref": "s.17(3), s.17(4)",
     "kind": "one", "options": BODY, "more": {"body_ref": ("text", "Which notification or law")}, "when": ("state", "notified")},
    {"id": "benefits", "text": "Do you give out a benefit, licence or certificate of the State, or do it for a Government body?",
     "ref": "s.7(b), Rule 5", "kind": "one", "options": YN},
    {"id": "is_manager", "text": "Are you a registered Consent Manager yourself?", "ref": "s.6(9), Rule 4", "kind": "one",
     "options": YN, "special": True, "note": {YES: "The duties of a Consent Manager are not covered here."}},
    {"id": "manager", "text": "Can people give you their consent through a Consent Manager?", "ref": "s.6(7)-(9), Rule 4",
     "kind": "one", "options": YN, "special": True, "more": {"manager_name": ("text", "Which one")}, "when": YES},
    {"id": "exempt", "text": "Is some of your work exempt: court cases, preventing crime, mergers, loan default, research?",
     "ref": "s.17(1), s.17(2)(b)", "kind": "one", "options": YN, "special": True,
     "more": {"exempt_what": ("text", "Which work")}, "when": YES,
     "note": {YES: "An exemption counts for one activity, never for the whole organisation. Security always applies."}},
]  # fmt: skip
BY_ID = {q["id"]: q for q in QUESTIONS}
WHERE = {"setup": "Organisation profile, old form", "policy": "Questionnaire"}


# ---------------------------------------------------------------- the older answers
def _agreed(said: list[tuple[str, str]]) -> tuple[str, bool]:
    """(answer, whether two answers differ) of [(where, answer)]. "Not sure" gives way to somebody who knew."""
    known = {a for _, a in said if a not in ("", UNSURE)}
    if len(known) > 1:
        return "", True
    return (known.pop() if known else UNSURE if any(a == UNSURE for _, a in said) else ""), False


def moved(setup: Mapping[str, Any], sections: Mapping[str, Any]) -> dict:
    """The profile as the two older forms tell it. setup: storage.get_profile(); sections: the questionnaire. "open":
    {fact: "" or "unsure"} for people that nobody has settled; "ask": the facts with two different answers."""
    old = {k: str(v.get("value") or "") for k, v in setup.items()}
    part = lambda key: v if isinstance(v := sections.get(key), dict) else {}
    org, kids, sdf, terms = (part(k) for k in ("organisation", "children", "sdf", "vendor_terms"))
    meta = sections.get("_meta") or {}
    out: dict[str, Any] = {"ask": []}

    def fact(name, first, second, section, words=None):
        """first: what the old form said, second: what the questionnaire said, both in the words of this module."""
        value, differ = _agreed([("setup", first[1]), ("policy", second)])
        if differ:
            label = lambda v: (words or YN).get(v, v)
            a, b = setup.get(first[0]) or {}, meta.get(section) or {}
            out["ask"].append(
                {
                    "fact": name,
                    "said": [
                        {"where": WHERE["setup"], "what": label(first[1]), "by": a.get("updated_by"), "at": a.get("updated_at")},
                        {"where": WHERE["policy"], "what": label(second), "by": b.get("by"), "at": b.get("at")},
                    ],
                }
            )  # fmt: skip
        return value

    yn = lambda key: (key, v if (v := old.get(key, "")) in (YES, NO) else "")
    out["sdf"] = fact("sdf", yn("sdf"), SAID.get(sdf.get("status"), ""), "sdf")
    out["sdf_on"] = sdf.get("notified_on") or ""
    out["manager"] = fact("manager", yn("consent_manager"), SAID.get(org.get("consent_manager"), ""), "organisation")
    out["benefits"] = fact("benefits", yn("state_benefits"), SAID.get(org.get("state_benefits"), ""), "organisation")
    out["exempt"] = YES if YES in (old.get("exemptions"), old.get("research_only")) else yn("exemptions")[1]

    body = {"State": "state", "Notified": "notified", "No": NO}.get(org.get("special_class"), "")
    state = old.get("state_or_notified", "")
    # "Yes" in the old form does not say which of the two: with a "No" beside it they differ, alone it stays open
    out["body"] = fact(
        "body", ("state_or_notified", state if state == NO or body == NO else ""), body, "organisation", BODY
    )

    ticked = org.get("principals") or []
    people = [k for k, v in PEOPLE.items() if v in ticked]
    if ownwords.OTHER in ticked or org.get("principals_other"):
        people.append("others")
    settled = {}
    for name, key, asked, tick in (
        ("children", "children", kids.get("processes_children"), "Children (under 18)"),
        ("guardian", "disability_guardian", kids.get("disability"), "Persons with disability"),
    ):
        inside, differ = _agreed([("a", SAID.get(asked, "")), ("b", YES if tick in ticked else "")])
        if differ:  # the questionnaire contradicts itself
            out["ask"].append(
                {
                    "fact": name,
                    "said": [
                        {"where": "Questionnaire, Children and guardians", "what": asked, **_who(meta, "children")},
                        {"where": "Questionnaire, About your organisation", "what": f"“{tick}” is ticked", **_who(meta, "organisation")},
                    ],
                }
            )  # fmt: skip
            settled[name] = ""
        else:
            settled[name] = fact(name, yn(key), inside, "children")
    out["people"] = [k for k in PEOPLE if k in people or settled.get(k) == YES]
    out["open"] = {k: v for k, v in settled.items() if v not in (YES, NO)}

    chosen = list(org.get("sectors") or [])
    if org.get("health") == "Yes" and "health" not in chosen:
        chosen.append("health")
    was = OLD_SECTOR.get(old.get("sector", ""), old.get("sector", ""))
    if was and chosen and was not in chosen:
        names = {k: s["label"] for k, s in rulepack.load()["sectors"].items()}
        fact("sectors", ("sector", was), ", ".join(names.get(c, c) for c in chosen), "organisation", names)
        chosen = []
    out["sectors"] = chosen or ([was] if was else [])
    out["users"] = old.get("users_in_india", "")
    said, counted = SAID.get(org.get("third_schedule"), ""), large(out)
    if said in (YES, NO) and counted in (YES, NO) and said != counted:
        fact(
            "users",
            ("users_in_india", counted),
            said,
            "organisation",
            {YES: "A Third Schedule class", NO: "No Third Schedule class"},
        )
        out["users"] = ""
    elif not counted:
        out["third"] = said  # the old answer counts until the number of users is known

    abroad = [str(p.get("country")) for p in sections.get("processors") or [] if _outside(p)]
    out["abroad"] = fact("abroad", yn("transfers_abroad"), YES if abroad else "", "processors")
    if abroad:
        out["countries"] = ", ".join(dict.fromkeys(abroad))
    if (used := yn("processors")[1]) and not terms.get("uses_vendors") and not sections.get("processors"):
        out["vendors"] = used
    elif used and used != (YES if sections.get("processors") else SAID.get(terms.get("uses_vendors"), used)):
        fact(
            "vendors",
            ("processors", used),
            YES if sections.get("processors") else SAID[terms["uses_vendors"]],
            "vendor_terms",
        )
    known = any(v for k, v in out.items() if k not in ("open", "ask")) or out["ask"]
    settled_no = any(v == NO for v in settled.values())
    return {k: v for k, v in out.items() if v not in ("", [], {}, None)} | {"old": True} if known or settled_no else {}


def _who(meta, section):
    m = meta.get(section) or {}
    return {"by": m.get("by"), "at": m.get("at")}


def _outside(vendor: Mapping) -> bool:
    from . import policy

    return policy.in_india(vendor.get("country")) is False


def large(p: Mapping[str, Any]) -> str:
    """Whether the organisation is in a class of the Third Schedule: worked out from what it is and how many users it has."""
    classes = [s for s in p.get("sectors") or [] if s in LARGE]
    if not p.get("sectors"):
        return p.get("third") or ""
    if not classes:
        return NO
    if p.get("users") not in USERS or p["users"] == UNSURE:
        return p.get("third") or (UNSURE if p.get("users") == UNSURE else "")
    order = list(USERS)
    return YES if any(order.index(p["users"]) >= order.index(LARGE[c]) for c in classes) else NO


# ---------------------------------------------------------------- what the two engines read
def of(sections: Mapping[str, Any]) -> dict:
    """The profile inside what storage.policy_get() returns."""
    return sections.get("profile") or {}


def group(p: Mapping[str, Any], who: str) -> str:
    """Whether data of children, or of people with a guardian, is held: "yes", "no", "unsure" or "" (not answered)."""
    if who in (p.get("open") or {}):
        return p["open"][who]
    if who in (p.get("people") or []):
        return YES
    return NO if p.get("people") or p.get("old") else UNSURE if p.get("people_unsure") else ""


def vendors(sections: Mapping[str, Any]) -> str:
    """ "yes" as long as nobody said "We have no vendors". An empty list is not that answer."""
    if sections.get("processors"):
        return YES
    said, p = (sections.get("vendor_terms") or {}).get("uses_vendors"), of(sections)
    if any(a["fact"] == "vendors" for a in p.get("ask") or []):
        return YES
    return NO if said == "No" or (not said and p.get("vendors") == NO) else YES


def facts(sections: Mapping[str, Any]) -> dict[str, str]:
    """The answers that decide which duty applies, by the ids of rulepack/applicability.yaml. A fact that is not known is
    left out, and the duties that depend on it stay open."""
    p = of(sections)
    out, consent = {"processors": vendors(sections)}, sections.get("consent")
    # An activity of the data register says it, so it counts before the profile is saved too.
    research = isinstance(consent, dict) and consent.get("research") == "Yes"
    if not p:
        return out | {"research": YES} if research else out
    out["research"] = YES if research else NO
    # Who sets up an organisation here is under the Act. An exemption counts for one activity, not for the organisation.
    out |= {"in_scope": YES, "research_only": NO}
    out |= {"children": group(p, "children"), "disability_guardian": group(p, "guardian")}
    out |= {"sdf": p.get("sdf", ""), "consent_manager": p.get("manager", ""), "state_benefits": p.get("benefits", "")}
    out["transfers_abroad"] = YES if any(_outside(v) for v in sections.get("processors") or []) else p.get("abroad", "")
    third = large(p)
    if third == YES:
        one = next((s for s in p.get("sectors") or [] if s in LARGE and large({**p, "sectors": [s]}) == YES), "shop")
        out |= {"sector": CLASS[one], "users_in_india": "over_2_crore"}
    elif third == NO:
        out["sector"] = "other"
    elif classes := [s for s in p.get("sectors") or [] if s in LARGE]:
        out["sector"] = CLASS[classes[0]]
    return {k: v for k, v in out.items() if v in (YES, NO) or (k in ("sector", "users_in_india") and v)}


def into(sections: dict) -> dict:
    """The questionnaire with the facts of the profile at the places where its checks look for them."""
    p = of(sections)
    if not p:
        return sections
    part = lambda key: dict(v) if isinstance(v := sections.get(key), dict) else {}
    org, kids, sdf, terms = (part(k) for k in ("organisation", "children", "sdf", "vendor_terms"))
    if p.get("sectors"):
        org["sectors"] = p["sectors"]
    org["third_schedule"], org["state_benefits"] = SAYS[large(p)], SAYS[p.get("benefits", "")]
    org["consent_manager"] = SAYS[p.get("manager", "")]
    org["special_class"] = {"state": "State", "notified": "Notified", NO: "No"}.get(p.get("body", ""), "")
    answered = any(v not in (None, "", []) for k, v in kids.items() if k not in ("processes_children", "disability"))
    kids["processes_children"], kids["disability"] = SAYS[group(p, "children")], SAYS[group(p, "guardian")]
    if not answered:
        kids["untouched"] = True  # nobody has opened the topic yet: an open step, never a failure
    sdf["status"], sdf["notified_on"] = SAYS[p.get("sdf", "")], p.get("sdf_on", "")
    if not terms.get("uses_vendors") and p.get("vendors") == NO:
        terms["uses_vendors"] = "No"
    out = {**sections, "organisation": org, "children": kids, "sdf": sdf}
    return {**out, "vendor_terms": terms} if terms else out


# ---------------------------------------------------------------- the page
def asked(p: Mapping[str, Any]) -> list[dict]:
    """The questions for this organisation. The number of users is asked only of the three kinds that Rule 8 is about."""
    return [q for q in QUESTIONS if q["id"] != "users" or any(s in LARGE for s in p.get("sectors") or [])]


def answer(p: Mapping[str, Any], qid: str) -> str:
    """ "" (not answered), "unsure", or "known"."""
    if any(a["fact"] == qid for a in p.get("ask") or []):
        return ""
    if qid == "people":
        states = [group(p, k) for k in ("children", "guardian")]
        if p.get("people_unsure"):
            return UNSURE
        return "" if "" in states or not p.get("people") else UNSURE if UNSURE in states else "known"
    if qid == "sectors" and p.get("sectors_unsure"):
        return UNSURE
    v = p.get(qid)
    return "" if not v else UNSURE if v == UNSURE else "known"


def progress(p: Mapping[str, Any]) -> dict:
    """{asked, answered, unsure, done, may_scan}. "I do not know" is an answer for the first scan, and it leaves the step
    open."""
    qs = asked(p)
    said = [answer(p, q["id"]) for q in qs]
    unsure, blank = (
        [q for q, s in zip(qs, said, strict=True) if s == UNSURE],
        [q for q, s in zip(qs, said, strict=True) if not s],
    )
    vendor = any(a["fact"] == "vendors" for a in p.get("ask") or [])
    return {
        "asked": len(qs),
        "answered": len(qs) - len(blank) - len(unsure),
        "unsure": unsure,
        "blank": blank,
        "done": not blank and not unsure and not vendor,
        "may_scan": not blank,
    }


def read(form, now: Mapping[str, Any]) -> tuple[dict, dict[str, str]]:
    """(the profile that a person sent, {field: what to correct}). now: what counted until then."""
    get = lambda k: str(form.get(k) or "").strip()
    many = lambda k: form.getlist(k) if hasattr(form, "getlist") else form.get(k) or []
    p: dict[str, Any] = {}
    wrong: dict[str, str] = {}
    for q in QUESTIONS:
        qid = q["id"]
        if q["kind"] == "many":
            options = rulepack.load()["sectors"] if qid == "sectors" else q["options"]
            p[qid] = [v for v in options if v in many(qid)]
            if not p[qid] and UNSURE in many(qid):
                p[f"{qid}_unsure"] = True
        elif q["kind"] == "one":
            if (v := get(qid)) and v not in q["options"]:
                wrong[qid] = "Choose one of the answers"
            p[qid] = v
        else:
            p[qid] = get(qid)
            if fault := ownwords.text_fault(p[qid], 120, strict=False):
                wrong[qid] = fault
        when = q.get("when")
        for field, (kind, _) in (q.get("more") or {}).items():
            if when and p[qid] not in (when if isinstance(when, tuple) else (when,)):
                continue
            p[field] = get(field)
            if kind == "date" and p[field]:
                wrong |= _date_fault(field, p[field])
            elif fault := ownwords.text_fault(p[field], 160):
                wrong[field] = fault
    if not any(s in LARGE for s in p["sectors"]):
        p.pop("users", None), p.pop("users_on", None)
    # what stood open or in two versions about children and guardians is settled only by its own answer
    unsettled = {
        **(now.get("open") or {}),
        **{a["fact"]: "" for a in now.get("ask") or [] if a["fact"] in ("children", "guardian")},
    }
    p["open"] = {}
    for who in unsettled:
        if (v := get(f"settle_{who}")) == YES or who in p["people"]:
            p["people"] = [k for k in PEOPLE if k in p["people"] or k == who]
        elif v != NO:
            p["open"][who] = UNSURE if v == UNSURE else unsettled[who]
    if (v := get("settle_vendors")) in (YES, NO):
        p["vendors"] = v
    elif now.get("vendors"):
        p["vendors"] = now["vendors"]
    still = lambda f: (
        f in p["open"]
        if f in ("children", "guardian")
        else not p.get("vendors")
        if f == "vendors"
        else not p.get(f) and not p.get(f"{f}_unsure")
    )
    p["ask"] = [a for a in now.get("ask") or [] if still(a["fact"])]
    return {k: v for k, v in p.items() if v not in ("", [], {}, None)}, wrong


def _date_fault(field: str, text: str) -> dict[str, str]:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return {field: "Choose a date"}
    return {field: "Choose a date that is not in the future"} if day > date.today() else {}


def duties(sections: Mapping[str, Any]) -> dict:
    """What the answers mean for the duties: how many apply, which ones do not (with the clause), which ones are open."""
    from . import assurance

    said, pack = facts(sections), rulepack.load()
    why = {t["id"]: t for t in pack["applicability"]["triggers"]}
    asks = {"sector": "sectors", "users_in_india": "users", "children": "people", "disability_guardian": "people",
            "consent_manager": "manager", "state_benefits": "benefits", "transfers_abroad": "abroad"}  # fmt: skip
    applies, not_, open_ = 0, {}, {}
    for o in pack["obligations"]:
        a = assurance.applicability(o["id"], said)
        if a["state"] == "applies":
            applies += 1
        elif a["state"] == "not_applicable":
            t = why[a["trigger"]]
            not_.setdefault(t["id"], {"ref": t["ref"], "reason": t["reason"], "duties": []})["duties"].append(o)
        else:
            open_.setdefault(asks.get(a["missing"][0], a["missing"][0]), []).append(o)
    if not of(sections):  # nothing is answered yet
        open_ = {"": list(pack["obligations"])}
        applies, not_ = 0, {}
    groups = [{"question": BY_ID.get(k, {}).get("text", ""), "duties": v} for k, v in open_.items()]
    return {"all": len(pack["obligations"]), "applies": applies, "not": list(not_.values()), "open": groups}
