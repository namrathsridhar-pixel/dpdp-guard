"""The pages of the organisation: Home with the five steps, the one list of issues, the page of one issue, and Prove."""

from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import auth, findings, issues, org_profile, points, policy, proof, result, steps, storage, topics, waiting
from .web import deps

router = APIRouter()
PAGE = 100
SHOWS = {
    "": "All open",
    "fix": "To fix",
    "review": "Needs review",
    "records": "In your records",
    "mine": "Mine",
    "waiting": "Waiting for acceptance",
    "closed": "Closed",
}


@router.get("/home", response_class=HTMLResponse)
def home(request: Request):
    u = deps.user_of(request)
    o = deps.organisation(request)
    if auth.can(u, "register.view"):
        return deps.page(request, "home.html", o=o)
    return deps.page(request, "work.html", o=o, today=date.today().isoformat())


# ---------------------------------------------------------------- the list
def _shown(i: dict, show: str, me: str) -> bool:
    if show == "waiting":
        return i["state"] == "checked"
    if show == "closed":
        return not i["open"] and i["state"] != "checked"
    if not i["open"]:
        return False
    if show in ("fix", "review"):
        return i["result"] == show
    return i["kind"] == "records" if show == "records" else i["owner_id"] == me if show == "mine" else True


@router.get("/issues", response_class=HTMLResponse)
def issue_list(request: Request, show: str = "", system: str = "", p: int = 1, said: str = ""):
    u = deps.user_of(request)
    every, me = issues.every(deps.org_of(u), u), issues.member_id(u)
    systems = sorted({(i["source_id"] or "records", i["system"]) for i in every if i["source_id"] or i["kind"] == "records"}, key=lambda x: x[1].lower())  # fmt: skip
    show, system = show if show in SHOWS else "", system if system in {k for k, _ in systems} else ""
    here = [i for i in every if not system or (i["source_id"] or "records") == system]
    rows = [i for i in here if _shown(i, show, me)]
    if show == "waiting":
        rows = waiting.rows(rows, u, {issues.member_id(x): x["name"] for x in storage.list_users(deps.org_of(u))})
    pages = max(1, -(-len(rows) // PAGE))
    p = min(max(1, p), pages)
    return deps.page(
        request,
        "issues.html",
        today=date.today().isoformat(),
        rows=rows[(p - 1) * PAGE : p * PAGE],
        n=issues.count(every),
        tabs=[(k, v, sum(_shown(i, k, me) for i in here)) for k, v in SHOWS.items()],
        show=show,
        said=said,
        system=system,
        systems=systems,
        total=len(rows),
        p=p,
        pages=pages,
        scanned=any(i["kind"] != "records" for i in every) or bool(deps.organisation(request)["systems"]),
    )


@router.get("/issues/plan.csv")
def plan_of_all(request: Request, show: str = "", system: str = ""):
    """The open issues of the list as a plan of work, in the same order. The same columns as the plan of one system."""
    from . import plan

    u = deps.need(request, "report.pdf")
    me, show = issues.member_id(u), show if show in SHOWS and show not in ("closed", "waiting") else ""
    rows = [
        i
        for i in issues.every(deps.org_of(u), u)
        if _shown(i, show, me) and (not system or (i["source_id"] or "records") == system)
    ]
    return plan.download(plan.of_issues(rows), f"plan-of-work-{date.today().isoformat()}.csv")


# ---------------------------------------------------------------- one issue
def _one(request: Request, no: str) -> tuple[dict, dict]:
    u = deps.user_of(request)
    i = next((x for x in issues.every(deps.org_of(u), u) if x["id"] == no), None)
    if not i:
        raise HTTPException(404, "This issue is not in your list")
    return u, i


def _seen(i: dict) -> tuple[dict | None, dict | None]:
    """(what the last scan that saw it said about it, that scan)."""
    row = storage.get_scan(i["scan"]) if i["scan"] else None
    if not row or not row.get("report"):
        return None, None
    return result.issue(row["report"], result.number(i["kind"], i["place"]), storage.pictures_list(row["id"])), row


def _records(i: dict) -> dict:
    """An issue of your own records in the parts of the same page."""
    words = findings.words()["rules"].get(i["lead"]) or {}
    words = {**words, **(words.get("maybe") or {})} if i.get("say") else words  # recorded, but not for this system
    text = [s for s in (words.get("fix") if isinstance(words.get("fix"), str) else "",) if s]
    link = topics.place_of(i["lead"], i["title"])[1]
    if i["lead"] in ("POL-005", "REG-003", "REG-006"):
        link = "/records/vendors"
    link = i.get("link") or link
    return {
        **dict.fromkeys(("say", "should", "wording", "advice", "file"), ""),
        **{k: [] for k in ("facts", "code", "path", "pages", "also", "columns", "at")},
        **dict.fromkeys(("stored", "picture", "sure", "ask", "access")),
        "title": i["title"],
        "where": i["where"],
        "result": i["result"],
        "kind": "records",
        "line": 0,
        "names": [],
        "say": i.get("say") or (f"Seen in {', '.join(i['seen_in'])}." if i["seen_in"] else "Your own answer says it."),
        "ways": [{"name": "", "best": "", "steps": text or ["Correct the answer, or add what is missing."]}],
        "why": words.get("why") or "",
        "law_of": findings.law(i["lead"], i["refs"]) if i["basis"]["required"] else None,
        **{k: i[k] for k in ("basis", "effort", "people")},
        "link": link,
    }


@router.get("/issues/{no}", response_class=HTMLResponse)
def issue_page(request: Request, no: str, said: str = ""):
    from . import app

    u, i = _one(request, no)
    detail, row = _seen(i)
    if i["kind"] == "records":
        detail = _records(i)
    elif detail and i.get("linked"):  # another system of the product has it, or may have it: no question of its own
        detail |= {"title": i["title"], "result": i["result"], "ask": None}
    elif detail and i["result"] == "fix":  # also when a person confirmed what the scan was not sure about
        detail |= {"result": "fix", "ask": None}
    org = deps.org_of(u)
    src = storage.get_source(i["source_id"], org) if i["source_id"] else None
    fixer = auth.can(u, "work.assign") or (i["owner_id"] and i["owner_id"] == issues.member_id(u))
    people = [{"id": issues.member_id(x), "name": x["name"]} for x in issues.members(org)]
    if auth.mode() != "oidc" and not any(x["id"] == issues.member_id(u) for x in people):
        people = [{"id": issues.member_id(u), "name": u["name"]}, *people]
    more = _look(i, row, u, app) if detail and row else {}
    if i["kind"] == "code" and detail and row and not i["owner"]:
        from . import places

        more["team"] = (places.build(row["report"]).get("owners") or {}).get(detail.get("group"))
    return deps.page(
        request,
        "issue.html",
        here=i["source_id"],
        open_system=not i["source_id"] or auth.can_source(u, "source.view", i["source_id"]),
        i=i,
        d=detail,
        r=(row or {}).get("report"),
        sid=i["scan"],
        src=src,
        people=people,
        done=issues.reached(i),
        track=issues.TRACK,
        alone=issues.ALONE,
        history=issues.history(i, org),
        records=_compared(i, u, org),
        **_gone(i),
        reasons=points.DISMISS_REASONS,
        soon=(date.today() + timedelta(days=90)).isoformat(),
        today=date.today().isoformat(),
        may={
            "assign": auth.can(u, "work.assign"),
            "repaired": fixer and i["open"] and i["state"] in ("found", "assigned", "unchecked"),
            "demo": bool(fixer) and i["state"] in ("found", "assigned", "unchecked") and _demo(i, src),
            "scan": bool(src) and i["open"] and auth.can_source(u, app._scan_perm(src["kind"]), src["id"]),
            "accept": i["state"] == "checked" and not waiting.why_not(i, u, issues.alone(org)),
            "decide": auth.can(u, "finding.not_issue") and i["life"] == "open",
            "whose": auth.can(u, "finding.not_issue") and bool(i["phone"]) and i["open"] and not i["answer"],
            "risk": auth.can(u, "risk.accept") and i["open"],
            "back": auth.can(u, "risk.accept")
            if i["state"] == "risk"
            else auth.can(u, "finding.not_issue")
            and (bool(i["answer"]) or (i["life"] in ("open", "decided") and bool(_reviews(i)))),
        },
        said=said,
        **more,
    )


def _gone(i: dict) -> dict:
    """A table or a column that the last scan did not find: the question what happened, or the answer somebody gave."""
    from . import record

    ask = {(m["table"], m["column"]): {**m, "asked": g["asked"]} for g in i["gaps"] for m in g.get("missing") or []}
    by = next((g for g in i["gaps"] if g.get("by") and g["by"].get("scan")), None)
    return {
        "missing": list(ask.values()) if i["open"] else [],
        "answered": {**by["by"], "words": record.answer_words(by)} if by else None,
        "notes": _notes(i),
    }


def _notes(i: dict) -> list[str]:
    """How we know that it is fixed, what to do when a scan alone cannot say it, and where the data went."""
    from . import record

    out = []
    for g in i["gaps"]:
        if i["life"] == "fixed" and (how := record.proof_words(g)):
            out.append(f"How we know: {how}.")
        if i["life"] == "unchecked" and (todo := record.what_to_do(g)):
            out.append(f"What to do: {todo}")
    if i.get("moved"):
        out.append(record.moved_words(i).replace("new gap", "new issue"))
    return list(dict.fromkeys(out))


def _look(i: dict, row: dict, user: dict, app) -> dict:
    """What helps the person who repairs it: how to look at the location, who can read it, which rows."""
    from . import place_sql, places, places_files

    p = places.one(row["report"], i["place"]) if i["kind"] in ("database", "files") else None
    if not p:
        return {}
    backend = ((row["report"].get("inventory") or {}).get("database") or {}).get("backend") or ""
    to_fix = app._rows_to_fix(user, row["id"]) or {}
    keys = {f"{x['table']}.{x['column']}": x for x in to_fix.get("consent") or []} | (to_fix.get("by") or {})
    return {
        "look": place_sql.look(p, backend),
        "readers": place_sql.readers(p["group"], backend),
        "look_file": places_files.look(p),
        "access": places.access_of(p, row["report"]),
        "fixrows": keys.get(i["place"]),
        "until": to_fix.get("until"),
        "again": storage.place_checks(row["id"], row.get("org_id", "default")).get(i["place"]),
        "can_check": places.can_check_alone(p) and bool(i["source_id"]) and i["life"] == "open",
    }


def _compared(i: dict, user: dict, org: str) -> list[dict]:
    """The scan and your records side by side, for the types of data at this location. Both facts, and no judgement."""
    if i["kind"] == "records" or not i["types"] or not auth.can(user, "register.view"):
        return []
    from . import register

    labels = {k: v for k, v, _ in register.options(storage.custom_types(org))}
    rows, out = storage.register_rows(org), []
    for kind in i["types"]:
        names = set(kind.split("|"))
        mine = [r for r in rows if r["category"] in names]
        here = [r for r in mine if i["source_id"] in r.get("systems", ()) or not register.says_where(r)]
        # where entries say their systems, only those of this system speak about it
        out.append({"type": issues.type_name(kind, labels), "rows": here, "elsewhere": bool(mine and not here)})
    return out


@router.post("/issues/{no}/{what}")
def act(
    request: Request,
    no: str,
    what: str,
    owner: str = Form(""),
    due: str = Form(""),
    reason: str = Form(""),
    until: str = Form(""),
    answer: str = Form(""),
    back: str = Form(""),
    system: str = Form(""),
):
    """One step on the path of an issue. Only a scan can say that it is fixed."""
    u, i = _one(request, no)
    for value in (due, until):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise HTTPException(400, "Choose a date") from None
    try:
        if what == "assign":
            deps.need(request, "work.assign")
            issues.assign(i, u, owner, due)
        elif what == "repaired":
            if i["owner_id"] != issues.member_id(u):
                deps.need(request, "work.assign")
            issues.repaired(i, u)
        elif what == "demo-repair":
            if i["owner_id"] != issues.member_id(u):
                deps.need(request, "work.assign")
            _repair_demo(i, u)
        elif what == "accept":
            deps.need(request, "risk.accept")
            issues.accept(i, u)
        elif what == "risk":
            deps.need(request, "risk.accept")
            if until and until <= date.today().isoformat():
                raise HTTPException(400, "Choose an end date in the future")
            issues.accept_risk(i, u, " ".join(reason.split()), until)
        elif what == "whose":
            deps.need(request, "finding.not_issue")
            issues.whose(i, u, answer)
        elif what in ("not-issue", "confirm"):
            deps.need(request, "finding.not_issue")
            _decide(request, i, "not_issue" if what == "not-issue" else "confirmed", reason)
            issues.decided(i, u, "not_issue" if what == "not-issue" else "confirmed", reason)
        elif what == "back":
            _take_back(request, u, i)
        else:
            raise HTTPException(404)
    except issues.Refused as e:
        raise HTTPException(409, str(e)) from None
    storage.audit(u["name"], f"issue.{what}", i["id"], i["title"][:120])
    if what == "accept" and back == "waiting":  # pressed in the list: there is often a next one
        more = f"&system={quote(system, safe='')}" if system else ""
        return RedirectResponse(f"/issues?show=waiting&said=accept{more}", status_code=303)
    return RedirectResponse(f"/issues/{quote(no)}?said={answer if what == 'whose' else what}", status_code=303)


def _demo(i: dict, src: dict | None) -> bool:
    """Only the app's own made-up database can be repaired with a press, and only while demo databases are offered."""
    from . import app, demo_repair

    return app._demo_databases_on() and i["open"] and demo_repair.can(src, i["place"])


def _repair_demo(i: dict, u: dict) -> None:
    from . import demo_repair

    src = storage.get_source(i["source_id"], deps.org_of(u)) if i["source_id"] else None
    if not src or not _demo(i, src):
        raise HTTPException(404)
    try:
        demo_repair.repair(src, i["place"])
    except Exception:  # the message could name a file or a server
        raise HTTPException(409, "The demo database could not be repaired. Load it again and try once more.") from None


def _reviews(i: dict) -> list[tuple[str, str]]:
    """(check, observation) of every decision that somebody made about this issue in its last scan."""
    from . import engine, places

    row = storage.get_scan(i["scan"]) if i["scan"] and i["kind"] != "records" else None
    made = storage.reviews(row["id"], row.get("org_id", "default")) if row and row.get("report") else {}
    if not made:
        return []
    if p := places.one(row["report"], i["place"]):
        seen = [(f["rule_id"], f.get("instance_id") or "") for f in p["findings"]]
    else:
        seen = [(x["rule_id"], x["id"]) for x in engine.reviewable(row["report"]) if x["rule_id"] in i["rules"]]
    return [(rule, x) for rule, x in dict.fromkeys(seen) if x in made]


def _take_back(request: Request, u: dict, i: dict) -> None:
    """Whoever may decide may also take the decision back. The issue is then open again, as the scan saw it."""
    from .app import review_finding

    if i["state"] == "risk":
        deps.need(request, "risk.accept")
        issues.decided(i, u, "back")
        return
    deps.need(request, "finding.not_issue")
    if i["answer"]:
        issues.decided(i, u, "back")
        return
    made = _reviews(i)
    if not made:
        raise HTTPException(409, "There is no decision to take back")
    for rule, x in made:
        review_finding(request, i["scan"], rule, x, "withdraw", "")
    issues.decided(i, u, "back")


def _decide(request: Request, i: dict, decision: str, reason: str) -> None:
    """A decision about a result stands beside the scan and never in it. It goes to every check that saw this problem."""
    from .app import review_finding
    from .routes_places import decide

    if decision == "not_issue" and reason not in points.DISMISS_REASONS:
        raise HTTPException(400, "Choose a reason")
    if i["kind"] == "records" or i["life"] != "open":
        raise HTTPException(409, "Correct the answer in your records")
    detail, row = _seen(i)
    if not detail or not row:
        raise HTTPException(409, "Scan the system again first")
    if not detail["whole"]:
        decide(request, row["id"], i["place"], decision, reason)
        return
    from . import engine

    mine = [x for x in engine.reviewable(deps.reviewed(row)) if x["rule_id"] in i["rules"]]
    for x in mine:
        if decision == "not_issue" or x["outcome"] == "Needs Review":
            review_finding(request, row["id"], x["rule_id"], x["id"], decision, reason)


# ---------------------------------------------------------------- step 5
@router.get("/prove", response_class=HTMLResponse)
def prove(request: Request):
    u = deps.need(request, "register.view")
    org = deps.org_of(u)
    sections = policy.upgraded(storage.policy_get(org))
    seen = deps.organisation(request)["systems"]
    rows = steps.duties(org, sections, issues.every(org, u), seen)
    return deps.page(
        request,
        "prove.html",
        n=proof.count(rows),
        areas=proof.areas(rows),
        profile=org_profile.progress(org_profile.of(sections)),
        scanned=any(s["last"] for s in seen),
        packs=[s for s in seen if s["last"] and s["enabled"]] if auth.can(u, "pack.export") else [],
    )


@router.get("/prove/{oid}", response_class=HTMLResponse)
def duty(request: Request, oid: str):
    """One duty: the words of the law, what we know about it, and its proof."""
    from . import rulepack
    from .app import evidence_guide

    u = deps.user_of(request)
    if not any(auth.can(u, p) for p in ("register.view", "evidence.submit", "evidence.review")):
        raise HTTPException(403, "Your role cannot open the duties of the organisation")
    org = deps.org_of(u)
    sections, every = policy.upgraded(storage.policy_get(org)), issues.every(org, u)
    rows = steps.duties(org, sections, every, deps.organisation(request)["systems"])
    d = next((x for x in rows if x["id"] == oid), None)
    if not d:
        raise HTTPException(404, "There is no duty with this number")
    pack = rulepack.load()
    rules = {rid: r for rid, r in pack["rules"].items() if oid in (r.get("obligations") or [])}
    law = next(o for o in pack["obligations"] if o["id"] == oid)
    return deps.page(
        request,
        "duty.html",
        d={**d, "changed": law.get("changed")},
        proofs=[e for e in storage.list_evidence() if e["obligation_id"] == oid],
        other_needed=lambda e: issues.needs_another(u, e.get("created_by_id"), e["created_by"]),
        guide=evidence_guide(oid),
        found=[i for i in every if i["open"] and {*i["rules"]} & {*rules}],
        answers=proof.said_about(oid, sections) if auth.can(u, "register.view") else [],
        parts=proof.asked(oid, sections) if auth.can(u, "register.view") else [],
        checks=sorted({(findings.words()["rules"].get(k) or {}).get("check") or r["title"] for k, r in rules.items()}),
        today=date.today().isoformat(),
    )
