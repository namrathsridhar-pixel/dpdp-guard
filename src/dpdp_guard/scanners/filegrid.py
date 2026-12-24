"""Which row of a sheet or a CSV holds the names of the columns, and how a name is shown.

A row counts as the row of names only when the rows below it say so. When nothing says so, the columns are called
column_1, column_2 ... and the row is read as data: a value is never shown as a name. A cell in the row of names can be
personal data as well (one column for each person): it is called by its place, and its text is read with the data."""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from .. import gazetteer, protection
from ..datatypes import ColumnClassifier
from . import database
from .filetext import plain
from .repo import split_ident

LOOK = 60  # rows that are looked at to find the names
WIDE = 80  # columns that take part in that
LONG = 200  # signs of a cell that are compared: a name is short
BETWEEN = " > "
_NUMBER = re.compile(r"[-+(]*(?:rs\.?|inr|₹|[$€£])?\s*[-+]?\d[\d,. ]*(?:e[+-]?\d+)?\s*(?:%|\)|cr|dr|/-)?", re.I)
_DAY = re.compile(
    r"(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}|\d{1,2}[-/ .]?[a-z]{3,9}[-/ .,']+\d{2,4}|[a-z]{3,9}\.? \d{1,2},? \d{4})(?:[T ,].*)?|\d{1,2}:\d\d(?::\d\d)?(?: ?[ap]m)?",
    re.I,
)
_CODE = re.compile(r"(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9/_.-]{5,}")
_NOTHING = {
    "",
    "-",
    "--",
    "na",
    "n/a",
    "n.a.",
    "nil",
    "null",
    "none",
    "nan",
    "not given",
    "not available",
    "unknown",
    "?",
}
_YEAR = re.compile(r"(?:FY ?)?(?:19|20)\d\d(?:[-/]\d\d(?:\d\d)?)?", re.I)
_PART = re.compile(r"[A-Za-z]{1,3}[ -]?\d{1,4}")  # Q1, T-2, FY26
_WRITTEN = re.compile(r"[A-Za-z]+(?:_[A-Za-z0-9]+)+|[a-z]+(?:[A-Z][a-z0-9]*)+")  # cust_code, firstName
# Ordinary words of a row of names. What is personal data is not decided here: that is in the rule pack.
_WORDS = frozenset(
    """account address age amount answer area article author balance bank batch bill block board brand branch capital
    category cheque city class client close code colour color comment comments company contact cost country created credit
    currency customer date day debit deposit department dept description designation details discount district doctor
    driver due duration email employee end expiry father file from fee fees gender grade gst guardian height high hours
    house hsn id ifsc index invoice isbn item items key kind land language level link location low marks member message mode model
    month mother mrp name narration nationality no note notes number occupation officer open option order owner paid parent
    particulars party patient payment percentage period person phone mobile pin place position price product profession
    project publisher purpose qty quantity question rank rate reading reason receipt ref reference region remark remarks
    result role roll room salary school score section sensor serial series sex shop signature sl sno source sr stage
    standard start state status stock store street student subject supplier symbol tax team temperature text time title to
    total town tracking transaction type unit units uom updated url user value vehicle vendor version village visitor
    volume ward warehouse website weight width withdrawal year zone allowance basic bonus component conveyance deduction
    earning earnings esi gross hra pf tds""".split()
)

# More ordinary words, in names of columns, sheets and files. They only say where the name of a person ends.
_ORDINARY = frozenset(
    """jan feb mar apr may jun jul aug sep sept oct nov dec january february march april june july august september october
    november december mon tue tues wed thu thur thurs fri sat sun monday tuesday wednesday thursday friday saturday sunday
    math maths mathematics science physics chemistry biology botany zoology english hindi sanskrit marathi tamil telugu
    kannada malayalam bengali gujarati punjabi urdu odia assamese history geography civics economics commerce computer art
    arts drawing music evs sst social sports game moral general knowledge kharif rabi zaid north south east west central
    upper lower left right present absent holiday daily weekly monthly quarterly yearly annual half full final first second
    third last new old current previous next low medium high small large other misc sum average avg min max count net gross
    cash cheque card upi online offline neft rtgs imps temp pressure humidity voltage power speed density moisture rpm ph
    backup copy export import dump data list sheet master register report statement form template sample test draft updated
    latest revised signed approved pending active inactive all payslip payroll slip resume cv biodata offer letter contract
    agreement certificate proof photo scan quote quotation summary detail dashboard analysis tracker log output input lead
    attendance leave marksheet admission exam loan claim policy kyc survey response feedback registration participant
    length depth size area plot acre hectare godown rack shelf bin lot kg litre
    directory audit hr finance admin sales marketing purchase inventory donor tenant booking private limited pvt ltd llp
    theory practical internal external inward outward opening closing issue issued budget actual target achieved own rent
    male female boy girl trader enterprise hospital clinic college trust society foundation solution service technology industry nagar road of the
    and for by in on at with to a an or not is my our xlsx xls csv txt json pdf doc docx""".split()
)
_ROWS_ARE_PEOPLE = frozenset(
    """name student learner employee emp staff member customer client patient person child candidate applicant beneficiary
    user roll teacher driver worker labour""".split()
)
_BOTH = frozenset("ram dev more kale".split())  # a name and an ordinary word: alone it says nothing
_TITLES = frozenset("mr mrs miss dr prof shri sri smt shrimati kumari".split())
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_a-zA-Z]+")


@lru_cache(maxsize=1)
def _classifier() -> ColumnClassifier:
    return ColumnClassifier()


@lru_cache(maxsize=50_000)
def kind(cell: str) -> str:
    """number, day, mail, code, text or "" for nothing."""
    s = cell.strip()
    if s.lower() in _NOTHING:
        return ""
    if s[0] in "0123456789+-(₹$€£Rri" and _NUMBER.fullmatch(s):
        return "number"
    if len(s) <= 40 and _DAY.fullmatch(s):
        return "day"
    if "@" in s and " " not in s:
        return "mail"
    return "code" if len(s) <= 40 and _CODE.fullmatch(s) else "text"


@lru_cache(maxsize=50_000)
def known(cell: str) -> bool:
    """A word that is usual in a row of names, or that the rule pack knows as one."""
    if len(cell) > LONG:
        return False
    name = column_name(cell)
    return bool(set(split_ident(name)) & _WORDS) or bool(_classifier().classify(name))


@lru_cache(maxsize=50_000)
def is_value(cell: str) -> bool:
    """A cell in the row of names that is data itself: a number, a date, an address or a person."""
    s = cell.strip()
    k = kind(s)
    if k in ("mail", "day") or (k == "number" and len(re.sub(r"\D", "", s)) > 4 and not _YEAR.fullmatch(s)):
        return True
    return bool(re.search(r"\d(?:[ -]?\d){5}", s)) or is_person(s)


def is_person(cell: str) -> bool:
    return bool(people(cell))


@lru_cache(maxsize=50_000)
def _ordinary(word: str) -> bool:
    w = word.lower()
    some = {w, w.removesuffix("s"), w.removesuffix("es")}
    return (
        bool(some & (_WORDS | _ORDINARY | database.PEOPLE_WORDS))
        or protection.place(w) != "app"
        or bool(_classifier().classify(w))
    )


@lru_cache(maxsize=50_000)
def people(text: str) -> tuple[tuple[int, int], ...]:
    """Where the name of a person stands in the name of a column, a sheet or a file: ((start, end), ...). Our lists hold
    the most frequent names only, so a word beside a name belongs to it unless it is an ordinary one: "Nandini Hawla"."""
    lists = gazetteer._lists()
    names, out = (lists["first_names"] | lists["surnames"]) - _BOTH - _TITLES, []
    run: list[re.Match] = []

    def close():
        words = [m[0].lower() for m in run]
        if any(w in names for w in words) or (
            len(words) > 1 and (words[0] in _TITLES or gazetteer.has_name(" ".join(words)))
        ):
            out.append((run[0].start(), run[-1].end()))
        run.clear()

    for m in WORD.finditer(text[:300]):
        if run and re.search(r"[^\s_.'’-]", text[run[-1].end() : m.start()]):
            close()
        if _ordinary(m[0]):
            close()
        else:
            run.append(m)
    close()
    return tuple(out)


def column_name(text: str) -> str:
    """A name as the rules read it: words joined by "_", without dots ("A/c No." is an account number, "D.O.B." is DOB)."""
    s = plain(text)
    s = re.sub(r"\ba/c\b", "Account", s, flags=re.I)
    s = re.sub(r"(?<!\w)((?:[^\W\d_]\.){2,}[^\W\d_]?)", lambda m: m[1].replace(".", ""), s)
    s = re.sub(r"['’]s\b", "", s)  # Father's Name
    out = "".join(c if c == "_" or c.isalnum() or _is_mark(c) else "_" for c in s)
    out = re.sub(r"_{2,}", "_", out).strip("_")
    if len(out) > 64:
        out = out[:64].rpartition("_")[0] or out[:64]
    return out


def _is_mark(c: str) -> bool:
    import unicodedata

    return unicodedata.category(c)[0] == "M"  # the vowel signs of Indian scripts


def free(name: str, used: set) -> str:
    """The name, or the name with a number when it is taken: Name, Name_2. Large and small letters are the same."""
    out, n = name, 2
    while out.lower() in used or out.lower() in ("_id", "_more", "rowid") or out.lower().startswith("sqlite_"):
        out, n = f"{name}_{n}", n + 1
    used.add(out.lower())
    return out


class Names:
    """The columns of one sheet or CSV."""

    def __init__(self, width: int):
        self.row: int | None = None  # the number of the row with the names
        self.first = 0  # the first row of data, among the rows that were looked at
        self.above: list[str] = []  # the lines above the table
        self.kept: list | None = None  # what stands in the row of names and is data
        self.same: tuple = ()  # the row of names, to know it again on the next page
        self.shown: list[str] = [""] * width
        self.written: dict[str, str] = {}  # {name: as it is written in the file}
        self.places: list[
            tuple[int, int, bool]
        ] = []  # in a form: (row, column, lost digits) of what belongs to each name


def _cell(v) -> str:
    return "" if v is None else v if isinstance(v, str) else str(v)


def _short(cell: str) -> str:
    """A long text is no name: its beginning is enough to compare it, and the sign at the end keeps it too long."""
    cell = cell[: LONG + 50].strip()
    return cell if len(cell) <= LONG else cell[:LONG] + "…"


class _Look:
    """The first rows, with the kind of every cell."""

    def __init__(self, rows: list):
        self.rows = [[_short(_cell(c)) for c in cells[:WIDE]] for _, cells in rows]
        self.width = max((len(r) for r in self.rows), default=0)
        for r in self.rows:
            r += [""] * (self.width - len(r))
        self.kinds = [
            [kind(c.removesuffix("…")) for c in r] for r in self.rows
        ]  # 462548145421247…: Excel lost the rest

    def below(self, i: int, j: int) -> tuple[str, set, float]:
        """(the kind of the cells below row i in column j, or "" when they are words; their texts; how many of them are
        words that are usual in a row of names)."""
        at = [n for n in range(i + 1, min(len(self.rows), i + 41)) if self.kinds[n][j] and self.rows[n] != self.rows[i]]
        if not at:
            return "", set(), 0.0
        texts = [self.rows[n][j].casefold() for n in at]
        kinds = Counter(self.kinds[n][j] for n in at)
        top, many = kinds.most_common(1)[0]
        some = set(texts)
        if top == "text" and len(at) >= 6 and len(some) <= 5 and max(map(len, some)) <= 3:
            top = "flag"  # P and A, M and F, yes and no
        usual = sum(known(self.rows[n][j]) for n in at) / len(at)
        return (top if top != "text" and many >= 0.7 * len(at) else ""), some, usual

    def judge(self, i: int) -> tuple[float, bool]:
        """(how much speaks for row i as the row of names, whether that is strong). 0 when it is not enough."""
        if all(r == self.rows[i] for r in self.rows[i + 1 :]):
            return 0.0, False  # the same row again and again says nothing about what it is
        named = typed = against = blank = written = texts = words = 0
        for j in range(self.width):
            head, k = self.rows[i][j], self.kinds[i][j]
            below, some, usual = self.below(i, j)
            if not k:
                blank += bool(below)
                continue
            if below == "number" and _YEAR.fullmatch(head) and not any(map(_YEAR.fullmatch, some)):
                typed += 1  # State, 2001, 2011: the years stand above other numbers
                continue
            if below == ("flag" if below == "flag" and (len(head) <= 3 or head.casefold() in some) else k):
                against += 1
                continue
            if k != "text" and not (k == "code" and known(head)):
                continue
            if is_person(head):
                continue
            texts += 1
            words += known(head) or _plain_words(head) or bool(_WRITTEN.fullmatch(head))
            fresh = head.casefold() not in some
            typed += bool(below) and fresh
            if fresh and known(head) and usual < 0.3:
                named += 1
            elif fresh and _WRITTEN.fullmatch(head):
                written += 1
        sure = named + written
        enough = (
            (sure >= 2 and sure >= 0.3 * texts)
            or (typed >= 2 and not blank)
            or (typed >= 1 and sure >= 1)
            or (self.width == 1 and (typed or sure))
        )
        if not enough or against > 0.1 * (typed + against):
            return 0.0, False
        strong = (typed >= 2 and not blank) or sure >= 3 or words >= 0.5 * texts
        return 3 * sure + 2 * typed - blank + 0.01 * texts, strong


def find(rows: list[tuple[int, list]], width: int) -> Names:
    """rows: the first rows that hold something, [(number, cells)]."""
    out, look = Names(width), _Look(rows)
    best, at, strong = 0.0, None, False
    for i in range(min(len(rows), 25)):
        if at is not None and i > at + 6:
            break
        if i + 1 == len(rows):  # nothing below: names without rows, or a list of one line
            cells = [c for c in look.rows[i] if c]
            fine = i == 0 and cells and sum(map(known, cells)) >= 0.5 * len(cells) and not any(map(is_value, cells))
            score, sure = (1.0, False) if fine else (0.0, False)
        else:
            score, sure = look.judge(i)
        if score > best:
            best, at, strong = score, i, sure
    if at is None:
        out.shown = [""] * width
        return _finish(out)
    low = at + 1 if _goes_on(look, at) else at  # the names stand in two rows, and the upper one says more
    top = at
    while top > 0 and low - top < 2 and rows[top - 1][0] + 1 == rows[top][0] and _is_group(look, top - 1, top):
        top -= 1
    heads = [_cells(cells, width) for _, cells in rows[top : low + 1]]
    at = low
    names = _joined(heads)
    if top and rows[top - 1][0] + 1 == rows[top][0]:  # "Sr" stands one row higher, beside a group that is not shown
        for parts, higher in zip(names, _cells(rows[top - 1][1], width), strict=False):
            if not parts and higher and _usual(higher) and not is_value(higher):
                parts.append(higher)
    out.row, out.first = rows[at][0], at + 1
    out.same = tuple(c.casefold() for c in heads[-1])
    if out.first < len(rows) and _numbers_only(rows[out.first][1]):
        out.first += 1
    out.above = [" ".join(filter(None, map(_cell, cells))) for _, cells in rows[:top]]
    _name(out, names, heads[-1], strong and not _people_on_top(look, low))
    return _finish(out)


def _people_on_top(look: _Look, i: int) -> bool:
    """One column for each person, as in an attendance sheet: the names in row i that we do not know stand above cells that
    are alike, and nothing says that the rows are the people."""
    head, open_ = look.rows[i], []
    for j, c in enumerate(head):
        if not c:
            continue
        words = set(split_ident(column_name(c)))
        below, some, _ = look.below(i, j)
        if words & _ROWS_ARE_PEOPLE or _classifier().classify(column_name(c)):
            return False
        if not below and some and sum(map(is_person, some)) >= 0.5 * len(some):
            return False
        if re.search(r"[\d_@/(){}<>=+*&%#]", c) or known(c) or all(map(_ordinary, WORD.findall(c))):
            continue
        short = below == "number" and max(len(re.sub(r"\D", "", x)) for x in some) <= 7
        open_.append(below if below == "flag" or short else "")
    most = max((open_.count(k) for k in ("flag", "number")), default=0)
    return most >= 2 and most >= 0.6 * len(open_)


def _cells(cells: list, width: int) -> list[str]:
    got = [plain(_cell(c)) for c in cells]
    return got + [""] * (width - len(got))


def _goes_on(look: _Look, i: int) -> bool:
    """Row i + 1 belongs to the names as well: it fills gaps of row i with words that are names."""
    if i + 2 >= len(look.rows) or not look.judge(i + 1)[0]:
        return False
    upper, lower = look.rows[i], look.rows[i + 1]
    gaps = sum(bool(b) and not a for a, b in zip(upper, lower, strict=True))
    return gaps > 0 and not any(is_value(c) for c in lower if c)


def _is_group(look: _Look, i: int, below: int) -> bool:
    """Row i says what several names below it belong to: Student, Father. A title is one cell at the left; "Branch, Pune"
    is a name with its value. A word that we do not know can be a person, so it is read as text and never shown."""
    cells, names = look.rows[i], look.rows[below]
    filled = [j for j, c in enumerate(cells) if c]
    if not filled or (len(filled) == 1 and filled[0] == next((j for j, c in enumerate(names) if c), 0)):
        return False
    if any(
        is_value(cells[j]) or len(cells[j]) > 60 or not (_usual(cells[j]) or _PART.fullmatch(cells[j])) for j in filled
    ):
        return False
    if len(filled) == 2 and filled[1] == filled[0] + 1 and all(names[j] for j in filled) and sum(map(bool, names)) > 2:
        return False
    return any(bool(a) != bool(b) for a, b in zip(cells, names, strict=True))


def _joined(heads: list[list[str]]) -> list[list[str]]:
    """For each column the names from top to bottom. A merged cell has its text in the first column only."""
    out: list[list[str]] = [[] for _ in heads[0]]
    for level, row in enumerate(heads):
        last, under = "", heads[level + 1 :]
        for j, text in enumerate(row):
            if level == len(heads) - 1:
                if text:
                    out[j].append(text)
                continue
            lower = any(r[j] for r in under)
            if text:
                last = text if lower else ""
                out[j].append(text)
            elif last and lower:
                out[j].append(last)
    return out


def _numbers_only(cells: list) -> bool:
    """The row 1, 2, 3 ... or (1), (2) ... below the names of an official form."""
    got = [re.sub(r"[()\s]", "", _cell(c)).removesuffix(".0") for c in cells if _cell(c).strip()]
    return (
        len(got) >= 3
        and all(x.isdigit() for x in got)
        and [int(x) for x in got]
        in (
            list(range(1, len(got) + 1)),
            list(range(0, len(got))),
        )
    )


def _plain_words(text: str) -> bool:
    words = WORD.findall(text) if len(text) <= LONG else []
    return bool(words) and all(map(_ordinary, words))


def _usual(text: str) -> bool:
    """A name that can be shown whatever stands around it: usual words, or one that a program wrote."""
    return bool(known(text) or _WRITTEN.fullmatch(text) or _plain_words(text))


def form(rows: list[tuple[int, list]]) -> tuple[Names, list] | None:
    """(names, values) when the rows are a form that is filled in: the names stand at the left and what belongs to each at
    the right, once or twice in a line. Read as one row of a table, a value keeps its name beside it."""
    look = _Look(rows)
    used = [j for j in range(look.width) if any(r[j] for r in look.rows)]
    if len(used) not in (2, 4) or used[-1] >= WIDE - 1:
        return None
    pairs = [
        (i, a, b) for i, r in enumerate(look.rows) for a, b in zip(used[::2], used[1::2], strict=True) if r[a] or r[b]
    ]
    while (
        pairs
        and not look.rows[pairs[0][0]][pairs[0][2]]
        and _usual(top := look.rows[pairs[0][0]][pairs[0][1]])
        and not is_value(top)
    ):
        pairs.pop(0)  # the title of the form
    heads = [look.rows[i][a] for i, a, b in pairs if look.rows[i][b]]
    right = [(look.rows[i][b], look.kinds[i][b]) for i, _, b in pairs if look.rows[i][b]]
    if sum(map(known, heads)) < 2 or sum(map(_usual, heads)) < 0.5 * len(heads):
        return None
    if len({h.casefold() for h in heads}) < 0.8 * len(heads) or sum(map(is_value, heads)) > 0.2 * len(heads):
        return None  # a list: the same words again and again, or people at the left
    if not any(k in ("number", "day", "mail", "code") for _, k in right) or sum(
        known(v) for v, _ in right
    ) >= 0.5 * len(right):
        return None  # words that explain words
    out = Names(len(pairs))
    names = [_cells([rows[i][1][a]], 1) for i, a, _ in pairs]
    _name(out, names, [n[0] for n in names], False)
    out.shown = [n or f"line_{rows[i][0]}" for n, (i, _, _) in zip(out.shown, pairs, strict=True)]
    values = [rows[i][1][b] if b < len(rows[i][1]) else None for i, _, b in pairs]
    out.places = [
        (rows[i][0], b, look.kinds[i][b] == "number" and _cell(v)[-1:] == "…")
        for (i, _, b), v in zip(pairs, values, strict=True)
    ]
    return _finish(out), values


def _name(out: Names, names: list[list[str]], lowest: list[str], strong: bool):
    """The names as they are shown. Beside a person's name or number in this row, a word that we do not know may be one too."""
    alone = [t for ts in names for t in ts if is_value(t) and kind(t) != "day" and not (kind(t) == "number")]
    single = sum(len(re.findall(r"[^\W\d_]+", t)) == 1 for t in alone)
    careful = not strong or len(alone) - single > 0 or single > 1
    kept: list = [None] * len(names)
    for j, parts in enumerate(names):
        good = [
            t
            for t in parts
            if not is_value(t) and ((not careful and t == parts[-1]) or _usual(t) or _PART.fullmatch(t))
        ]
        for t in parts:
            if t not in good:
                kept[j] = t if t == lowest[j] or not kept[j] else kept[j]
        if good and (parts[-1] in good or len(parts) == 1):
            shown = [n for t in good if (n := column_name(t))]
            out.shown[j] = BETWEEN.join(shown)
            if shown:
                out.written[out.shown[j]] = BETWEEN.join(good)
    out.kept = kept if any(kept) else None


def _finish(out: Names) -> Names:
    used: set = set()
    names, written = [], {}
    for j, name in enumerate(out.shown):
        shown = free(name or f"column_{j + 1}", used)
        if name in out.written:
            written[shown] = out.written[name]
        names.append(shown)
    out.shown, out.written = names, written
    return out
