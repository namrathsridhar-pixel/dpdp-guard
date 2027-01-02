"""What one report says: its issues, each at its location, and its checks. Read by the quick check and by the pages of the
organisation, so both say the same thing in the same words. It knows a report and nothing else: no register, no policies,
no documents, no database of the app."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from . import engine, findings, places, places_files, points, record, work

OPEN = ("fix", "review")
RESULT = {"fix": "To fix", "review": "Needs review"}
WHOLE = {"website": "The whole site", "repo": "The whole code", "database": "The whole database", "files": "All files"}
KEPT = {
    "readable": "In full, not masked or encrypted",
    "masked": "Masked, such as XXXX 1234",
    "encrypted": "Encrypted",
    "token": "Replaced by a token",
    "hashed": "Hashed",
    "unclear": "Not clear",
}
STORED = ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003")  # the checks that ask how a value is stored


def section_of(report: dict, section: str) -> str:
    return "files" if section == "database" and places_files.is_about(report) else section


def said(p: dict, kind: str) -> str:
    """Where a place is, as a person says it."""
    if kind == "code":
        return f"{p['group']}, line {p['name']}" if p["name"] else p["group"]
    return places._in_words(p) or p["key"].removeprefix("public.")


def path_of(url: str) -> str:
    from .places_site import _path

    return _path(url) if "://" in url else url


def marks(p: dict, rules: list[str]) -> list[list[str]]:
    """What a line of code is known by after it moved: [check, the function it is in, or the fields it names]. Names from
    the code only, and each check once."""
    out = []
    for f in p["findings"]:
        e = f.get("evidence") or {}
        if not e.get("file") or f["rule_id"] not in rules:
            continue
        inside = next((x["text"] for x in reversed(e.get("path") or []) if x.get("kind") == "function"), "")
        names = ", ".join(sorted(str(n) for n in e.get("names") or [])[:5])
        out.append([f["rule_id"], (e.get("written_as") or inside or names)[:120]])
    return [list(m) for m in dict.fromkeys(map(tuple, out))]


def phone(p: dict, rules: list[str]) -> list[str] | None:
    """[the name it is written under, the masked number] when this line of code holds a phone number and nothing else. Only
    then the page asks whose number it is. The masked form is the one that the report shows already."""
    if rules != ["CODE-SEC-001"] or p["types"] != ["PHONE"]:
        return None
    found = [f["evidence"] for f in p["findings"] if f["rule_id"] == "CODE-SEC-001"]
    names = sorted({str(e.get("written_as") or "") for e in found})
    return [", ".join(names) if all(names) else "", ", ".join(sorted(str(e.get("value") or "") for e in found))]


def number(kind: str, key: str) -> str:
    """The name of an issue in the address of its page. Made from names (table and column, file and line, check) only."""
    return hashlib.sha256(f"{kind}|{key}".encode()).hexdigest()[:12]


def found(report: dict) -> list[dict]:
    """Every open result at its location, in short keys because they are stored for each scan. Names, counts and masked
    hints only. Each open check has at least one location: the whole system when it names none."""
    out: list[dict] = []
    had: set[str] = set()
    results = {i["rule_id"]: i for i in points._technical(report)}
    in_file = {"in_file": True} if places_files.is_about(report) else {}
    for built in places.builds(report):
        for p in built["places"]:
            # a control that the code seems to have is no issue: a person confirms it among the checks
            rules = [r for r in p["rules"] if not (results.get(r) or {}).get("found")]
            if not rules:
                continue
            had |= set(rules)
            out.append(
                {
                    **{"kind": built["kind"], "k": p["key"], "g": p["group"], "n": p["name"], "s": p["status"]},
                    **{
                        "r": rules,
                        "l": p["lead"] if p["lead"] in rules else rules[0],
                        "v": p["severity"],
                        "t": p["title"],
                        "a": p["also"],
                    },
                    **{"where": said(p, built["kind"]), "types": p["types"], "m": marks(p, rules)},
                    **({"people": p["people"]} if p.get("people") else {}),
                    **({"phone": ph} if built["kind"] == "code" and (ph := phone(p, rules)) else {}),
                    **(in_file if built["kind"] == "database" else {}),
                }
            )
    for i in results.values():
        rid, state = i["rule_id"], record.STATE.get(i["outcome"], "untested")
        if state not in record.OPEN or i.get("found") or i["state"] == "excluded" or rid in had:
            continue
        pages = [path_of(x) for x in record._places(report, rid)] if i["section"] == "website" else []
        where = and_more(pages)
        out.append(
            {
                **{"kind": i["section"], "k": rid, "g": "", "n": "", "s": state, "r": [rid], "l": rid},
                **{"v": i["severity"], "t": record.gap_words(rid, state), "a": [], "types": [], "m": [], "all": True},
                "where": where or WHOLE.get(section_of(report, i["section"]), "The whole system"),
                **(in_file if i["section"] == "database" else {}),
            }
        )
    return out


def and_more(pages: list[str]) -> str:
    """The first page, and how many more: "/a and 2 more pages"."""
    more = len(pages) - 1
    return f"{pages[0]} and {more} more page{'s' if more > 1 else ''}" if more > 0 else "".join(pages)


def order(row: dict) -> tuple:
    """To fix before to review, the most serious first, then more people, then less work."""
    severities = ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO")
    serious = severities.index(row["v"]) if row["v"] in severities else 9
    facts = {"people": row.get("people"), "effort": work.effort(row["l"], bool(row.get("in_file")))}
    return row["s"] != "fix", serious, *work.weight(facts), row["where"]


def rows(report: dict) -> list[dict]:
    """The issues of a report for a table on a page, the most serious first."""
    out = []
    for x in sorted(found(report), key=order):
        out.append(
            {
                "no": number(x["kind"], x["k"]),
                "result": "fix" if x["s"] == "fix" else "review",
                "title": x["t"],
                "where": x["where"],
                **work.about(x["l"], (), bool(x.get("in_file")), x.get("people") or 0),
                "phone": x.get("phone"),
                "severity": x["v"],
                "kind": x["kind"],
                "key": x["k"],
                "rule": x["l"],
                "whole": bool(x.get("all")),
            }
        )
    return out


# ---------------------------------------------------------------- the checks
def _told(report: dict, pictures: dict | None = None) -> tuple[dict, dict | None]:
    r = report if "review_items" in report else engine.reviewed(report, {})
    from .report import UI_COPY

    pts = points.compute(r, r.get("assessment"), UI_COPY.get("manual_review", {}))
    places_files.reword(r, pts)
    places_files.upload_words(r, pts)
    return pts, findings.build(r, pts, pictures)


LINKED = ("file", "line", "history", "commit", "commit_full")  # what the link to a line of code needs
NO_PROOF = re.compile(r"\s*This is not proof that there is none(: a person confirms)?\.")


def told(report: dict) -> dict | None:
    """Everything a result says in words (findings.build), with your answers beside it."""
    return _told(report)[1]


def plainly(text: str) -> str:
    """A sentence of a check as a person would write it: "4 inspected page(s)" is "4 pages"."""
    text = re.sub(r"\b1 (?:inspected )?page\(s\)", "1 page", text)
    text = re.sub(r"\b([\d,]+) (?:inspected )?page\(s\)", r"\1 pages", text)
    return text.replace("Readable identifiers were found", "Full numbers were found")


def apart(report: dict) -> list[dict]:
    """What was seen and is not counted: values in tests and examples, and files that Git does not share. One entry for
    each reason: {why, places, more}."""
    groups: dict[str, list[str]] = {}
    for f in report.get("sample_findings") or []:
        e = f.get("evidence") or {}
        at = f"{e.get('file', '')}, line {e['line']}" if e.get("line") else e.get("file", "")
        groups.setdefault(f.get("review_reason") or e.get("reason") or "", []).append(at)
    out = []
    for why, found in groups.items():
        found = list(dict.fromkeys(x for x in found if x))
        out.append({"why": why, "places": found[:10], "more": max(0, len(found) - 10)})
    return out


def checks(report: dict) -> dict[str, Any]:
    """What the scan tested: {passed, unchecked, none, blind, advice}. "none": it looked and saw nothing of the kind,
    which proves nothing and is never called passed."""
    pts, told = _told(report)
    if not told:
        return {
            "passed": [],
            "unchecked": [],
            "none": [],
            "blind": [],
            "advice": [],
            "apart": apart(report),
            "old": True,
        }
    text = lambda rid, default: (findings.words()["rules"].get(rid) or {}).get("good") or default
    ours = ("POL-", "REG-")  # the records of the organisation are no check of a system
    short = lambda rid: (findings.law(rid) or {}).get("short", "")
    alone = (report.get("website") or {}).get("from_files")  # a notice in a file, and no website
    site = (" on the pages of this site", " in this notice" if alone else " on the pages of this site")
    return {
        "passed": [
            {"text": text(i["rule_id"], i["title"]).replace(*site), "law": short(i["rule_id"])}
            for i in pts["passed"]
            if not i["rule_id"].startswith(ours)
        ],
        "unchecked": [
            *({"text": plainly(x)} for x in told["unseen"]),
            *({"text": x, "by_you": True} for x in told["left_out"]),
        ],
        "none": [{"text": plainly(NO_PROOF.sub("", x["said"]))} for x in told["quiet"]],  # the page says it once
        "blind": told["blind"],
        "advice": told["advice"],
        "apart": apart(report),
        "old": False,
    }


def numbers(report: dict) -> dict[str, int]:
    """The four numbers over a result: issues to fix and to review, checks passed and not checked."""
    at, c = found(report), checks(report)
    fix = sum(x["s"] == "fix" for x in at)
    return {
        "fix": fix,
        "review": len(at) - fix,
        "passed": len(c["passed"]),
        "unchecked": len(c["unchecked"]),
    }


# ---------------------------------------------------------------- one issue
def _stored(p: dict, report: dict) -> dict | None:
    """How the values of a column are stored, as a small table: {head, rows, note}."""
    tables = ((report.get("inventory") or {}).get("database") or {}).get("tables") or []
    table = next((t for t in tables if t["name"] == p["group"]), {})
    col = next((c for c in table.get("columns") or [] if c["name"] == p["name"]), None)
    if not col or not col.get("sampled"):
        return None
    many, sampled = "lines" if p.get("file") and "line" in (p["file"].get("unit") or "") else "rows", col["sampled"]
    states = {k: v for k, v in (col.get("states") or {}).items() if v}
    exact = {k: v["exact"] for k, v in (col.get("values") or {}).items() if v.get("exact") is not None}
    whole = max(exact.values(), default=0)
    out = [
        {"text": KEPT[k], "n": states.get(k, 0), "bad": k == "readable"}
        for k in KEPT
        if states.get(k) or k in ("readable", "masked", "encrypted")
    ]
    empty = (col.get("profile") or {}).get("empty")
    if empty is not None:
        out.append({"text": "Empty", "n": empty})
    rest = sampled - sum(x["n"] for x in out)
    if rest > 0:
        out.append({"text": "Another value", "n": rest})
    own = ((report.get("inventory") or {}).get("database") or {}).get("types") or {}
    names = [places._noun(k, own.get(k, ""))[0] for k in places._type_names(col)[:2]]
    return {
        "head": f"How the {' and the '.join(names) or 'value'} {'are' if len(names) > 1 else 'is'} stored",
        "of": f"In {places.num(sampled)} {many} we read",
        "rows": out,
        "whole": f"In the whole {'file' if p.get('file') else 'table'}: {places.num(whole)} in full" if whole else "",
    }


def _plain(text: str) -> str:
    """The words of the page for the older words of the checks."""
    return text.replace("Readable is fine", "In full is fine").replace("(never readable)", "(never in full)")


def _law(rule: str, refs=()) -> dict | None:
    return None if rule in work.words()["practice"] else findings.law(rule, refs)


def issue(report: dict, no: str, pictures: dict | None = None, row: dict | None = None, told: dict | None = None):
    """The page of one issue: what we saw, what should be there, why, and the law. None when it is not in this report. row, told: known already, when a whole report is written."""
    row = row or next((x for x in rows(report) if x["no"] == no), None)
    if not row:
        return None
    words = {
        **(findings.words()["rules"].get(row["rule"]) or {}),
        **places_files.rule_words(report).get(row["rule"], {}),
    }
    out: dict[str, Any] = {
        **row,
        **{"say": "", "facts": [], "stored": None, "code": [], "path": [], "pages": [], "picture": None, "view": None},
        **{"sure": None, "also": [], "wording": "", "limits": [], "rules": [row["rule"]], "steps": [], "source": {}},
        "why": words.get("why") or "",
        "advice": words.get("advice") or "",
    }
    if row["whole"]:
        return _whole(report, out, pictures, told)
    p = places.one(report, row["key"])
    if not p:
        return None
    evidence = [f["evidence"] for f in p["findings"]]
    ask = findings.question(p["lead"], evidence) if row["result"] == "review" else None
    if ask and (p.get("file") or {}).get("document"):
        ask = ask | {"text": ask["text"].replace("in one of these columns", "in this document")}
    first = p["findings"][0]
    ways = places.fixes(p)
    out |= {
        "why": findings.told(p["lead"], evidence).get("why") or out["why"] if findings.told_apart(evidence) else out["why"],
        "law_of": _law(p["lead"], first.get("ref") or []),
        "stored": _stored(p, report) if {*p["rules"]} & {*STORED} else None,
        "sure": p.get("found"),
        "also": p["also"],
        "rules": p["rules"],
        "ways": [{"name": w["name"], "best": w.get("best", ""), "steps": w["steps"]} for w in ways],
        "should": _plain(p.get("required") or "") if p["lead"] in STORED else "",
        "code": (p.get("facts") or {}).get("code") or [],
        "line": int(p["name"]) if row["kind"] == "code" and str(p["name"]).isdigit() else 0,
        "names": (p.get("facts") or {}).get("names") or [],
        "file": (p.get("facts") or {}).get("file") or "",
        "source": {k: v for k in LINKED if (v := (first.get("evidence") or {}).get(k))} if row["kind"] == "code" else {},
        "path": (p.get("facts") or {}).get("path") or [],
        "access": places.access_of(p, report),
        "ask": ask,
        "types": p["types"],
        "group": p["group"],
        "name": p["name"],
    }  # fmt: skip
    return out


def _whole(report: dict, out: dict, pictures: dict | None, told: dict | None = None) -> dict | None:
    """An issue that no single place has: a part of a website, or something that is missing everywhere."""
    told = told or _told(report, pictures)[1]
    i = next((x for x in (told or {}).get("items") or [] if x["rule_id"] == out["rule"]), None)
    if not i:
        return None
    e = i["evidence"]
    fixes = [{"name": c["label"], "best": "", "steps": [c["fix"]]} for c in i["cases"]] if len(i["cases"]) > 1 else []
    text = i["cases"][0]["fix"] if len(i["cases"]) == 1 else i["fix"]
    out |= {
        "say": i["say"],
        "why": i["why"],
        "facts": e.get("facts") or [],
        "pages": e.get("pages") or [],
        "picture": e.get("picture"),
        "at": [
            {"where": f"{x['file']}, line {x['line']}" if x.get("line") else x.get("file", ""), "said": x.get("said", "")}
            for x in e.get("places") or []
        ],
        "columns": e.get("columns") or [],
        "ways": fixes or [{"name": "", "best": "", "steps": [s for s in (text, i["old"]) if s]}],
        "should": "",
        "law_of": None if out["rule"] in work.words()["practice"] else i["law"],
        "wording": i["wording"],
        "limits": i["limits"],
        "steps": i["steps"],
        "ask": i["ask"] if out["result"] == "review" else None,
        "access": None,
        "types": [],
        "group": "",
        "name": "",
        "line": 0,
    }  # fmt: skip
    return out
