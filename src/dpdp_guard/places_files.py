"""The files behind a result: what was read and what was not, for the Overview, and the file and sheet of every place.

Everything here comes from inventory["files"] of a scan (scanners/files.py): names, counts and reasons, never a value.
The words are in ui_copy.json, under "files"."""

from __future__ import annotations

import re

from . import file_source, places_schema

SHOWN = 8  # files listed before the rest is folded away
DOCUMENTS = ("PDF", "Word")
LINES = ("log", "text", *DOCUMENTS)  # what holds lines and no columns
COULD_NOT = "could not open: "  # how the scanner starts each reason
ABOVE = re.compile(r"^(\S+ lines?) above the table: ")
# Notes about something that was read. Any other note says that a part was not, and then nothing is called complete.
HARMLESS = re.compile(
    r"^This is a hidden sheet|: read as well$|of merged cells: |^A form: |^There is no row of column names|"
    r"on they are read in groups of|called by (?:its|their) place: |above the table: |cells than the others$|"
    r"without an end: read as written$|the column names$|could not be read as JSON: read as text$|"
    r"not usual: read, |: read in pieces$|: read one by one$"
)
APART = re.compile(r"without anything in (?:it|them)$|of the system left out|^Macros were not run$")  # holds no list


def words() -> dict:
    from .report import UI_COPY

    return UI_COPY["files"]


def of(report: dict | None) -> dict | None:
    """What a scan says about the files it read. None for a scan of anything else, or when it failed."""
    return (((report or {}).get("inventory") or {}).get("database") or {}).get("files")


def is_about(report: dict | None) -> bool:
    """True for the result of a folder or of uploads."""
    return of(report) is not None or file_source.is_files(((report or {}).get("meta") or {}).get("db_label"))


# ---------------------------------------------------------------- the words of the checks
def rule_words(report: dict | None) -> dict[str, dict]:
    """{check: its words for files}: title, remediation, rationale, review_hint and review_reason as in the rule pack
    and ui_copy.json; gap, say, why, fix as in plain.yaml. Empty for any other result."""
    if not is_about(report):
        return {}
    return {rid: {"remediation": w["fix"], **w} if w.get("fix") else w for rid, w in words()["rules"].items()}


def rules_for(report: dict | None, rules: dict) -> dict:
    """The checks of the rule pack, with the words for files in place of the words for a database."""
    return {**rules, **{rid: {**rules[rid], **w} for rid, w in rule_words(report).items() if rid in rules}}


def reword(report: dict | None, checks) -> None:
    """The same for the list of checks that a page shows (points.compute). The stored report keeps the engine's words."""
    said = rule_words(report)
    if isinstance(checks, dict):
        if (w := said.get(checks.get("rule_id") or "")) and "title" in checks:
            title = w.get("title")
            checks |= {k: title for k in ("title", "issue") if title and k in checks}
            checks |= {"remediation": w["remediation"]} if w.get("remediation") and "remediation" in checks else {}
        if said and checks.get("state") == "Not checked" and "reason" in checks:  # an area: a rescan shows no more
            checks["reason"] = words()["area_open"]
        checks = list(checks.values())
    if said and isinstance(checks, list):
        for x in checks:
            reword(report, x)


def neutral(x):
    """What the scanner says about "this database" or "the table", said about the files. Names, counts and all other
    words stay."""
    if isinstance(x, dict):
        return {k: neutral(v) for k, v in x.items()}
    if isinstance(x, list):
        return [neutral(v) for v in x]
    if isinstance(x, str) and ("atabase" in x or " table" in x):
        for said, better in words()["instead"].items():
            x = x.replace(said, better)
    return x


# ---------------------------------------------------------------- where a table stands
def by_table(report: dict | None) -> dict[str, dict]:
    """{table: the file it comes from}, with "at": the file and its sheet, as people say it. Empty for a database."""
    w, out = words(), {}
    for t in (of(report) or {}).get("read") or []:
        out[t["table"]] = {**t, "at": t["file"] + (f", {w['sheet']} {t['sheet']}" if t.get("sheet") else "")}
    return out


def where(entry: dict | None, column: str = "") -> dict | None:
    """Where a place stands, for a person who opens the file: {file, sheet, hidden, at, column, letter}. column: as the
    file writes it, and letter: what stands above it in Excel. None when the table is not from a file."""
    if not entry:
        return None
    names, letter = entry.get("columns") or {}, (entry.get("letters") or {}).get(column, "")
    if entry.get("kind") in LINES:  # a text has no columns: the scan itself calls them "line" and "logged_at"
        said = words()["line_time"] if column == "logged_at" else inside(entry.get("places") or [])
    elif column.startswith("above_the_table") and column not in names:
        said = words()["above_name"]
    else:
        said = names.get(column) or column
    return {
        "file": entry["file"],
        "sheet": entry.get("sheet") or "",
        "hidden": bool(entry.get("hidden")),
        "at": entry["at"],
        "document": entry.get("kind") in DOCUMENTS,
        "unit": "lines" if entry.get("kind") in LINES else "rows",
        "column": said,
        "letter": letter if entry.get("sheet") and len(letter) < 4 else "",
    }


def inside(places: list[str]) -> str:
    """Where in a document: "page 3", "paragraphs 2, 3 and 9 more", "table 1, row 2 and 4 more places"."""
    split = [re.fullmatch(r"(page|paragraph) ([\d,]+)", p) for p in places]
    if len(places) < 2:
        return "".join(places)
    if all(split) and len({m[1] for m in split if m}) == 1:
        word, some = places[0].split()[0] + "s", [m[2] for m in split if m]
        more = f"{len(some) - 3:,} more" if len(some) > 4 else ""
        some = some[:3] if more else some
        return f"{word} {', '.join(some[: None if more else -1])} and {more or some[-1]}"
    more = len(places) - 1
    return f"{places[0]} and {more:,} more place{'s' if more > 1 else ''}"


def files_of(files: dict, tables: list[dict]) -> str:
    """How many files these tables stand in: two sheets of a workbook are one file."""
    w = words()
    return _count(len({files.get(t["name"], {}).get("file", t["name"]) for t in tables}), w["file"], w["files"])


def said_at(files: dict, place: str) -> str:
    """ "customers.Aadhaar_No" as a person says it: "customers.csv: Aadhaar No.". files: by_table(report). A place that
    is in no file stays as it is."""
    table, _, column = str(place).rpartition(".")
    w = where(files.get(table), column) or where(files.get(str(place)))
    return ": ".join(filter(None, (w["at"], w["column"]))) if w else str(place)


def column_at(files: dict, table: str, column: str) -> str:
    """One column as its file writes it. A column that is in no file stays as it is."""
    w = where(files.get(table), column)
    return (w["column"] or words()["whole_line"]) if w else column


def evidence_at(files: dict, evidence: dict) -> str:
    """The places of one finding, as people say them. Empty when the result is not about files."""
    at = evidence.get("where") if isinstance(evidence.get("where"), list) else [evidence.get("table") or ""]
    if not files or evidence.get("url"):
        return ""
    return ", ".join(dict.fromkeys(said_at(files, x) for x in at or [] if x)) or words()["everywhere"]


def look(place: dict) -> list[str]:
    """How a person finds the place with their own eyes: the file, the sheet and the column."""
    f, w = place.get("file"), words()["look"]
    if not f:
        return []
    out = [w["file"]]
    if f["sheet"]:
        out.append(w["hidden_sheet"] if f["hidden"] else w["sheet"])
    if f["column"]:
        out.append(w["document"] if f.get("document") else w["letter"] if f["letter"] else w["column"])
    names = {k: str(f[k]) for k in ("file", "sheet", "column", "letter")}
    return [re.sub(r"\{(\w+)\}", lambda m: names[m[1]], s).replace("..", ".") for s in out]


def _box_name(entry: dict) -> str:
    """The name in a box of the picture, where a few letters fit: the file without its folders, and its sheet."""
    file, sheet = entry["file"].rpartition("/")[2], entry.get("sheet") or ""
    room = places_schema.LETTERS - len(sheet) - 2
    if sheet and room >= 8:
        return f"{places_schema.short(file, room)}: {sheet}"
    return places_schema.short(sheet or file)


def onto_map(made: dict, report: dict | None) -> dict:
    """The data map with the names that the files use: the file, its sheet, the header of each column, the notes."""
    files = by_table(report)
    made["at"] = {name: f["at"] for name, f in files.items()}
    for box in (made.get("picture") or {}).get("boxes") or []:
        box["text"] = _box_name(files[box["name"]]) if box["name"] in files else box["text"]
    for t in made["tables"]:
        if f := files.get(t["name"]):
            t |= {"kind": words()["kinds_of"].get(f.get("kind"), ""), "rows": f.get("rows") or t["rows"], "key": []}
            t["notes"] = about(f)
            t["unit"] = "lines" if f.get("kind") in LINES else "rows"
            for c in t["columns"]:
                at = where(f, c["name"]) or {}
                c |= {"said": column_at(files, t["name"], c["name"]), "letter": at["letter"], "is_key": False}
    return made


def about(entry: dict) -> list[str]:
    """The notes of the scan about one table, for the data map."""
    out = []
    for note in entry.get("notes") or []:
        above = ABOVE.match(note)
        out.append(f"{above[1]} {words()['above']}" if above else note)
    return out


# ---------------------------------------------------------------- what was read and what was not
def _count(n: int, one: str, many: str) -> str:
    from .places import num

    return f"{num(n)} {one if n == 1 else many}"


def _reason(why: str) -> dict:
    """Why a file could not be opened, and what a person can do about it."""
    w, why = words(), why.removeprefix(COULD_NOT)
    if why.startswith("the reader failed"):  # a fault of ours: its name helps nobody here
        return {"why": w["reader_failed"], "do": w["reason_other"]}
    return {"why": why, "do": w["reasons"].get(why, w["reason_other"])}


def overview(report: dict | None) -> dict | None:
    """The part "What we read" of the Overview. None when the scan read no files."""
    f = of(report)
    if f is None:
        return None
    w, stats = words(), ((report or {}).get("stats") or {}).get("database") or {}
    names_only = not stats.get("mode_values_per_column")  # Schema only: no value was looked at
    read: dict[str, dict] = {}
    for t in f.get("read") or []:
        x = read.setdefault(t["file"], {"file": t["file"], "rows": 0, "sheets": 0, "hidden": False, "missed": []})
        x["rows"] += t.get("rows") or 0
        x["sheets"] += bool(t.get("sheet"))
        x["hidden"] = x["hidden"] or bool(t.get("hidden"))
        x["unit"] = "line" if t.get("kind") in LINES else "row"
        x["missed"] += [n for n in t.get("notes") or [] if not (HARMLESS.search(n) or APART.search(n))]
    for x in read.values():
        said = [_count(x["sheets"], w["sheet"], w["sheets"])] if x["sheets"] > 1 else []
        x["said"] = ", ".join([*said, *([w["hidden"]] if x["hidden"] else [])])
        x["amount"] = w["names_read"] if names_only else _count(x["rows"], x["unit"], x["unit"] + "s")
        x["missed"] = list(dict.fromkeys(x["missed"]))
    not_opened, not_read = f.get("not_opened") or [], f.get("not_read") or []
    left = list(f.get("left_out") or [])
    odd = [x for x in left if not APART.search(x)]
    if empty := f.get("empty"):
        left.append(_count(empty, w["empty"], w["empties"]))
    sheets_only = {c["file"] for c in not_opened if c.get("sheet")}  # one sheet is damaged, the others were read
    unread = sum(not c.get("sheet") for c in not_opened) + len(sheets_only - set(read))
    unread += sum(k["number"] for k in not_read)
    parts = bool(sheets_only & set(read)) or any(x["missed"] for x in read.values()) or not stats.get("complete")
    says = [w["names_only"]] if read and names_only else []
    if not read:
        says.append(w["read_none"])
    elif unread or odd:
        says.append(w["not_proof"])
    elif parts:
        says.append(w["part_only"])
    elif not names_only:
        says.append(w["all_read"])
    return {
        "read": list(read.values()),
        "closed": [{"file": c["file"], "sheet": c.get("sheet") or "", **_reason(c["why"])} for c in not_opened],
        "kinds": [{"kind": k["kind"], "amount": _count(k["number"], w["file"], w["files"])} for k in not_read],
        "left": left,
        "unread": unread,
        "missed": bool(unread or odd or parts or not read),
        "says": says,
        "shown": SHOWN,
    }


def blind(report: dict | None) -> list[str]:
    """What no scan of files can see, for the list "What we did not see"."""
    label = ((report or {}).get("meta") or {}).get("db_label")
    return words()["blind"] + [words()["blind_upload"]] * file_source.is_upload(label)


def shared_reason(reasons: list[str]) -> str:
    """The reason that keeps several questions open: the files that were not read. "What we read" says it already."""
    from collections import Counter

    ((said, n),) = Counter(reasons).most_common(1) or [("", 0)]
    return said if n > 1 else ""


def own_reason(reason: str, shared: str) -> str:
    """What keeps this question open besides the shared reason."""
    if not shared:
        return reason
    return "" if reason == shared else reason.removeprefix(shared + ". ")


def too_large(left: int, rows: int) -> list[str]:
    """What the limit of the mode left out: tables without a look at their values, or rows of each column."""
    w = words()["large"]
    if left:
        return [w["left"].replace("{tables}", _count(left, "table", "tables"))]
    return [w["rows"].replace("{rows}", _count(rows, "", "").strip())] if rows else []


def unread_words(report: dict | None) -> str:
    """How many files were not read, for the top of the Overview. Empty when every file was."""
    o, w = overview(report), words()
    if not o or not o["unread"] or not o["read"]:
        return ""
    return w["unread_one"] if o["unread"] == 1 else w["unread_many"].replace("{n}", _count(o["unread"], "", "").strip())


def unread_names(report: dict | None) -> str:
    """The files that were not read, by name, for beside the number of issues. Of a kind that is only counted, the kind."""
    if not (o := overview(report)):
        return ""
    w = words()
    named = list(dict.fromkeys(c["file"] for c in o["closed"]))
    said = named[:SHOWN] + ([w["and_more"].replace("{n}", f"{len(named) - SHOWN:,}")] if len(named) > SHOWN else [])
    said += [f"{k['kind']} ({k['amount']})" for k in o["kinds"]]
    return f"{w['not_read']}: {', '.join(said)}." if said else ""


def unread_short(report: dict | None) -> str:
    """The same in a few words, for a list of scans: a number of issues must not stand there alone."""
    if not (o := overview(report)) or not o["missed"]:
        return ""
    n, w = o["unread"], words()
    return f"{_count(n, w['file'], w['files'])} {w['short_unread']}" if n else w["short_part"]


def upload_words(report: dict | None, pts: dict) -> None:
    """Uploads are not kept, so "scan again" is no advice for them: the files must be uploaded again."""
    if not file_source.is_upload(((report or {}).get("meta") or {}).get("db_label")):
        return
    for holder, key in (
        (pts, "reason"),
        (pts.get("gate") or {}, "reason"),
        ((pts.get("criteria") or {}).get("verdict") or {}, "text"),
    ):
        for old, new in words()["again_upload"].items():
            if holder.get(key):
                holder[key] = holder[key].replace(old, new)


# ---------------------------------------------------------------- a second look at one file
def judge(place: dict, report: dict, scan: dict, known) -> tuple[str, str]:
    """(fixed / fix / check / unknown, words) from a second look at the file of one place. report: the checks of that
    look. "Fixed" only when the same file and sheet were read to the end and the data is not under another name now."""
    from . import places

    w, stats = words()["again"], scan["stats"]
    now, f = by_table(report).get(place["group"]), place["file"]
    if not now or (now["file"], now.get("sheet") or "") != (f["file"], f["sheet"]):
        shut = next((x for x in (of(report) or {})["not_opened"] if x["file"] == f["file"]), None)
        return "unknown", w["closed"].replace("{why}", _reason(shut["why"])["why"]) if shut else w["gone"]
    mine = [p for b in places.builds(report) for p in b["places"] if p["group"] == place["group"]]
    if same := next((p for p in mine if p["key"] == place["key"]), None):
        changed = same["title"] != place["title"]
        return same["status"], w["now" if changed else "same"].replace("{title}", places._lower(same["title"]))
    alike = lambda p: set(p["types"]) & set(place["types"]) and (place["name"] or set(p["rules"]) & set(place["rules"]))
    if moved := next((p for p in mine if p["key"] not in known and alike(p)), None):
        return moved["status"], w["moved"].replace("{column}", moved["file"]["column"] or w["beside"])
    left = (stats.get("every_row") or {}).get("left")
    unread = overview({**report, "stats": {"database": stats}})["missed"]
    if unread or left or scan["errors"] or not stats.get("tables_scanned"):
        return "unknown", w["partly"]
    entries = scan["inventory"].get("columns") or []
    column = next((c for c in entries if (c["table"], c["column"]) == (place["group"], place["name"])), None)
    if place["name"] and column and column["state"] == "Not checked":
        return "unknown", w["not_read"]
    if place["name"] and not column:
        return "unknown", w["column_gone"]
    if scan["inventory"].get("looked", {}).get("empty"):
        return "unknown", w["no_rows"]
    return "fixed", ""
