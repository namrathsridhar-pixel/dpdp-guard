"""Files as a source: CSV, TSV, Excel, JSON lines, logs, PDF and Word, in a folder or uploaded.

Each sheet, CSV, JSON file, log and document becomes one table of a copy in memory, and the database scan reads that copy
(database.py, as it does for MongoDB): the same rules, the same result, the same screens.

1. What is there: ordinary files inside the chosen folder. A link that leads out of it is never followed.
2. The names of the columns (filegrid.py), then every row up to the limits of size and time.
3. What was not read is said: files that could not be opened, kinds that are not read yet, rows over a limit.

Nothing is written to disk, run or sent. A password or a one-time code is not even copied."""

from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import stat
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime, timedelta
from functools import lru_cache
from itertools import chain, islice

from .. import datatypes, live, protection
from ..masking import mask_value
from ..validators import detect_all
from . import database, db_dates, documents, filegrid, filetext, mongo, xlsx_reader
from .filetext import Text
from .xlsx_reader import BROKEN, PASSWORD, Book, Other, Unreadable

VALUES = 1000  # of each column that are read one by one; every row is searched as well (every_row.py)
CELLS = 250_000
FILES = 5000
TABLES = 500
ROWS = 1_000_000  # of one table
ALL_BYTES = 400_000_000  # for all tables together: the copy lives in memory
BATCH = 20_000_000  # characters that are written into it at once
COLUMNS = 500  # more than this, and the rest is read in groups of a hundred
WIDEST = 16_384  # as wide as Excel allows; what lies beyond is read as one text
GROUP = 100
DEEP = 40  # folders inside folders
KEYS = 100  # more different keys in one object than this: the keys are data
NESTED = 4
ENTRIES = 200_000  # files and folders that are looked at to list a folder

UNKNOWN = "Files of a kind we do not know"
_KINDS = {
    "PDF documents": "pdf",
    "Word documents": "docx docm dotx dotm",
    "Old Word files (.doc) and other texts": "doc dot odt rtf",
    "Presentations": "ppt pptx pptm pps ppsx odp",
    "Photos and pictures": "jpg jpeg jfif png gif bmp tif tiff webp heic heif svg psd raw dcm",
    "Sound and video": "mp3 wav m4a ogg opus aac flac amr mp4 mov avi mkv wmv 3gp webm",
    "E-mails": "eml msg pst ost mbox",
    "Zip and other archives": "zip rar 7z gz tgz tar bz2 xz zst",
    "Copies of databases": "sql bak dump dmp db db3 sqlite sqlite3 mdb accdb dbf mdf ldf ibd rdb",
    "Excel files of the old kind (.xls)": "xls xlt",
    "Excel files of the binary kind (.xlsb)": "xlsb",
    "OpenDocument files": "ods ots fods",
    "Data files of other programs": "parquet avro orc feather pkl rds sav sas7bdat dta numbers",
    "Contacts and calendars": "vcf ics",
    "Web pages and XML": "html htm xhtml mht mhtml xml xsl xsd",
    "Program code and settings": "py js mjs ts tsx jsx java kt go rb php cs c h cpp rs swift sh bat ps1 css scss vue "
    "yaml yml toml ini cfg conf env properties lock ipynb",
}
_KIND = {ending: kind for kind, endings in _KINDS.items() for ending in endings.split()}
_EXCEL = {"xlsx", "xlsm", "xltx", "xltm", "xls", "xlt"}
_TABLE = {"csv", "tsv", "tab", "psv", *_EXCEL}
_JSON = {"json", "jsonl", "ndjson"}
_LOG = re.compile(r"\.(?:log|out|err|trace)(?:[-_.]?\d[\d._-]*)?$", re.I)
_SIGNS = (
    (b"%PDF", "PDF documents"),
    *((s, "Photos and pictures") for s in (b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"II*\0", b"MM\0*")),
    *((s, "Zip and other archives") for s in (b"\x1f\x8b", b"Rar!", b"7z\xbc\xaf", b"\xfd7zXZ", b"BZh")),
    (b"SQLite format 3", "Copies of databases"),
)
_SYSTEM_FOLDERS = {
    *(".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode", "__macosx"),
    *("$recycle.bin", "system volume information", ".trash", ".trashes", ".spotlight-v100", ".fseventsd"),
}
_SYSTEM_FILES = re.compile(
    r"\.ds_store|thumbs\.db|ehthumbs\.db|desktop\.ini|\.localized|\.gitkeep|\._.*|~\$.*|\.~lock\..*", re.I
)
_OWN_NAME = re.compile(r"(?:sheet|worksheet|tabelle|feuil|hoja|planilha|foglio|blad)[ _]?\d*(?: ?\(\d+\))?", re.I)
CLOSED = "this account may not read it, or it is gone"
CHANGED = "it was changed while the folder was read"
NO_TEXT = "it is not a text file"
NO_JSON = "it is not valid JSON"
JSON_LARGE = "it holds a JSON value that is too large to read in one piece"
MEMORY = "the limit of memory for one scan was reached"


class _Late(Exception):
    """Stopped, or the time is over."""


def _reason(e: Exception) -> str:
    """Why a file could not be read. The text of an unknown fault is not shown: it may hold a value."""
    if isinstance(e, Unreadable):
        return str(e)
    if isinstance(e, OSError):
        return CLOSED
    return "it needs too much memory" if isinstance(e, MemoryError) else f"the reader failed ({type(e).__name__})"


def _number(n: int, one: str, many: str = "") -> str:
    """1 file, 3 files; 1 line has, 3 lines have."""
    return f"{n:,} {one if n == 1 else many or one + 's'}"


# ---------------------------------------------------------------- names
_DAY_RUN = re.compile(
    r"(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:\d\d){0,4}|(?:[0-2]\d|3[01])(?:0[1-9]|1[0-2])(?:19|20)\d\d(?:\d\d){0,3}"
)


@lru_cache(maxsize=20_000)
def shown(name: str, hint: bool = True) -> str:
    """The name of a file, a folder or a sheet as the report may show it. A person or a number in it is masked, so that the
    file can still be found: "Asha Verma 9812345678.csv" is "A… V… XXXXXX5678.csv". Without hint: "person number.csv"."""
    from ..validators import find_identifiers

    out = filetext.plain(name.encode("utf-8", "replace").decode())
    out = re.sub(r"[^\s@/]+@[^\s@/]+\.[A-Za-z]{2,}(?=\W|$)", lambda m: f"{m[0][0]}***@***" if hint else "mail", out)

    def number(m) -> str:
        digits = re.sub(r"\D", "", m[0])
        return m[0] if _DAY_RUN.fullmatch(digits) else mask_value(digits) if hint else "number"

    out = re.sub(r"\+?\d(?:[ .-]?\d){5,}", number, out)
    if re.search(r"[A-Za-z]\d{4}|\d{4}[A-Za-z]", out):
        for _, value in list(find_identifiers(out, include_mask_only=True)):
            out = out.replace(value, mask_value(value) if hint else "number")
    for a, b in reversed(filegrid.people(out)):
        words = filegrid.WORD.findall(out[a:b])
        out = out[:a] + (" ".join(f"{w[0]}…" for w in words) if hint else "person") + out[b:]
    return out


def _some(names: list[str]) -> str:
    more = len(names) - 3
    return ", ".join(names[:3]) + (f" and {more:,} more" if more > 0 else "")


def _table_name(text: str) -> str:
    return filegrid.column_name(shown(text, hint=False)) or "table"


class Entry:
    """One file: how the report calls it, and how it is opened."""

    def __init__(self, parts: tuple[str, ...], size: int, opened: Callable):
        self.parts, self.size, self.opened = parts, size, opened
        self.shown = "/".join(map(shown, parts))
        self.name = parts[-1]
        self.stem, dot, ending = self.name.rpartition(".")
        self.ending = ending.lower() if dot else ""
        self.stem = self.stem or self.name
        self.notes: list[str] = []  # about a whole workbook
        self.open: list[str] = []  # what lies beside its cells, and is not read


class Listing:
    def __init__(self, label: str):
        self.label = label
        self.files: list[Entry] = []
        self.empty = self.links = self.odd = self.system = 0
        self.errors: list[str] = []  # what could not be looked at


# ---------------------------------------------------------------- what is there
def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
    except ValueError:  # another drive
        return False


def _opener(path: str, root: str, same: tuple) -> Callable:
    """Opens the very file that was listed: not a link, a pipe or another file that took its place meanwhile."""

    def opened():
        flags = os.O_RDONLY
        for name in ("O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY", "O_NOCTTY"):
            flags |= getattr(os, name, 0)
        fd = os.open(path, flags)
        try:
            now, here = os.fstat(fd), f"/proc/self/fd/{fd}"
            real = os.path.realpath(here if os.path.exists(here) else path)
            if not stat.S_ISREG(now.st_mode) or (now.st_dev, now.st_ino) != same or not _inside(real, root):
                raise Unreadable(CHANGED)
            return os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise

    return opened


def _is_link(e: os.DirEntry) -> bool:
    return e.is_symlink() or bool(getattr(e, "is_junction", lambda: False)())


def listed(place) -> Listing:
    """The files of a folder, one file, or uploads: [(name, bytes or an open binary file)]."""
    if not isinstance(place, str | os.PathLike):
        out = Listing("uploaded files")
        for name, content in place:
            f = io.BytesIO(content) if isinstance(content, bytes | bytearray) else content
            size = f.seek(0, 2)
            f.seek(0)
            _add(out, (re.split(r"[\\/]", str(name))[-1] or "file",), size, lambda f=f: _again(f))
        return _within_limit(out)
    given = os.path.realpath(place)
    if os.path.isfile(given):
        root, about = os.path.dirname(given), os.stat(given)
        out = Listing(shown(os.path.basename(given)))
        same = (about.st_dev, about.st_ino)
        _add(out, (os.path.basename(given),), about.st_size, _opener(given, root, same))
        return out
    if not os.path.isdir(given):
        raise ValueError("This folder or file could not be opened")
    out, seen = Listing(shown(os.path.basename(given)) or "files"), 0
    closed: list[str] = []
    deep: list[str] = []
    todo: list[tuple[str, tuple[str, ...]]] = [(given, ())]
    while todo and seen <= ENTRIES:
        folder, parts = todo.pop()
        try:
            with os.scandir(folder) as it:
                entries = sorted(islice(it, ENTRIES + 1 - seen), key=lambda e: e.name)
        except OSError:
            if not parts:
                raise ValueError("This folder or file could not be opened") from None
            closed.append("/".join(map(shown, parts)))
            continue
        for e in entries:
            seen += 1
            if seen > ENTRIES:
                break
            try:
                if _is_link(e):  # inside the folder it leads to something that is read anyway
                    out.links += not _inside(os.path.realpath(e.path), given)
                elif e.is_dir(follow_symlinks=False):
                    if e.name.lower() in _SYSTEM_FOLDERS:
                        out.system += 1
                    elif len(parts) >= DEEP:
                        deep.append("/".join(map(shown, (*parts, e.name))))
                    else:
                        todo.append((e.path, (*parts, e.name)))
                else:
                    about = os.stat(e.path, follow_symlinks=False)
                    if stat.S_ISREG(about.st_mode):
                        same = (about.st_dev, about.st_ino)
                        _add(out, (*parts, e.name), about.st_size, _opener(e.path, given, same))
                    else:
                        out.odd += 1
            except OSError:
                closed.append("/".join(map(shown, (*parts, e.name))))
    if closed:
        out.errors.append(f"{_some(closed)} could not be opened: {CLOSED}")
    if deep:
        out.errors.append(f"{_some(deep)} was not opened: a scan goes {_number(DEEP, 'folder')} deep")
    if seen > ENTRIES:
        out.errors.append(f"Not every file was looked at: a scan looks at up to {ENTRIES:,} files and folders")
    return _within_limit(out)


def _again(f):
    f.seek(0)
    return _Borrowed(f)


class _Borrowed:
    """An uploaded file: it belongs to the caller, who closes it."""

    def __init__(self, f):
        self.read, self.seek, self.tell, self._f = f.read, f.seek, f.tell, f

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def seekable(self):
        return True


def _add(out: Listing, parts: tuple[str, ...], size: int, opened: Callable):
    if _SYSTEM_FILES.fullmatch(parts[-1]):
        out.system += 1
    elif not size:
        out.empty += 1
    else:
        out.files.append(Entry(parts, size, opened))


def _within_limit(out: Listing) -> Listing:
    out.files.sort(key=lambda e: e.parts)
    if len(out.files) > FILES:  # the files whose names say least about people are left out
        first = sorted(out.files, key=lambda e: not database._about_people(_table_name(e.stem)))[:FILES]
        out.errors.append(f"{len(out.files) - FILES:,} files were not read: a scan reads up to {FILES:,} files")
        keep = set(map(id, first))
        out.files = [e for e in out.files if id(e) in keep]
    return out


# ---------------------------------------------------------------- one table
class Field:
    def __init__(self, secret: bool = False, sql_type: str = "TEXT"):
        self.secret, self.sql_type = secret, sql_type


class Table:
    """One sheet, CSV, JSON file or log."""

    def __init__(self, entry: Entry, kind: str, sheet: int | None = None, name: str = "", hidden: bool = False):
        self.entry, self.kind, self.sheet, self.sheet_name, self.hidden = entry, kind, sheet, name, hidden
        self.name = ""  # the name in the copy and in the result
        self.fields: dict[str, Field] = {}
        self.count = 0  # rows in the copy
        self.rows = 0  # rows of the file that were read
        self.read, self.whole = False, True
        self.names: filegrid.Names | None = None
        self.encoding = self.separator = ""
        self.notes: list[str] = []
        self.open: list[str] = []  # why a check that found nothing here may not pass
        self.short: Counter = Counter()  # column: numbers that lost digits
        self.uneven = self.broken = self.again = self.pieces = 0
        self.full = False  # a limit was reached: the rest is only counted
        self.groups: list[tuple[str, int, int]] = []  # (name, first, last + 1) of the groups of a very wide sheet
        self.beside: list[tuple[str, str, list[str]]] = []  # (where, column, types) recognised outside the rows of data
        self.letters: dict[str, str] = {}
        self.places: dict[str, list[str]] = {}  # of a document: {type of data: where it stands}
        self.notice = ""  # the text of a privacy notice

    def ways(self) -> list[str]:
        """Its names from short to long: customers, north_customers."""
        folders = [_table_name(p) for p in self.entry.parts[:-1]]
        if self.kind in ("log", "text"):
            whole = re.sub(r"\.txt$", "", self.entry.name, flags=re.I)
            out = [_table_name(whole)]
        elif self.sheet is None or _OWN_NAME.fullmatch(self.sheet_name.strip()):
            out = [_table_name(self.entry.stem)]
        else:
            out = [_table_name(self.sheet_name), f"{_table_name(self.entry.stem)}_{_table_name(self.sheet_name)}"]
        for p in reversed(folders):
            out.append(f"{p}_{out[-1]}")
        return [_as_log(n) for n in out] if self.kind in ("log", "text") else out


def _as_log(name: str) -> str:
    """The rules tell a log by its name: app.log is app_log, output.txt is output_log."""
    return name if protection.place(name) != "app" and not protection.place_is_ambiguous(name) else f"{name}_log"


def _named(tables: list[Table]) -> None:
    """A short name for each, the same at every scan of the same files. Two that would be alike take the name of their
    folder or workbook as well."""
    ways = [t.ways() for t in tables]
    level = [0] * len(tables)
    while True:
        groups: dict[str, list[int]] = {}
        for i, w in enumerate(ways):
            groups.setdefault(w[level[i]].lower(), []).append(i)
        longer = [i for g in groups.values() if len(g) > 1 for i in g if level[i] + 1 < len(ways[i])]
        if not longer:
            break
        for i in longer:
            level[i] += 1
    used: set = set()
    for i, t in enumerate(tables):
        t.name = filegrid.free(ways[i][level[i]], used)


# ---------------------------------------------------------------- values
_KEPT = re.compile(r'="([^"]*)"|\'([\d+].*)', re.S)
_POINT = re.compile(r"(\d{6,15})\.0+")


def _clean(v) -> str | None:
    """A cell as the copy keeps it, without the signs that keep Excel from changing it (="0123", '0123)."""
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if v[0] in "='" and (m := _KEPT.fullmatch(v)):
        v = (m[1] if m[1] is not None else m[2]).strip()
    elif v[-1] == "0" and "." in v and (m := _POINT.fullmatch(v)):
        v = m[1]
    return v[: mongo.CELL] or None


def _together(cells: list) -> str | None:
    """Cells that have no column, as one text. A text longer than a cell counts as cut (database.MAX_CELL)."""
    out, size = [], 0
    for c in cells:
        if size > mongo.CELL:
            break
        if c := _clean(c):
            out.append(c)
            size += len(c) + 3
    return " | ".join(out) or None


_MONTH = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_TIME = r"(?:[T ,]+(\d{1,2}):(\d\d)(?::(\d\d))?(?:\.\d+)?\s*([ap]\.?m\.?)?(?:Z|[+-]\d\d:?\d\d)?)?"
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + _TIME, re.I)
_PAIR = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})" + _TIME, re.I)
_WORD_DAY = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[-/ .]*([a-z]{3})[a-z]*[-/ .,']*(\d{4}|\d{2})" + _TIME, re.I)
_WORD_FIRST = re.compile(r"([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})" + _TIME, re.I)


def _day(text: str, month_first: bool = False) -> str | None:
    """A date in any of the ways that people and programs write it, as 2026-05-01 or 2026-05-01 10:20:00."""
    s = text.strip()
    if not 6 <= len(s) <= 40:
        return None
    if m := _ISO.fullmatch(s):
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    elif m := _PAIR.fullmatch(s):
        day, month, year = int(m[1]), int(m[2]), _year(m[3])
        if (month_first and day <= 12) or month > 12:
            day, month = month, day
    elif m := _WORD_DAY.fullmatch(s):
        day, month, year = int(m[1]), _MONTH.get(m[2].lower(), 0), _year(m[3])
    elif m := _WORD_FIRST.fullmatch(s):
        day, month, year = int(m[2]), _MONTH.get(m[1].lower(), 0), int(m[3])
    else:
        return None
    try:
        found = date(year, month, day).isoformat()
    except ValueError:
        return None
    if m[4] is None:
        return found
    hour = int(m[4]) % 12 + 12 * ("p" in m[7].lower()) if m[7] else int(m[4])
    return f"{found} {hour:02}:{m[5]}:{m[6] or '00'}" if hour < 24 else found


def _year(text: str) -> int:
    if len(text) == 4:
        return int(text)
    year = 2000 + int(text)
    return year if year <= date.today().year + 5 else year - 100


def _serial(text: str) -> str | None:
    """45292 or 45292.5: how Excel keeps a day when the cell has no date format."""
    try:
        when = datetime(1899, 12, 30) + timedelta(days=float(text))
    except (ValueError, OverflowError):
        return None
    return when.date().isoformat()


def _as_days(name: str, values: list[str], birth: bool) -> Callable[[str], str] | None:
    """How to turn the values of a column into dates, or None when they are none."""
    by_name = birth or db_dates.looks_dated(name, "")
    if by_name and sum(
        bool(re.fullmatch(r"\d{4,5}(?:\.\d+)?", v)) and 7000 <= float(v) < 73_000 for v in values
    ) >= 0.8 * len(values):
        return lambda v: _serial(v) or v
    pairs = [m for v in values if (m := _PAIR.fullmatch(v.strip()))]
    if pairs and not by_name and sum(len(m[3]) == 2 for m in pairs) > 0.2 * len(values):
        return None  # 12-05-98 can be the number of a part
    month_first = not any(int(m[1]) > 12 for m in pairs) and any(int(m[2]) > 12 for m in pairs)
    read = [_day(v, month_first) for v in values]
    if sum(r is not None for r in read) < 0.8 * len(values):
        return None
    if birth:

        def born(v):
            d = _day(v, month_first)
            if d and d > date.today().isoformat():  # 05-03-61 is 1961
                d = f"{int(d[:4]) - 100}{d[4:]}"
            return d or v

        return born
    return lambda v: _day(v, month_first) or v


# ---------------------------------------------------------------- JSON
def _plain_json(v):
    """The way in which MongoDB writes numbers, dates and ids into JSON, undone."""
    if isinstance(v, dict) and len(v) == 1:
        key, inner = next(iter(v.items()))
        if key == "$date":
            inner = _plain_json(inner)
            if isinstance(inner, int | float) or (isinstance(inner, str) and inner.lstrip("-").isdigit()):
                try:
                    return (datetime(1970, 1, 1) + timedelta(milliseconds=int(inner))).isoformat(" ", "seconds")
                except (OverflowError, ValueError):
                    return str(inner)  # no date of this world
            return inner
        if key in ("$oid", "$uuid", "$numberLong", "$numberInt", "$numberDecimal", "$numberDouble"):
            return inner
    return v


def _flat(doc: dict, path: tuple = (), deep: int = 1) -> Iterator[tuple[tuple, object]]:
    for key, v in doc.items():
        v, at = _plain_json(v), (*path, str(key))
        if isinstance(v, dict) and v and deep < NESTED and len(v) <= KEYS and all(mongo._is_name(str(k)) for k in v):
            yield from _flat(v, at, deep + 1)
        else:
            yield at, v


def _pairs(v):
    """Keys that are values, such as a phone number, become values: only values are searched, and only names are shown."""
    if isinstance(v, dict):
        if all(mongo._is_name(str(k)) for k in v):
            return {k: _pairs(_plain_json(x)) for k, x in v.items()}
        return [{"key": str(k), "value": _pairs(_plain_json(x))} for k, x in v.items()]
    return [_pairs(_plain_json(x)) for x in v] if isinstance(v, list) else v


def _paths(doc) -> Iterable[tuple[tuple, object]]:
    """The fields of one document. A list or a text is one field, "value"."""
    return _flat(doc) if isinstance(doc, dict) else [(("value",), doc)] if isinstance(doc, list) else []


def _json_fault(e: ValueError) -> Unreadable:
    return e if isinstance(e, Unreadable) else Unreadable(JSON_LARGE if isinstance(e, filetext.TooLarge) else NO_JSON)  # type: ignore[return-value]


def _leaves(v) -> str:
    """The texts and numbers in lists inside lists, however deep, as one text. A name stands before its value."""
    out: list[str] = []
    todo, size = [v], 0
    while todo and size < mongo.CELL:
        x = todo.pop()
        if isinstance(x, dict):
            todo += [y for k, y in reversed(x.items()) if not mongo._is_secret(str(k)) for y in (y, str(k))]
        elif isinstance(x, list):
            todo += reversed(x)
        elif x is not None:
            out.append(str(x))
            size += len(out[-1]) + 1
    return " ".join(out)


def _json_cell(v) -> str | None:
    if v is None or v == "" or v == [] or v == {}:
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.15g}"
    if isinstance(v, dict | list):
        return json.dumps(mongo._without_secrets(_pairs(v)), ensure_ascii=False)[: mongo.CELL * 4]
    return _clean(str(v))


# ---------------------------------------------------------------- the copy
_q = mongo._q


class Source:
    """The copy in memory, in the form that database._scan reads."""

    name = "files"

    def __init__(self, place, progress, stop, seconds: float, values: bool = True, only: str = ""):
        from sqlalchemy import create_engine, event

        self.stop, self.end, self.progress, self.values = stop, time.monotonic() + seconds, progress, values
        self.tables: dict[str, Table] = {}
        self.views: list[str] = []
        self.errors: list[str] = []
        self.beyond: list[str] = []
        self.not_opened: list[dict] = []
        self.not_read: Counter = Counter()
        self.open: list[str] = []  # what lies in a file beside its tables, and is not read
        self.empty = self.empty_sheets = 0
        self.shared: tuple | None = None  # (workbook, its texts): read once for all its sheets
        self.clf = datatypes.ColumnClassifier()
        self.list = listed(place)
        address = f"file:dpdp-{uuid.uuid4().hex}?mode=memory&cache=shared"
        self.keep = sqlite3.connect(address, uri=True, check_same_thread=False)
        self.keep.execute("PRAGMA temp_store = MEMORY")
        self.engine = create_engine(
            "sqlite://", creator=lambda: sqlite3.connect(address, uri=True, check_same_thread=False), pool_size=2
        )

        @event.listens_for(self.engine, "connect")
        def _in_memory(raw, _):
            raw.execute("PRAGMA temp_store = MEMORY")  # a large sort must not write values to a file either
            raw.execute("PRAGMA query_only = 1")

        try:
            self._all(only)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.engine.dispose()
        self.keep.close()

    def is_part(self, table: str) -> bool:
        return False  # what is in the copy is searched completely; what is not in it is said

    def _tick(self):
        if self.stop.is_set() or time.monotonic() > self.end:
            raise _Late

    # ------------------------------------------------------------ which tables there are
    def _all(self, only: str):
        found: list[Table] = []
        self.errors += self.list.errors
        self.empty += self.list.empty
        for n, e in enumerate(self.list.files):
            try:
                self._tick()
                found += self._look_at(e)
            except _Late:
                left = _number(len(self.list.files) - n, "file was", "files were")
                self.errors.append(f"{left} not read: {self._why_late()}")
                break
            except Other as other:
                self.not_read[str(other)] += 1
            except Exception as why:  # one damaged file never stops the others, and it is said
                self._closed(e, _reason(why))
        _named(found)
        if only:
            found = [t for t in found if t.name == only]
            if found:  # what is wrong with other files says nothing about this table
                for other_files in (self.errors, self.not_opened, self.not_read, self.open):
                    other_files.clear()
                self.open += found[0].entry.open
                self.empty, only_this = 0, Listing(self.list.label)
                only_this.files, self.list = [found[0].entry], only_this
        found.sort(key=lambda t: not database._about_people(t.name))
        if len(found) > TABLES:
            self.errors.append(f"{len(found) - TABLES:,} tables were not read: a scan reads up to {TABLES:,} tables")
            found, self.beyond = found[:TABLES], [t.name for t in found[TABLES:]]
        for n, t in enumerate(found, 1):
            self._read(t)
            if (left := found[n:]) and self._used_up():
                said = _number(len(left), "more table was", "more tables were")
                self.errors.append(f"{said} not read: {self._why_late()}")
                self.beyond += [x.name for x in left]
                break
        self.shared = None

    def _why_late(self) -> str:
        if self.stop.is_set():
            return "the scan was stopped"
        return MEMORY if self._bytes() > ALL_BYTES else "the time ran out"

    def _closed(self, e: Entry, why: str, sheet: str = ""):
        self.not_opened.append({"file": e.shown, "why": f"could not open: {why}"} | ({"sheet": sheet} if sheet else {}))
        self.errors.append(f"{e.shown}{f', sheet {sheet},' if sheet else ''} could not be opened: {why}")

    def _look_at(self, e: Entry) -> list[Table]:
        """The tables of one file. Other names a kind that is not read; Unreadable says why a file cannot be."""
        with e.opened() as f:
            head = f.read(16)
            f.seek(0)
            if head.startswith(xlsx_reader.OLE):
                if e.ending in _EXCEL and xlsx_reader.has_password(f):
                    raise Unreadable(PASSWORD)
                raise Other(_KIND.get("xls" if e.ending in _EXCEL else e.ending, UNKNOWN))
            if head.startswith(b"%PDF"):
                return [Table(e, "document", name="PDF")]
            if head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
                if e.ending in documents.WORD:
                    return [Table(e, "document", name="Word")]
                if e.ending in _KIND and e.ending not in _EXCEL:
                    raise Other(_KIND[e.ending])
                book = Book(f, self._tick)
                if beside := book.beside():
                    e.open.append(f"{e.shown} also holds {', '.join(beside)} (not read)")
                    e.notes += e.open
                    self.open += e.open
                if book.macros:
                    e.notes.append("Macros were not run")
                return [Table(e, "sheet", n, s.name, s.hidden) for n, s in enumerate(book.sheets)]
            if kind := next((k for sign, k in _SIGNS if head.startswith(sign)), None):
                raise Other(kind)
            try:
                text = Text(f, e.size, self._tick)
            except ValueError:
                if e.ending in _TABLE | _JSON:
                    raise Unreadable(BROKEN if e.ending in _EXCEL else NO_TEXT) from None
                raise Other(_KIND.get(e.ending, UNKNOWN)) from None
            lines = text.first()
            if not lines:
                self.empty += 1
                return []
            if e.ending in _EXCEL and lines[0].lstrip()[:1] == "<":
                raise Other(_KIND["html"])
            if e.ending in _KIND and e.ending not in _EXCEL:
                raise Other(_KIND[e.ending])
            return [Table(e, _kind_of_text(e, lines))]

    # ------------------------------------------------------------ one table
    def _read(self, t: Table):
        """Copy one table."""
        self.progress(f"Reading {t.entry.shown}" + (f", sheet {shown(t.sheet_name)}" if t.sheet is not None else ""))
        try:
            with t.entry.opened() as f:
                if t.kind == "sheet":
                    self._sheet(t, f)
                elif t.kind == "document":
                    self._document(t, f)
                else:
                    self._text(t, Text(f, t.entry.size, self._tick))
        except _Late:
            self._partly(t, self._why_late())
        except Exception as why:  # one damaged file never stops the others, and it is said
            if t.rows:
                self._partly(t, _reason(why))
            else:
                self.tables.pop(t.name, None)
                self._closed(t.entry, _reason(why), shown(t.sheet_name) if t.sheet is not None else "")
        if t.name in self.tables and self.values:
            try:
                self._finish(t)
            except Exception as why:
                self._partly(t, _reason(why))

    def _used_up(self) -> bool:
        return self.stop.is_set() or time.monotonic() > self.end or self._bytes() > ALL_BYTES

    def _bytes(self) -> int:
        pages = self.keep.execute("PRAGMA page_count").fetchone()[0]
        return pages * self.keep.execute("PRAGMA page_size").fetchone()[0]

    def _partly(self, t: Table, why: str, total: str = ""):
        """Only the beginning of a table was read."""
        if t.name not in self.tables:
            self.beyond.append(t.name)
            self.errors.append(f"{t.name} was not read: {why}")
            return
        rows = f"{t.rows:,} of {total} rows" if total else _number(t.rows, "row")
        said = f"Only the first {rows} of {t.name} {'was' if t.rows == 1 and not total else 'were'} read: {why}"
        self.errors.append(said)
        t.notes.append(said)

    def _text(self, t: Table, text: Text):
        try:
            {"table": self._separated, "json": self._objects}.get(t.kind, self._lines)(t, text)
        finally:
            t.encoding = text.encoding
            if text.unread:
                t.notes.append(f"{_number(text.unread, 'sign')} could not be read")
            if text.cut:
                t.notes.append(f"{_number(text.cut, 'part')} of a line with millions of signs: read one by one")

    def _create(self, t: Table, columns: list[tuple[str, bool]]):
        t.fields = {name: Field(secret) for name, secret in columns}
        self.keep.execute(f"CREATE TABLE {_q(t.name)} ({', '.join(map(_q, ['_id', *t.fields, '_more']))})")
        self.tables[t.name] = t

    def _insert(self, t: Table, rows: list[tuple]):
        marks = ", ".join("?" * (len(t.fields) + 2))
        self.keep.executemany(f"INSERT INTO {_q(t.name)} VALUES ({marks})", rows)
        t.count += len(rows)
        self.keep.commit()

    def _fill(self, t: Table, rows: Iterable[tuple], share: Callable[[], float]):
        """rows: (number, the texts of every field, what has no field). Stops at the limits and says what is left."""
        if not self.values:
            return
        batch: list[tuple] = []
        it, why, size = iter(rows), "", 0
        t.read = True
        try:
            for number, values, more in it:
                batch.append((number, *values, more))
                t.rows += 1
                size += sum(map(len, filter(None, values))) + len(more or "")  # one text can stand in many cells
                if len(batch) >= 1000 or size > BATCH:
                    self._insert(t, batch)
                    batch, size = [], 0
                    self._tick()
                    if self._bytes() > ALL_BYTES:
                        why = MEMORY
                        break
                if t.rows >= ROWS:
                    why = f"a scan reads up to {_number(ROWS, 'row')} of a table"
                    break
        finally:
            self._insert(t, batch)
        if not why:
            return
        t.full, left, end = True, 0, time.monotonic() + 3
        for _ in it:
            left += 1
            if left % 1000 == 0 and time.monotonic() > end:
                self._partly(t, why, f"about {int(round((t.rows + left) / max(share(), 0.001), -3)):,}")
                return
        if left:
            self._partly(t, why, f"{t.rows + left:,}")

    # ------------------------------------------------------------ rows with columns
    def _separated(self, t: Table, text: Text):
        lines = text.first(100)
        said = re.fullmatch(r"\s*\"?sep=(.)\"?\s*", lines[0], re.I)
        sep, width, _ = filetext.separator(lines[1:] if said else lines, t.entry.ending)
        sep = said[1] if said else sep

        def broken():
            t.broken += 1

        t.separator = filetext.SEPARATORS.get(sep, sep) if width > 1 else ""
        rows = filetext.records(text.lines(), sep, width, broken)
        self._grid(t, islice(rows, 1, None) if said else rows, lambda: text.at / max(1, text.size), width)

    def _sheet(self, t: Table, f):
        same = self.shared and self.shared[0] is t.entry
        book = Book(f, self._tick, self.shared[1] if same and self.shared else None)
        self.shared = (t.entry, book.texts())
        sheet = book.sheets[t.sheet or 0]
        try:
            self._grid(t, book.rows(sheet), lambda: sheet.share, 0)
        finally:
            if t.fields and t.names:
                self._about_sheet(t, sheet, t.names.shown, t.names.places)

    def _about_sheet(self, t: Table, sheet: xlsx_reader.Sheet, names: list[str], places: list[tuple[int, int, bool]]):
        letters = xlsx_reader.letters
        at = {n: j for j, n in enumerate(names)}
        t.letters = {n: letters(j) for n, j in at.items() if j < COLUMNS}
        lost = [
            (names[j] if j < COLUMNS else next((g for g, a, b in t.groups if a <= j < b), ""), n)
            for j, n in sheet.lost.items()
        ]
        if places:  # a form: the cell of each answer
            at = {n: j for n, (_, j, _) in zip(names, places, strict=True)}
            t.letters = {n: f"{letters(j)}{row}" for n, (row, j, _) in zip(names, places, strict=True)}
            lost = [(n, 1) for n, (_, _, short) in zip(names, places, strict=True) if short]
        t.letters |= {n: f"{letters(a)} to {letters(b - 1)}" for n, a, b in t.groups}
        if t.hidden:
            t.notes.append("This is a hidden sheet: Excel does not show it, but everyone who has the file can open it")
        hidden = [n for n, j in at.items() if any(a <= j <= b for a, b in sheet.hidden_columns)]
        if hidden:
            t.notes.append(f"{_number(len(hidden), 'hidden column')} ({_some(hidden)}): read as well")
        part = "" if sheet.share == 1.0 else " in the part that was read"
        if sheet.hidden_rows:
            t.notes.append(f"{_number(sheet.hidden_rows, 'hidden row')}{part}: read as well")
        if sheet.merged:
            t.notes.append(f"{_number(sheet.merged, 'group')} of merged cells: the text counts once, in the first cell")
        if sheet.no_result:
            said = f"{_number(sheet.no_result, 'formula has', 'formulas have')} no saved result"
            t.notes.append(f"{said}, and a formula is never calculated here")
            t.open.append(f"{said} in {t.name}")
        for n, one, many, what in (
            (sheet.no_address, "cell has", "cells have", "an address that does not exist"),
            (sheet.taken, "cell has", "cells have", "the address of another cell"),
            (sheet.no_number, "row has", "rows have", "a number that does not exist"),
        ):
            if n:
                said = f"{_number(n, one, many)} {what}: skipped"
                t.notes.append(said)
                t.open.append(f"{said} in {t.name}")
        for field, n in lost:
            if field:
                t.short[field] += n
                t.notes.append(f"{_number(n, 'number')} in {field} lost digits: Excel keeps only 15 digits of a number")

    def _grid(self, t: Table, rows: Iterator[tuple[int, list]], share: Callable[[], float], usual: int):
        filled = ((n, cells) for n, cells in rows if any(c is not None and c.strip() for c in cells))
        look = list(islice(filled, filegrid.LOOK))
        if not look:
            self.empty += t.sheet is None
            self.empty_sheets += t.sheet is not None
            return
        widest = max(len(cells) for _, cells in look)
        width = min(widest, WIDEST)
        names = filegrid.find(look, width)
        form = filegrid.form(look) if names.row is None and len(look) < filegrid.LOOK else None
        if form:
            (names, answers), number = form, look[0][0]
            look, width, widest, usual = [(number, []), (number, answers)], len(answers), len(answers), 0
            names.first = 1
            t.notes.append(
                "A form: the names stand at the left, and what belongs to them at the right. Read as one row"
            )
        t.names = names
        secret = [self._is_secret(n) for n in names.shown]
        single, used = min(width, COLUMNS), {n.lower() for n in names.shown}
        for a in range(COLUMNS, width, GROUP):
            b = min(a + GROUP, width)
            t.groups.append((filegrid.free(f"columns_{a + 1}_to_{b}", used), a, b))
        columns = [*zip(names.shown[:single], secret, strict=False), *((n, False) for n, _, _ in t.groups)]
        seen = self._types_in(names.above)
        above = names.above if seen else []
        if above:
            columns.append((filegrid.free("above_the_table", used), False))
            t.beside.append(("above the table", columns[-1][0], seen))
        if seen := self._types_in([" | ".join(k for k in names.kept or () if k)[: mongo.CELL]]):
            t.beside.append(("in the row of column names", "", seen))
        self._create(t, columns)
        for n, _, _ in t.groups:
            t.fields[n].sql_type = "JSON"
        if names.row is None and not form:
            t.notes.append("There is no row of column names that we recognise: the columns are called by their place")
        if t.groups:
            t.notes.append(f"{widest:,} columns: from column {COLUMNS + 1} on they are read in groups of {GROUP}")
        if hidden := sum(k is not None for k in names.kept or ()):
            said = _number(hidden, "column is called by its", "columns are called by their")
            t.notes.append(f"{said} place: what stands above may be a person or a number")
        if names.above and not above and self.values:
            said = _number(len(names.above), "line")
            t.notes.append(f"{said} above the table: no personal data was recognised there")
        hide, pad = [j for j in range(single) if secret[j]], [None] * bool(above)

        def values(cells: list) -> tuple[list, str | None]:
            got = [_clean(c) for c in cells[:width]]
            got += [None] * (width - len(got))
            for j in hide:
                got[j] = None
            out = got[:single]
            for _, a, b in t.groups:
                some = {names.shown[j]: got[j] for j in range(a, b) if got[j] is not None and not secret[j]}
                out.append(json.dumps(some, ensure_ascii=False)[: mongo.CELL * 4] if some else None)
            return out + pad, _together(cells[width:]) if len(cells) > width else None

        same = list(names.same)
        while same and not same[-1]:
            same.pop()
        expected = usual or width

        def data():
            for n, cells in chain(look[names.first :], filled):
                if same and self._same(cells, same):
                    t.again += not t.full
                    continue
                t.uneven += len(cells) != expected and usual > 0 and not t.full
                yield n, *values(cells)

        if self.values:  # first, so that a limit does not cost them
            extra = [(names.row or look[0][0], *values(names.kept))] if names.kept else []
            pad_all = [None] * (len(columns) - 1)
            extra += [(n, [*pad_all, line], None) for (n, _), line in zip(look, above, strict=False)]
            self._insert(t, [(n, *v, more) for n, v, more in extra])
        try:
            self._fill(t, data(), share)
        finally:
            if t.uneven:
                said = _number(t.uneven, "line has", "lines have")
                t.notes.append(f"{said} more or fewer cells than the others")
            if t.broken:
                t.notes.append(f"{_number(t.broken, 'line has', 'lines have')} a quote without an end: read as written")
            if t.again:
                t.notes.append(f"{_number(t.again, 'line repeats', 'lines repeat')} the column names")

    @staticmethod
    def _same(cells: list, names: list[str]) -> bool:
        """The row of names again, as at the top of every printed page."""
        first = next(j for j, c in enumerate(names) if c)
        if len(cells) < len(names) or len(cells[first] or "") > len(names[first]) + 50:
            return False
        if filetext.plain(cells[first] or "").casefold() != names[first]:
            return False
        got = [filetext.plain(c or "").casefold() for c in cells]
        return got[: len(names)] == names and not any(got[len(names) :])

    def _types_in(self, lines: list[str]) -> list[str]:
        """The types of personal data in lines beside a table: a statement starts with the name of its owner."""
        if not self.values or not any(lines):
            return []
        got = database.read_column("text", None, lines, [], self.clf, {}, free_text=True)
        return sorted({*got["hits"], *got["inventory"], *got["possible"]}) if got else []

    @staticmethod
    @lru_cache(maxsize=20_000)
    def _is_secret(name: str) -> bool:
        return mongo._is_secret(name.replace(filegrid.BETWEEN, "."))

    # ------------------------------------------------------------ JSON and lines of text
    def _objects(self, t: Table, text: Text):
        docs = filetext.documents(text, filetext.is_json_lines(text.first(100)))
        look: list[tuple] = []
        fault: ValueError | None = None
        try:
            for d in docs:
                look.append(d)
                if len(look) >= 1000 or text.at > BATCH:
                    break
        except ValueError as e:  # what stands before the fault is read
            fault = e
        if not look:
            if fault:
                raise _json_fault(fault)
            self.empty += 1
            return
        used: set = set()
        fields: dict[tuple, str] = {}
        t.names = filegrid.Names(0)
        for _, doc in look:
            for path, _v in _paths(doc):
                if path not in fields and all(map(mongo._is_name, path)) and len(fields) < COLUMNS:
                    name = filegrid.free(filegrid.BETWEEN.join(filegrid.column_name(k) or "field" for k in path), used)
                    fields[path], t.names.written[name] = name, filegrid.BETWEEN.join(path)
        if not fields:
            fields[("value",)] = "value"
        self._create(t, [(n, self._is_secret(n)) for n in fields.values()])
        odd = lost = 0

        def values(doc) -> tuple[list, str | None]:
            nonlocal odd
            row, rest, pairs = dict.fromkeys(fields), {}, []
            for path, v in _paths(doc):
                if path in row:
                    if not t.fields[fields[path]].secret:
                        row[path] = _json_cell(v)
                elif self._is_secret(".".join(path)):
                    continue
                elif all(map(mongo._is_name, path)):
                    rest[filegrid.BETWEEN.join(path)] = _pairs(v)
                else:  # a key that is a value, such as a phone number, is read as one
                    odd += not t.full
                    pairs.append({"key": filegrid.BETWEEN.join(path), "value": _pairs(v)})
            if pairs:
                rest["more"] = pairs
            more = json.dumps(mongo._without_secrets(rest), ensure_ascii=False)[: mongo.CELL * 4] if rest else None
            return list(row.values()), more

        def data():
            nonlocal lost
            for n, doc in chain(look, docs):
                if isinstance(doc, str):
                    got, said = ([None] * len(fields), _clean(doc)), True
                else:
                    try:
                        got, said = values(doc), False
                    except RecursionError:  # lists inside lists without end
                        got, said = ([None] * len(fields), _leaves(doc) or None), True
                lost += said and not t.full
                yield n, *got
            if fault:
                raise _json_fault(fault)

        try:
            self._fill(t, data(), lambda: text.at / max(1, text.size))
        except ValueError as e:
            raise _json_fault(e) from None
        finally:
            if lost:
                t.notes.append(f"{_number(lost, 'line')} could not be read as JSON: read as text")
            if odd:
                said = _number(odd, "field whose name is", "fields whose names are")
                t.notes.append(f"{said} not usual: read, but not shown by name")

    def _lines(self, t: Table, text: Text):
        lines = text.first()
        timed = sum(filetext.logged_at(x) is not None for x in lines) >= 0.5 * len(lines)
        self._create(t, [("line", False), *([("logged_at", False)] if timed else [])])
        long = 0

        def data():
            nonlocal long
            last = None
            for n, line in enumerate(text.lines(), 1):
                if not line.strip():
                    continue
                if timed:
                    last = filetext.logged_at(line) or last
                parts = filetext.pieces(line)
                long += len(parts) > 1 and not t.full
                t.pieces += (len(parts) - 1) * (not t.full)
                for part in parts:
                    yield n, [part.strip() or None, *([last] if timed else [])], None

        try:
            self._fill(t, data(), lambda: text.at / max(1, text.size))
        finally:
            if long:
                t.notes.append(f"{_number(long, 'very long line')}: read in pieces")

    def _document(self, t: Table, f):
        """The lines of a PDF or Word file, and where each type of data stands in it."""
        if not self.values:  # it has no names of columns, and its text is not asked for
            self._create(t, [("line", False)])
            return
        told = documents.read(f, t.entry.size, t.sheet_name.lower(), self._tick)
        t.notes += told["notes"] + told["missed"]
        t.open += [f"{t.entry.shown}: {x[0].lower()}{x[1:]}" for x in told["missed"]]
        lines = [x for _, x in told["lines"]]
        if documents.is_notice(t.entry.stem, lines):
            t.notice = (" " if t.sheet_name == "PDF" else "\n").join(lines)  # a PDF ends its lines inside a sentence
        self._create(t, [("line", False)])
        self._fill(t, ((n, [x or None], None) for n, (_, x) in enumerate(told["lines"], 1)), lambda: 1.0)
        for n, (at, line) in enumerate(told["lines"][: t.rows]):
            if n % 200 == 0:
                self._tick()
            for kind in {hit[0] for hit in detect_all(line)}:
                if at not in (seen := t.places.setdefault(kind, [])):
                    seen.append(at)

    # ------------------------------------------------------------ what the columns hold
    def _finish(self, t: Table):
        """The type of every column, from its values; dates in one form; numbers that Excel shortened. All of it inside
        the copy."""
        used = self.keep.execute(f"SELECT COUNT(_more) FROM {_q(t.name)}").fetchone()[0]
        more = ""
        if used:
            taken = {c.lower() for c in t.fields} | {n.lower() for n in (t.names.shown if t.names else ())}
            more = filegrid.free("more_fields" if t.kind == "json" else "more_cells", taken)
            t.fields[more] = Field()
            self.keep.execute(f"ALTER TABLE {_q(t.name)} RENAME COLUMN _more TO {_q(more)}")
        columns = [c for c, f in t.fields.items() if not f.secret and f.sql_type != "JSON"]
        facts = self._facts(t, columns)
        change = []
        self.keep.create_function("dpdp_day", 2, self._to_day, deterministic=True)
        self.to_day: dict[str, Callable] = {}
        for c in columns:
            n, whole, number, yes_no, short, zeros, round_ = facts[c]
            f = t.fields[c]
            if not n:
                if not t.names or c in t.names.written or t.kind not in ("sheet", "table") or c == more:
                    continue
                del t.fields[c]  # an empty column without a name is no column
                continue
            if yes_no == n:
                f.sql_type = "BOOLEAN"
                change.append(f"{_q(c)} = lower({_q(c)})")
                continue
            if short:
                t.short[c] += short
            if zeros >= 3 and round_ <= 0.5 * zeros:  # 987654321012 was 9.87654E+11, and is 987654000000 now
                t.short[c] += zeros
                change.append(
                    f"{_q(c)} = CASE WHEN {_ZEROS.format(c=_q(c))} THEN substr({_q(c)}, 1, 6) || '…' ELSE {_q(c)} END"
                )
                continue
            birth = self.clf.classify(c, t.name) == "DOB"
            values = [
                str(v)
                for (v,) in self.keep.execute(f"SELECT {_q(c)} FROM {_q(t.name)} WHERE {_q(c)} IS NOT NULL LIMIT 200")
            ]
            if convert := _as_days(c, values, birth):
                if not all(re.fullmatch(r"\d{4}-\d\d-\d\d(?: \d\d:\d\d:\d\d)?", v) for v in values):
                    self.to_day[c] = lru_cache(maxsize=50_000)(convert)
                    change.append(f"{_q(c)} = dpdp_day('{c.replace(chr(39), chr(39) * 2)}', {_q(c)})")
                f.sql_type = "DATE"
            elif whole == n:
                f.sql_type = "INTEGER"
                change.append(f"{_q(c)} = CAST({_q(c)} AS INTEGER)")
            elif number == n:
                f.sql_type = "NUMERIC"
                change.append(f"{_q(c)} = CAST({_q(c)} AS NUMERIC)")
        for i in range(0, len(change), 100):
            self.keep.execute(f"UPDATE {_q(t.name)} SET {', '.join(change[i : i + 100])}")
        dated = [c for c, f in t.fields.items() if f.sql_type == "DATE"]
        for c in dated:
            other, clock = self.keep.execute(
                f"SELECT SUM({_q(c)} NOT GLOB '[12][0-9][0-9][0-9]-[01][0-9]-[0-3][0-9]*'), SUM(length({_q(c)}) > 10) "
                f"FROM {_q(t.name)}"
            ).fetchone()
            t.fields[c].sql_type = "TEXT" if other else "DATETIME" if clock else "DATE"
        self.keep.commit()
        lost = {c: n for c, n in t.short.items() if not any(f" in {c} lost digits" in x for x in t.notes)}
        for c, n in lost.items():
            t.notes.append(
                f"{_number(n, 'number was', 'numbers were')} shortened by Excel in {c} (1.23457E+11 stands for twelve digits), so nobody can check them"
            )
        for c, n in t.short.items():
            t.open.append(
                f"{_number(n, 'number')} in {t.name}.{c} {'was' if n == 1 else 'were'} shortened by Excel, so nobody can check them"
            )

    def _to_day(self, column: str, v):
        return v if v is None else self.to_day[column](str(v))

    def _facts(self, t: Table, columns: list[str]) -> dict[str, tuple]:
        """For each column: values, whole numbers, numbers, yes or no, and three signs of numbers that lost digits."""
        out: dict[str, tuple] = {}
        for i in range(0, len(columns), 100):
            some = columns[i : i + 100]
            asked = ", ".join(x.format(c=_q(c)) for c in some for x in _FACTS)
            got = self.keep.execute(f"SELECT {asked} FROM {_q(t.name)}").fetchone()
            for j, c in enumerate(some):
                out[c] = tuple(x or 0 for x in got[j * len(_FACTS) : (j + 1) * len(_FACTS)])
        return out

    # ------------------------------------------------------------ for the result
    def cells(self, most: int) -> int:
        """How many cells the scan would read one by one."""
        return sum(len(t.fields) * min(most, t.count) for t in self.tables.values())

    def unsure(self) -> set[str]:
        """Texts of which nothing says that they are a log."""
        return {t.name for t in self.tables.values() if t.kind == "text"}

    def documents(self) -> set[str]:
        return {t.name for t in self.tables.values() if t.kind == "document"}

    def told(self) -> dict:
        """The part of the inventory about files."""
        read = []
        told: set[int] = set()  # what concerns a whole workbook is said once
        for t in sorted(self.tables.values(), key=lambda t: (t.entry.shown, t.sheet or 0)):
            names, whole = t.names, [] if id(t.entry) in told else t.entry.notes
            told.add(id(t.entry))
            read.append(
                {
                    "table": t.name,
                    "file": t.entry.shown,
                    "sheet": shown(t.sheet_name) if t.sheet is not None else None,
                    "hidden": t.hidden,
                    "kind": {"sheet": "Excel", "table": "CSV", "json": "JSON", "log": "log", "text": "text"}.get(
                        t.kind, t.sheet_name
                    ),
                    "rows": t.rows - t.pieces,
                    "header_row": names.row if names else None,
                    "columns": {c: names.written[c] for c in t.fields if names and c in names.written},
                    "letters": {c: x for c, x in t.letters.items() if c in t.fields},
                    "encoding": t.encoding,
                    "separator": t.separator,
                    "notes": [*t.notes, *whole],
                    **({"places": list(dict.fromkeys(x for at in t.places.values() for x in at))} if t.places else {}),
                }
            )
        unread = sum(self.not_read.values())
        kinds = ", ".join(f"{k}: {n:,}" for k, n in self.not_read.most_common())
        files_read = len({t.entry.parts for t in self.tables.values()})
        summary = (
            f"{_number(len(read), 'table')} from {_number(files_read, 'file')} read"
            if read
            else "No file with rows or lines was read"
        )
        if self.not_opened:
            summary += f". {_number(len(self.not_opened), 'file')} could not be opened"
        if unread:
            summary += f". {_number(unread, 'file was', 'files were')} not read ({kinds})"
        left_out = []
        if n := self.list.links:
            left_out.append(f"{_number(n, 'link was', 'links were')} not followed: out of this folder")
        if n := self.list.odd:
            left_out.append(
                f"{_number(n, 'entry is', 'entries are')} not an ordinary file (a pipe or a device): not opened"
            )
        if n := self.empty_sheets:
            left_out.append(f"{_number(n, 'sheet')} without anything in {'it' if n == 1 else 'them'}")
        left_out += [x for e in self.list.files if id(e) not in told for x in e.notes]
        if n := self.list.system:
            left_out.append(
                f"{_number(n, 'file or folder', 'files or folders')} of the system left out (such as .git or Thumbs.db)"
            )
        return {
            "summary": summary,
            "read": read,
            "not_opened": self.not_opened,
            "not_read": [{"kind": k, "number": n} for k, n in self.not_read.most_common()],
            "left_out": left_out,
            "empty": self.empty,
        }

    def reasons(self) -> list[str]:
        """Why a check that found nothing is not a pass, the most important first."""
        out = []
        if self.errors:
            more = len(self.errors) - 1
            out.append(self.errors[0] + (f" (and {more} more)" if more else ""))
        opened = [*(x for t in self.tables.values() for x in t.open), *self.open]
        if opened:
            out.append(opened[0] + (f" (and {len(opened) - 1} more)" if len(opened) > 1 else ""))
        if n := sum(self.not_read.values()):
            kinds = ", ".join(f"{k} ({m:,})" for k, m in self.not_read.most_common())
            out.append(f"{_number(n, 'file was', 'files were')} not read: {kinds}")
        if n := self.list.links:
            out.append(f"{_number(n, 'link was', 'links were')} not followed: out of this folder")
        if not self.tables and not out:
            out.append("No file with rows or lines was found")
        return out


_ZEROS = "(length({c}) = 12 AND {c} NOT GLOB '*[^0-9]*' AND {c} GLOB '*000000')"
_FACTS = (
    "COUNT({c})",
    "SUM(length({c}) <= 9 AND {c} NOT GLOB '*[^0-9]*' AND {c} NOT GLOB '0?*')",
    "SUM(length({c}) <= 15 AND {c} GLOB '*[0-9]*' AND {c} NOT GLOB '*[^0-9.-]*' AND {c} NOT GLOB '*.*.*' "
    "AND {c} NOT GLOB '?*-*' AND {c} NOT GLOB '0[0-9]*')",
    "SUM(lower({c}) IN ('true', 'false'))",
    "SUM(length({c}) <= 12 AND ({c} GLOB '[0-9].[0-9]*[eE]+1[1-8]' OR {c} GLOB '[0-9][eE]+1[1-8]'))",
    f"SUM({_ZEROS})",
    "SUM(length({c}) = 12 AND {c} NOT GLOB '*[^0-9]*' AND {c} GLOB '*0000000')",
)


def _kind_of_text(e: Entry, lines: list[str]) -> str:
    """table, json, log, or text when nothing says what it is."""
    if e.ending in _JSON:
        return "json" if lines[0].lstrip()[:1] in "{[" else "text"
    if _LOG.search(e.name):
        return "log"
    if e.ending in _TABLE:
        return "table"
    if filetext.is_json_lines(lines):
        return "json"
    sep, width, share = filetext.separator(lines[:100])
    if share >= 0.8 and width > 1:
        rows = [(n, r) for n, r in filetext.records(lines[:100], sep, width) if r]
        if rows and filegrid.find(rows[: filegrid.LOOK], max(len(r) for _, r in rows)).row is not None:
            return "table"
    if sum(filetext.logged_at(x) is not None for x in lines) >= 0.5 * len(lines):
        return "log"
    place = _table_name(e.stem)
    if protection.place(place) != "app" and not protection.place_is_ambiguous(place):
        return "log"
    if len(lines) >= 3 and share >= 0.9 and (width > 2 or (width == 2 and sep != ",")):
        return "table"
    return "text"


# ---------------------------------------------------------------- the scan
NO_LOG = "Nothing in this file says that it is a log. A person must look whether these data may be there."
BESIDE = "This stands {where}, not in its rows. All rows may be about this one person, so a person must look."
SHORT = "Excel wrote a long number in a short form (1.23457E+11). The digits are gone in this file, so nobody can check them."


NOT_FOR_DOCUMENTS = {
    "DB-SEC-003": "A PDF or Word document is not a log.",
    "DB-RET-001": "A document has no rows with a date. How long it is kept is a question for the data register.",
}


def scan_files(
    place,
    progress=lambda m: None,
    stop: threading.Event | None = None,
    max_values: int = VALUES,
    max_cells: int | None = CELLS,
    time_budget_s: int | None = None,
    policy: dict | None = None,
    locate=None,
    only: str = "",
    name: str = "",
) -> dict:
    """Scan a folder, one file, or uploads. The result has the form of database.scan_database, with one more part:
    inventory["files"] says which file each table comes from, and what was not read.

    place: the path of a folder or a file, or a list [(name, bytes or an open binary file)].
    max_values 0 reads the names of the columns only. policy, locate and only: as for a database. name: how the source is
    called on screen; without it, the name of the folder.

    Raises ValueError when the folder itself cannot be opened."""
    from sqlalchemy.engine import URL

    stop, began = stop or threading.Event(), time.monotonic()
    budget = min(database.TIME_BUDGET_S, time_budget_s or database.DEFAULT_BUDGET_S)
    progress("Looking at the files")
    source = Source(place, progress, stop, budget / 2, bool(max_values), only)
    try:
        left = max(1, int(budget - (time.monotonic() - began)))
        limit = None if max_cells is None or source.cells(max_values) <= max_cells else max_cells
        url = URL.create("files", database=name or source.list.label)
        with live.capture(_careful(live.current(), source.unsure(), source.documents())):
            out = database._scan(url, progress, stop, max_values, limit, left, policy, locate, only, source)  # type: ignore[arg-type]
    finally:
        source.close()
    return _with_files(out, source, policy or {})


def _careful(callback, unsure: set[str], papers: set[str]):
    """The live findings, where a text that may be no log is for a person to look at, and a document is never one."""
    if not callback or not (unsure or papers):
        return callback

    def seen(item: dict):
        if item["rule_id"] in NOT_FOR_DOCUMENTS and item["where"].partition(".")[0] in papers:
            return
        if item["rule_id"] == "DB-SEC-003" and item["where"].partition(".")[0] in unsure:
            item = item | {"result": "Needs review"}
        callback(item)

    return seen


def _as_documents(out: dict, papers: set[str], notices: set[str], only: bool) -> None:
    """The checks that make no sense for a document. notices: written for everybody, so nobody is asked whether they are
    about a person. only: there is nothing but documents."""

    def fits(s: dict) -> bool:
        e, rule = s["evidence"], s["rule_id"]
        about = {e["table"]} if e.get("table") else set(e.get("more_places") or ())
        return not (rule in NOT_FOR_DOCUMENTS and about & papers or rule == "DB-INV-003" and about and about <= notices)

    for t in out["inventory"]["tables"]:
        if t["name"] in papers:
            t["document"] = True
    for c in out["inventory"].get("columns") or []:
        if c["table"] in notices and c["state"] == "Not checked":
            c |= {"state": "Not personal", "reason": "a privacy notice is written for everybody", "question": None}
    before = {s["rule_id"] for s in out["signals"]}
    out["signals"] = [s for s in out["signals"] if fits(s)]
    gone = before - {s["rule_id"] for s in out["signals"]}
    for rule, why in NOT_FOR_DOCUMENTS.items():
        if only:
            out["executed"].pop(rule, None)
            out["unproven"].pop(rule, None)
            out["skipped"].add(rule)
            out["inapplicable"].add(rule)
            out["inapplicable_reasons"][rule] = why
        elif rule in gone:
            out["unproven"][rule] = f"Not asked about documents. {why}"


def _with_files(out: dict, source: Source, policy: dict) -> dict:
    """The result of the database scan, with the files behind the tables, and no pass where something was not read."""
    inventory, label = out["inventory"], out["inventory"]["label"]
    inventory["files"] = source.told()
    unsure, papers, more = source.unsure(), source.documents(), []
    if papers:
        notices = {t.name for t in source.tables.values() if t.notice}
        _as_documents(out, papers, notices, len(papers) == len(source.tables))
    for t in source.tables.values():
        for column, n in t.short.items():
            more.append(
                {
                    "rule_id": "DB-INV-003",
                    "confidence": "Possible",
                    "evidence": {
                        "file": f"{label}/{t.name}",
                        "table": t.name,
                        "column": column,
                        "weak": True,
                        "reason": SHORT,
                        "snippet": f"{column}: {_number(n, 'number')} lost digits in Excel. Look at the original list",
                        "categories": [],
                    },
                }
            )
        for where, column, types in t.beside:
            seen = {
                k
                for c in next((x["columns"] for x in inventory["tables"] if x["name"] == t.name), [])
                for k in (c.get("values") or {})
            }
            if not seen.issuperset(types):  # one line above thousands of rows: a sample of the rows can miss it
                more.append(
                    {
                        "rule_id": "DB-INV-003",
                        "confidence": "Possible",
                        "evidence": {
                            "file": f"{label}/{t.name}",
                            "table": t.name,
                            "column": column,
                            "weak": True,
                            "reason": BESIDE.format(where=where),
                            "snippet": f"{t.name}: personal data {where}",
                            "categories": types,
                        },
                    }
                )
    out["unproven"].pop("DB-SEC-006", None)  # a file knows no accounts
    out["nothing_to_ask"] = [r for r in out.get("nothing_to_ask", ()) if r != "DB-SEC-006"]
    out["skipped"].add("DB-SEC-006")
    out["inapplicable"].add("DB-SEC-006")
    out["inapplicable_reasons"]["DB-SEC-006"] = "A file has no accounts. Who may open it is decided where it lies."
    meta = datatypes.categories(policy.get("custom_types") or [])
    out["signals"] += database.explain(more, label, inventory["tables"], meta)
    for s in out["signals"]:
        ev = s["evidence"]
        if t := source.tables.get(ev.get("table") or ""):
            ev["in_file"] = t.entry.shown
            if t.sheet is not None:
                ev["sheet"] = shown(t.sheet_name)
            if t.hidden:
                ev["hidden_sheet"] = True
            if t.name in unsure and s["rule_id"] == "DB-SEC-003" and s.get("confidence") == "Confirmed":
                s["confidence"] = "Likely"
                ev |= {"weak": True, "reason": NO_LOG}
    if notices := [(t.entry.shown, t.notice) for t in source.tables.values() if t.notice]:
        out["notice"] = documents.notice_result(notices)
    if reasons := source.reasons():
        inventory.get("looked", {}).pop("proof", None)  # something was not read: nothing is proven to be repaired
        fired, said = {s["rule_id"] for s in out["signals"]}, ". ".join(reasons)
        rules = ["DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-INV-003", "DB-RET-001", "DB-CHD-001", "DB-UID-001"]
        rules += ["DB-SEC-004"] if policy.get("non_production") else []
        rules += [r for r in ("DB-CON-001", "DB-RET-002") if r in out["executed"]]
        for rule in rules:
            if rule in fired:
                continue
            before = out["unproven"].get(rule, "")
            before = "" if before == "The scan stopped before every table was read" else before
            out["unproven"][rule] = f"{said}. {before}" if before else said
            out["executed"].pop(rule, None)
    out["stats"]["files"] = {
        "read": len({t.entry.parts for t in source.tables.values()}),
        "not_opened": len(source.not_opened),
        "not_read": sum(source.not_read.values()),
        "empty": source.empty,
        "rows": sum(t.rows - t.pieces for t in source.tables.values()),
    }
    return out
