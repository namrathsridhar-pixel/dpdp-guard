"""You said, we found: the organisation's own policy answers beside what one scan saw.

Nothing is judged here. Each answer is tied to the checks that can test it, and takes over the results the report already
has: a gap the scan is sure about does not match the answer, a warning sign is to check, and an answer is supported only
when every check that speaks for it passed. A problem therefore stays one gap, whatever was answered. Answers no check of
this scan can test are counted as the organisation's word only, never as confirmed."""

from __future__ import annotations

from typing import Any

# (step, question, what the answer says, checks that can speak against it, checks that must all pass to support it).
# An empty last field: the scan can cast doubt on the answer but can never support it.
CLAIMS: list[tuple[str, str, str, tuple[str, ...], tuple[str, ...]]] = [
    (
        "security",
        "encryption",
        "Personal data is encrypted, masked or tokenised",
        ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-SEC-004", "CODE-SEC-001", "CODE-SEC-002", "CODE-SEC-005"),
        ("DB-SEC-001", "DB-SEC-003"),
    ),
    ("security", "monitoring", "Logs show who accessed personal data", ("CODE-SEC-006",), ()),
    ("security", "logs_one_year", "Security logs are kept for one year", ("CODE-SEC-007",), ()),
    (
        "consent",
        "affirmative",
        "People agree by a clear action, with nothing chosen for them",
        ("WEB-CON-001", "WEB-CON-002", "WEB-CON-003", "WEB-CON-004", "WEB-CON-006"),
        ("WEB-CON-001", "WEB-CON-003"),
    ),
    (
        "consent",
        "easy_withdrawal",
        "Consent is as easy to withdraw as to give",
        ("WEB-CON-007", "CODE-CON-002"),
        ("WEB-CON-007",),
    ),
    (
        "consent",
        "stop_on_withdrawal",
        "We stop using data after consent is withdrawn",
        ("DB-CON-001", "WEB-CON-004"),
        ("DB-CON-001",),
    ),
    ("consent", "records", "We keep proof of each consent", ("CODE-CON-001",), ()),
    (
        "notice",
        "before_consent",
        "People see the notice when we ask for consent",
        ("WEB-NOT-001", "WEB-NOT-013"),
        ("WEB-NOT-001", "WEB-NOT-013"),
    ),
    (
        "notice",
        "itemised",
        "The notice lists each type of data and its purpose",
        ("WEB-NOT-001", "WEB-NOT-002"),
        ("WEB-NOT-002",),
    ),
    (
        "notice",
        "withdraw_link",
        "The notice says how to withdraw consent",
        ("WEB-NOT-001", "WEB-NOT-003"),
        ("WEB-NOT-003",),
    ),
    (
        "notice",
        "rights_link",
        "The notice explains people's rights and how to complain",
        ("WEB-NOT-001", "WEB-NOT-004", "WEB-GRV-001"),
        ("WEB-NOT-004", "WEB-GRV-001"),
    ),
    (
        "notice",
        "board",
        "The notice says how to complain to the Data Protection Board",
        ("WEB-NOT-001", "WEB-NOT-005"),
        ("WEB-NOT-005",),
    ),
    (
        "notice",
        "languages",
        "The notice is in English or a language of the Eighth Schedule",
        ("WEB-NOT-006",),
        ("WEB-NOT-006",),
    ),
    ("contacts", "published", "Our privacy contact is published", ("WEB-DPO-001",), ("WEB-DPO-001",)),
    ("rights", "access", "People can get a summary of their data", ("CODE-DPR-001",), ()),
    ("rights", "correction_erasure", "People can have their data corrected and erased", ("CODE-DPR-002",), ()),
    ("rights", "nomination", "People can nominate someone to act for them", ("CODE-DPR-004", "WEB-DPR-004"), ()),
    (
        "retention",
        "erase_when_done",
        "Personal data is erased when it is no longer needed",
        ("DB-RET-001", "DB-RET-002", "CODE-RET-001"),
        ("DB-RET-002",),
    ),
    ("children", "no_tracking", "Children are not tracked or shown targeted ads", ("CODE-CHD-002",), ()),
]
NO_CHILDREN = "no_children"
ORDER = {"mismatch": 0, "check": 1, "supported": 2}


def answers(profile: dict) -> dict:
    """What a report needs of the DPDP questionnaire: which claims were made, never a name, address or free text."""
    from . import policy

    made = [f"{s}.{q}" for s, q, *_ in CLAIMS if (profile.get(s) or {}).get(q) == "Yes"]
    if (profile.get("children") or {}).get("processes_children") == "No":
        made.append(NO_CHILDREN)
        made = [m for m in made if m != "children.no_tracking"]  # not asked when there are no children
    yes = sum(
        (profile.get(s) or {}).get(q["id"]) == "Yes"
        for s in policy.SECTIONS
        for q in policy.questions(s)
        if q["kind"] == "yn"
        and not q.get("info")
        and not q.get("extra")
        and policy.applies(q, profile.get(s) or {}, profile)
    )
    return {"made": made, "total": yes + (NO_CHILDREN in made)}


def compare(report: dict, pts: dict) -> dict | None:
    """One row per answer this scan can test, worst first, and how many answers it cannot test."""
    from . import findings, policy, register

    given = report.get("answers") or {}
    if not given.get("total") or pts.get("legacy"):
        return None
    state = {i["rule_id"]: i["state"] for g in ("todo", "passed", "untested") for i in pts[g]}
    words = findings.words()["rules"]
    says = lambda rid, *fields: next((x for f in fields if (x := (words.get(rid) or {}).get(f))), rid)
    rows: list[dict[str, Any]] = []

    def add(section, said, status, found, rules=()):
        rows.append(
            {
                "said": said,
                "step": section,
                "step_title": policy.STEP[section]["title"],
                "status": status,
                "found": found,
                "rules": list(rules),
            }
        )

    for section, q, said, against, support in CLAIMS:
        if f"{section}.{q}" not in given["made"]:
            continue
        sure = [r for r in against if state.get(r) == "fix"]
        doubt = [r for r in against if state.get(r) == "review"]
        if sure or doubt:
            rules = sure or doubt
            found = [{"text": _gap(words, r, state[r]), "rule_id": r} for r in rules]
            add(section, said, "mismatch" if sure else "check", found, rules)
        elif support and all(state.get(r) == "done" for r in support):
            add(section, said, "supported", [{"text": says(r, "good"), "rule_id": ""} for r in support], support)
    if NO_CHILDREN in given["made"] and (where := register.observed(report)[0].get("CHILD")):
        text = f"Data that looks like a child's or a guardian's: {where[0]}"
        add("children", "We do not handle children's data", "check", [{"text": text, "rule_id": ""}])
    rows.sort(key=lambda r: ORDER[r["status"]])
    count = {k: sum(r["status"] == k for r in rows) for k in ORDER}
    return {"rows": rows, **count, "word_only": max(0, given["total"] - len(rows))}


def _gap(words, rid, state):
    """The heading this result has everywhere else in the report."""
    w = words.get(rid) or {}
    return ((w.get("maybe") or {}).get("gap") if state == "review" else None) or w.get("gap") or rid
