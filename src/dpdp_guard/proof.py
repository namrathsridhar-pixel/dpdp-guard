"""Step 5, Prove: for each duty of the Act and the Rules, what the organisation has to show for it.

Four states, the strictest one that fits: "open" (an issue is open, or nothing is there), "said" (the organisation says so,
and there is no proof yet), "proof" (an accepted document, or a complete scan that can prove it), "not" (the profile says
that the duty does not apply, with the clause). "I do not know" in the profile leaves a duty open."""

from __future__ import annotations

from datetime import date
from typing import Any

from . import assurance, criteria, org_profile, policy, rulepack, topics

WORDS = {"open": "Open", "said": "Self-declared, no proof yet", "proof": "With proof", "not": "Does not apply"}
AREA = {"User rights and grievance": "Rights and complaints"}  # one word for one thing on the pages
SHOWN = {"Proved (document)": "An accepted document", "Proved (system)": "A complete scan"}


def _answers(sections: dict) -> dict[str, list[tuple[str, str]]]:
    """{duty: [(step of the questionnaire, "yes" / "no" / "open")]}: what the organisation answered about each duty."""
    out: dict[str, list[tuple[str, str]]] = {}
    for step in policy.STEPS:
        for q in step["questions"]:
            duties = [*(q.get("ob") or []), *(q.get("also") or [])]
            if not duties or q["kind"] == "list":
                continue
            data = sections.get(q.get("section") or step["key"]) or {}
            if not isinstance(data, dict) or not policy.applies(q, data, sections):
                continue
            v = data.get(q["id"])
            if q["kind"] == "yn":
                state = {"Yes": "yes", "No": "no", "Not applicable": "yes"}.get(str(v), "open")
            else:
                state = "yes" if v not in (None, "", [], "Not sure") else "open"
            for oid in duties:
                out.setdefault(oid, []).append((step["key"], state))
    return out


def said_about(oid: str, sections: dict) -> list[dict]:
    """What you said about one duty: [{text, said, step, where, link}]. link: the page where it is said now."""
    out = []
    for step in policy.STEPS:
        for q in step["questions"]:
            data = sections.get(q.get("section") or step["key"]) or {}
            if oid not in [*(q.get("ob") or []), *(q.get("also") or [])] or q["kind"] == "list":
                continue
            if not isinstance(data, dict) or not policy.applies(q, data, sections):
                continue
            v = data.get(q["id"])
            own = policy.explained(q, data)
            shown = own or (", ".join(map(str, v)) if isinstance(v, list) else str(v or "Not answered"))
            where, link = topics.place(q.get("section") or step["key"], q["id"])
            line = {"text": q["text"], "said": shown[:300], "step": step["key"], "own": bool(own)}
            out.append({**line, "where": where, "link": link})
    return out


def asked(oid: str, sections: dict) -> list[dict]:
    """The parts of your records with a question about one duty that said_about does not show: [{title, link}]."""
    shown = {x["where"] for x in said_about(oid, sections)}
    out = {}
    for s in policy.STEPS:
        for q in s["questions"]:
            if oid in [*(q.get("ob") or []), *(q.get("also") or [])]:
                title, link = topics.place(q.get("section") or s["key"], q["id"])
                if title not in shown:
                    out.setdefault(title, link)
    return [{"title": t, "link": link} for t, link in out.items()]


def duties(
    sections: dict, evidence: list[dict], reports: list[dict], broken: dict[str, int], today: date | None = None
):
    """[{id, ref, summary, theme, state, words, by, issues, step}] for every duty. reports: the latest one of each system.
    broken: {check: how many open issues}. A duty with an open issue is open, whatever a document says."""
    facts, today = org_profile.facts(sections), today or date.today()
    begun = bool(org_profile.of(sections))
    said, pack = _answers(sections), rulepack.load()
    results = [assurance.assess(r, facts, evidence, today)["duties"] for r in reports]
    of_duty: dict[str, set[str]] = {}
    for rid, rule in pack["rules"].items():
        for oid in rule.get("obligations") or []:
            of_duty.setdefault(oid, set()).add(rid)
    titles = {key: title for key, title, *_ in criteria.CRITERIA}
    out = []
    for o in pack["obligations"]:
        oid, ap = o["id"], assurance.applicability(o["id"], facts)
        live = [e for e in evidence if e["obligation_id"] == oid and assurance._live(e, today)]
        states = [d[oid]["status"] for d in results if oid in d]
        answers = said.get(oid, [])
        n = sum(broken.get(rid, 0) for rid in of_duty.get(oid, ()))
        by = ""
        if ap["state"] == "not_applicable" and begun:
            state, by = "not", ap.get("ref") or ""
        elif ap["state"] == "unknown" or not begun or n or "Failing" in states:
            state = "open"
        elif any(e["kind"] == "document" and e["status"] == "accepted" for e in live):
            state, by = "proof", SHOWN["Proved (document)"]
        elif "Proved (system)" in states:
            state, by = "proof", SHOWN["Proved (system)"]
        elif any(e["kind"] == "attestation" and e["status"] in ("accepted", "submitted") for e in live) or (
            answers and all(a == "yes" for _, a in answers)
        ):
            state = "said"
        else:
            state = "open"
        out.append(
            {
                **{k: o.get(k) for k in ("id", "ref", "summary", "theme", "effective", "quote", "source", "further")},
                **{"state": state, "words": WORDS[state], "by": by, "issues": n, "reason": ap.get("reason") or ""},
                "unsure": ap["state"] == "unknown" or not begun,
                "step": next((k for k, a in answers if a != "yes"), answers[0][0] if answers else ""),
                "waiting": sum(e["kind"] == "document" and e["status"] == "submitted" for e in live),
                "area": titles[criteria.OBLIGATION_HOME.get(oid) or criteria.THEME.get(o["theme"], "governance")],
            }
        )
    return out


def count(rows: list[dict]) -> dict[str, Any]:
    """{proof, said, open, applies, not}. A duty whose question in the profile is open counts as one that applies."""
    n = {k: sum(d["state"] == k for d in rows) for k in WORDS}
    return n | {"applies": len(rows) - n["not"], "all": len(rows)}


def areas(rows: list[dict]) -> list[dict]:
    """The duties that apply, by topic, in the order of the law."""
    out: dict[str, list[dict]] = {}
    for d in rows:
        out.setdefault(AREA.get(d["area"], d["area"]), []).append(d)
    return [{"name": k, "duties": v, "n": count(v)} for k, v in out.items()]
