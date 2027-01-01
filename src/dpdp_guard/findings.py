"""One finding in plain words: the Summary of a report and the page of each finding.

Everything here is chosen from what the scan already stored: the result of each check, its evidence (names, places and
counts, never a value), the wording in plain.yaml and the law as quoted in the rule pack. Nothing is judged again, so
the Summary can never disagree with the detailed report.
"""

from __future__ import annotations

import re
import textwrap
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from . import claims, criteria, places_files, points, rulepack
from .scanners import chosen

KIND = {"website": "website", "code": "code", "database": "database"}
# What each kind of scan can never see, for the "Not checked" list.
BLIND = {
    "website": ["Pages behind a login", "What happens to data after a form is sent"],
    "code": ["What your running systems really hold", "Settings kept outside this repository"],
    "database": [
        "Tables the scanning user cannot open",
        "Who can open the database, and backups",
        "What a column with a vague name stands for, when it holds only tokens, hashes or masked values",
    ],
}
HIDDEN = "Email addresses and long numbers are hidden."
NOTES = {  # what a picture shows, under it
    "home": f"The first view of the website. {HIDDEN}",
    "banner": "The cookie banner a first-time visitor saw.",
    "form": f"The form, before anything was typed. {HIDDEN}",
    "form2": f"The form, before anything was typed. {HIDDEN}",
    "top": f"The start of the notice. {HIDDEN}",
    "data": f"The closest passage in the notice, highlighted by us. {HIDDEN}",
    "rights": f"The closest passage in the notice, highlighted by us. {HIDDEN}",
    "withdraw": f"The closest passage in the notice, highlighted by us. {HIDDEN}",
    "contact": f"The closest passage in the notice, highlighted by us. {HIDDEN}",
}
LOOKS = {"no_phrase_match", "right_not_matched", "no_notice_at_collection"}  # nothing was found
UNCLEAR = {"statement_without_route", "board_named_only", "right_without_route"}  # it is there, but not how to use it


@lru_cache(maxsize=1)
def words() -> dict:
    """plain.yaml: the wording of every check."""
    return yaml.safe_load((Path(__file__).parent / "plain.yaml").read_text(encoding="utf-8"))


def law(rule_id: str, refs=()) -> dict | None:
    """The one provision to show beside a finding: its name, the official words and the page of the Gazette PDF."""
    from .report import cite

    rp = rulepack.load()
    duties = {o["id"]: o for o in rp["obligations"]}
    rule = rp["rules"].get(rule_id) or {}
    refs = list(rule.get("ref") or refs)
    lead = (words()["rules"].get(rule_id) or {}).get("duty")  # the closest of the check's duties, when it has several
    for oid in [*([lead] if lead else []), *(rule.get("obligations") or [])]:
        o = duties.get(oid) or {}
        if o.get("quote"):
            ref = o["source"].rsplit(", ", 1)[1]  # "DPDP Rules 2025, …, Rule 3(b)": the provision the quote is from
            return _law(cite([ref])[0], o["quote"], o.get("effective"), [r for r in refs if r != ref])
    for ref in refs:
        o = next((d for d in rp["obligations"] if d["source"].rsplit(", ", 1)[1].startswith(ref)), None)
        c = cite([ref])[0]
        if o or c["url"]:
            return _law(c, (o or {}).get("quote", ""), (o or {}).get("effective"), [r for r in refs if r != ref])
    return None


def _law(c, quote, effective, also):
    name = c["label"].replace("Act Section", "Section").replace("Rules, Rule", "Rule")
    return {
        "name": name,
        "short": re.sub(r"\(.*", "", name),
        "doc": c["doc"],
        "quote": textwrap.shorten(quote, 640, placeholder=" …"),
        "url": c["url"],
        "page": c["page"],
        "applies": f"{date.fromisoformat(str(effective)):%d %B %Y}".lstrip("0") if effective else "",
        "also": also,
    }


def _website(report, rid):
    """The instances of one website check that need work, worst first."""
    xs = (((report.get("website") or {}).get("rules") or {}).get(rid) or {}).get("instances") or []
    return [i for o in ("Failed", "Needs Review") for i in xs if i["outcome"] == o]


def _copy(rid, reasons, state, said=None, told=""):
    """The words for this result. A result the scan could not settle never uses the words of a clear failure.
    said: words that fit a scan of files better."""
    w = {**(words()["rules"].get(rid) or {}), **(said or {})}
    if (said or {}).get("fix"):  # a file has one answer for all kinds of data: it has no protection of its own
        w = {k: v for k, v in w.items() if k not in ("cases", "old")}
    by = w.get("by") or {}
    reason = next((r for r in by if r in reasons), "")  # the order in plain.yaml says which reason leads
    unsure = (w.get("maybe") or {}) if state == "review" else {}
    return {**w, **unsure, **(by.get(reason) or {}), **(w.get(told) or {} if told else {})}, reason


NUMBERS = {
    "AADHAAR",
    "PAN",
    "PASSPORT",
    "VOTER_ID",
    "DRIVING_LICENSE",
    "BANK",
    "CARD",
    "UPI",
    "GSTIN",
    "ABHA",
    "ISSUED_ID",
}


def _cases(copy, found) -> list[dict]:
    """What should be there instead, one text for each situation that was found: {label, fix, places}. Empty when the check
    has one situation only. A situation is a type of data (card), a group of types (secret, number, field), any data about a
    person (person) or a whole record (whole)."""
    texts, at = copy.get("cases") or {}, {}
    for e in found if texts else ():
        told = e.get("snippet") or ""
        kinds = set(e.get("whole") or ())
        for c in e.get("categories") or ():
            group = "secret" if c == "CREDENTIAL" else "number" if c in NUMBERS else "field"
            kinds.add(next((k for k in (c.lower(), group, "person") if k in texts), group))
        if not kinds and "whole record" in told:  # a report from before this version
            kinds = {"whole"}
        if " a password" in told or (not kinds and "secret" in texts):  # a hash with no type beside it is of a password
            kinds.add("secret")
        for k in kinds:
            at.setdefault(k, []).append(_place(e) or f"{e.get('file')}:{e.get('line')}")
    return [{**texts[k], "places": list(dict.fromkeys(at[k]))} for k in texts if k in at]


def _question(copy, found: bool) -> dict:
    """The one question for a person, and what a yes means: {text, fine}. found: every part is in the code, and only a
    person can say that it works."""
    if found:
        return {"text": copy.get("confirm") or "Does this control work?", "fine": True}
    yes, text = copy.get("ask") or ("problem", "Is this a real gap?")
    return {"text": text, "fine": yes == "fine"}


def question(rule_id: str, found=()) -> dict:
    """The question for one place: {text, fine}."""
    return _question(told(rule_id, found), any((e or {}).get("found") for e in found))


def told(rule_id: str, found=()) -> dict:
    """The words of a check, with those of the reason why old rows are only a question (told_apart) laid over them."""
    w = words()["rules"].get(rule_id) or {}
    return {**w, **(w.get(told_apart(found)) or {})}


def told_apart(found) -> str:
    """Why old rows are only a question: "hold" (a legal hold keeps one of them: nobody may be told to delete), "under_a_year"
    (older than the own limit, younger than the one year of Rule 8(3)), "for_law" (only another law still keeps them) or
    "several_uses" (older than the limit of one use, not of another). "" when that is not true of all of them."""
    if any((e or {}).get("hold") for e in found or ()):
        return "hold"
    for why in ("under_a_year", "for_law", "several_uses"):
        if found and all((e or {}).get(why) for e in found):
            return why
    return ""


def instead_of_deleting(rule_id: str, found) -> str:
    """What to do with rows that nobody may be told to delete. "" when the usual advice fits."""
    return told(rule_id, found).get("fix") or "" if told_apart(found) else ""


def situations(rule_id: str, found) -> list[dict]:
    """What should be there instead at one place, for each situation that was found there."""
    return _cases(words()["rules"].get(rule_id) or {}, found)


def _picture(shows, pages, pictures):
    """The best picture for a finding: the form of the page it is about, else the first passage that was found."""
    for key in shows or []:
        for k in ("form", "form2") if key == "form" else (key,):
            if k in pictures and (key != "form" or not pages or pictures[k] in pages):
                return {"key": k, "page": pictures[k], "note": NOTES.get(k, NOTES["top"])}
    return None


def _evidence(report, item, instances, pictures, copy, rows, columns, files):
    """What the finding rests on, in the shape that suits the kind of scan."""
    rid, section = item["rule_id"], item["section"]
    if section == "website":
        pages = [p for p in dict.fromkeys(i.get("page") for i in instances) if p]
        return {
            "kind": "website",
            "picture": _picture(copy.get("shows"), pages if rid in ("WEB-NOT-013", "WEB-CON-003") else [], pictures),
            "facts": list(dict.fromkeys(i["observed"] for i in instances))[:4],
            "pages": pages[:4],
        }
    found = [f["evidence"] for f in report.get("findings") or [] if f.get("rule_id") == rid]
    if section == "database":
        places = [w for e in found for w in (e.get("where") if isinstance(e.get("where"), list) else [])]
        places = list(dict.fromkeys(places or [x for e in found if (x := _place(e))]))
        return {
            "kind": "database",
            "columns": [
                {"place": places_files.said_at(files, p), **columns.get(p, {}), "rows": (rows or {}).get(p)}
                for p in places[:8]
            ],
            "more": max(0, len(places) - 8),
            # the count of each column says it already, when there is one
            "facts": []
            if any(columns.get(p, {}).get("count") for p in places)
            else list(dict.fromkeys(e["how_much"] for e in found if e.get("how_much")))[:3],
        }
    if section == "code":
        return {
            "kind": "code",
            "places": shown(report, sorted(found, key=_in_file))[:5],
            "more": max(0, len(found) - 5),
            "facts": [],
        }
    return {"kind": "text", "facts": list(item.get("evidence") or [])[:6]}


def _in_file(e):
    return e.get("file") or "", e.get("line") or 0


def shown(report, found):
    """Places in the code as a person reads them: the type by its name, and the line itself when the scan kept it. Texts
    and values in that line were hidden by the scan (scanners/excerpt.py)."""
    from . import datatypes

    own = (report.get("meta") or {}).get("own_types") or {}
    labels = {k: v["label"] for k, v in datatypes.categories().items()} | own
    out = []
    for e in found:
        said = (e.get("snippet") or "").replace(" (syntax tree)", "")
        for c in e.get("categories") or ():
            said = re.sub(rf"\b{re.escape(c)}\b", lambda _, c=c: labels.get(c) or c, said)
        said = re.sub(r"^Logging call passes (.+)$", lambda m: f"{m[1][:1].upper()}{m[1][1:]} written to a log", said)
        said = (
            re.sub(r"\((\w+)\)$", r'(the name says "\1")', said)
            if e.get("call") and "used as a log (" in said
            else said
        )
        line = next((x["text"].strip() for x in e.get("code") or () if x["n"] == e.get("line")), "")
        out.append({**e, "said": said, "line_text": line})
    return out


def _place(e):
    return f"{e['table']}.{e['column']}" if e.get("table") and e.get("column") else e.get("table") or ""


def _columns(report):
    """{table.column: what it holds, needs and showed} from the Personal data view."""
    if not (report.get("inventory") or {}).get("database"):
        return {}
    from .report import personal_data_view

    return {
        f"{t['name']}.{c['name']}": {
            "label": c["label"],
            "count": c["exact"] or c["rows"],
            "required": c["required"],
            "observed": c["protection"],
            "state": c["state"],
        }
        for t in personal_data_view(report)["tables"]
        for c in t["columns"]
    }


def _tag(item, reasons):
    if item["state"] == "fix":
        return {
            "text": "To fix" if item["severity"] not in ("CRITICAL", "BLOCKER") else "Critical: fix first",
            "tone": "bad",
        }
    if UNCLEAR & set(reasons):
        return {"text": "Unclear: please check", "tone": "warn"}
    if LOOKS & set(reasons):
        return {"text": "Not found: please check", "tone": "warn"}
    return {"text": "Please check", "tone": "warn"}


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


SPOKEN = {  # the 10 areas, as said in a headline
    "Privacy notice": "the privacy notice",
    "Consent and lawful use": "consent",
    "User rights and grievance": "people's rights",
    "Security safeguards": "security",
    "Retention and deletion": "deleting old data",
    "Children's data": "children's data",
    "Personal data inventory": "your data register",
    "Sharing, vendors and transfers": "sharing with vendors",
}


def _looked_at(report) -> str:
    """How much a scan read, in one short sentence."""
    stats, inv = report.get("stats") or {}, report.get("inventory") or {}
    parts = []
    if n := ((inv.get("website") or {}).get("scope") or {}).get("inspected"):
        parts.append(_plural(n, "page"))
    if n := (stats.get("repo") or {}).get("files_scanned"):
        parts.append(f"{n:,} file{'s' if n != 1 else ''}")
    db, files = stats.get("database") or {}, places_files.overview(report)
    if n := len(files["read"]) if files else db.get("tables_scanned"):
        values = db.get("values_sampled")
        read = _plural(n, "file" if files else "table")
        parts.append(read + (f" and a sample of {values:,} values" if values else ""))
    return f"We looked at {' and '.join(parts)}. " if parts else ""


def _headline(items, areas, passed, untested, looked=""):
    """One line a manager can repeat. "Gap" only for clear evidence; anything the scan cannot settle is "possible". A
    clean result counts what passed and what was not checked; it never says ready, safe or compliant."""
    seen = sum(bool(i.get("found")) for i in items)
    fix = sum(i["state"] == "fix" for i in items)
    ask = len(items) - fix - seen
    confirm = (
        f" {_plural(seen, 'control')} {'was' if seen == 1 else 'were'} found in the code: please confirm."
        if seen
        else ""
    )
    if not items:
        if not passed:
            return "Nothing could be checked", "The scan did not finish, so this means nothing. Please run it again."
        fine = f"{looked}A clean scan is a good sign, not proof."
        if untested:
            return f"{_plural(passed, 'check')} passed, {untested} not checked", (
                f"{fine} The {untested if untested > 1 else 'one'} not checked {'are' if untested > 1 else 'is'} listed below."
            )
        return (
            f"No problem found in the {passed} checks we ran"
            if passed > 1
            else "No problem found in the 1 check we ran",
            fine,
        )
    where = " in " + " and ".join(SPOKEN.get(a, a.lower()) for a in areas) if 0 < len(areas) <= 2 else ""
    if fix and ask:
        return f"{_plural(fix, 'gap')} to fix, {ask} to check", (
            f"We saw clear signs of {fix}. For the other {ask if ask > 1 else 'one'}, the scan saw a warning sign but cannot "
            f"be certain, so please look at {'them' if ask > 1 else 'it'} once.{confirm}"
        )
    if fix:
        return f"{_plural(fix, 'gap')} to fix{where}", f"We saw clear signs of each one.{confirm}"
    if ask:
        return f"{_plural(ask, 'possible gap')}{where}", (
            "The scan saw a warning sign for each, but cannot be certain. Open one to see what it saw, and decide."
            + confirm
        )
    return f"{_plural(seen, 'control')} found, please confirm", (
        "The scan saw no gap. It found these controls in the code, but only a person can say that they work."
    )


def build(report: dict, pts: dict, pictures: dict | None = None, rows: dict | None = None) -> dict | None:
    """The Summary of a report. None for a report made with an older rule pack: it is shown as scanned, not re-judged.

    pictures: {key: page} kept for this scan. rows: {table.column: rows to fix} the reader may see."""
    if pts.get("legacy"):
        return None
    copy_all, columns, said = words(), _columns(report), places_files.rule_words(report)
    of_files, files = places_files.is_about(report), places_files.by_table(report)
    labels = {c["key"]: c["label"] for c in pts["criteria"]["criteria"]}
    items = []
    open_ = [x for x in pts["todo"] if x["state"] in ("fix", "review")]
    # The DPDP questionnaire is the organisation's own answers, the same in every report: listed apart and never counted as
    # something this scan found. A question nobody has answered yet is only a number with a link.
    ours = lambda x: x["rule_id"].startswith("POL-")
    unanswered = [x for x in open_ if ours(x) and x["state"] == "review"]
    stated = [x for x in unanswered if x.get("stated")]  # answered, and the answer is no proof
    for i in sorted(
        (x for x in open_ if x not in unanswered), key=lambda x: (ours(x), x["state"] != "fix", bool(x.get("found")))
    ):
        rid = i["rule_id"]
        instances = _website(report, rid) if i["section"] == "website" else []
        reasons = [x["reason"] for x in instances]
        copy, reason = _copy(rid, reasons, i["state"], said.get(rid), told_apart([i]))
        if (
            i.get("weak") and i["section"] != "code"
        ):  # a sign of a problem: its own title fits, with the reason for doubt
            if isinstance(i["weak"], str) and i["weak"] not in (copy.get("say") or ""):
                copy = {**copy, "say": f"{copy.get('say') or i['issue']} {i['weak']}"}
        elif i.get("weak"):  # only a sign of a control was found: neither "missing" nor "in place" would be true
            what = (copy.get("check") or i["title"]).removeprefix("Whether ").rstrip(".")
            what = what[:1].lower() + what[1:]
            copy = {**copy, "gap": f"Not proven yet: {what}"}
            copy["say"] = i["weak"] if isinstance(i["weak"], str) else "The scan found a sign of it, not proof."
            if i.get("found"):  # all its parts are in the code; only a person can say that it works
                copy |= {
                    "gap": f"Found in the code, please confirm: {what}",
                    "short": what[:1].upper() + what[1:],  # in a list that already has this heading
                    "fix": "Open this place in the code and check that it really works. If it does, record your answer as "
                    f"\u201c{points.DISMISS_REASONS[-1]}\u201d. If not: {copy.get('fix') or i['remediation']}",
                }
        lead = [x for x in instances if x["reason"] == reason] or instances
        kind = i["section"] if i["section"] in KIND else "register"
        evidence = _evidence(report, i, lead, pictures or {}, copy, rows, columns, files)
        by_hand = "files" if of_files and kind == "database" else kind
        if kind == "code" and not any(e.get("line") for e in evidence["places"]):
            by_hand = "missing"
        items.append(
            {
                "n": len(items) + 1,
                "rule_id": rid,
                "state": i["state"],
                "severity": i["severity"],
                "section": i["section"],
                "policy": ours(i),
                "found": bool(i.get("found")),
                "tag": {"text": "Found: please confirm", "tone": "seen"} if i.get("found") else _tag(i, reasons),
                "gap": copy.get("gap") or i["issue"],
                "short": copy.get("short") or "",
                "say": copy.get("say") or i["issue"],
                "why": copy.get("why") or i["reason"],
                "fix": copy.get("fix") or i["remediation"],
                "cases": _cases(
                    copy,
                    sorted(
                        (f["evidence"] for f in report.get("findings") or [] if f.get("rule_id") == rid), key=_in_file
                    ),
                ),
                "old": copy.get("old") or "",
                "advice": copy.get("advice") or "",
                "ask": _question(copy, bool(i.get("found"))),
                "wording": copy.get("wording") or "",
                "steps": copy.get("steps") or copy_all["steps"][by_hand],
                "law": law(rid, i["ref"]),
                "area": labels.get(criteria.criterion_of(rid), ""),
                "evidence": evidence,
                "limits": list(dict.fromkeys(x["limitation"] for x in lead if x.get("limitation")))[:2],
            }
        )
    text = lambda rid, field, default: (copy_all["rules"].get(rid) or {}).get(field) or default
    kinds = [
        k for k, x in (("website", "website"), ("code", "repo"), ("database", "database")) if report["inventory"].get(x)
    ]
    good = [text(i["rule_id"], "good", i["title"]) for i in pts["passed"] if not ours(i)]
    off = set((report.get("meta") or {}).get("left_out") or [])
    missed = [i["rule_id"] for i in pts["untested"]]
    reason = {i["rule_id"]: i["evidence"][0] for i in pts["untested"] if i.get("unproven") and i.get("evidence")}
    unread = bool((places_files.overview(report) or {}).get("missed"))  # files, or parts of them
    shared = places_files.shared_reason(list(reason.values())) if unread else ""
    left = ((report["inventory"].get("database") or {}).get("chosen") or {}).get("left") or []
    if left:  # the top of the result names these tables once
        reason = {k: v.replace(chosen.words(left), "").strip().rstrip(".") for k, v in reason.items()}
    unseen = [
        text(i["rule_id"], "check", i["title"])
        + (
            f". Could not confirm: {why}"
            if (why := places_files.own_reason(reason.get(i["rule_id"], ""), shared))
            else ""
        )
        for i in pts["untested"]
        if i["rule_id"] not in off
    ]
    quiet = [
        {"text": text(rid, "good", c.get("title") or rid), "said": (c.get("evidence") or [""])[0]}
        for rid, c in (report.get("checks") or {}).items()
        if c.get("nothing_to_ask")
    ]
    scanned = [i for i in items if not i["policy"]]
    areas = list(dict.fromkeys(i["area"] for i in scanned if i["area"]))
    title, sub = _headline(
        scanned,
        areas,
        sum(not ours(i) for i in pts["passed"]),
        sum(not ours(i) for i in pts["untested"]),
        _looked_at(report),
    )
    return {
        "title": title,
        "sub": sub,
        "clean": not scanned and bool(good) and not unseen and not (off & set(missed)) and not unread,
        "items": items,
        "good": list(dict.fromkeys(good)),
        "good_by": {i["rule_id"]: text(i["rule_id"], "good", i["title"]) for i in pts["passed"] if not ours(i)},
        "unseen": list(dict.fromkeys(unseen)),
        "quiet": quiet,  # looked for and not seen: never a pass, because a scan cannot prove it
        "left_out": [text(rid, "check", rid) for rid in missed if rid in off],
        "blind": [
            *_unread(report),
            *(x for k in kinds for x in (places_files.blind(report) if of_files and k == "database" else BLIND[k])),
        ],
        "advice": _advice(report),
        "found": _found(report),
        "claims": claims.compare(report, pts),
        "policy_open": len(unanswered) - len(stated),
        "policy_ok": sum(map(ours, pts["passed"])) + len(stated),
        "kinds": kinds,
        "areas": areas,
        "home": "home" in (pictures or {}),
    }


def _unread(report):
    """How many pages of a website were found but not read, and why; for a large database, what the limit left out."""
    st = (report.get("stats") or {}).get("database") or {}
    unsearched = (st.get("every_row") or {}).get("left") or 0
    if unsearched and not st.get("cells_capped"):
        return [f"Rare numbers in {_plural(unsearched, 'large table')}: not every row was searched. In-depth does that"]
    if st.get("cells_capped"):
        left, rows = st.get("tables_unsampled") or 0, st.get("rows_for_each_column") or 0
        if places_files.is_about(report):
            return places_files.too_large(left, rows)
        if left:
            return [f"The values in {_plural(left, 'table')}: this database is larger than the limit of this mode"]
        if rows:
            return [f"More than {rows} rows of each column: this database is large. In-depth reads more"]
    scope = ((report.get("website") or {}).get("observations") or {}).get("scope") or {}
    late = scope.get("time_cut") or 0
    over = len(scope.get("omitted") or []) - late
    pages = ((report.get("website") or {}).get("observations") or {}).get("pages") or []
    lost = [p for p in pages if not p.get("ok") and p.get("error_kind") not in ("not_html", "budget")]
    names = ", ".join(p.get("path") or "/" for p in lost[:3]) + (" and others" if len(lost) > 3 else "")
    shut = [f"{_plural(len(lost), 'page')} that did not open: {names}"] * bool(lost)
    return (
        shut
        + [f"{_plural(late, 'page')} that did not fit in the time limit"] * bool(late)
        + [f"{_plural(over, 'more page')} on this website, beyond the {scope.get('attempted')} this scan reads"]
        * (over > 0)
    )


# How a column looked, worst first: (state in the Personal data view, words, tone)
LOOKED = [
    ("readable", "Readable: fix this", "bad"),
    ("review", "Please check", "warn"),
    ("inventory", "Readable, which is fine here", "ok"),
    ("protected", "Protected", "ok"),
    ("not_sampled", "Not looked at", "none"),
]


def types_in(label: str) -> list[str]:
    """The types in a column's label. A comma inside brackets belongs to the name: "Identifier you issue (employee code,
    enrolment ID)" is one type."""
    return re.split(r", (?![^(]*\))", label)


def _found(report):
    """The types of personal data this scan saw: [{label, columns, says, tone}]. Names and counts only. For a database
    each one says whether it is protected, so that finding it can never be mistaken for a gap."""
    from . import datatypes, register

    if not (report.get("inventory") or {}).get("database"):
        own = (report.get("meta") or {}).get("own_types") or {}
        labels = {k: v["label"] for k, v in datatypes.categories().items()} | own
        cats, _ = register.observed(report)
        names = [" or ".join(labels.get(x, x) for x in k.split("|")) for k in cats]
        return [{"label": n, "columns": 0, "says": "", "tone": ""} for n in names]
    from .report import personal_data_view

    may_be_read = {x["label"] for x in datatypes.catalogue() if x["tier"] == "C"}
    rank = [k for k, _, _ in LOOKED]
    seen: dict[str, list] = {}
    for c in (c for t in personal_data_view(report)["tables"] for c in t["columns"]):
        types = [x for x in types_in(c["label"]) if x != "Link to a person"]  # a key between tables is not a type
        for x in types:
            state = c["state"]
            if state == "readable" and len(types) > 1 and x in may_be_read:
                # "Phone number, UPI ID" fails for the UPI ID; the phone number only where it may not be read at all
                state = "readable" if any(i["rule_id"] != "DB-SEC-001" for i in c["issues"]) else "inventory"
            seen.setdefault(x, []).append((rank.index(state), c["protection"]))
    out = []
    for label, columns in seen.items():
        worst = min(r for r, _ in columns)
        how = {h.lower() for r, h in columns if r == worst}
        state, says, tone = LOOKED[worst]
        if state == "protected" and len(how) == 1 and next(iter(how)) in ("token", "hashed", "encrypted", "masked"):
            says = f"Protected: {next(iter(how))}"
        out.append({"label": label, "columns": len(columns), "says": says, "tone": tone, "rank": worst})
    return sorted(out, key=lambda x: x["rank"])


def _advice(report):
    """Good practice the law does not ask for: shown as an idea, never as a gap."""
    seen = {
        (rid, i["reason"]): i
        for rid, x in ((report.get("website") or {}).get("rules") or {}).items()
        for i in x.get("instances") or []
    }
    out = []
    if ("WEB-NOT-012", "no_variants") in seen and ("WEB-NOT-001", "notice_linked") in seen:
        out.append("Offer the notice in the Indian languages your visitors read, with a visible language choice.")
    if ("WEB-CON-005", "reject_in_two_steps") in seen:
        out.append("Refusing cookies takes 2 clicks. Make it one, as easy as accepting.")
    if ("WEB-NOT-008", "cookie_lifetime_not_located") in seen:
        out.append("Say in the notice how long cookies stay on a visitor's device.")
    if any(k == ("WEB-NOT-006", "language_read_as_english") for k in seen):
        out.append("Set the page language, so that screen readers read the notice correctly.")
    return out
