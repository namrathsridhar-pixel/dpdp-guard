"""One list of places behind every screen of a result.

A place is a column, a table or a line of code. It is listed once, with one status, however many checks noticed it, so
a number can never differ between two screens. Nothing is judged here: a place is Fix when a check failed there and
Check when a check needs a person. Names, counts and kinds only, never a value."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from . import places_files

STATUS = {"fix": ("To fix", "✕"), "check": ("Needs review", "?"), "ok": ("No issue", "✓"), "wait": ("Your answer", "…")}
IN_LISTS = {"fix": "Fix", "check": "Check", "ok": "OK", "wait": "Your answer"}  # the downloads keep their words
READABLE = ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004")  # the checks about values that can be read
LEAD = [  # which check gives a place its headline when several noticed it
    *("DB-UID-001", "DB-SEC-003", "DB-SEC-001", "DB-SEC-004", "DB-CON-001", "DB-CHD-001", "DB-RET-002"),
    *("DB-SEC-005", "DB-SEC-006", "DB-RET-001", "DB-SEC-002", "DB-INV-003"),
]
SEVERITY = ("BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO")
NOUN = {"database": "database", "code": "code", "website": "website", "all": "system"}
MINE = {"database": "DB-", "code": "CODE-", "website": "WEB-"}  # the checks of each kind of result
CONTACT = {"NAME", "EMAIL", "PHONE"}
NO_PART = {"NAME", "EMAIL", "ADDRESS", "DOB"}  # "full" would mean something else here: a full name, a full address
BARE = "not masked or encrypted"  # never "plain text": a masked number is text too, and it is no problem


@lru_cache(maxsize=1)
def words() -> dict:
    return yaml.safe_load((Path(__file__).parent / "places.yaml").read_text(encoding="utf-8"))


def num(n) -> str:
    """A number the Indian way: 1,20,000."""
    s = str(int(n or 0))
    head, tail = s[:-3], s[-3:]
    return ",".join([*re.findall(r"\d{1,2}(?=(?:\d{2})*$)", head), tail]) if head else tail


def _count(n: int, one: str, many: str) -> str:
    return f"{num(n)} {one if n == 1 else many}"


def _noun(category: str, label: str) -> tuple[str, str]:
    known = words()["nouns"].get(category)
    return tuple(known) if known else (f"value ({label})", f"values ({label})")


def _join(items) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


# ---------------------------------------------------------------- database
def _amount(col: dict, table: dict) -> tuple[int | None, str]:
    """(how many rows match, how we know: every row / counted / estimate / sample) for the readable values of a column."""
    values = [v for v in (col.get("values") or {}).values() if (v or {}).get("count")]
    if not values:
        return None, ""
    top = max(values, key=lambda v: (v.get("exact") or 0, v["count"]))
    if table.get("sampling") == "every row":
        return top["count"], "every row"
    if top.get("exact"):
        return top["exact"], "counted"
    read, total = col.get("sampled") or 0, table.get("rows_estimate") or 0
    return (round(total * top["count"] / read), "estimate") if read and total > read else (top["count"], "sample")


def _readable(col, table, label, rid) -> str:
    n, how = _amount(col, table)
    cats = [k for k, v in (col.get("values") or {}).items() if (v or {}).get("count")]
    kinds = [_noun(k, label) for k in cats]
    if len(cats) == 1 and (col["values"][cats[0]] or {}).get("unsaid"):
        kinds = [("number that may be a phone number", "numbers that may be phone numbers")]
    many = _join(k[1] for k in kinds) or "personal values"
    full = (
        "full "
        if len(cats) == 1 and cats[0] not in NO_PART and not kinds[0][0].startswith(("number that", "value ("))
        else ""
    )
    about = "About " if how == "estimate" else ""
    if len(kinds) > 1:
        many = " or ".join([", ".join(k[1] for k in kinds[:-1]), kinds[-1][1]])
    if n is None:
        many = f"{full}{many}"
        return f"{many[:1].upper()}{many[1:]}, {BARE}"
    if col.get("inside") or len(kinds) != 1:  # inside longer text, or more than one kind in one column
        where = "log lines" if table.get("place") in ("log", "audit", "error") else "rows"
        where = "lines" if table.get("document") else where
        if len(kinds) > 1 and not about:
            about = "At least "  # each type was counted by itself, and one row can hold several
        return f"{about}{num(n)} {where[:-1] if n == 1 else where} {'contains' if n == 1 else 'contain'} {many}"
    inside = " inside the text" if col.get("json") else ""
    return f"{about}{_count(n, *(full + k for k in kinds[0]))}{inside}, {BARE}"


def _title(rid: str, finding: dict, col: dict, table: dict, label: str) -> str:
    e = finding.get("evidence") or {}
    n = e.get("count") or 0
    if rid in READABLE:
        return _readable(col, table, label, rid)
    if rid == "DB-CHD-001":
        if n:
            return f"{_count(n, 'person is', 'people are')} under 18, and no parent's yes was found"
        return "Holds children's data, and no parent's yes was found"
    if rid == "DB-CON-001":
        return f"{_count(n, 'row was', 'rows were')} used after the person took consent back"
    if rid == "DB-RET-002":
        if e.get("hold"):
            return f"{_count(n, 'row is', 'rows are')} older than your limit, and under a legal hold"
        if e.get("under_a_year"):
            return f"{_count(n, 'row is', 'rows are')} older than your own limit, but younger than one year"
        if e.get("for_law"):
            return f"{_count(n, 'row is', 'rows are')} older than your own limit, and only a law still keeps {'it' if n == 1 else 'them'}"
        if e.get("several_uses"):
            return f"{_count(n, 'row is', 'rows are')} older than the limit of one use, but not of another"
        return f"{_count(n, 'row is', 'rows are')} older than the period you declared"
    if rid == "DB-RET-001":
        rows = table.get("rows_estimate") or 0
        return f"Nothing shows when {'these ' + num(rows) + ' rows' if rows > 1 else 'this data'} should be deleted"
    if rid == "DB-SEC-002":
        if "CREDENTIAL" in (e.get("categories") or []):
            return "We never read codes or passwords. Confirm that they are stored as a hash"
        return f"Named like {label[:1].lower() + label[1:] if label[1:2].islower() else label}. Confirm that it is protected"
    if rid == "DB-SEC-006":
        return "Every account of the database may read this table"
    if rid == "DB-SEC-005":
        return f"{_count(n or 1, 'message template puts', 'message templates put')} a private detail into the message"
    if rid == "DB-UID-001":
        return "Looks like Aadhaar Virtual IDs, which nobody may store"
    if rid == "DB-INV-003":
        if "FILE" in (e.get("categories") or []):
            return "Pictures or documents. They may be scans of ID papers"
        if not e.get("column") and len(e.get("where") or []) > 1:
            names = [w.rpartition(".")[2] for w in e["where"]]
            return f"{_join(names)} together can point to one person"
        seen = max((col.get("possible") or {}).values(), default=0)
        if "NAME" in (e.get("categories") or []) and seen:
            return f"{num(seen)} of {num(col.get('sampled'))} texts we read seem to hold a person's name"
        return f"May hold personal data. Someone who knows this {'document' if table.get('document') else 'table'} should look"
    from .findings import words as plain

    return (plain()["rules"].get(rid) or {}).get("gap") or finding.get("title") or rid


def _about_column(rid, e, table_columns) -> str:
    """The column a finding is about, or "" for the whole table."""
    if rid == "DB-CHD-001":  # the finding names the mark for children; the people were counted by their birth date
        dated = [c["name"] for c in table_columns if c.get("minors")]
        if dated:
            return dated[0]
    return e.get("column") or ""


def _database(report) -> tuple[list[dict], dict]:
    inv = (report.get("inventory") or {}).get("database") or {}
    from . import datatypes

    types = datatypes.categories([{"key": k, "name": v} for k, v in (inv.get("types") or {}).items()])
    tables = {t["name"]: t for t in inv.get("tables") or []}
    columns = {(t["name"], c["name"]): c for t in tables.values() for c in t.get("columns") or []}
    found: dict[tuple, list] = {}
    whole = []
    for f in report.get("findings") or []:
        rid, e = f.get("rule_id", ""), f.get("evidence") or {}
        if not rid.startswith("DB-") or f.get("severity") == "INFO" or not e.get("table"):
            continue
        table = _full_name(e["table"], tables)
        column = _about_column(rid, e, (tables.get(table) or {}).get("columns") or [])
        named = [w.rpartition(".")[2] for w in e.get("where") or []] if not column else [column]
        if column or (rid in READABLE and named):
            for c in named:
                found.setdefault((table, c), []).append(f)
        else:
            whole.append((table, named, f))
    for table, named, f in whole:  # about several columns at once: beside a column already listed, else the table
        at = next((c for c in named if (table, c) in found), "") if f["rule_id"] == "DB-INV-003" else ""
        found.setdefault((table, at), []).append(f)

    out, files = [], places_files.by_table(report)
    for (table, column), fs in found.items():
        t, col = tables.get(table) or {"name": table}, columns.get((table, column)) or {}
        fs.sort(key=lambda f: (f.get("confidence") != "Confirmed", _rank(f["rule_id"])))
        lead = fs[0]
        cats = list(
            dict.fromkeys(
                k
                for k in [
                    *[k for k, v in (col.get("values") or {}).items() if (v or {}).get("count")],
                    col.get("category") or "",
                    *(col.get("possible") or {}),
                ]
                if k
            )
        )
        label = _labels(cats, types)
        titles = {f["rule_id"]: _title(f["rule_id"], f, col, t, label or "personal data") for f in fs}
        said = list(dict.fromkeys(titles[f["rule_id"]] for f in fs))
        out.append(
            {
                "key": f"{table}.{column}" if column else table,
                "group": table,
                "name": column,
                "status": "fix" if lead.get("confidence") == "Confirmed" else "check",
                "title": said[0],
                "also": said[1:],
                "what": label,
                "types": cats,
                "rules": list(dict.fromkeys(f["rule_id"] for f in fs)),
                "lead": lead["rule_id"],
                "severity": min((f.get("severity", "INFO") for f in fs), key=SEVERITY.index),
                "findings": fs,
                "required": (col.get("protection") or {}).get("required") or "",
                "observed": (col.get("protection") or {}).get("observed") or "",
                "long": bool(col.get("inside") or col.get("json")),  # the values sit inside longer text
                "found": _of_lines(sure_words(lead, col, t), t),
                "people": _people(fs, col, t),
                "file": places_files.where(files.get(table), column),
            }
        )
    return out, tables


def _of_lines(sure: dict, table: dict) -> dict:
    """The same words about a PDF or Word file, which has lines and no rows."""
    if not table.get("document"):
        return sure
    text = re.sub(r"\brow(s?)\b", r"line\1", sure["text"])
    return sure | {"text": text.replace("this table", "this document").replace("this log", "this document")}


def _people(fs: list[dict], col: dict, table: dict) -> int:
    """How many people this can be about, at most: one row is one person at most. 0 when nobody counted."""
    return _counted(fs, col, table) or (
        table.get("rows_estimate") or 0 if any(f["rule_id"] == "DB-RET-001" for f in fs) else 0
    )


def sure_words(finding: dict, col: dict, table: dict) -> dict:
    """How sure we are, from what was read and counted: {"level", "text"}."""
    from . import findings

    rid, e = finding["rule_id"], finding.get("evidence") or {}
    values = {k: v for k, v in (col.get("values") or {}).items() if (v or {}).get("count")}
    if rid not in READABLE or not values:
        if finding.get("confidence") == "Confirmed":
            return {"level": "Sure", "text": "These rows were counted, not estimated. " + (e.get("why") or "")}
        return {
            "level": "Not sure",
            "text": (e.get("why") if findings.told_apart([e]) else "")
            or e.get("reason")
            or finding.get("reason")
            or "A sign, not proof. Someone who knows this table should look.",
        }
    k, v = max(values.items(), key=lambda x: (x[1].get("exact") or 0, x[1]["count"]))
    read = col.get("sampled") or 0
    if v.get("unsaid"):
        return {
            "level": "Not sure",
            "text": "The numbers have the form of a mobile number, but no word beside them says so. They may also be order "
            "or reference numbers. Someone who knows this log should look.",
        }
    if v.get("searched"):
        many = f"{num(v.get('exact') or v['count'])} rows"
        text = f"Too rare for our sample, so every row was searched: {many}. "
        if v.get("word"):
            text += "The word beside each number says what it is."
            sure = finding.get("confidence") == "Confirmed"
            return {"level": "Sure" if sure else "Not sure", "text": text if sure else text + " Only one was found."}
        text += f"{num(v['different'])} of {num(v['same'])} different numbers of this shape pass the check."
        if finding.get("confidence") == "Confirmed":
            return {"level": "Sure", "text": text + " By luck that would happen less than once in a million."}
        return {"level": "Not sure", "text": text + " Random numbers sometimes pass too, so this is no proof."}
    test = {"AADHAAR": "pass the Aadhaar check digit", "CARD": "pass the card check digit"}.get(
        k, "have the right format"
    )
    text = f"{num(v['count'])} of {num(read)} {'rows we read' if table.get('sampling') != 'random rows' else 'random rows'} {test}."
    if v.get("exact") and table.get("sampling") != "every row":
        text += f" Then every row with this format was counted: {num(v['exact'])}."
    elif table.get("sampling") != "every row" and (table.get("rows_estimate") or 0) > read:
        text += " The number for the whole table is an estimate from these rows."
    sure = finding.get("confidence") == "Confirmed"
    return {"level": "Very sure" if sure and k in ("AADHAAR", "CARD") else "Sure" if sure else "Not sure", "text": text}


def _full_name(table: str, tables) -> str:
    """Some checks name a table without its schema: "learners" for "public.learners"."""
    if table in tables:
        return table
    same = [n for n in tables if n.endswith("." + table)]
    return same[0] if len(same) == 1 else table


def _type_names(col: dict) -> list[str]:
    kinds = [
        col.get("category"),
        *(col.get("values") or {}),
        *(col.get("observed") or {}),
        *(col.get("possible") or {}),
    ]
    return list(dict.fromkeys(k for k in kinds if k))


def _labels(keys, types) -> str:
    own = {"FILE": "Documents or images", "IDENTIFIER": "Possible ID"}
    return ", ".join(
        dict.fromkeys((types.get(k) or {}).get("label") or own.get(k) or k.replace("_", " ").title() for k in keys)
    )


def _rank(rid: str) -> int:
    return LEAD.index(rid) if rid in LEAD else len(LEAD)


def _column_row(entry, col, place, beside=None, closed=False) -> dict:
    """One line of the data map. Every column is in exactly one group: known, other, technical, waiting or unread."""
    from . import protection

    state = entry.get("state") or ""
    typed = bool(col.get("category") or col.get("values") or col.get("observed") or col.get("possible"))
    row = {"name": entry["column"], "what": entry.get("type") or "", "status": "", "why": "", "group": "other"}
    p = col.get("protection") or {}
    if place:
        return {
            **row,
            "what": place["what"] or row["what"],
            "status": place["status"],
            "why": place["title"],
            "group": "known",
            "key": place["key"],
        }
    if typed or state in ("Proven", "Likely"):
        why = p.get("reason") if col.get("branch") else "Normal in this table"
        if p.get("state") in ("failed", "review"):
            if beside:
                return {
                    **row,
                    "status": "ok",
                    "group": "known",
                    "why": f"Part of the question about {beside['name'] or 'the whole table'}",
                }
            why = "Your team closed this place" if closed else "Not proven to be protected. No check failed here"
            return {**row, "status": "ok", "group": "known", "why": why}
        if p.get("observed") and p["observed"] not in (
            protection.STATE_LABEL["readable"],
            protection.STATE_LABEL["none"],
        ):
            why = f"{p['observed']}" if p.get("state") == "ok" else "No problem was found here"
        return {**row, "status": "ok", "why": why, "group": "known"}
    if state == "Not personal":
        return {**row, "why": entry.get("reason") or "", "group": "technical"}
    if state == "Not checked":
        return {
            **row,
            "status": "wait" if entry.get("question") else "",
            "why": entry.get("reason") or "",
            "group": "waiting" if entry.get("question") else "unread",
        }
    return {**row, "why": entry.get("reason") or "", "group": "other"}


def data_map(report, places, tables) -> dict:
    """Every table and every column, once."""
    from . import categories, datatypes, places_schema, protection

    inv = (report.get("inventory") or {}).get("database") or {}
    types = datatypes.categories([{"key": k, "name": v} for k, v in (inv.get("types") or {}).items()])
    by_key = {p["key"]: p for p in places}
    entries = inv.get("columns")
    if entries is None:  # a report from before every column was accounted for
        entries = [
            {"table": t["name"], "column": c["name"], "state": "Likely", "reason": "", "type": c.get("label")}
            for t in tables.values()
            for c in t.get("columns") or []
        ]
    cols = {(t["name"], c["name"]): c for t in tables.values() for c in t.get("columns") or []}
    out: dict[str, dict] = {}
    beside = {}  # columns that an open question names, listed under another column of the same table
    for p in places:
        for f in p["findings"]:
            for w in (f.get("evidence") or {}).get("where") or []:
                t, _, c = w.rpartition(".")
                beside.setdefault(f"{_full_name(t, tables)}.{c}", p)
    closed = {
        (
            (i.get("where") or "").rpartition("/")[2].rpartition(".")[2],
            re.match(r"\w*", i.get("observed") or "").group(),
        )
        for i in report.get("review_items") or []
        if (i.get("decision") or {}).get("decision") == "not_issue" or i.get("resolution")
    }
    totals = dict.fromkeys(("known", "other", "technical", "waiting", "unread"), 0)
    structure = inv.get("structure") or {}
    for e in entries:
        name, t = e["table"], tables.get(e["table"]) or {}
        c = cols.get((name, e["column"])) or {}
        if keys := _type_names(c) or ([e["type"]] if e.get("type") in types else []):
            e = {**e, "type": _labels(keys, types)}
        at = f"{name}.{e['column']}"
        row = _column_row(e, c, by_key.get(at), beside.get(at), (name.rpartition(".")[2], e["column"]) in closed)
        totals[row["group"]] += 1
        built = structure.get(name) or {}
        row |= {
            "category": e.get("category") or "",
            "category_label": categories.label(e.get("category")),
            "category_by": categories.HOW.get(e.get("category_by") or "", ""),
            "data_type": e.get("data_type") or "",
            "is_key": e["column"] in built.get("key", ()),
            "link": next((x for x in built.get("links", ()) if x["column"] == e["column"]), None),
        }
        table = out.setdefault(
            name,
            {
                "name": name,
                "rows": t.get("rows_estimate") or 0,
                "place": t.get("place") or "",
                "columns": [],
                "access": t.get("access"),
            },
        )
        table["columns"].append(row)
    order = {"fix": 0, "check": 1, "ok": 2, "wait": 3, "": 4}
    for name, table in out.items():
        table["columns"].sort(key=lambda r: order[r["status"]])
        table["named"] = [r for r in table["columns"] if r["group"] == "known"]
        table["rest"] = [r for r in table["columns"] if r["group"] in ("other", "technical")]
        table["open"] = [r for r in table["columns"] if r["group"] in ("waiting", "unread")]
        table["whole"] = by_key.get(name)  # a place that is the table itself
        mine = [p for p in places if p["group"] == name]
        table["counts"] = {s: sum(p["status"] == s for p in mine) for s in ("fix", "check")}
        table["kind"] = protection.place_label(table["place"]) if table["place"] else ""
        table["short"] = name.removeprefix("public.")
        if name in structure:
            table |= {k: structure[name][k] for k in ("key", "links", "steps")}
            table["about"] = categories.label(structure[name].get("about"))
            table["used_by"] = sorted({t for t, s in structure.items() for x in s["links"] if x["to"] == name})
    totals["columns"] = sum(totals.values())
    first: dict[str, int] = {}
    for n, p in enumerate(places):
        first.setdefault(p["group"], n)  # the same order as the fix list
    ranked = sorted(out.values(), key=lambda t: (first.get(t["name"], len(places)), -t["rows"], t["name"]))
    counts: dict[str, int] = {}
    for t in ranked:
        for row in t["columns"]:
            if row["category"]:
                counts[row["category"]] = counts.get(row["category"], 0) + 1
    held = [{**c, "n": counts[c["key"]]} for c in categories.every() if c["key"] in counts]
    out = {"tables": ranked, "totals": totals, "picture": places_schema.picture(ranked), "categories": held}
    return out | {"views": inv.get("views") or []}


def _by_category(places, entries, types) -> list[dict]:
    """What the database knows about a person, by category: the columns of each, and the worst status among them. A
    category that holds only columns of no known type has no status: nobody checked how they are protected."""
    from . import categories

    listed = {p["key"]: p for p in places}
    held: dict[str, list] = {}
    for e in entries:
        if e.get("category"):
            held.setdefault(e["category"], []).append(e)
    out = []
    for c in categories.every():
        es = held.get(c["key"]) or []
        if not es:
            continue
        ps = [p for e in es if (p := listed.get(f"{e['table']}.{e['column']}"))]
        worst = next((s for s in ("fix", "check") if any(p["status"] == s for p in ps)), "ok")
        first = next((p for p in places if p["status"] == worst and p in ps), None)  # the first on the list
        typed = [t for t in dict.fromkeys(e.get("type") for e in es) if t]
        out.append(
            {
                "title": c["label"],
                "what": f"{_count(len(es), 'column', 'columns')}" + (f": {_labels(typed, types)}" if typed else ""),
                "status": worst if typed or first else "",
                "why": first["title"] if first else "No problem was found" if typed else "Listed by name only",
                "key": first["key"] if first else "",
                "category": c["key"],
            }
        )
    order = {"fix": 0, "check": 1, "ok": 2, "": 3}
    return sorted(out, key=lambda g: order[g["status"]])


def _about_a_person(places, tables, types, entries=()) -> list[dict]:
    """What the database knows about a person: one line for each group, with the worst status in it."""
    if any(e.get("category") for e in entries):
        return _by_category(places, entries, types)
    listed = {p["key"]: p for p in places}  # a report from before the categories
    out, used = [], set()
    kinds: dict[str, list] = {}
    for t in tables.values():
        for c in t.get("columns") or []:
            for k in _type_names(c):
                kinds.setdefault(k, []).append(listed.get(f"{t['name']}.{c['name']}"))
    groups = [*words()["groups"], ["Data types you added", [k for k in kinds if k.startswith("OWN")]]]
    for title, keys in groups:
        held = [k for k in keys if k in kinds]
        used.update(held)
        if not held:
            continue
        ps = [p for k in held for p in kinds[k] if p and (k in p["types"])]
        # a type that is normal here stays OK when its column is listed for another type it holds
        ps = [
            p
            for p in ps
            if p["lead"] != "DB-SEC-001" or set(p["types"]) & set(held) - {"NAME", "EMAIL", "PHONE", "ADDRESS", "DOB"}
        ]
        worst = next((s for s in ("fix", "check") if any(p["status"] == s for p in ps)), "ok")
        first = next((p for p in places if p["status"] == worst and p in ps), None)  # the first on the list
        out.append(
            {
                "title": title,
                "what": _labels(held, types),
                "status": worst,
                "why": first["title"] if first else "No problem was found",
                "key": first["key"] if first else "",
            }
        )
    return out


def undeclared(report) -> list[str]:
    """The kinds of data that are not in the data register (REG-001), by name."""
    for c in report.get("register_checks") or []:
        if c.get("rule_id") == "REG-001" and c.get("outcome") == "Failed":
            mark = " found but not declared"
            return [e.split(mark)[0] for e in c.get("evidence") or [] if mark in e]
    return []


def builds(report: dict, summary: dict | None = None) -> list[dict]:
    """The places of each kind of source in a result: database, code, and with the summary also the website."""
    from . import places_code, places_site

    inventory = report.get("inventory") or {}
    out = [_build_database(report)] if inventory.get("database") else []
    out += [places_code.build(report)] if inventory.get("repo") else []
    out += [places_site.build(report, summary)] if inventory.get("website") and summary else []
    for b in out:
        for p in b["places"]:
            p["kind"] = b["kind"]
    return out


def build(report: dict) -> dict | None:
    """The places of a result with a database or code: the first of the two. None for any other kind of scan."""
    return next(iter(builds(report)), None)


def _together(parts: list[dict]) -> dict:
    """Several sources in one scan: one list, one set of numbers, a data map for each."""
    if len(parts) == 1:
        return {**parts[0], "maps": {parts[0]["kind"]: parts[0]["map"]}}
    places = sorted(
        (p for b in parts for p in b["places"]),
        key=lambda p: (p["status"] != "fix", SEVERITY.index(p["severity"]) if p["severity"] in SEVERITY else 9),
    )
    first = next((b for b in parts if b["kind"] in ("database", "code")), parts[0])
    return {
        **first,
        "kind": "all",
        "places": places,
        "fix": sum(b["fix"] for b in parts),
        "check": sum(b["check"] for b in parts),
        "maps": {b["kind"]: b["map"] for b in parts},
        "owners": {k: v for b in parts for k, v in (b.get("owners") or {}).items()},
        "people": next((b["people"] for b in parts if b["people"]), None),
    }


def _build_database(report: dict) -> dict:
    inv = report["inventory"]["database"]
    from . import datatypes

    places, tables = _database(report)
    places.sort(key=lambda p: (p["status"] != "fix", SEVERITY.index(p["severity"]), -_size(p, tables), p["key"]))
    types = datatypes.categories([{"key": k, "name": v} for k, v in (inv.get("types") or {}).items()])
    fix = sum(p["status"] == "fix" for p in places)
    people = [
        t
        for t in tables.values()
        if len(CONTACT & {c.get("category") for c in t.get("columns") or []}) > 1 and t.get("rows_estimate")
    ]
    return {
        "kind": "database",
        "places": places,
        "fix": fix,
        "check": len(places) - fix,
        "map": places_files.onto_map(data_map(report, places, tables), report),
        "person": _about_a_person(places, tables, types, inv.get("columns") or ()),
        "people": max(people, key=lambda t: t["rows_estimate"], default=None),
        "undeclared": undeclared(report),
    }


def _size(p, tables) -> int:
    t = tables.get(p["group"]) or {}
    col = next((c for c in t.get("columns") or [] if c["name"] == p["name"]), {})
    return _counted(p["findings"], col, t)


def _counted(fs: list[dict], col: dict, table: dict) -> int:
    return max(_amount(col, table)[0] or 0, *(int((f.get("evidence") or {}).get("count") or 0) for f in fs))


def one(report: dict, key: str) -> dict | None:
    """One place by its name, or None when it is not on the list (fixed, closed, or never found)."""
    return next((p for b in builds(report) for p in b["places"] if p["key"] == key), None)


def fixes(place: dict) -> list[dict]:
    """The ways to fix a place, the best one first. A check that has a text for each situation (plain.yaml) uses it."""
    from . import findings

    known, by_type, lead = words()["fixes"], ("CREDENTIAL", "AADHAAR", "CARD"), place["lead"]
    if place.get("file"):  # nobody encrypts one column of a file: its own ways lie over the ways of a database
        known, by_type = known | words()["files"], ("CREDENTIAL", "CARD")
        known = known | words()["documents"] if place["file"].get("document") else known
    if lead in ("DB-SEC-001", "DB-SEC-002"):
        return next((known[k] for k in by_type if k in place["types"]), known["protect"])
    plain = findings.words()["rules"].get(lead) or {}
    old = [plain["old"]] if plain.get("old") else []
    if lead not in known:
        found = [f["evidence"] for f in place["findings"] if f.get("rule_id", lead) == lead]
        if wait := findings.instead_of_deleting(lead, found):
            return [{"name": "What to do", "steps": [wait]}]
        ways = [{"name": c["label"], "steps": [c["fix"], *old]} for c in findings.situations(lead, found)]
        if ways:
            return ways
    return known.get(lead) or [{"name": "What to do", "steps": [plain.get("fix") or "Look at this place.", *old]}]


# ---------------------------------------------------------------- what the screens show
def screens(report, summary, since=None, work=None, again=None, people_names=()) -> dict | None:
    """Everything the Overview, the Fix list and the Data map show, from one list of places."""
    from . import findings

    if not summary:
        return None
    parts = builds(report, summary)
    if not parts:
        return None
    built = _together(parts)
    kinds_here = [b["kind"] for b in parts]
    for p in (p for p in built["places"] if p["kind"] != "website"):
        p["law"] = findings.law(p["lead"], p["findings"][0].get("ref") or [])
    placed = {r for p in built["places"] for r in p["rules"]}
    code = "code" in kinds_here
    expected = {r for r, _ in words()["expected"]}
    asks = [
        i
        for i in summary["items"]
        if i["section"] in kinds_here and i["rule_id"] not in placed and i["rule_id"] not in expected
    ]
    groups: dict[str, dict] = {}
    rows = {t["name"]: t["rows"] for t in (built["maps"].get("database") or {}).get("tables") or []}
    is_a = {"database": "Database table", "code": "Code file", "website": "Website"} if len(parts) > 1 else {}
    owners = built.get("owners") or {}
    for p in built["places"]:
        n, unit = rows.get(p["group"]), (p.get("file") or {}).get("unit") or "rows"
        g = groups.setdefault(
            p["group"],
            {
                "key": p["group"],
                "kind": p["kind"],
                "file": p.get("file"),
                "note": " · ".join(filter(None, (is_a.get(p["kind"]), f"{num(n)} {unit}" if n else ""))),
                "owner": owners.get(p["group"], ""),
                "places": [],
            },
        )
        g["places"].append(p)
    checklist = []
    if code:
        from . import places_code

        checklist = places_code.checklist(summary, report)
        kinds = {k["what"]: k for k in built["maps"]["code"]["kinds"]}
        built["person"] = (
            built["person"]
            if "database" in kinds_here
            else [
                {
                    "title": x["label"],
                    "what": f"Used {_count(kinds[x['label']]['uses'], 'time', 'times')}" if x["label"] in kinds else "",
                    "status": next((p["status"] for p in built["places"] if x["label"] in p["what"].split(", ")), "ok"),
                    "why": next(
                        (p["title"] for p in built["places"] if x["label"] in p["what"].split(", ")),
                        "No problem was found",
                    ),
                    "key": next((p["key"] for p in built["places"] if x["label"] in p["what"].split(", ")), ""),
                }
                for x in summary["found"]
            ]
        )
    mine = tuple(MINE[k] for k in kinds_here)
    title, lead = _headline(built, summary, mine, report)
    missing = sum(c["says"].startswith("Not found") for c in checklist)
    if missing:
        lead += f" {_count(missing, 'thing', 'things')} the law expects {'was' if missing == 1 else 'were'} not found in this code."
    plain = findings.words()["rules"]
    return {
        **built,
        "noun": NOUN[built["kind"]],
        "title": title,
        "lead": lead,
        "asks": asks,
        "register": [  # what the data register still needs; the missing kinds are named apart
            i
            for i in summary["items"]
            if i["section"] not in ("website", "code", "database")
            and not i["policy"]
            and not (i["rule_id"] == "REG-001" and built["undeclared"])
        ],
        "checklist": checklist,
        "good": list(dict.fromkeys(t for r, t in summary["good_by"].items() if r.startswith(mine))),
        "groups": list(groups.values()),
        "work": work or {},
        "again": again or {},
        "since": since or {},
        "people_names": list(people_names),
        "problems": {p["lead"]: (plain.get(p["lead"]) or {}).get("gap") or p["title"] for p in built["places"]},
    }


def _headline(built, summary, mine, report) -> tuple[str, str]:
    fix, check = built["fix"], built["check"]
    who = places_files.words()["these"] if places_files.is_about(report) else f"this {NOUN[built['kind']]}"
    parts = []
    if fix:
        parts.append(f"{_count(fix, 'place needs', 'places need')} fixing.")
    if check:
        parts.append(
            f"{_count(check, 'place needs', 'places need')} a look."
            if not fix
            else f"{num(check)} {'needs' if check == 1 else 'need'} a look."
        )
    title = " ".join(parts) or (
        "No problem was found in what we could check"
        if any(r.startswith(mine) for r in summary["good_by"])
        else "Nothing could be checked"
    )
    lead = ""
    if t := built["people"]:
        at = (built["maps"].get("database") or {}).get("at") or {}
        name = at.get(t["name"]) or t["name"].removeprefix("public.")
        lead = f"The largest table about people, {name}, has {num(t['rows_estimate'])} rows. "
    if fix:
        first = built["places"][0]
        at = f"{first['group']}, line {first['name']}" if first["kind"] == "code" and first["name"] else first["key"]
        at = _lower(first["group"]) if first["kind"] == "website" else at.removeprefix("public.")
        lead += f"Start with {_in_words(first) or at}: {_lower(first['title'])}."
    elif check:
        lead += f"Nothing failed. Someone who knows {who} should look at the places below."
    else:
        lead += "That is not proof that nothing is wrong: see what this scan did not see."
    return title, " ".join(filter(None, (lead, places_files.unread_words(report))))


def _in_words(place: dict) -> str:
    """A place of a files scan as a person says it: the file, its sheet and the column. Empty for any other place."""
    f = place.get("file")
    return ": ".join(filter(None, (f["at"], f["column"]))) if f else ""


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:] if text[1:2].islower() or text[1:2] == " " else text


def table_view(place: dict, report: dict) -> dict | None:
    """The table around a column, for a picture with dots: a few neighbours and the marked column."""
    inv = (report.get("inventory") or {}).get("database") or {}
    table = next((t for t in inv.get("tables") or [] if t["name"] == place["group"]), {})
    names = [c["column"] for c in inv.get("columns") or [] if c["table"] == place["group"]]
    names = names or [c["name"] for c in table.get("columns") or []]
    if not place["name"] or place["name"] not in names:
        return None
    known = [c["name"] for c in table.get("columns") or [] if c["name"] != place["name"]]
    near = [n for n in ("id", *known) if n in names and n != place["name"]][:4]
    show = [n for n in names if n in near or n == place["name"]]
    col = next((c for c in table.get("columns") or [] if c["name"] == place["name"]), {})
    shape = (col.get("profile") or {}).get("shape") or ""
    n, how = _amount(col, table) if place["lead"] in READABLE else (None, "")
    files = places_files.by_table(report)
    if (files.get(place["group"]) or {}).get(
        "kind"
    ) in places_files.LINES:  # a text has lines: its columns are only ours
        names = show = [place["name"]]
    return {
        "columns": show,
        "said": {n: places_files.column_at(files, place["group"], n) for n in show},
        "more": len(names) - len(show),
        "rows": table.get("rows_estimate") or 0,
        "shape": "" if shape == "mixed" else shape,
        "hit": f"{'about ' if how == 'estimate' else ''}{num(n)} of them match" if n else "",
    }


def access_of(place: dict, report: dict) -> dict | None:
    inv = (report.get("inventory") or {}).get("database") or {}
    return next((t.get("access") for t in inv.get("tables") or [] if t["name"] == place["group"]), None)


def can_check_alone(place: dict) -> bool:
    """A consent check compares two tables, so reading one again could not show that it is fixed."""
    return not {"DB-CON-001", "DB-CHD-001"} & set(place["rules"])


def plan_rows(screen: dict) -> list[list[str]]:
    """The Fix list as a plan of work: one line for each place."""
    from datetime import datetime

    day = lambda t: datetime.fromtimestamp(t).strftime("%Y-%m-%d") if t else ""
    out = [
        [
            "Status",
            "Place",
            "What we found",
            "Data",
            "Law",
            "How to fix it",
            "Owner",
            "Fix by",
            "First seen",
            "Checked again",
        ]
    ]
    for p in screen["places"]:
        w, a = screen["work"].get(p["group"]) or {}, screen["again"].get(p["key"]) or {}
        seen = (screen["since"].get(p["lead"]) or {}).get("at")
        way = {"name": "", "steps": [p["way"]]} if p.get("way") else fixes(p)[0]
        out.append(
            [
                *(
                    IN_LISTS[p["status"]],
                    _in_words(p) or (f"{p['group']}: {p['at']}" if p.get("at") else p["key"]),
                    p["title"],
                    p["what"],
                    (p["law"] or {}).get("name", ""),
                ),
                *(
                    f"{way['name']}. {way['steps'][0]}".removeprefix(". "),
                    w.get("owner", ""),
                    w.get("due", ""),
                    day(seen),
                ),
                f"{day(a.get('at'))} {'looks fixed' if a['status'] == 'fixed' else a.get('says', '')}" if a else "",
            ]
        )
    return out


def column_rows(screen: dict) -> list[list[str]]:
    """The data map as a list: every table and column once, or every kind of data in the code."""
    from . import categories

    if "database" not in screen["maps"]:
        head = ["Kind of data", "Uses in the code", "Names", "Files", "Written to logs", "Saved", "Sent to"]
        return [head] + [
            [
                k["what"],
                str(k["uses"]),
                ", ".join(k["names"]),
                ", ".join(k["files"]),
                str(k["log"]),
                str(k["storage"]),
                ", ".join(k["outside"]),
            ]
            for k in screen["maps"]["code"]["kinds"]
        ]
    groups = {
        "known": "Known kind",
        "other": "Other detail about a person",
        "technical": "Technical",
        "waiting": "Waits for an answer",
        "unread": "Not read",
    }
    out = [
        [
            "Table",
            "Rows",
            "Column",
            "What it holds",
            "Group",
            "Status",
            "Why",
            "Data type",
            "Key",
            "Linked to",
            "Category",
        ]
    ]
    files = screen["maps"]["database"].get("at") or {}
    out[0] += ["File", "Column in the file"] if files else []
    for t in screen["maps"]["database"]["tables"]:
        for c in t["columns"]:
            status = IN_LISTS[c["status"]] if c["status"] else ""
            built = [c.get("data_type") or "", "yes" if c.get("is_key") else "", (c.get("link") or {}).get("to", "")]
            built.append(c.get("category_label") or "")
            built += [files.get(t["name"], ""), c.get("said", "")] if files else []
            out.append([t["name"], str(t["rows"]), c["name"], c["what"], groups[c["group"]], status, c["why"], *built])
    why = "A view shows data of the tables. Its columns are listed by name and not read."
    for v in screen["maps"]["database"].get("views") or []:
        for c in v["columns"]:
            seems = [c.get("data_type") or "", "", "", categories.label(c["category"]) if c["category"] else ""]
            out.append([v["name"], "", c["name"], "", "View", "", why, *seems])
    return out
