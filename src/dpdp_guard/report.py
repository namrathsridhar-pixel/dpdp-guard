"""Scan orchestration + rendering: dashboard HTML, PDF, JSON, SARIF (FR-5, FR-11, FR-15)."""

import copy
import json
import os
import re
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from . import (
    __version__,
    categories,
    criteria,
    dashboard,
    datatypes,
    dates,
    engine,
    file_source,
    modes,
    places,
    places_files,
    points,
    protection,
    rulepack,
    whyfailed,
)
from .connectors import repositories
from .scanners import linkage
from .scanners.database import matched_rows
from .scanners.repo import ScanError, scan_repo
from .scanners.website import _launch, scan_website

env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape())
env.globals["mode_label"] = modes.label  # v3: Quick / In-depth for website and code; a database keeps its three
# v3: no score, grade or points on any screen or export. points.py still decides each check's state and the release
# gate; DPDP_SHOW_SCORE=1 brings the old score display back (hidden, not deleted).
SHOW_SCORE = os.environ.get("DPDP_SHOW_SCORE", "0") == "1"
env.globals["show_score"] = SHOW_SCORE
env.globals["headline"] = dashboard.areas_and_issues
env.globals["issue_line"] = dashboard.issue_line
env.globals["area_reason"] = criteria.shown_reason
env.globals["present_kinds"] = criteria.present_kinds
_PROVISIONAL = re.compile(
    r"Provisional: only (\d+) of (\d+) checks gave a clear result \(([\d.]+)%\)\. The score firms up once 80% of checks can run\."
)


def gate_reason(text: str | None) -> str:
    """The release-gate reason in v3 words: points.py words a few reasons in terms of the score, shown here without
    it (the gate itself is unchanged). With DPDP_SHOW_SCORE=1 the original words are kept."""
    text = text or ""
    if SHOW_SCORE:
        return text
    text = _PROVISIONAL.sub(r"Only \1 of \2 checks gave a clear result (\3%); a release decision needs 80%.", text)
    return text.replace(
        "No applicable checks could be scored for this scope.", "No applicable check could run for this scope."
    ).replace("Run Standard for a release decision.", "Run In-depth for a release decision.")


env.globals["gate_reason"] = gate_reason
env.globals.update(is_files=file_source.is_files, is_upload=file_source.is_upload)
env.globals.update(
    files_overview=places_files.overview,
    files_unread=places_files.unread_names,
    files_of=places_files.files_of,
    files_by_table=places_files.by_table,
    files_at=places_files.evidence_at,
    file_said=places_files.said_at,
    column_said=places_files.column_at,
)


@lru_cache(maxsize=1)  # one small file, asked for on every line of a long list
def _pages():
    import yaml

    f = rulepack.ROOT / "legal" / "pages.yaml"
    return yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {"act": {}, "rules": {}}


def _page(table: dict, n: int):
    """Page where section/rule n starts; falls back to the nearest earlier one."""
    keys = [k for k in table if k <= n]
    return table[max(keys)] if keys else None


def _sub(table, n: str, rest: str):
    """Page for a sub-clause such as 10(2) or 3(c)(iii) when it starts on a later page; the closest one listed."""
    parts = re.findall(r"\(\w+\)", rest or "")
    for k in range(len(parts), 0, -1):
        if page := (table or {}).get(n + "".join(parts[:k])):
            return page
    return None


def cite(ref) -> list[dict]:
    """'s.8(5), Rule 6(1)(a)' -> readable labels linked to the official PDF page."""
    import re

    pages = _pages()
    parts = ref if isinstance(ref, list) else [x.strip() for x in str(ref).split(",")]
    out = []
    for part in parts:
        m = re.match(r"s\.(\d+)(.*)", part)
        r = re.match(r"Rule (\d+)(.*)", part)
        if m:
            pg = _sub(pages.get("sub_act"), m.group(1), m.group(2)) or _page(pages["act"], int(m.group(1)))
            out.append(
                {
                    "label": f"Act Section {m.group(1)}{m.group(2)}",
                    "doc": "DPDP Act, 2023",
                    "url": f"/legal/act.pdf#page={pg}" if pg else "/legal/act.pdf",
                    "page": pg,
                }
            )
        elif r:
            pg = _sub(pages.get("sub_rules"), r.group(1), r.group(2)) or _page(pages["rules"], int(r.group(1)))
            out.append(
                {
                    "label": f"Rules, Rule {r.group(1)}{r.group(2)}",
                    "doc": "DPDP Rules, 2025",
                    "url": f"/legal/rules.pdf#page={pg}" if pg else "/legal/rules.pdf",
                    "page": pg,
                }
            )
        elif "Schedule" in part:
            pg = (pages.get("schedules") or {}).get(part.split()[0]) if part.split()[1:2] == ["Schedule"] else None
            url = f"/legal/rules.pdf#page={pg}" if pg else "/legal/rules.pdf"
            out.append({"label": f"Rules, {part}", "doc": "DPDP Rules, 2025", "url": url, "page": pg})
        elif part:
            out.append({"label": part, "doc": "", "url": None, "page": None})
    return out


_HIDDEN = re.compile(r"\[redacted\]|X{4,}")  # how scanners/repo._location and website.safe_path hide a part of a name


def no_link(meta: dict, e: dict) -> str:
    """Why a place has no link, in plain words, or "". A link that opens "404" looks as if the finding were wrong."""
    if e.get("history") and not e.get("commit_full"):
        return "Only in an old version of this file. Scan again for a link to that version."
    if _HIDDEN.search(e.get("file") or ""):
        return "A part of the file name is hidden, because it looks like personal data or a secret."
    if e.get("url") and not e.get("file"):
        if _HIDDEN.search(e["url"]) or e["url"] in ((meta or {}).get("cut_links") or ()):
            return "A part of this address is left out for privacy, so a link would open another page."
    return ""


def _cut_links(website: dict | None) -> list[str]:
    """Addresses that were opened only with something after "?": we do not keep that part, so a link would go wrong."""
    pages = ((website or {}).get("observations") or {}).get("pages") or []
    whole = {p["url"] for p in pages if not p.get("cut")}
    return sorted({p["url"] for p in pages if p.get("cut")} - whole)[:300]


def src_link(meta: dict, e: dict):
    """Clickable location of a finding: GitHub file#line for code, the page URL for websites. None when it cannot work."""
    if no_link(meta, e):
        return None
    repo = (meta or {}).get("repo_url") or ""
    if e.get("file", "").startswith("("):
        return None
    service = repositories.service(meta.get("repo_provider") or "") or repositories.by_address(repo)[0]
    if e.get("file") and service and repo.startswith("https://"):
        base = repo.rstrip("/").removesuffix(".git")
        sha = (e.get("commit_full") if e.get("history") else meta.get("repo_commit")) or "HEAD"
        if not re.fullmatch(r"[a-f0-9]{40}|HEAD", sha) or ".." in e["file"].split("/"):
            return None
        return service.line(base, sha, e["file"], e.get("line"))
    if e.get("url", "").startswith("http"):
        return e["url"]
    return None


UI_COPY = json.loads((Path(__file__).parent / "ui_copy.json").read_text(encoding="utf-8"))


def ui_rule(rule_id: str, field: str, default: str = "") -> str:
    """Screen-only wording for a rule. JSON/SARIF and stored findings keep the engine title."""
    return UI_COPY.get("rules", {}).get(rule_id, {}).get(field) or default


def ui_rule_of(report: dict | None):
    """ui_rule for one result: a scan of files has its own words for some checks, because nobody asks about a table."""
    said = places_files.rule_words(report)
    return lambda rid, field, default="": said.get(rid, {}).get(field) or ui_rule(rid, field, default)


def ui_step(label: str, field: str, **names) -> str:
    """Progress-step text from ui_copy.json, with {placeholders} filled in."""
    c = UI_COPY.get("steps_by_current_label", {}).get(label, {})
    text = c.get(field) or label
    for k, v in names.items():
        text = text.replace("{" + k + "}", v or "")
    return text


FRIENDLY = [  # scanner activity in standard product wording
    (r"^Opening (.+)$", r"Connecting to \1"),
    (r"^Inspecting (\d+) of (\d+) allowed pages$", r"Scanning page \1 of \2"),
    (r"^Checking the notice on (.+)$", r"Analyzing privacy notice (\1)"),
    (r"^Testing Reject on the homepage$", "Testing cookie consent: Reject"),
    (r"^Testing Accept on the homepage$", "Testing cookie consent: Accept"),
    (r"^Testing (.+) on the homepage$", "Testing cookie consent: before any choice"),
    (r"^Testing the preferences panel$", "Testing cookie preferences"),
    (r"^Comparing form fields with disclosures$", "Analyzing forms"),
    (r"^Preparing findings$", "Generating report"),
]


def friendly(message: str) -> str:
    """Rewrite a technical error message in plain words for the scan page."""
    import re

    for pat, rep in FRIENDLY:
        if re.match(pat, message):
            return re.sub(pat, rep, message)
    return message


from .criteria import criterion_of as crit_of  # noqa: E402

env.filters["query"] = lambda d: urlencode({k: v for k, v in d.items() if v not in ("", None)})
env.filters["day"], env.filters["moment"] = dates.day, dates.moment  # older names of the two below
env.filters["date"], env.filters["time"] = dates.day, dates.moment
env.globals.update(
    crit_of=crit_of, cite=cite, src_link=src_link, no_link=no_link, ui_rule=ui_rule, ui_step=ui_step, ui_copy=UI_COPY
)

DISCLAIMER = (
    "DPDP Guard reports automated technical indicators mapped to the Digital Personal Data Protection Act, 2023 "
    "and DPDP Rules, 2025. It is not legal advice and does not certify compliance. Obligations needing manual evidence "
    "require organisational records."
)

REPO_STEPS = ["Downloading repository", "Reading code files", "Reviewing repository controls"]
WEB_STEPS = ["Crawling website", "Testing consent banner"]
DB_STEPS = ["Connecting to database", "Reading database structure", "Sampling columns"]
FILE_STEPS = ["Looking at the files", "Reading the files", "Checking the values"]
STEPS = ["Queued", *REPO_STEPS, *WEB_STEPS, *DB_STEPS, *FILE_STEPS, "Applying DPDP rules", "Done"]


def steps_for(repo: bool, site: bool, db: bool = False, files: bool = False) -> list[str]:
    """Only the steps that apply to this scan's targets."""
    return (
        (REPO_STEPS if repo else [])
        + (WEB_STEPS if site else [])
        + (DB_STEPS if db else [])
        + (FILE_STEPS if files else [])
        + ["Applying DPDP rules"]
    )


def run_scan(
    repo_url=None,
    token=None,
    site_url=None,
    progress=lambda m: None,
    allow_local=False,
    suppressed=None,
    scan_id=None,
    outcome=lambda step, state: None,
    db_url=None,
    stop=None,
    detail=lambda m: None,
    site_settings=None,
    activity=None,
    mode=None,
    db_policy=None,
    changed_since=None,
    found=None,
    locate=None,
    picture=None,
    left_out=None,
    files=None,
    repo_access=None,
) -> dict:
    """found: optional callback receiving masked previews as scanners find them (live progress).
    locate: optional callback receiving the primary keys of rows to fix (In-depth database scans). They are never part
    of the returned report; the caller must keep them encrypted.
    picture: optional callback receiving {key, page, jpeg} for a few public pages of a website, masked. Never part of
    the returned report either.
    left_out: checks the person switched off (scope.py); they are reported as Not Tested.
    files: (the path of a folder or uploaded files, its label) for a scan of files instead of a database (file_source.py)."""
    from . import live

    with live.capture(found):
        return _run_scan(
            repo_url,
            token,
            site_url,
            progress,
            allow_local,
            suppressed,
            scan_id,
            outcome,
            db_url,
            stop,
            detail,
            site_settings,
            activity,
            mode,
            db_policy,
            changed_since,
            locate,
            picture,
            left_out,
            files,
            repo_access,
        )


def _run_scan(
    repo_url,
    token,
    site_url,
    progress,
    allow_local,
    suppressed,
    scan_id,
    outcome,
    db_url,
    stop,
    detail,
    site_settings,
    activity,
    mode,
    db_policy,
    changed_since,
    locate=None,
    picture=None,
    left_out=None,
    files=None,
    repo_access=None,
) -> dict:
    """Run the requested scans. A target that fails or finds nothing to scan makes the run INCOMPLETE:
    no score is given, because missing evidence must never look like a pass."""
    from . import modes, scope

    mode = modes.normalise(mode or (site_settings or {}).get("scan_mode"))
    M = modes.MODES[mode]
    results, inventory, errors, stats, targets, status = {}, {}, [], {}, {}, {}
    website_section = None
    if repo_url:
        current_step = REPO_STEPS[0]
        progress(current_step)

        def repo_event(message):
            nonlocal current_step
            if message not in REPO_STEPS:
                detail(message)
                return
            if message != current_step:
                outcome(current_step, "done")
                current_step = message
                progress(message)

        try:
            from urllib.parse import urlparse

            u = urlparse(repo_url)
            if u.username or u.password or u.query or u.fragment:
                repo_url = None
                raise ValueError("Remove credentials and query strings from repository URLs")
            r = scan_repo(
                repo_url,
                token,
                allow_local,
                repo_event,
                max_files=M["repo_files"],
                time_budget_s=M["repo_seconds"],
                changed_since=changed_since,
                own_types=(db_policy or {}).get("custom_types"),
                **({"access": repo_access} if repo_access else {}),
            )
            n = r["stats"].get("files_scanned", 0)
            inventory["repo"], stats["repo"] = r["inventory"], r["stats"]
            errors += r["errors"]
            if n:
                results["repo"], targets["repo"] = r, repo_url
                status["repo"] = {"state": "complete", "files_scanned": n}
            else:
                status["repo"] = {"state": "empty", "reason": "No source files were found to scan"}
        except Exception as e:
            msg = e.reason if isinstance(e, ScanError) else f"Repository inspection failed ({type(e).__name__})"
            errors.append(f"Repository scan failed: {msg}")
            status["repo"] = {"state": "failed", "reason": msg}
        state = status["repo"]["state"]
        if state == "complete":
            state = "partial" if r["stats"].get("timed_out") or r["stats"].get("files_over_limit") else "done"
            outcome(REPO_STEPS[1], state)
            state = "partial" if "CODE-SEC-003" in r.get("skipped", ()) else "done"
        outcome(current_step, state)
        for st in REPO_STEPS[REPO_STEPS.index(current_step) + 1 :]:
            outcome(st, "untested")
    if site_url:
        from .scanners.website import BrowserUnavailable, prepare_url, safe_url

        progress("Crawling website")
        try:

            def website_event(message):
                if message.startswith("Testing "):
                    progress(WEB_STEPS[1])
                elif message in ("Comparing form fields with disclosures", "Preparing findings"):
                    progress("Applying DPDP rules")
                detail(friendly(message))
                if activity is not None:
                    activity(friendly(message))

            site_url = safe_url(prepare_url(site_url))
            from .scanners.website import limits as web_limits

            ws = dict(site_settings or {})
            mw = modes.website(
                mode, web_limits()["page_cap"], ws.get("accept_journey", False), ws.get("preferences_journey", True)
            )
            if "page_limit" in ws:  # an explicit, smaller page limit narrows the mode; it never widens it
                mw["page_limit"] = min(int(ws["page_limit"]), mw["page_limit"])
            ws.update(mw)
            ws["cookie_choices"] = not scope.JOURNEYS <= set(left_out or ())
            ws["own_types"] = (db_policy or {}).get("custom_types")
            extra = {"picture": picture} if picture else {}
            w = scan_website(site_url, website_event, ws, **extra)
            inventory["website"] = w["inventory"]
            errors += w["errors"]
            website_section = w["website"]
            state = {"Completed": "complete", "Partial": "partial", "Failed": "failed"}[w["state"]]
            if state != "failed":
                results["website"], targets["website"] = w, site_url
            status["website"] = {"state": state, "pages_scanned": w["inventory"]["scope"]["inspected"]}
            if w["reason"]:
                status["website"]["reason"] = w["reason"]
        except BrowserUnavailable:
            errors.append(
                "Chromium could not start. Check CHROMIUM_PATH or run python -m playwright install chromium in the scanner environment."
            )
            status["website"] = {"state": "failed", "reason": errors[-1]}
        except ValueError:  # invalid or out-of-scope input
            site_url = None
            errors.append("Website address or scan settings could not be used")
            status["website"] = {"state": "failed", "reason": errors[-1]}
        except Exception as e:
            errors.append(f"Website scan failed: {type(e).__name__}")
            status["website"] = {"state": "failed", "reason": type(e).__name__}
        site_state = status["website"]["state"]
        crawled = inventory.get("website", {}).get("scope", {})
        crawl = "failed" if site_state == "failed" else ("partial" if crawled.get("failed") else "done")
        outcome(WEB_STEPS[0], crawl)
        journeys = (website_section or {}).get("observations", {}).get("journeys", {})
        states = {journeys.get(k, {}).get("state") for k in ("reject", "preferences", "accept")}
        consent = "failed" if "error" in states else ("done" if "completed" in states else "untested")
        outcome(WEB_STEPS[1], consent)
    db_label = None
    if db_url:
        from .scanners import access
        from .scanners.database import safe_label, scan_database

        try:
            db_label = safe_label(db_url)
        except Exception:
            db_label = "database"
        try:
            d = scan_database(
                db_url,
                progress,
                stop,
                max_values=M["db_values"],
                max_cells=M["db_cells"],
                time_budget_s=M["db_seconds"],
                policy=db_policy,
                locate=locate,
            )
            inventory["database"], stats["database"] = d["inventory"], d["stats"]
            errors += d["errors"]
            n = d["stats"]["tables_scanned"]
            if n and d["stats"]["complete"]:
                results["database"], targets["database"] = d, db_label
                status["database"] = {"state": "complete", "tables_scanned": n}
            elif n:
                results["database"], targets["database"] = d, db_label
                status["database"] = {
                    "state": "partial",
                    "reason": "Stopped by user before every table was sampled"
                    if (stop and stop.is_set())
                    else said
                    if "held" in (seen := d["inventory"].get("looked", {}))
                    and (said := access.not_whole(seen["part"], seen["refused"]))
                    else "Budget reached before every table was sampled",
                }
            else:
                status["database"] = {"state": "empty", "reason": "No tables were found"}
        except Exception as e:  # never echo the connection string: it may hold a password
            from .scanners import connect

            stopped = connect.why(e, db_url.split(":")[0].split("+")[0])
            known = stopped.text != connect.OTHER
            msg = stopped.text if known else f"Check database access and read permissions ({type(e).__name__})"
            errors.append(f"Database scan failed: {msg[:300]}")
            status["database"] = {"state": "failed", "reason": msg[:300]}
        for st in DB_STEPS:
            outcome(st, "done" if status["database"]["state"] == "complete" else status["database"]["state"])
    if files:  # read like a database, and shown like one: every screen, check and export stays the same
        d, db_label = _files(files, mode, progress, detail, outcome, stop, db_policy, locate, errors, status), files[1]
        if d:
            inventory["database"], stats["database"] = d["inventory"], d["stats"]
            if d["stats"]["tables_scanned"]:
                results["database"], targets["database"] = d, db_label
            if notice := d.pop("notice", None):
                results["website"], targets["website"] = notice, db_label
                website_section = notice["website"]
    progress("Applying DPDP rules")
    scope.apply(results, left_out)
    ev = engine.evaluate(results, targets, suppressed or {})
    outcome("Applying DPDP rules", "done")
    incomplete = [k for k, v in status.items() if v["state"] != "complete"]
    # complete: every target finished; partial: usable evidence with gaps; failed: nothing usable (WS-05, AC-20)
    run_state = "complete" if status and not incomplete else ("partial" if results else "failed")
    ev.pop("meta")
    if run_state != "complete":
        names = {"repo": "repository", "website": "website", "database": "files" if files else "database"}
        why = (
            "; ".join(f"{names[k]}: {status[k].get('reason', status[k]['state'])}" for k in incomplete)
            or "nothing was scanned"
        )
        ev["summary"] = [
            f"Scan {'partial' if run_state == 'partial' else 'failed'} ({why}). Missing evidence is not a pass: "
            f"results below cover only what was checked."
        ] + ev["summary"]
    report = {
        "meta": {
            # names of the organisation's own types, so the report can label what a scan listed
            **(
                {"own_types": {t["key"]: t["name"] for t in own}}
                if (own := (db_policy or {}).get("custom_types"))
                else {}
            ),
            "scan_id": scan_id,
            "repo_commit": stats.get("repo", {}).get("commit"),
            "repo_branch": stats.get("repo", {}).get("branch"),
            **({"repo_provider": repo_access["provider"]} if repo_access else {}),
            "repo_url": repo_url,
            "site_url": site_url,
            **({"cut_links": cut} if (cut := _cut_links(website_section)) else {}),
            "db_label": db_label,
            "tool_version": __version__,
            "scanned_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
            "scan_date": date.today().isoformat(),
            "targets": list(results),
            "run_state": run_state,
            "target_status": status,
            "schema": "dpdp-guard-report/3.0",
            "scan_mode": mode,
            **({"left_out": sorted(left_out)} if left_out else {}),
            "mode_limits": {k: M[k] for k in M if k not in ("label", "summary")} | {"journeys": list(M["journeys"])},
        },
        **({"website": website_section} if website_section else {}),
        **ev,
        "inventory": inventory,
        "stats": stats,
        "errors": errors,
        "disclaimer": DISCLAIMER,
    }

    return points.snapshot(report)


def _files(files, mode, progress, detail, outcome, stop, policy, locate, errors: list, status: dict) -> dict | None:
    """Scan a folder or uploaded files. The state goes to status["database"]: a file that could not be read makes it
    partial, never complete. What the scanner says of itself is turned into the words of files."""
    from .scanners import files as scanner

    place, label = files
    words, at = UI_COPY["files"]["progress"], -1

    def event(message):
        nonlocal at
        if at == 2 or message == "Connecting to database":  # the copy is made: from here it is read like a database
            now, says = 2, words.get(message, message)
        else:
            now, says = int(message != FILE_STEPS[0]), message
        if now != at:
            if at >= 0:
                outcome(FILE_STEPS[at], "done")
            at = now
            progress(FILE_STEPS[now])
        if says and says not in FILE_STEPS:
            detail(says)

    try:
        d = places_files.neutral(
            scanner.scan_files(
                place, event, stop, **modes.files(mode), policy=policy, locate=locate, name=file_source.said(label)
            )
        )
    except Exception as e:  # the message of an unknown fault may hold a value or a path: only its kind is said
        why = f"The files could not be read ({type(e).__name__})"
        errors.append(why)
        status["database"] = {"state": "failed", "reason": why}
        for n, st in enumerate(FILE_STEPS):
            outcome(st, "done" if n < at else "failed" if n == max(at, 0) else "untested")
        return None
    errors += d["errors"]
    n, closed = d["stats"]["tables_scanned"], len(d["inventory"]["files"]["not_opened"])
    state: dict = {"state": "complete", "tables_scanned": n}
    if not n:
        state = {"state": "empty", "reason": "No file with rows or lines could be read"}
    elif not d["stats"]["complete"]:
        why = f"{closed:,} file{'s' if closed != 1 else ''} could not be opened" if closed else "Not every row was read"
        state = {
            "state": "partial",
            "reason": "Stopped by you before every file was read" if stop and stop.is_set() else why,
        }
    status["database"] = state
    how = {"complete": "done"}.get(state["state"], state["state"])
    for st, says in zip(FILE_STEPS, ("done", how, "done" if n else "untested"), strict=True):
        outcome(st, says)
    return d


def fix_examples() -> dict:
    """Fix snippets per rule and language (rulepack/fixes.yaml)."""
    import yaml

    path = rulepack.ROOT / "fixes.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}


def render_html(
    report: dict,
    scan_id: str | None = None,
    printable=False,
    auth=False,
    assessment=None,
    user=None,
    can=None,
    auth_mode=None,
    expand=None,
    rows_to_fix=None,
    pictures=None,
    since=None,
    plan=None,
    request=None,
) -> str:
    """Render the report page for a scan. plan: {work, again, people_names} for a result shown as places. rows_to_fix: decrypted row locators, for the signed-in page only.
    pictures: {key: page} of the page pictures kept for the scan. since: when each gap was first seen (record.py)."""
    from . import assurance, findings, points
    from .auth import ROLES

    rules = places_files.rules_for(report, rulepack.load()["rules"])
    a = assessment or report.get("assessment") or assurance.assess(report)
    if "review_items" not in report:
        report = engine.reviewed(report, {})
    pts = points.compute(report, a, UI_COPY.get("manual_review", {}))
    places_files.reword(report, pts)
    places_files.upload_words(report, pts)
    from collections import Counter
    from datetime import date as _date

    today = _date.today()
    by_day = Counter(o.get("effective") for o in report.get("obligations", []) if o.get("effective"))
    deadlines = [
        {
            "date": d,
            "label": dates.day(d),
            "duties": n,
            "days": (_date.fromisoformat(d) - today).days,
        }
        for d, n in sorted(by_day.items())
    ]
    told = findings.build(report, pts, pictures, (rows_to_fix or {}).get("by"))
    summary = None if printable else told
    PL = places.screens(report, summary, since, **(plan or {})) if summary and scan_id else None
    return env.get_template("report.html").render(
        request=request,
        r=report,
        rtf=rows_to_fix or {},
        summary=summary,
        PL=PL,
        every=every_column_view(report) if PL else None,
        STATUS=places.STATUS,
        at={},
        kind_of=lambda p: p["kind"],
        today=today.isoformat(),
        since=since or {},
        scan_id=scan_id,
        printable=printable,
        rules=rules,
        ui_rule=ui_rule_of(report),
        a=a,
        user=user,
        can=can or (lambda p: True),
        pts=pts,
        role_names=ROLES,
        deadlines=deadlines,
        obls={o["id"]: o for o in rulepack.load()["obligations"]},
        auth_mode=auth_mode,
        dismiss_reasons=points.DISMISS_REASONS,
        fix_snippets={rid: examples_for(report, rid) for rid in fix_examples()},
        four={i["rule_id"]: i for i in told["items"]} if printable and told else {},
        shown_code=lambda found: findings.shown(report, found),
        fix_examples=lambda rid, i: examples_for(report, rid, i["evidence"].get("places") or []),
        expand=expand,
    )


def _marked(text: str, names) -> Markup:
    """A line of code with the names of the fields marked. Everything is escaped first."""
    out = str(escape(text))
    if names:
        words = "|".join(re.escape(str(escape(n))) for n in sorted(names, key=len, reverse=True))
        out = re.sub(rf"(?<![\w])({words})(?![\w])", r"<mark>\1</mark>", out)
    return Markup(out)


env.globals["marked"] = _marked


def places_of(report, scan_id, since=None, plan=None) -> dict | None:
    """The places of a result as the screens show them, for the lists people download."""
    from . import assurance, findings, points

    if "review_items" not in report:
        report = engine.reviewed(report, {})
    a = report.get("assessment") or assurance.assess(report)
    summary = findings.build(report, points.compute(report, a, UI_COPY.get("manual_review", {})))
    return places.screens(report, summary, since, **(plan or {}))


def render_place(report, scan_id, key, name, since=None, plan=None, rows_to_fix=None, **who) -> str | None:
    """The page of one place, or None when it is not on the list. who: user, can, auth_mode, own, own_org, can_check."""
    from datetime import date as _date

    from . import findings, place_sql, points
    from .auth import ROLES

    built = next((b for b in places.builds(report) if any(x["key"] == key for x in b["places"])), None)
    if not built:
        return None
    p = next(x for x in built["places"] if x["key"] == key)
    backend = ((report.get("inventory") or {}).get("database") or {}).get("backend") or ""
    p["law"] = findings.law(p["lead"], p["findings"][0].get("ref") or [])
    p["ways"] = places.fixes(p)
    plan = plan or {}
    undeclared = places.undeclared(report)
    return env.get_template("place.html").render(
        r=report,
        p=p,
        view=places.table_view(p, report),
        look=place_sql.look(p, backend),
        readers=place_sql.readers(p["group"], backend),
        access=places.access_of(p, report),
        look_file=places_files.look(p),
        words={
            **(findings.words()["rules"].get(p["lead"]) or {}),
            **places_files.rule_words(report).get(p["lead"], {}),
        },
        ask=findings.question(p["lead"], [f["evidence"] for f in p["findings"]]),
        work=(plan.get("work") or {}).get(p["group"]) or {},
        again=(plan.get("again") or {}).get(key),
        seen=(since or {}).get(p["lead"]),
        undeclared=[x for x in p["what"].split(", ") if x in undeclared],
        fixrows=(
            {f"{x['table']}.{x['column']}": x for x in (rows_to_fix or {}).get("consent") or []}
            | ((rows_to_fix or {}).get("by") or {})
        ).get(key),
        until=(rows_to_fix or {}).get("until"),
        reasons=points.DISMISS_REASONS,
        STATUS=places.STATUS,
        kind_of=lambda p: p["kind"],
        marked=_marked,
        team=(built.get("owners") or {}).get(p["group"]),
        others=sum(x["lead"] == p["lead"] for x in built["places"]) - 1,
        today=_date.today().isoformat(),
        name=name,
        scan_id=scan_id,
        printable=False,
        role_names=ROLES,
        **who,
    )


_LANGUAGE = {"py": "python", "js": "javascript", "ts": "javascript", "jsx": "javascript", "tsx": "javascript"}
_LANGUAGE |= {"mjs": "javascript", "cjs": "javascript", "java": "java", "kt": "java"}
_PROGRAMS = {"python", "javascript", "java", "go", "php", "csharp"}  # an example in another one of these helps nobody


def languages(report: dict) -> set[str]:
    """The languages a project is written in: those of at least one file in five."""
    stats = (report.get("stats") or {}).get("repo") or {}
    n = {"python": stats.get("python_parsed") or 0}
    for k, v in (stats.get("syntax_parsed") or {}).items():
        lang = {"typescript": "javascript", "tsx": "javascript", "c_sharp": "csharp"}.get(k, k)
        n[lang] = n.get(lang, 0) + (v or 0)
    return {k for k, v in n.items() if v and v * 5 >= sum(n.values())}


def examples_for(report: dict, rule_id: str, places=()) -> dict:
    """The fix example in the language of the file with the finding; for something that was not found anywhere, in the
    language of the project. None in that language: no example, the words say it."""
    examples = fix_examples().get(rule_id) or {}
    files = {lang for e in places if (lang := _LANGUAGE.get((e.get("file") or "").rsplit(".", 1)[-1]))}
    wanted = files or languages(report)
    return {k: v for k, v in examples.items() if k in wanted or k not in _PROGRAMS}


def render_finding(
    report, scan_id, rule_id, name, assessment=None, rows_to_fix=None, pictures=None, since=None, **who
) -> str | None:
    """The page of one finding, or None when the check needs no work. who: user, can and auth_mode for the frame."""
    from . import assurance, findings, points
    from .auth import ROLES

    if "review_items" not in report:
        report = engine.reviewed(report, {})
    a = assessment or report.get("assessment") or assurance.assess(report)
    pts = points.compute(report, a, UI_COPY.get("manual_review", {}))
    places_files.reword(report, pts)
    s = findings.build(report, pts, pictures, (rows_to_fix or {}).get("by"))
    ids = [i["rule_id"] for i in s["items"]] if s else []
    if rule_id not in ids:
        return None
    n = ids.index(rule_id)
    return env.get_template("finding.html").render(
        r=report,
        i=s["items"][n],
        seen=(since or {}).get(rule_id),
        total=len(ids),
        prev=ids[n - 1] if n else None,
        next=ids[n + 1] if n + 1 < len(ids) else None,
        name=name,
        scan_id=scan_id,
        printable=False,
        snippets=examples_for(report, rule_id, s["items"][n]["evidence"].get("places") or []),
        rows_ready=bool(rows_to_fix),
        role_names=ROLES,
        **who,
    )


def render_pdf(
    report: dict, title="", organisation="", at: float | None = None, mine: list[dict] | None = None
) -> bytes:
    """Render the report as a PDF with the bundled Chromium."""
    from playwright.sync_api import sync_playwright

    from . import printed

    html = printed.html(report, title, organisation, at, mine)
    with sync_playwright() as p:
        b = _launch(p)
        pg = b.new_context(offline=True).new_page()  # a report needs nothing from outside
        pg.set_content(html, wait_until="load")
        pdf = pg.pdf(
            format="A4",
            print_background=True,
            margin={"top": "12mm", "bottom": "14mm", "left": "10mm", "right": "10mm"},
            display_header_footer=True,
            header_template="<span></span>",
            footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#888">DPDP Guard report · page <span class="pageNumber"></span>/<span class="totalPages"></span></div>',
        )
        b.close()
    return pdf


def public_json(report: dict) -> dict:
    """Expose technical and evidence ledgers without reviewer notes or document names."""
    r = copy.deepcopy(report)
    if "website" in r.get("inventory", {}):
        r["inventory"]["website"].pop("screenshot", None)
    r.pop("website_readiness", None)
    for duty in r.get("assessment", {}).get("duties", {}).values():
        duty["evidence"] = [
            {k: item.get(k) for k in ("id", "kind", "status", "expires_at")} for item in duty.get("evidence", [])
        ]
    if r.get("model_version") == points.VERSION:
        p = points.compute(r)
        places_files.upload_words(r, p)
        r["readiness"] = {k: p[k] for k in ("version", "technical", "evidence", "gate", "checks", "manual")}
        r["readiness"]["gate"] = {**p["gate"], "reason": gate_reason(p["gate"]["reason"])}
        r["score"] = p["technical"]["score"]
        r["areas"] = areas_json(p, r.get("meta"))
    else:
        r.pop("readiness", None)
        r["score"] = None
    return r if SHOW_SCORE else without_score(r)


SCORE_KEYS = {"score", "points", "earned", "available", "possible", "rating", "grade", "provisional", "explain"}
SCORE_KEYS |= {"evidence_score", "score_delta", "previous_score", "lowest_score", "decided", "cap", "headline"}


def without_score(data):
    """v3: the same data with every score, grade and points field taken out (exports and summaries)."""
    if isinstance(data, dict):
        return {k: without_score(v) for k, v in data.items() if k not in SCORE_KEYS}
    if isinstance(data, list):
        return [without_score(v) for v in data]
    return data


def areas_json(p: dict, meta: dict | None = None) -> dict:
    """The 10 DPDP areas in their fixed order with one state and reason each, plus the v3 headline counts."""
    h = dashboard.areas_and_issues(p)
    return {
        "met": h["areas_met"],
        "answered": h["areas_answered"],  # no scan can test these; good answers, never counted as met
        "total": h["areas_total"],  # the areas this scan tests
        "scope": h["areas_scope"],  # all DPDP areas (10); the list below has each one with its state
        "issues": h["issues"],
        "clear_results": h["checks_clear"],
        "checks_known": h["checks_known"],
        "need_review": h["checks_review"],
        "release_gate": p["gate"]["status"],
        "list": [
            {
                "key": c["key"],
                "area": c["label"],
                "state": c["state"],
                "reason": criteria.shown_reason(c, bool(p.get("public")), criteria.present_kinds(meta)),
                "ref": c["ref"],
            }
            for c in p["criteria"]["criteria"]
        ],
        "disclaimer": points.DISCLAIMER,
    }


SARIF_LEVEL = {"BLOCKER": "error", "CRITICAL": "error", "MAJOR": "warning", "MINOR": "note", "INFO": "note"}


def to_sarif(report: dict) -> dict:
    """SARIF 2.1.0 (FR-15.1). Repo findings use file locations; website findings use the URL as artifact."""
    rules = rulepack.load()["rules"]
    used = sorted({f["rule_id"] for f in report["findings"]})
    sarif_rules = [
        {
            "id": rid,
            "name": rid.replace("-", ""),
            "shortDescription": {"text": rules[rid]["title"]},
            "fullDescription": {"text": rules[rid]["rationale"]},
            "help": {"text": rules[rid]["remediation"]},
            "defaultConfiguration": {"level": SARIF_LEVEL[rules[rid]["severity"]]},
            "properties": {
                "dpdp_ref": rules[rid]["ref"],
                "obligations": rules[rid]["obligations"],
                "confidence": rules[rid].get("confidence", "Possible"),
                "severity": rules[rid]["severity"],
                "tags": ["privacy", "dpdp"],
            },
        }
        for rid in used
    ]
    results = []
    for f in report["findings"]:
        ev = f["evidence"]
        uri = (
            ev.get("file")
            if ev.get("file") and not ev["file"].startswith("(")
            else (ev.get("url") or ev.get("file") or "")
        )
        loc = {"physicalLocation": {"artifactLocation": {"uri": uri.lstrip("/") if uri else "."}}}
        if ev.get("line"):
            loc["physicalLocation"]["region"] = {"startLine": int(ev["line"])}
        results.append(
            {
                "ruleId": f["rule_id"],
                "level": SARIF_LEVEL[f["severity"]] if f["confidence"] == "Confirmed" else "note",
                "properties": {
                    "outcome": report.get("checks", {}).get(f["rule_id"], {}).get("outcome", "Informational")
                },
                "message": {"text": f"{f['title']}. {ev.get('snippet', '')} (DPDP {', '.join(f['ref'])})"},
                "locations": [loc],
                "partialFingerprints": {"dpdpGuard/v1": f["fingerprint"]},
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "DPDP Guard",
                        "version": __version__,
                        "informationUri": "https://github.com/namrathsridhar-pixel/dpdp-guard",
                        "rules": sarif_rules,
                    }
                },
                "results": results,
                "properties": {
                    **({"score": report["score"]} if SHOW_SCORE else {}),
                    "risk": report["risk"],
                    "readiness": report.get("readiness") if SHOW_SCORE else without_score(report.get("readiness")),
                    "run_state": report.get("meta", {}).get("run_state"),
                    "rulepack_version": report["rulepack_version"],
                },
            }
        ],
    }


def exit_code(report: dict, fail_on: str | None, include_possible: bool = False) -> int:
    """Model 4.0 release gate (SCORE-04): 1 = Fail, 2 = insufficient evidence or incomplete scan, 0 = Pass.
    fail_on is an explicit extra CLI threshold, documented separately from the canonical gate."""
    if fail_on:  # explicit severity threshold: incomplete first, then findings at or above the level
        snap = report.get("assessment_snapshot") or {}
        if report.get("meta", {}).get("run_state") != "complete" or not snap.get(
            "conclusive", 1 if report.get("score") is not None else 0
        ):
            return 2  # nothing conclusive can never pass a threshold either
        return 1 if gate(report, fail_on, include_possible) else 0
    status = report.get("readiness", {}).get("gate", {}).get("status")
    return 1 if status == "Fail" else 0 if status == "Pass" else 2


def gate(report: dict, fail_on: str | None, include_possible: bool = False) -> bool:
    """True when the quality gate fails (FR-15.2). Only Confirmed findings block unless include_possible."""
    if not fail_on:
        return False
    if fail_on.upper() == "CRITICAL" and (report.get("comparison") or {}).get("comparable"):
        if points.compute(report)["gate"]["status"] == "Fail":
            return True
    limit = engine.SEV_ORDER.index(fail_on.upper())
    return any(
        engine.SEV_ORDER.index(f["severity"]) <= limit
        and (include_possible or f.get("confidence", "Possible") == "Confirmed")
        for f in report["findings"]
    )


def scan_summary(report: dict) -> dict:
    """Small, safe summary kept beside each scan for lists (no evidence, no values). Points here are as scanned,
    before any later reviewer decisions or manual evidence."""
    meta, w = report.get("meta", {}), report.get("website") or {}
    p = points.compute(report, report.get("assessment"))
    out = {
        "model_version": points.VERSION,
        "gate": p["gate"]["status"],
        "mode": p["mode"],
        "evidence_score": p["evidence"]["score"],
        "run_state": meta.get("run_state"),
        "targets": sorted((meta.get("target_status") or {}).keys()),
        "issues": {k: v for k, v in report.get("severity_counts", {}).items() if v},
        "score": p["score"],
        "level": p["rating"],
        "coverage": p["coverage"],
        "earned": p["earned"],
        "possible": p["available"],
        "to_fix": p["to_fix"],
        "to_review": p["to_review"],
        "not_checked": p["not_checked"],
    }
    if w.get("rules"):
        scope = (w.get("observations") or {}).get("scope", {})
        out["website"] = {
            "state": w.get("run_state"),
            "pages": scope.get("inspected", 0),
            "failed": w.get("rule_counts", {}).get("Failed", 0),
            "review": w.get("rule_counts", {}).get("Needs Review", 0),
        }
    return out


def pr_summary(report: dict) -> str:
    """Markdown for a pull-request comment: gate, areas met, issues, failed checks with file and line, and the law.
    Masked only."""
    from . import issues

    p = points.compute(report, report.get("assessment"))
    h = dashboard.areas_and_issues(p)
    st = (report.get("stats") or {}).get("repo") or {}
    scope = (
        f"{st.get('files_scanned', 0)} changed file(s) since `{st.get('changed_since')}`"
        if st.get("pr_mode")
        else f"{st.get('files_scanned', 0)} of {st.get('files_in_scope', st.get('files_scanned', 0))} files"
    )
    areas = dashboard.areas_line(h) if not h["older"] else "Older scan, numbers of its day"
    lines = [
        f"### DPDP Guard · Release gate: **{p['gate']['status']}**",
        "",
        f"{gate_reason(p['gate']['reason'])}  ",
        f"Scope: {scope} · {areas} · {issues.in_report(report)['words']}",
        "",
    ]
    if SHOW_SCORE:  # v3 switched the score off; DPDP_SHOW_SCORE=1 brings it back
        lines.insert(
            3,
            "Compliance score: "
            + (f"{p['score']}/100 ({p['explain'].get('grade')})" if p["score"] is not None else f"none ({p['reason']})")
            + "  ",
        )
    rules = rulepack.load()["rules"]
    fails = [f for f in report.get("findings", []) if f.get("confidence") == "Confirmed" and f["severity"] != "INFO"]
    if fails:
        lines += ["| Severity | Check | Where | Law |", "|---|---|---|---|"]
        for f in fails[:25]:
            e = f["evidence"]
            where = (e.get("file") or e.get("url") or "") + (f":{e['line']}" if e.get("line") else "")
            lines.append(
                f"| {f['severity'].title()} | {f['rule_id']} {rules.get(f['rule_id'], {}).get('title', '')} | "
                f"`{where}` | {', '.join(f.get('ref') or [])} |"
            )
    else:
        lines.append("No confirmed failure in the scanned code.")
    lines += ["", f"_{points.DISCLAIMER}_"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- Personal data tab (v4 UI)
_SEC_RULES = {
    "DB-SEC-001",
    "DB-SEC-002",
    "DB-SEC-003",
    "DB-SEC-004",
    "DB-CON-001",
    "DB-INV-003",
    "DB-RET-001",
    "DB-RET-002",
    "DB-CHD-001",
}


VERDICT = {"ok": "OK", "failed": "Failed", "review": "Needs review", "info": "Link"}


def _how_by_value(cats) -> str:
    """How the values of a column were recognised: by checksum, by format, or by format and column name."""
    d = protection._data()
    found = {(d["found_by"].get(c) or {}).get("how", "format") for c in cats}
    return " · ".join(d["how_label"][h] for h in ("checksum", "format", "context", "list") if h in found)


def _percent(share: float) -> str:
    """The statistical "rule of three": nothing seen in n rows means at most 3/n of all rows, with 95% confidence."""
    return f"{100 * share:.0f}%" if share >= 0.01 else f"{100 * share:.1f}%"


def coverage_box(report: dict) -> list[dict]:
    """What a database scan looked at and what it did not: {title, text, state (yes, part, no)} per line. Reports made
    before these numbers were kept show only the lines they have."""
    st = ((report or {}).get("stats") or {}).get("database") or {}
    if "columns_total" not in st:
        return []
    types = datatypes.catalogue()
    values = bool(st.get("mode_values_per_column"))
    n = lambda k, one: f"{st.get(k, 0):,} {one}{'s' if st.get(k, 0) != 1 else ''}"
    proof = [t["label"] for t in types if t["fails"]]
    named = [t["label"] for t in types if not t["how"] and t["read"]]
    quick = "Not in this scan: Quick reads names and types only, never a value"
    out = [
        ("Checked by value", f"{n('columns_read', 'column')} read for: " + ", ".join(proof), "yes")
        if values
        else ("Checked by value", quick, "no")
    ]
    out.append(("Found by column name only", ", ".join(named), "part"))
    out.append(
        (
            "Names and addresses in text",
            f"{n('free_text_columns', 'text column')} compared with a small offline list of Indian names and places. A name outside the list is not found. No AI is used",
            "part",
        )
        if values
        else ("Names and addresses in text", quick, "no")
    )
    if searched := st.get("every_row"):
        n_t, left = searched.get("tables") or 0, searched.get("left") or 0
        if n_t or left:
            out.append(
                (
                    "Rare numbers",
                    f"every row of {n_t:,} table{'s' if n_t != 1 else ''} was searched for Aadhaar, PAN, card, UPI and ABHA numbers, and for passport, voter ID, licence and "
                    "bank numbers that a word names"
                    + (
                        f"; {left:,} not, or not to the end, because of size, time or too many look-alikes"
                        if left
                        else ""
                    ),
                    "part" if left else "yes",
                )
            )
        rows = st.get("rows_for_each_column") or 0
        if rows and n_t + left:
            out.append(
                (
                    "What has no number format",
                    f"names, addresses and illnesses in text can only be seen in the {rows:,} rows we read. Where we saw none, "
                    f"we can be 95% sure that fewer than {_percent(3 / rows)} of the rows hold one we would recognise",
                    "part",
                )
            )
    out.append(
        (
            "Linked tables",
            f"{n('linked_columns', 'column')} lead to a person, directly or through up to 3 tables",
            "yes",
        )
    )
    out.append(
        (
            "JSON fields",
            f"{n('json_columns', 'JSON column')} read field by field" if values else quick,
            "yes" if values else "no",
        )
    )
    files = f"{n('binary_columns', 'file column')}; images or PDFs seen in {st.get('file_columns', 0)}. Recognised by the first bytes, never opened"
    if not st.get("binary_columns"):
        files = "No column that holds files"
    out.append(("Stored files", files if values else quick, "part" if values else "no"))
    if values:
        how = ", ".join(
            f"{m} ({k} table{'s' if k != 1 else ''})" for m, k in (st.get("sampling_methods") or {}).items()
        )
        out.append(
            (
                "How rows were chosen",
                (how[:1].upper() + how[1:] or "No rows to read")
                + f". Up to {st.get('rows_for_each_column') or st['mode_values_per_column']} values per column",
                "yes",
            )
        )
    if links := st.get("value_links"):
        left = links.get("left") or 0
        said = f"{links.get('compared', 0):,} pairs of columns compared by their values, {links.get('found', 0)} links found"
        out.append(
            (
                "Links between tables",
                "Keys and column names" + (f"; {said}" if links.get("compared") or left else ""),
                "part" if left else "yes",
            )
        )
    missed = [f"{n('columns_unread', 'password, OTP or key column')} (never read, by design)"]
    if st.get("tables_skipped"):
        missed.append(f"{n('tables_skipped', 'table')} over the limit")
    if st.get("cells_capped"):
        rows, promised = st.get("rows_for_each_column") or 0, st.get("mode_values_per_column") or 0
        missed.append(
            f"values in {n('tables_unsampled', 'table')}, the least likely to be personal (sample limit reached)"
            if st.get("tables_unsampled")
            else f"more than {rows} rows of each column, so that every table could be read (sample limit)"
            if 0 < rows < promised
            else "some values: the sample limit was reached"
        )
    if (st.get("value_links") or {}).get("left"):
        missed.append(f"{st['value_links']['left']:,} pairs of columns that may link two tables (limit reached)")
    if not st.get("complete", True):
        missed.append("tables the time limit or an error left out")
    out.append(("Not read", "; ".join(missed), "no"))
    return [{"title": a, "text": b, "state": c} for a, b, c in out]


def personal_data_view(report: dict) -> dict:
    """The database report's Personal data tab, built from what the scan already stored: one line per column, grouped
    by table, with a real type, how it was found, an honest count, a protection state and the issues it raises.
    Only labels, names and counts: no value from the database is ever stored or shown."""
    inv = ((report or {}).get("inventory") or {}).get("database") or {}
    findings, said = (report or {}).get("findings") or [], ui_rule_of(report)
    ordinary = lambda t: t["place"] == "app" and places_files.is_about(report)  # a file is no table of an application
    issues: dict = {}
    for f in findings:
        rid = f.get("rule_id", "")
        if rid not in _SEC_RULES:
            continue
        e = f.get("evidence") or {}
        key = (e.get("table") or "", e.get("column") or "")
        title = said(rid, "title", f.get("title") or rid)
        item = {"rule_id": rid, "title": title, "severity": f.get("severity", ""), "ref": f.get("ref") or []}
        item["failed"] = f.get("confidence") == "Confirmed"
        bucket = issues.setdefault(key, [])
        if rid not in {i["rule_id"] for i in bucket}:
            bucket.append(item)
        if rid in ("DB-SEC-003", "DB-SEC-004") and not e.get("column"):  # raised for the table: name it on its columns
            for w in e.get("where") or []:
                table, _, column = str(w).rpartition(".")
                named = issues.setdefault((table, column), [])
                if table and rid not in {i["rule_id"] for i in named}:
                    named.append(item)
    types = datatypes.categories([{"key": k, "name": v} for k, v in (inv.get("types") or {}).items()])
    tables, summary = [], {"readable": 0, "protected": 0, "review": 0, "inventory": 0, "not_sampled": 0, "columns": 0}
    for t in inv.get("tables") or []:
        cols = []
        for c in t.get("columns") or []:
            sampled = c.get("sampled") or 0
            vals = {k: v for k, v in (c.get("values") or {}).items() if (v or {}).get("count")}
            observed = {k: n for k, n in (c.get("observed") or {}).items() if n}
            cat, exact = c.get("category") or "", ""
            labels = [c["label"]] if c.get("label") else []
            found = [(types.get(k) or {}).get("label") or k.replace("_", " ").title() for k in [*vals, *observed]]
            labels += [x for x in dict.fromkeys(found) if x not in labels]
            if not labels and c.get("related"):
                labels = ["Link to a person"]
            label = ", ".join(labels) or "Personal data"
            if vals:
                how, conf = _how_by_value(vals), "High"
                n = matched_rows(c)
                rows = f"{n} of {sampled} sampled values"
                top = max(vals.values(), key=lambda v: v["count"])
                total = t.get("rows_estimate") or 0
                if t.get("sampling") == "every row":
                    exact = "every row was read"
                elif top.get("searched"):
                    rows = "not in the sample; found by searching every row"
                    exact = f"{top.get('exact') or top['count']:,} rows match in the whole table"
                elif top.get("exact"):
                    exact = f"{top['exact']:,} rows match in the whole table"
                elif "exact" in top and total > sampled:
                    exact = f"about {round(total * top['count'] / sampled):,} rows (estimated from the sample)"
            elif observed:
                how, conf = _how_by_value(observed), "High"
                n = max(observed.values())
                rows = f"{n} of {sampled} sampled values"
            elif c.get("possible") and not cat:
                maybe = max(c["possible"], key=c["possible"].get)
                label = f"{(types.get(maybe) or {}).get('label', maybe.capitalize())} (possible)"
                how, conf = "Offline name and place list", "Medium"
                if maybe == "IDENTIFIER":
                    how, conf = "Column statistics", "Low"
                if maybe == "FILE":
                    label = "Documents or images (may be ID scans)"
                    how, conf = "File type from the first bytes: " + ", ".join(sorted(c.get("files") or {})), "Medium"
                rows = f"{c['possible'][maybe]} of {sampled} sampled values"
                if maybe == "FILE":
                    rows = f"{c['possible'][maybe]} files recognised in the rows checked"
            elif c.get("related") and not cat:
                how, conf, rows = f"Joins {c['related']}", "Medium", "linked table"
            elif sampled:
                how, conf = "By column name", "Medium"
                looks = (c.get("protection") or {}).get("observed")
                rows = f"{sampled} values read"
                if looks != protection.STATE_LABEL["readable"]:  # never "none readable" next to a "Readable" label
                    unknown = looks == protection.STATE_LABEL["unclear"]
                    rows = f"{sampled} values checked, {'no known format' if unknown else 'none readable'}"
            else:
                how, conf = "By column name", "Medium"
                rows = "values not read" if cat == "CREDENTIAL" else "not sampled"
            if cat == "CREDENTIAL":
                prot, state = "Not read (password, OTP or token)", "not_sampled"
            elif vals:
                prot, state = "Readable", "readable"
            elif c.get("protected"):
                prot, state = "Protected (name shows encryption, hashing or masking)", "protected"
            elif c.get("sensitive") and sampled:
                prot, state = "No readable values; protection not shown", "review"
            elif c.get("sensitive"):
                prot, state = "Protection not shown", "review"
            elif observed:
                prot, state = "Readable: allowed in app tables with access controls", "inventory"
            elif c.get("related") and not cat:
                prot, state = "Link only: no personal values in this column", "inventory"
            elif sampled:
                prot, state = "No readable values found", "inventory"
            else:
                prot, state = "Not sampled", "not_sampled"
            col_issues = issues.get((t.get("name", ""), c.get("name", "")), [])
            if any(i["rule_id"] == "DB-SEC-001" for i in col_issues):
                state = "readable"
            p = c.get("protection") or {}  # one verdict per column (absent in reports made before it existed)
            if p:
                prot = p["observed"]
                state = {"failed": "readable", "review": "review", "info": "inventory"}.get(p["state"]) or (
                    "inventory" if p["observed"] == protection.STATE_LABEL["readable"] else "protected"
                )
                if p["observed"] == protection.STATE_LABEL["none"] and p["state"] == "ok":
                    state = "not_sampled"
            summary[state] += 1
            summary["columns"] += 1
            cols.append(
                {
                    "name": c.get("name", ""),
                    "db_type": c.get("type", ""),
                    "label": label,
                    "how": how,
                    "confidence": conf,
                    "rows": rows,
                    "exact": exact,
                    "json": [
                        f"{path}: {', '.join((types.get(k) or {}).get('label') or k for k in kinds)}"
                        for path, kinds in (c.get("json") or {}).items()
                    ],
                    "protection": prot,
                    "required": p.get("required", ""),
                    "verdict": VERDICT[p["state"]] if p else "",
                    "reason": p.get("reason", ""),
                    "law": protection.law(p["type"]) if p.get("type") else ["s.2(t)"],
                    "state": state,
                    "sensitive": bool(c.get("sensitive")),
                    "child": bool(c.get("child")),
                    "related": c.get("related"),
                    "issues": col_issues,
                }
            )
        table_issues = list(issues.get((t.get("name", ""), ""), []))
        # Quasi-identifiers: together they can single out a person even with no ID number (k-anonymity practice).
        quasi = sorted(
            {
                lbl
                for c in t.get("columns") or []
                for cat, lbl in (
                    ("DOB", "date of birth"),
                    ("ADDRESS", "address or PIN code"),
                    ("LOCATION", "location"),
                    ("GENDER", "gender"),
                    ("NAME", "name"),
                )
                if c.get("category") == cat or cat in (c.get("observed") or {})
            }
        )
        combo = t["combination"] if "combination" in t else quasi if len(quasi) >= 3 else []
        order = {"readable": 0, "review": 1, "inventory": 2, "protected": 3, "not_sampled": 4}
        cols.sort(key=lambda x: (order.get(x["state"], 9), x["name"]))
        tables.append(
            {
                "name": t.get("name", ""),
                "rows_estimate": t.get("rows_estimate") or 0,
                "place": protection.place_label(t["place"]) if t.get("place") and not ordinary(t) else "",
                "columns": cols,
                "issues": table_issues,
                "combo": combo,
                "worst": cols[0]["state"] if cols else "inventory",
            }
        )
    tables.sort(key=lambda x: ({"readable": 0, "review": 1}.get(x["worst"], 2), x["name"]))
    return {"tables": tables, "summary": summary, "label": inv.get("label", ""), "every": every_column_view(report)}


STATE_SIGN = {  # a word and a sign for each state, never colour alone
    "Proven": ("✓", "proven"),
    "Likely": ("≈", "likely"),
    "About a person, type not known": ("?", "about"),
    "Not personal": ("–", "not"),
    "Not checked": ("…", "unchecked"),
}


def every_column_view(report: dict) -> dict | None:
    """Every column of the database, its state and reason, the questions that wait for a person, and the answers
    already given for this saved database (file 16, C1). Names and counts only."""
    inv = ((report or {}).get("inventory") or {}).get("database") or {}
    columns = inv.get("columns")
    if columns is None:
        return None  # a report from before every column was accounted for
    answers: list = []
    source_id = None
    scan_id = ((report or {}).get("meta") or {}).get("scan_id")
    if scan_id:
        try:
            from . import storage

            source_id, answers = storage.column_answers_for_scan(scan_id)
        except Exception:
            answers = []
    given = {(a["table"], a["column"]): a for a in answers}
    tables: dict = {}
    for c in columns:
        sign, css = STATE_SIGN.get(c["state"], ("", ""))
        tables.setdefault(c["table"], []).append({**c, "sign": sign, "css": css})
    questions = []
    for q in inv.get("questions") or []:
        if q["kind"] == "table":
            questions.append({**q, "answered": given.get((q["table"], None))})
        elif q["kind"] == "bulk":
            questions.append({**q, "answered": {t: given.get((t, None)) for t in q["tables"] if given.get((t, None))}})
        else:
            questions.append({**q, "answered": given.get(("*record_dates", None))})
    order = {s: i for i, s in enumerate(STATE_SIGN)}
    return {
        "totals": inv.get("totals") or {},
        "not_listed": inv.get("not_listed") or [],
        "views": [
            {
                **v,
                "personal": list(dict.fromkeys(categories.label(c["category"]) for c in v["columns"] if c["category"])),
            }
            for v in inv.get("views") or []
        ],
        "questions": questions,
        "tables": [
            {
                "name": t,
                "columns": sorted(cs, key=lambda c: order.get(c["state"], 9)),
                "personal": sum(c["css"] in ("proven", "likely", "about") for c in cs),
            }
            for t, cs in tables.items()
        ],
        "source_id": source_id,
        "answers": len(answers),
        "given": {f"{a['table']}.{a['column']}": a for a in answers if a.get("column")},
        "similar": linkage.suggestions(columns, answers),
    }


env.globals["type_labels"] = lambda keys, own=None: [
    (datatypes.categories([{"key": k, "name": v} for k, v in (own or {}).items()]).get(k) or {}).get("label") or k
    for k in keys
]
env.globals["coverage_box"] = coverage_box
env.globals["pd_view"] = personal_data_view  # the report page renders without the web app too (PDF, CLI)


def _short_where(value: str) -> str:
    """'Website form · host/path/register.html' -> 'Website form · register.html'; keeps it readable in a table."""
    kind, _, rest = str(value or "").partition(" · ")
    if not rest:
        return kind
    tail = rest.rstrip("/").rsplit("/", 1)[-1] or rest
    return f"{kind} · {tail}"


env.filters["dmy"] = dates.day
env.filters["num"] = places.num
env.filters["tname"] = lambda name: str(name or "").removeprefix("public.")
env.filters["short_where"] = _short_where
env.filters["typed"] = lambda category, labels: labels.get(category, category)
ACTION_LABELS = {  # the audit log in plain words; the code stays in the row's tooltip
    "scan.start": "Scan started",
    "scan.shared": "Report shared",
    "scan.unshared": "Report unshared",
    "login": "Signed in",
    "logout": "Signed out",
    "work.saved": "Owner or date saved",
    "place.checked": "One place checked again",
    "source.create": "Source added",
    "source.saved": "Source saved",
    "source.enabled": "Source switched on",
    "source.disabled": "Source switched off",
    "source.test": "Connection tested",
    "source.meta": "Owner or schedule changed",
    "source.grant": "Access given",
    "source.revoke": "Access removed",
    "register.save": "Register entry saved",
    "register.delete": "Register entry removed",
    "register.import": "Register imported",
    "policy.save": "Questionnaire answer saved",
    "policy.change": "Policy changed",
    "profile.set": "Profile answer saved",
    "demo.scenario": "Demo scenario loaded",
    "demo.load": "Demo data loaded",
    "demo.database": "Demo database loaded",
    "register.demo_data": "Demo data loaded",
    "policy.demo_data": "Demo data loaded",
    "demo.removed": "Demo data removed",
    "pack.export": "Evidence pack exported",
    "evidence.download": "Evidence downloaded",
    "finding.exclude": "Finding excluded",
    "dbhost.allow": "Database host allowed",
    "inside.allowed": "Internal website allowed",
    "inside.removed": "Internal website no longer allowed",
    "inside.scanned": "Internal website scanned",
    "audit.sealed": "Audit log sealed",
    "user.end_date": "Last day set",
    "grant.source": "System shared",
    "grant.revoked": "System no longer shared",
    "user.joined": "Person joined",
    "user.roles": "Role changed",
    "user.active": "Access given back",
    "user.suspended": "Access suspended",
    "user.removed": "Person removed",
    "invitation.sent": "Invitation sent",
    "invitation.resent": "Invitation extended",
    "invitation.revoked": "Invitation taken back",
    "dbhost.remove": "Database host removed",
    "product.save": "Product saved",
    "schedule.add": "Schedule added",
    "schedule.delete": "Schedule removed",
    "schedule.refused": "Scheduled scan refused",
    "schedule.skipped": "Scheduled scan skipped",
}


def _action_label(code: str) -> str:
    c = str(code or "")
    return ACTION_LABELS.get(c) or c.replace(".", " ").replace("_", " ").capitalize()


env.filters["action_label"] = _action_label


def _shown_target(t) -> str:
    """How a source's target is shown: the bundled sample code as a name, never its internal "demo:" address."""
    t = str(t or "")
    return f"{t.removeprefix('demo:')} (sample repository)" if t.startswith("demo:") else file_source.said(t)


env.filters["shown_target"] = _shown_target
env.filters["whyfailed"] = whyfailed.explain
