"""The guided view: Scan, Fix, Prove. It leads from one thing to do to the next, over all sources of the organisation.

It judges nothing itself. Problems come from the same list as every result page (places.py), the law from the rule pack,
the answers from the DPDP questionnaire. It is off until DPDP_VIEW switches it on for the installation: "choice" lets each person
choose, "guided" shows it first. The classic view is always complete."""

from __future__ import annotations

import os
from contextvars import ContextVar

from . import findings, places, policy, rulepack

COOKIE = "dpdp_view"
_now: ContextVar[bool] = ContextVar("guided_view", default=False)


def offered() -> bool:
    """Is the guided view switched on for this installation?"""
    return os.environ.get("DPDP_VIEW", "") in ("choice", "guided")


def choose(cookie: str | None) -> bool:
    """Keep for this request which view the person chose. An old choice counts for nothing while the view is off."""
    on = offered() and (cookie or os.environ["DPDP_VIEW"]) == "guided"
    _now.set(on)
    return on


def guided() -> bool:
    return _now.get()


# ---------------------------------------------------------------- Fix: one problem at a time
def problems(entries: list[dict]) -> list[dict]:
    """The open places of the latest scan of each source, the worst first: what a scan is sure about, then the questions.

    entries: [{source, scan: row, report, summary, again: {place: second look}}]. A place that a second look found fixed is
    left out, and says so on its own page."""
    out = []
    for e in entries:
        said = {i["rule_id"]: _seen(i) for i in (e.get("summary") or {}).get("items", []) if i["section"] == "website"}
        for b in places.builds(e["report"], e.get("summary")):
            for p in b["places"]:
                if (e["again"].get(p["key"]) or {}).get("status") == "fixed":
                    continue
                where = p["at"] if p["kind"] == "website" else p["key"]
                if p.get("file"):
                    where = ", ".join(filter(None, (p["file"]["at"], p["file"].get("column"))))
                if p["kind"] == "website":
                    p = {**p, "found": {"text": said.get(p["lead"], "")}}
                here = {"id": f"{e['scan']['id']}:{p['key']}", "where": where, "source": e["source"]}
                out.append({**p, **here, "scan_id": e["scan"]["id"]})
    rank = {s: i for i, s in enumerate(("BLOCKER", "CRITICAL", "MAJOR", "MINOR"))}
    out.sort(key=lambda p: (p["status"] != "fix", rank.get(p["severity"], 9), p["source"]["name"], p["key"]))
    return out


def away(entries: list[dict], said: dict) -> list[dict]:
    """The latest scans that did not find tables of the scan before: {source, tables, earlier}. Their problems left the
    list without being repaired. said: {scan id: answers}; what a person said was deleted is left out."""
    out = []
    for e in entries:
        gone = {a["table"] for a in said.get(e["scan"]["id"], []) if a["said"] == "deleted" and not a["column"]}
        lost = (e["report"] or {}).get("lost_tables") or {}
        if tables := [t for t in lost.get("tables", []) if t not in gone]:
            out.append({"source": e["source"], "tables": tables, "earlier": lost["earlier"]})
    return out


def _seen(item: dict) -> str:
    """What a website scan saw, in the words of its own page: the sentence, then the first facts."""
    facts = [str(f).rstrip(".") for f in item["evidence"].get("facts") or []]
    more = f" and {len(facts) - 3} more" if len(facts) > 3 else ""
    return " ".join(filter(None, (item.get("say"), "; ".join(facts[:3]) + more + "." if facts else "")))


def explained(p: dict) -> dict:
    """The four parts of a problem: what the law says, what was found, what should be there, and how to see it is done."""
    if p["kind"] == "website":  # a place is a question about the whole site, with its own law and words
        best = {"name": "", "steps": [p["way"]]} if p.get("way") else None
        return {"law": p["law"], "best": best, "others": [], "alone": False, "done": "A new scan no longer finds it."}
    ways = places.fixes(p)
    alone = p["kind"] == "database" and places.can_check_alone(p)
    return {
        "law": findings.law(p["lead"], p["findings"][0].get("ref") or [] if p.get("findings") else []),
        "best": ways[0] if ways else None,
        "others": ways[1:],
        "alone": alone,
        "done": "We read this place again and the problem is gone."
        if alone
        else "A new scan reads the same place again and no longer finds it.",
    }


# ---------------------------------------------------------------- Prove: one question at a time
def _section(step: dict, q: dict) -> str:
    return q.get("section") or step["key"]


def questions(profile: dict) -> tuple[list[dict], int]:
    """(the Yes/No questions of the law that apply and have no answer yet, how many apply in all). Questions that need
    more than Yes or No, and good practice, stay in the full questionnaire."""
    open_, n = [], 0
    for step in policy.STEPS:
        if step["key"] == "protection":  # a table of choices, not a duty of its own
            continue
        for q in step["questions"]:
            section = _section(step, q)
            data = profile.get(section)
            data = data if isinstance(data, dict) else {}
            if q["kind"] != "yn" or q.get("extra") or q.get("profile") or not policy.applies(q, data, profile):
                continue
            if section == "vendor_terms" and (profile.get("processors") is not None) == (q["id"] == "uses_vendors"):
                continue
            n += 1
            if data.get(q["id"]) not in policy.YN and not policy.explained(q, data):  # own words: "Explained by you"
                open_.append({**q, "section": section, "step": step["title"], "key": f"{section}.{q['id']}"})
    return open_, n


def why(q: dict) -> dict | None:
    """The duty behind a question, in the official words."""
    duties = {o["id"]: o for o in rulepack.load()["obligations"]}
    o = next((duties[d] for d in q.get("ob") or [] if d in duties and duties[d].get("quote")), None)
    return {"ref": o["ref"], "quote": o["quote"], "summary": o["summary"]} if o else None


def gap(profile: dict, q: dict) -> bool:
    """True when "No" breaks a duty. "No, we have no vendors" is only a fact, and must never be called a gap."""
    data = profile.get(q["section"])

    def failed(value: str) -> set:
        said = {**profile, q["section"]: {**(data if isinstance(data, dict) else {}), q["id"]: value}}
        return {(c["rule_id"], str(e)) for c in policy.checks(said) if c["outcome"] == "Failed" for e in c["evidence"]}

    return bool(failed("No") - failed("Not sure"))


def answered(profile: dict, key: str, value: str) -> tuple[str, dict] | None:
    """(section, its new content) for one answer, or None when this question is not asked. Nothing else changes."""
    q = next((q for q in questions(profile)[0] if q["key"] == key), None)
    if not q or value not in policy.YN:
        return None
    data = profile.get(q["section"])
    said = {k: v for k, v in (data if isinstance(data, dict) else {}).items() if k != policy.own_field(q)}
    return q["section"], {**said, q["id"]: value}
