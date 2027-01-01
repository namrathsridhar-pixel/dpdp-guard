"""The data register as an Excel file: one row for each activity, out and in again.

A file of an older version, with one row for each type of data, still works: its rows become activities by the same rule as the
older entries (activities.proposals). Reading a file saves nothing: `plan` says what it would change, and a person presses
Save. A name that the product does not know is never guessed and never made: it is listed, and the cell stays as it was."""

from __future__ import annotations

import io
import re
from typing import Any

from . import activities, activity_form, org_profile, ownwords, register, storage
from .declared import read_date

HEADS = {  # field: the heading, and how wide the column is
    "name": ("What do you do?", 30),
    "purpose": ("Why do you need the data?", 44),
    "people": ("Whose data?", 26),
    "data": ("Which data?", 40),
    "basis": ("Why is it allowed?", 34),
    "keep": ("How long do you keep it?", 34),
    "own": ("Another period for one type", 34),
    "vendors": ("Who else gets it?", 30),
    "systems": ("Which systems?", 26),
    "notice": ("Which notice?", 26),
    "agree_at": ("Where do people agree?", 28),
    "allowed_by": ("Who checked that no law forbids it?", 30),
    "withdraw_at": ("Where can they take it back?", 28),
    "longer": ("Longer because of a law", 28),
    "longer_keep": ("How long does the law ask for?", 30),
    "hold": ("Legal hold", 40),
    "decides": ("What else is it used for?", 30),
    "exempt": ("Exemption for children's data", 34),
    "owner_id": ("Who looks after it?", 20),
}
NOBODY = "Nobody"
NOWHERE = "None of these systems"
MOST_ROWS = register.MAX_ROWS


# ---------------------------------------------------------------- out
def cells(a: dict, x: dict) -> list[str]:
    """One activity as the cells of its row. x: what the forms choose from (routes_records.around)."""
    w, names = activity_form.words(), lambda k: {i["id"]: i["name"] for i in x[k]}
    types = lambda c: register.name_of(c, x["types"])  # noqa: E731
    why, vendors, systems = activity_form.basis_said(a), names("vendors"), names("systems")
    notice = next((n for n in x["notices"] if n["id"] == a.get("notice")), None)
    old = [n for d in a["data"] for n in activity_form.names_in(d["shared_words"])]
    who = [vendors[v["id"]] for v in a["vendors"] if v["id"] in vendors]
    row = {
        "name": a["name"],
        "purpose": a["purpose"],
        "people": "; ".join(org_profile.PEOPLE[p] for p in a["people"] if p in org_profile.PEOPLE),
        "data": "; ".join(types(d["category"]) for d in a["data"]),
        "basis": ", ".join(
            t for t in (why["text"], why["clause"] if activity_form.basis_key(a)[:4] != "old:" else "") if t
        )
        or a["basis_note"],  # fmt: skip
        "keep": activities.said(a["keep"]),
        "own": "; ".join(
            f"{types(d['category'])}: {t}" for d in a["data"] if d["keep"] and (t := activities.said(d["keep"]))
        ),
        "vendors": NOBODY if a["nobody"] else "; ".join(dict.fromkeys([*who, *old])),
        "systems": NOWHERE if a.get("nowhere") else "; ".join(systems[s] for s in a["systems"] if s in systems),
        "longer_keep": activities.said(a.get("longer_keep") or {}),
        "hold": activities.hold_said(a.get("hold")),
        "notice": " ".join(t for t in (notice["name"], notice["version"]) if t) if notice else "",
        "decides": activity_form.DECIDES.get(a.get("decides") or "", ""),
        "exempt": w["children"][a["exempt"]]["text"] if a.get("exempt") else "",
        "owner_id": names("owners").get(a["owner_id"], ""),
        **{k: a.get(k) or "" for k in ("allowed_by", "agree_at", "withdraw_at", "longer")},
    }
    return [row[k] for k in HEADS]


ONE = (
    "basis",
    "notice",
    "decides",
    "exempt",
    "owner_id",
)  # questions with one answer: a list to choose from in the file
SEVERAL = ("people", "data", "vendors", "systems")  # several answers in one cell, with ";" between them


def choices(x: dict) -> dict[str, list[str]]:
    """{question: every word that the file understands there}, as the forms show them."""
    w = activity_form.words()
    notices = [" ".join(t for t in (n["name"], n["version"]) if t) for n in x["notices"]]
    return {
        "people": list(org_profile.PEOPLE.values()),
        "data": [x["types"][c] for c in activity_form.in_order(x["types"])],
        "basis": [f"{b['text']}, {b['clause']}" if b["clause"] else b["text"] for b in w["basis"].values()],
        "vendors": [NOBODY, *(v["name"] for v in x["vendors"])],
        "systems": [NOWHERE, *(s["name"] for s in x["systems"])],
        "notice": notices,
        "decides": list(activity_form.DECIDES.values()),
        "exempt": [e["text"] for e in w["children"].values()],
        "owner_id": [p["name"] for p in x["owners"]],
    }


def _add_choices(wb, ws, x: dict) -> None:
    """The second sheet "Choices" with all allowed words, and a list to choose from in each column with one answer."""
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    sheet = wb.create_sheet("Choices")
    for n, (k, words) in enumerate(((k, v) for k, v in choices(x).items() if v), 1):
        letter = get_column_letter(n)
        sheet.column_dimensions[letter].width = HEADS[k][1]
        for row, text in enumerate([HEADS[k][0], *words], 1):
            cell = sheet.cell(row, n)
            cell.value, cell.data_type = text, "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.cell(1, n).font = Font(bold=True)
        if k in ONE:
            among = DataValidation("list", formula1=f"Choices!${letter}$2:${letter}${len(words) + 1}", allow_blank=True)
            among.error, among.errorTitle = "Choose one of the words on the sheet Choices.", "Not in the list"
            ws.add_data_validation(among)
            at = get_column_letter(list(HEADS).index(k) + 1)
            among.add(f"{at}2:{at}{MOST_ROWS + 1}")
    sheet.freeze_panes = "A2"


def workbook(rows: list[dict], x: dict, to_fill_in: bool = False) -> bytes:
    """An Excel file with a row for each activity. A text that starts like a formula stays a text. to_fill_in: with the
    sheet "Choices"."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws: Any = wb.active
    ws.title = "Data register"
    ws.append([head for head, _ in HEADS.values()])
    for a in rows:
        ws.append([None] * len(HEADS))
        for n, text in enumerate(cells(a, x), 1):
            cell = ws.cell(ws.max_row, n)
            cell.value, cell.data_type = text or None, "s" if text else "n"
    for n, (_, wide) in enumerate(HEADS.values(), 1):
        ws.column_dimensions[get_column_letter(n)].width = wide
        ws.cell(1, n).font = Font(bold=True)
    for line in ws.iter_rows():
        for c in line:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    if to_fill_in:
        _add_choices(wb, ws, x)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- in
def _parts(text: str) -> list[str]:
    return [p for x in re.split(r"[;\n]", text) if (p := " ".join(x.split()))]


def _plain(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def _find(name: str, among: dict[str, str]) -> str:
    """The key of an entry with exactly this name, in capital or small letters, or ""."""
    return next((k for k, v in among.items() if _plain(v) == _plain(name)), "")


def plan(table: list[list], x: dict, org: str = "default") -> dict:
    """What a file would do: {"items": [{"name", "state": new | changed | unchanged, "changes": [(question, now, then)],
    "body", "id", "mark"}], "problems": [...], "older": whether it is a file of an older version}."""
    table = [[("" if c is None else str(c)) for c in row] for row in table]
    if not table or not any(any(c.strip() for c in row) for row in table):
        return {"items": [], "problems": ["The file is empty"], "older": False}
    heads = [_plain(h) for h in table[0]]
    at = {k: heads.index(_plain(head)) for k, (head, _) in HEADS.items() if _plain(head) in heads}
    if "name" not in at:
        return _older(table, x, org)
    if len(table) - 1 > MOST_ROWS:
        return {
            "items": [],
            "problems": [f"The file has more than {MOST_ROWS:,} rows. Nothing was read"],
            "older": False,
        }
    have = {_plain(a["name"]): a for a in activities.every(org)}
    wait = {register.plain(r["purpose"]) for r in activities.waiting(org) if register.plain(r["purpose"])}
    items, problems, names = [], [], set()
    for n, row in enumerate(table[1:], 2):
        cell = lambda k: row[at[k]].strip() if k in at and at[k] < len(row) else ""  # noqa: B023, E731
        if not any(c.strip() for c in row):
            continue
        body: dict[str, Any] = {}
        said = [f"Row {n}: {t}" for t in _row(cell, x, body)]
        if not body.get("name"):
            problems += said or [f"Row {n}: what you do is missing"]
            continue
        if _plain(body["name"]) in names:
            problems.append(f"Row {n}: '{body['name'][:40]}' is in the file twice. Only the first row was read")
            continue
        names.add(_plain(body["name"]))
        if _plain(body["name"]) not in have and {register.plain(body.get("purpose")), _plain(body["name"])} & wait:
            problems.append(
                f"Row {n}: '{body['name'][:40]}' is among your older entries. Look at it there first, or it counts twice"
            )
            continue
        problems += said
        items.append(_item(body, have.get(_plain(body["name"])), x))
    return {"items": items, "problems": problems, "older": False}


def _row(cell, x: dict, body: dict) -> list[str]:
    """Fill body with what the cells say, and return what could not be read. An empty cell changes nothing."""
    wrong: list[str] = []
    for k, size in (
        ("name", 120),
        ("purpose", 300),
        ("allowed_by", 120),
        ("agree_at", 200),
        ("withdraw_at", 200),
        ("longer", 300),
    ):
        text = " ".join(cell(k).split())
        if why := ownwords.text_fault(text, size, strict=False):
            wrong.append(f"{HEADS[k][0]} {why} This cell was not read")
        elif text:
            body[k] = text
    people = [_find(p, org_profile.PEOPLE) or p for p in _parts(cell("people"))]
    unknown = [p for p in people if p not in org_profile.PEOPLE]
    if unknown:
        wrong.append(f"Whose data? '{unknown[0][:40]}' is not in the list")
    if known := [p for p in people if p in org_profile.PEOPLE]:
        body["people"] = known
    data = []
    for p in _parts(cell("data")):
        if kind := ownwords.personal(p, strict=False):  # somebody wrote data of people in place of types of data
            wrong.append(f"Which data? This looks like a real {kind}. A register holds types of data, never the data")
        elif c := _type(p, x["types"]):
            data.append(c)
        else:
            wrong.append(f"Which data? '{p[:40]}' is not a known type of data")
    if data:
        body["data"] = list(dict.fromkeys(data))
    _basis(cell("basis"), body, wrong)
    for k in ("keep", "own"):
        _period(k, cell(k), body, wrong, x["types"])
    if text := " ".join(cell("longer_keep").split()):
        p = activities.period(text)
        if p["n"] and not ownwords.text_fault(text, 300, strict=False):
            body["longer_keep"] = p
        else:
            wrong.append(f"{HEADS['longer_keep'][0]} Write one number and what it counts from, for example 8 years after the invoice. This cell was not read")  # fmt: skip
    if text := " ".join(cell("hold").split()):
        _hold(text, body, wrong)
    who = _parts(cell("vendors"))
    if [_plain(w) for w in who] == [_plain(NOBODY)]:
        body["nobody"] = True
    elif who:
        ids = {w: _find(w, {v["id"]: v["name"] for v in x["vendors"]}) for w in who}
        body["vendors"] = [i for i in ids.values() if i]
        if left := [w for w, i in ids.items() if not i]:
            if why := next((t for w in left if (t := ownwords.text_fault(w, 120, strict=False))), ""):
                wrong.append(f"Who else gets it? {why}")
            else:
                body["words"] = ", ".join(left)
                wrong.append(
                    f"Who else gets it? Not in your vendors: {', '.join(left)}. The activity keeps the name, and asks you"
                )
    for k, among in (("systems", {s["id"]: s["name"] for s in x["systems"]}),):
        if _plain(cell(k)) == _plain(NOWHERE):
            body["nowhere"], body["systems"] = True, []
            continue
        ids_ = [_find(p, among) for p in _parts(cell(k))]
        if "" in ids_:
            wrong.append("Which systems? One name is not a system of yours")
        if any(ids_):
            body[k], body["nowhere"] = [i for i in ids_ if i], False
    notices = {n["id"]: f"{n['name']} {n['version']}".strip() for n in x["notices"]}
    lists = {
        "notice": notices,
        "decides": activity_form.DECIDES,
        "exempt": {k: e["text"] for k, e in activity_form.words()["children"].items()},
        "owner_id": {p["id"]: p["name"] for p in x["owners"]},
    }
    for k, among in lists.items():
        if text := cell(k):
            if i := _find(text, among):
                body[k] = i
            else:
                wrong.append(f"{HEADS[k][0]} '{text[:40]}' is not in the list")
    return wrong


def _hold(text: str, body: dict, wrong: list[str]) -> None:
    """ "A legal claim, since 3 March 2026, until 3 March 2028, Head of legal", as the file writes it itself."""
    why = next((k for k, t in activities.HOLDS.items() if _plain(text).startswith(_plain(t))), "")
    hold: dict[str, str] = {"why": why} if why else {}
    for part in text[len(activities.HOLDS.get(why, "")) :].split(","):
        word, _, rest = (part := part.strip()).partition(" ")
        if word.lower() in ("since", "until") and (day := read_date(rest)):
            hold[word.lower()] = day.isoformat()
        elif part:
            hold["who"] = f"{hold['who']}, {part}" if "who" in hold else part
    who = hold.get("who", "")
    fault = ownwords.text_fault(who, activities.SIZE["keep_from"]) if who else ""
    late = hold.get("until", "9") < hold.get("since", "")
    if not why or fault or late or re.match(r"(since|until)\b", who, re.I):
        said = (
            fault
            or f"Write it like this: {activities.HOLDS['claim']}, since 3 March 2026, until 3 March 2028, Head of legal."
        )
        wrong.append(f"{HEADS['hold'][0]}: {said} This cell was not read")
    else:
        body["hold"] = hold


def _type(name: str, types: dict[str, str]) -> str:
    return (
        _find(name, types) or (name.upper() if name.upper() in types else "") or register.SYNONYMS.get(_plain(name), "")
    )


def _basis(text: str, body: dict, wrong: list[str]) -> None:
    said = _plain(text)
    if not said:
        return
    for b in activity_form.words()["basis"].values():
        if said in (_plain(b["text"]), _plain(f"{b['text']}, {b['clause']}"), b["clause"]) and said:
            body["basis"], body["clause"] = b["old"], b["clause"]
            return
    if old := register._basis(text):
        one = [b for b in activity_form.words()["basis"].values() if b["old"] == old]
        body["basis"], body["clause"] = old, one[0]["clause"] if len(one) == 1 else ""
    else:
        wrong.append(f"Why is it allowed? '{text[:40]}' is not a reason that the Act names")


def _period(k: str, text: str, body: dict, wrong: list[str], types: dict[str, str]) -> None:
    for part in [" ".join(text.split())] if k == "keep" else _parts(text):
        name, _, words = part.rpartition(":") if k == "own" else ("", "", part)
        if not words.strip():
            continue
        if why := ownwords.text_fault(words, 300, strict=False):
            wrong.append(f"{HEADS[k][0]} {why} This cell was not read")
            continue
        p = activities.period(words)
        if p["words"]:
            wrong.append(f"{HEADS[k][0]} '{words.strip()[:40]}' is not one number and what it counts from. The activity keeps these words, and asks you")  # fmt: skip
        if k == "keep":
            body["keep"] = p
        elif c := _type(name, types):
            body.setdefault("own", {})[c] = p
        else:
            wrong.append(f"{HEADS[k][0]}: '{name[:40]}' is not a known type of data")


def _item(body: dict, now: dict | None, x: dict, add: bool = False) -> dict:
    """The activity after the file, and what is different. add: types of data of an older file come to the ones that are
    there; a new file says all of them."""
    a = {**(now or activity_form.empty())}
    for k in (
        "name",
        "purpose",
        "people",
        "keep",
        "systems",
        "notice",
        "agree_at",
        "withdraw_at",
        "allowed_by",
        "nowhere",
        "longer",
        "longer_keep",
        "hold",
        "decides",
        "exempt",
        "owner_id",
    ):
        if k in body:
            a[k] = body[k]
    if "basis" in body:
        a["basis"], a["clause"], a["basis_note"] = body["basis"], body["clause"], ""
    elif body.get("basis_note") and not a["basis"]:
        a["basis_note"] = body["basis_note"]
    had = {d["category"]: d for d in a["data"]}
    if "data" in body:
        every = [*had, *body["data"]] if add else body["data"]
        a["data"] = [had.get(c) or activity_form.item(c) for c in dict.fromkeys(every)]
    own = body.get("own") or {}
    a["data"] = [{**d, "keep": own.get(d["category"], d["keep"])} for d in a["data"]]
    if body.get("nobody"):
        a["nobody"], a["vendors"] = True, []
    elif "vendors" in body or body.get("words"):
        links = {v["id"]: v for v in a["vendors"]}
        a["nobody"] = False
        a["vendors"] = [links.get(i, {"id": i, "gets": []}) for i in dict.fromkeys(body.get("vendors") or [])]
        a["data"] = [{**d, "shared_words": body.get("words", "")} for d in a["data"]]
    if "shared" in body:  # an older file names them for each type of data
        a["data"] = [{**d, "shared_words": body["shared"].get(d["category"], d["shared_words"])} for d in a["data"]]
        a["data"] = [
            {**d, "collected_at": body["collected"].get(d["category"]) or d["collected_at"]} for d in a["data"]
        ]
    before, after = cells(now, x) if now else [""] * len(HEADS), cells(a, x)
    changes = [(head, b, t) for (head, _), b, t in zip(HEADS.values(), before, after, strict=True) if b != t]
    state = "new" if not now else "changed" if changes else "unchanged"
    return {
        "name": activities.title(a),
        "state": state,
        "changes": changes,
        "body": a,
        "id": (now or {}).get("id", ""),
        "mark": (now or {}).get("mark", ""),
    }


def _older(table: list[list[str]], x: dict, org: str) -> dict:
    """A file with one row for each type of data, as older versions wrote it."""
    found, problems = register.parse_rows(table, storage.custom_types(org), ())
    waiting = {(r["category"], register.plain(r["purpose"])) for r in activities.waiting(org)}
    rows, there = [], 0
    for n, r in enumerate(found):
        if (r["category"], register.plain(r.get("purpose"))) in waiting:
            there += 1
            continue
        rows.append({**{k: r.get(k) or "" for k in storage.REGISTER_FIELDS}, "id": f"row{n}"})
    if there:
        problems.append(
            f"{there} {'row is' if there == 1 else 'rows are'} among your older entries already. Look at these first, in your register"
        )
    have = activities.every(org)
    items = []
    for p in activities.proposals(rows):
        now = next((a for a in have if _same_use(p["purpose"], a)), None)
        data = [d["category"] for d in p["data"]]
        body: dict[str, Any] = {
            "data": data,
            "name": now["name"] if now else "",
            "basis_note": p["basis_note"],
        }
        body |= {"purpose": p["purpose"]} if p["purpose"] and not now else {}
        body |= {"basis": p["basis"], "clause": ""} if p["basis"] and p["basis"] != (now or {}).get("basis") else {}
        body |= {"keep": p["keep"]} if any(p["keep"].values()) else {}
        body["own"] = {d["category"]: d["keep"] for d in p["data"] if d["keep"]}
        known = {d["category"]: d["shared_words"] for d in (now or {}).get("data") or []}
        said = {d["category"]: d["shared_words"] for d in p["data"] if d["shared_words"]}
        body["shared"] = {c: w for c, w in said.items() if not (c in known and now and _named(w, now, x))}
        body["collected"] = {d["category"]: d["collected_at"] for d in p["data"]}
        items.append(_item(body, now, x, add=True))
    return {"items": items, "problems": problems, "older": True}


def _same_use(purpose: str, a: dict) -> bool:
    said = register.plain(purpose)
    return bool(said) and said in (register.plain(a["purpose"]), register.plain(a["name"]))


def _named(words: str, a: dict, x: dict) -> bool:
    """Whether the vendors of an activity are the ones that an older file names."""
    names = {_plain(v["name"]) for v in x["vendors"] if v["id"] in {i["id"] for i in a["vendors"]}}
    return {_plain(n) for n in activity_form.names_in(words)} <= names


def save(items: list[dict], actor: str, org: str = "default") -> int:
    """All rows of a plan, or none: storage.Changed when somebody changed one of the activities meanwhile."""
    with storage.together() as conn:
        now = {a["id"]: a["mark"] for a in activities._read(conn, org)}
        todo = [i for i in items if i["state"] != "unchanged"]
        for i in todo:
            if i["id"] and now.get(i["id"]) != i["mark"]:
                raise storage.Changed(i["id"])
        for i in todo:
            activities.put(conn, i["body"], actor, org, i["id"], came_from="file")
    return len(todo)


def readable(table: list[list]) -> list[list[str]]:
    """The cells of a file, short enough to go to the page and back. A cell with a value of a person is emptied here, so it
    never reaches the page. Who decided on a legal hold is a role or a name: there a phone number is too much as well."""
    out = []
    heads = [_plain(str(c or "")) for c in table[0]] if table else []
    hold = heads.index(_plain(HEADS["hold"][0])) if _plain(HEADS["hold"][0]) in heads else -1
    for row in table[: MOST_ROWS + 2]:
        cells_ = ["" if c is None else str(c).strip()[:2000] for c in row[:40]]
        out.append(["" if ownwords.personal(c, strict=n == hold) else c for n, c in enumerate(cells_)])
    return out
