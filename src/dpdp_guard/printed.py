"""The report on paper: the same numbers, issues, data and checks as the page of a system, in one file (PDF or HTML)."""

from __future__ import annotations

from datetime import datetime

from . import engine, file_source, result

DETAIL = 40  # issues with what was seen and what to do; every other one still has its line


def scanned(report: dict) -> float | None:
    """When the scan ran. A report keeps it as text in UTC."""
    try:
        return datetime.strptime(report["meta"]["scanned_at"] + "+0000", "%Y-%m-%d %H:%M UTC%z").timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def name(report: dict) -> str:
    """What was scanned, for a report without a saved name."""
    from .dashboard import repository

    m = report.get("meta") or {}
    parts = [repository(m["repo_url"])] if m.get("repo_url") else []
    parts += [m["site_url"].removeprefix("https://").rstrip("/")] if m.get("site_url") else []
    parts += [file_source.said(m["db_label"])] if m.get("db_label") else []
    return " + ".join(parts) or "Report"


def _elsewhere(i: dict) -> dict:
    """An open issue that this scan did not look at again."""
    from .findings import law

    say = "The last scan did not look at this location again. It counts as open until a scan did."
    return {
        "no": "",
        "result": i["result"],
        "title": i["title"],
        "where": i["where"],
        "law": (law(i["lead"]) or {}).get("short", "Advice"),
        "say": say,
    }


def html(report: dict, title="", organisation="", at: float | None = None, mine: list[dict] | None = None) -> str:
    """mine: the issues that are open for the organisation (routes_systems.open_in). Without them: what this report saw."""
    from . import places
    from . import report as pages

    r = report if "review_items" in report else engine.reviewed(report, {})
    rows, told = result.rows(r), result.told(r)
    n = result.numbers(r)
    if mine is not None:
        seen = {x["no"]: x for x in rows}
        rows = [
            {**(seen.get(result.number(i["kind"], i["place"])) or _elsewhere(i)), "owner": i["owner"], "due": i["due"]}
            for i in mine
        ]
        n |= {k: sum(x["result"] == k for x in rows) for k in ("fix", "review")}
    checks = result.checks(r)
    issues = [x | (result.issue(r, x["no"], row=x, told=told) or {}) for x in rows[:DETAIL]] + rows[DETAIL:]
    state = (r.get("meta") or {}).get("run_state")
    return pages.env.get_template("print.html").render(
        r=r,
        title=title or name(r),
        organisation=organisation,
        at=at or scanned(r),
        n=n,
        issues=issues,
        checks=checks,
        old=checks["old"],
        failed=state == "failed",
        partly=state not in (None, "complete", "failed"),
        PL=pages.places_of(r, "print"),
        STATUS=places.STATUS,
        printable=True,
        can=lambda _: False,
        F=pages.UI_COPY["files"],
        row={"id": ""},
    )
