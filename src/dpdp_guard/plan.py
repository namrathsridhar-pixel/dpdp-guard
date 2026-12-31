"""The plan of work: the open issues as a table to download, one line for each, in the order of the list on the screen.
Names and counts only, never a value."""

from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import Response

from . import places, record, result, storage

# the first ten are as old as the first plan of work, and keep their names
COLUMNS = [
    *("Status", "Place", "What we found", "Data", "Law", "How to fix it", "Owner", "Fix by", "First seen"),
    *("Checked again", "Asked by", "Effort", "Why this effort", "Severity", "People at most", "System"),
]
SEVERE = {"BLOCKER": "Blocker", "CRITICAL": "Critical", "MAJOR": "Major", "MINOR": "Minor", "INFO": "Info"}
AGAIN = "The last scan did not look here again. Scan again"


def facts(i: dict, system: str = "") -> list:
    """The last columns of a line: who asks for it, how much work, how serious, how many people."""
    e = i["effort"]
    return [
        i["basis"]["label"],
        e["size"],
        e["why"],
        SEVERE.get(i["severity"], ""),
        i["people"] or "",
        i.get("system") or system,
    ]


def day(at: float | None) -> str:
    return datetime.fromtimestamp(at).strftime("%Y-%m-%d") if at else ""


def of_issues(rows: list[dict]) -> list[list]:
    """A line for each issue of the organisation (issues.every), in the order in which they come."""
    from . import findings

    seen: dict[str, dict] = {}
    out: list[list] = [COLUMNS]
    for i in rows:
        words, data, step = findings.words()["rules"].get(i["lead"]) or {}, "", ""
        if i["scan"]:
            if i["scan"] not in seen:
                seen[i["scan"]] = _of_scan(i["scan"])
            at = seen[i["scan"]]
            if p := at["places"].get((i["kind"], i["place"])):
                way = {"name": "", "steps": [p["way"]]} if p.get("way") else places.fixes(p)[0]
                data, step = p["what"], f"{way['name']}. {way['steps'][0]}".removeprefix(". ")
            elif row := at["rows"].get(result.number(i["kind"], i["place"])):
                detail = result.issue(at["report"], row["no"], row=row, told=at["told"])
                step = next((s for w in (detail or {}).get("ways") or [] for s in w["steps"]), "")
        step = (
            AGAIN
            if i["life"] == "unchecked"
            else step or (words.get("fix") if isinstance(words.get("fix"), str) else "")
        )
        out.append(
            [
                places.IN_LISTS["fix" if i["result"] == "fix" else "check"],
                *(i["where"], i["title"], data, i["basis"]["name"], step or "Correct the answer in your records"),
                *(i["owner"], i["due"], day(i["first"]), ""),
                *facts(i),
            ]
        )
    return out


def _of_scan(scan_id: str) -> dict:
    report = (storage.get_scan(scan_id) or {}).get("report")
    if not isinstance(report, dict):
        return {"report": None, "told": None, "places": {}, "rows": {}}
    return {
        "report": report,
        "told": result.told(report),
        "places": {(b["kind"], p["key"]): p for b in places.builds(report) for p in b["places"]},
        "rows": {x["no"]: x for x in result.rows(report)},
    }


def download(rows: list[list], name: str) -> Response:
    out = io.StringIO()
    csv.writer(out).writerows([record.cell(v) for v in line] for line in rows)
    return Response(
        "\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
