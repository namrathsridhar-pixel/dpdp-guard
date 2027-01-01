"""Step 2, Record: the policies, as topics with facts (topics.py). One topic is open at a time."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import (
    activities,
    activity_form,
    auth,
    dates,
    issues,
    ownwords,
    policy,
    protection,
    records,
    rulepack,
    steps,
    storage,
    topics,
)
from .web.deps import need, org_of, organisation, page

router = APIRouter()
LIST = "/records/policies"
ASK = {  # what makes an older "Yes" a fact
    "date": "Add the date to prove it.",
    "doc": "Add the document to prove it.",
    "url": "Add the address of the page.",
    "number": "Add the number.",
    "system": "Say where.",
    "systems": "Say it for each system.",
    "way": "Say how.",
    "checks": "Say what it shows.",
    "one": "Say which one.",
}
SEEN = {  # what a scan sees, so that nobody is asked: the topic, the words, and the duties behind it
    "consent": ("A scan looks at how people agree and take it back on", ("website",), ("C1", "C3", "C5")),
    "security": ("A scan looks at encryption in", ("database", "repo", "files"), ("S1",)),
    "children": ("A scan looks for trackers on", ("website",), ("K3",)),
}


@router.get("/records/policies", response_class=HTMLResponse)
def topic_list(request: Request, topic: str = "", step: str = "", saved: str = ""):
    """The list of topics. step: the name of a part of the older questionnaire, from a saved link."""
    need(request, "register.view")
    if step:
        link = "/profile" if step == "organisation" else topics.place(step)[1] if step in policy.SECTIONS else LIST
        return RedirectResponse(link, status_code=303)
    return _show(request, topic if topic in topics.TOPIC else "", saved=saved == "1")


@router.post("/records/policies/{topic}")
async def topic_save(request: Request, topic: str):
    u = need(request, "register.edit")
    if topic not in topics.TOPIC:
        raise HTTPException(404, "There is no topic with this name")
    org, form = org_of(u), await request.form()
    sections, raw = policy.upgraded(storage.policy_get(org)), storage.policy_raw(org)
    now = topics.every(org).get(topic) or {"facts": {}, "mark": ""}
    fs, systems = topics.fields(topic, sections, org), storage.list_sources(org)
    given, typed, wrong = topics.read(fs, form, now["facts"], raw, systems)
    seen, tiers = str(form.get("seen") or ""), None
    if topic == "security" and "seen_tiers" in form:
        new = topics.read_tiers(form, raw, storage.custom_types(org))
        tiers = (new, str(form["seen_tiers"])) if new is not None else None
    if wrong:
        return _show(request, topic, typed, wrong, seen, status=400)
    try:
        topics.save(topic, given, u.get("name", "user"), org, seen, tiers)
    except storage.Changed:
        from .app import CHANGED

        return _show(request, topic, typed, {"": CHANGED}, seen, status=409)
    return RedirectResponse(f"{LIST}?topic={topic}&saved=1#t-{topic}", status_code=303)


# ---------------------------------------------------------------- what the page shows
def _show(request: Request, topic: str, typed=None, wrong=None, seen=None, saved=False, status=200) -> HTMLResponse:
    from .app import _demo_here, _demo_loaded

    u = need(request, "register.view")
    org = org_of(u)
    sections, raw = policy.upgraded(storage.policy_get(org)), storage.policy_raw(org)
    every = issues.every(org, u)
    duties = steps.duties(org, sections, every, organisation(request)["systems"])
    state = {d["id"]: d for d in duties}
    proven = {d["id"] for d in duties if d["state"] == "proof"}
    rows = topics.overview(org, sections, proven, {d["id"] for d in duties if d["state"] == "not"})
    here = next((r for r in rows if r["key"] == topic and r["applies"] != "no"), None)
    more: dict[str, Any] = {}
    if here:
        more = _form(u, org, here, sections, raw, state, every, typed, wrong or {}, seen)
    return page(
        request,
        "policies.html",
        rows=rows,
        open=here,
        saved=saved,
        wrong=wrong or {},
        earlier=_earlier(org, sections, raw),
        ro=not auth.can(u, "register.edit"),
        demo=_demo_loaded(request),
        status_code=status,
        **more,
        **_demo_here(request, u, "policy"),
    )


def _form(u, org, here, sections, raw, state, every, typed, wrong, seen) -> dict[str, Any]:
    key = here["key"]
    t, saved = topics.TOPIC[key], topics.every(org).get(key) or {"facts": {}, "mark": ""}
    facts, systems = saved["facts"], storage.list_sources(org)
    asked = topics.fields(key, sections, org)
    duties_ = {
        f"{q.get('section') or s['key']}.{q['id']}": q.get("ob") or [] for s in policy.STEPS for q in s["questions"]
    }
    since: dict[str, list] = {}

    def group(fs: list[dict]) -> dict:
        title, law, hint = topics.group_of(fs[0])
        duty = {d for f in fs for q in (*f["old"], f["same"]) for d in duties_.get(q, ())}
        duty = {d for d in duty if (state.get(d) or {}).get("state") != "not"}
        return {
            "id": fs[0]["group"],
            "title": title,
            "law": law,
            "hint": " ".join(x for x in (hint, fs[0].get("hint", "")) if x),
            "one": len(fs) == 1 and fs[0]["group"] == fs[0]["id"],
            "good": all(f.get("good") for f in fs),
            "tag": fs[0].get("tag", ""),
            "to_prove": any(x and x.get("pick") != topics.NOT for f in fs for x in [facts.get(f["id"])]),
            "proven": bool(duty) and all(state[d]["state"] == "proof" for d in duty if d in state),
            "fields": [field(f) for f in fs],
            "by": next(({"by": x["by"], "at": x["at"]} for f in fs if (x := facts.get(f["id"]))), None),
        }

    def field(f: dict) -> dict:
        x = topics.value(f, facts, raw)
        v = typed[f["id"]] if typed and f["id"] in typed else x
        said = [] if f["id"] in facts else [_said(o, f, org, since) for o in topics.older(f, raw)]
        alike: dict[tuple[str, str], list[str]] = {}  # the same answer on the same day is one sentence
        for before, about, after, _ in said:
            alike.setdefault((before, after), []).append(about)
        out = {
            **f,
            "x": v,
            "old": [
                before + (f" ({', '.join(about)})" if all(about) else "") + after
                for (before, after), about in alike.items()
                if before
            ],
            "links": [link for *_, link in said if link],
        }
        if f["id"] == "tells_board" and f["id"] not in facts and (hours := topics.late_report(raw)):
            out["old"] = [
                *out["old"],
                f"You said {hours} hours for the report to the Board. The law gives 72. Say who tells it.",
            ]
        out["taken"] = bool(x.get("taken")) and not out["old"]
        last = topics.declared.read_date(x.get("v")) if f["kind"] == "date" else None
        if last and last < date.today() - timedelta(days=topics.YEAR):
            out["old"] = [*out["old"], "That was more than 12 months ago."]
        if day := topics.first_due(f, sections):
            out["old"] = [*out["old"], f"The first one is due by {dates.day(day)}."] if not last else out["old"]
        return out

    def said_no(f: dict) -> bool:
        return f["id"] not in facts and any(o["said"] == "No" for o in topics.older(f, raw))

    plain = topics.visible([f for f in asked if not f.get("more") and f["kind"] != "tiers"])
    extra = topics.visible([f for f in asked if f.get("more") and f["kind"] != "tiers"])
    own = storage.custom_types(org)
    chosen = topics.chosen_tiers(raw, own)
    answered = sum(any(topics._has(topics.value(f, facts, raw)) for f in fs) for fs in extra)
    tiers = any(f["kind"] == "tiers" for f in asked)
    names = {s["id"]: s["name"] for s in systems}
    history = [
        {**h, "what": records.changes(h, lambda b: topics.told(b, names))} for h in records.history("policy", key, org, 10)
    ]  # fmt: skip
    kinds = topics.scanned(org)
    return {
        "t": t,
        "groups": [group(fs) for fs in plain],
        "further": [group(fs) for fs in extra],
        "n_more": (answered + bool(chosen), len(extra) + tiers),
        "open_more": any(f["id"] in wrong or said_no(f) for fs in extra for f in fs),
        "systems": systems,
        "seen": seen if seen is not None else saved["mark"],
        "by": saved.get("updated_by"),
        "at": saved.get("updated_at"),
        "tiers": {"choices": topics.tier_choices(own), "levels": [(k, protection.tier_label(k)) for k in protection.TIERS[1:]], "chosen": chosen, "seen": raw["_meta"].get("protection", {}).get("v", "")} if tiers else None,
        "history": history,
        "duties": [state[d] for d in topics.duties_of(key) if d in state and state[d]["state"] != "not"],
        "scans": _scans(key, kinds, systems, every),
        "facts_elsewhere": _elsewhere(key, org, sections),
        "advice": [a for s in t["steps"] for a in policy.advice(sections).get(s, [])],
        "OPENS": ownwords.opens,
        "WAYS": topics.WAYS,
        "DELETES": topics.DELETES,
    }  # fmt: skip


def _said(o: dict, f: dict, org: str, since: dict) -> tuple[str, str, str, str]:
    """An older answer in a sentence: what was said and when, about what, what is still to be said, and its link."""
    section, _, name = o["q"].partition(".")
    if section not in since:
        since[section] = storage.policy_versions(section, org)
    at = None
    for v in since[section]:  # the newest first: the day on which the answer as it stands was given
        data = v["value"] if isinstance(v["value"], dict) else {}
        if data.get(name) != (o["said"] or data.get(name)) or (
            o["words"] and not data.get(name + "_other") and name + "_other" in data
        ):
            break
        at = v["at"]
    day = f" on {dates.day(at)}" if at else ""
    about = f"{o['short'][:1].lower()}{o['short'][1:]}" if len(f["old"]) > 1 else ""
    say, still = {
        "Yes": (f"You said yes{day}", f". {ASK.get(f['kind'], 'Add the name.')}"),
        "No": (f"You said no{day}", ". It stays an issue until you answer here."),
        "Not sure": (f"You were not sure{day}", "."),
    }.get(o["said"], ("", ""))
    if o["words"]:
        say, still = f"You wrote{day}", f": “{o['words']}”."
    if o["note"]:
        say, still = say or "Your earlier answer", f"{still or '.'} Your note: “{o['note']}”."
    return say, about, still, o["link"]


def _scans(key: str, kinds: set[str], systems: list[dict], every: list[dict]) -> dict | None:
    """What a scan says about the topic, or that none did yet."""
    if key not in SEEN:
        return None
    words, which, duties = SEEN[key]
    rules = {rid for rid, r in rulepack.load()["rules"].items() if {*duties} & {*(r.get("obligations") or [])}}
    names = [s["name"] for s in systems if s["kind"] in which]
    if not names:
        return None
    n = sum(i["open"] and i["kind"] != "records" and bool(rules & {*i["rules"]}) for i in every)
    what = f"{words} {', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''}."
    if not kinds & {*which}:
        return {"text": what, "said": "No scan is finished yet.", "link": "/systems"}
    said = f"{n} open {'issue' if n == 1 else 'issues'}." if n else "No open issue."
    return {"text": what, "said": said, "link": "/issues" if n else "/systems"}


def _elsewhere(key: str, org: str, sections: dict) -> list[dict]:
    """Facts that stand on another page and belong to the topic: shown with a link, never asked again."""
    out = []
    if key == "sdf":
        name = topics._said(sections, "contacts.dpo_name")
        out.append(
            {
                "text": f"The name of the officer: {name or 'missing'}",
                "link": f"{LIST}?topic=requests#q-contact",
                "at": "Requests and complaints",
            }
        )
        out.append(
            {
                "text": f"Notified on {dates.day(d)}"
                if (d := topics._said(sections, "profile.sdf_on"))
                else "The day of the notification is missing",
                "link": "/profile",
                "at": "Organisation profile",
            }
        )
    if key == "children":
        words = activity_form.words()["children"]
        for a in activities.every(org):
            if a.get("exempt") in words:
                text = f"Exemption: {words[a['exempt']]['text']}. {words[a['exempt']]['limit']}."
                out.append({"text": text, "link": f"/records/register/{a['id']}", "at": activities.title(a)})
    if key == "consent" and (sections.get("organisation") or {}).get("consent_manager") == "Yes":
        out.append(
            {
                "text": "People agree or take it back through a registered Consent Manager",
                "link": "/profile",
                "at": "Organisation profile",
            }
        )
    return out  # fmt: skip


def _earlier(org: str, sections: dict, raw: dict) -> list[dict]:
    """Older answers that count and that another page asks now: [{"ask", "said", "day", "link", "at"}]. One goes when the
    records there say it."""
    out = []
    for q, (link, title) in topics.ELSEWHERE.items():
        section, _, name = q.partition(".")
        data, now = raw.get(section), sections.get(section)
        if not isinstance(data, dict) or not isinstance(now, dict):
            continue
        if name == "uses_vendors":  # the list of vendors says it itself
            continue
        question = next(x for x in policy.questions(section) if x["id"] == name)
        words = policy.explained(question, data)
        if data.get(name) not in ("Yes", "No") and not words:
            continue
        if now.get(name) != data.get(name) or not policy.applies(question, now, sections):
            continue
        at = (raw["_meta"].get(section) or {}).get("at")
        out.append({"ask": question.get("short") or question["text"], "said": words or data[name], "own": bool(words), "at": at, "link": link, "where": title})  # fmt: skip
    return out
