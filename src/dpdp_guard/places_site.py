"""The places of a website result. A gap on a website is usually about the whole site, so a place is one question about one
part of it: the cookie banner, the privacy notice, the forms or the connection. Its page shows the picture."""

from __future__ import annotations

from . import places

PARTS = [
    ("Cookies and consent", ("WEB-CON-",)),
    ("Privacy notice", ("WEB-NOT-", "WEB-GRV-", "WEB-DPO-", "WEB-DPR-")),
    ("Connection", ("WEB-SEC-",)),
]
FORMS = {"WEB-CON-003", "WEB-NOT-013", "WEB-CON-008"}  # about the forms, whatever their number says


def part_of(rule_id: str) -> str:
    if rule_id in FORMS:
        return "Forms"
    return next((name for name, starts in PARTS if rule_id.startswith(starts)), "The whole site")


def build(report: dict, summary: dict) -> dict:
    out = []
    for i in summary["items"]:
        if i["section"] != "website":
            continue
        pages = i["evidence"].get("pages") or []
        out.append(
            {
                "key": i["rule_id"],
                "group": part_of(i["rule_id"]),
                "name": "",
                "at": _path(pages[0]) + (f" and {len(pages) - 1} more" if len(pages) > 1 else "")
                if pages
                else "The whole site",
                "href": f"finding/{i['rule_id']}",
                "status": "fix" if i["state"] == "fix" else "check",
                "title": i["short"] or i["gap"],
                "also": [],
                "what": "",
                "types": [],
                "rules": [i["rule_id"]],
                "lead": i["rule_id"],
                "severity": i["severity"],
                "findings": [],
                "law": i["law"],
                "way": i["fix"],
            }
        )
    fix = sum(p["status"] == "fix" for p in out)
    return {
        "kind": "website",
        "places": out,
        "fix": fix,
        "check": len(out) - fix,
        "map": {"tables": []},
        "people": None,
        "undeclared": places.undeclared(report),
        "person": [
            {"title": x["label"], "what": "", "status": "", "why": _asked_on(report, x["label"]), "key": ""}
            for x in summary["found"]
        ],
    }


def _asked_on(report: dict, label: str) -> str:
    """The pages whose forms ask for a kind of data."""
    from . import datatypes

    own = (report.get("meta") or {}).get("own_types") or {}
    types = datatypes.categories([{"key": k, "name": v} for k, v in own.items()])
    forms = ((report.get("inventory") or {}).get("website") or {}).get("forms") or []
    named = lambda f: [(types.get(k) or {}).get("label") or k for k in f.get("types") or []]
    pages = list(dict.fromkeys(_path(f.get("url") or "") for f in forms if label in named(f)))
    more = f" and {len(pages) - 3} more" if len(pages) > 3 else ""
    return ", ".join(pages[:3]) + more if pages else "Asked in a form"


def _path(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url).path or "/"
