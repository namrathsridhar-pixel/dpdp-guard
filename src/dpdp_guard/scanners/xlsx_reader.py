"""Excel files (.xlsx, .xlsm) read from the XML inside them, sheet by sheet and row by row.

openpyxl is not used for this: in its reading mode for large files it does not say which sheets, rows and columns are
hidden or merged, it leaves out rows when a file states a wrong size, and it does not open files with a damaged style.

Nothing in a workbook is run or followed: a formula counts by the result that was saved with it, macros are left alone,
and links to other files are only counted. Everything stays in memory, and a file made to do harm stops early: there are
limits on the number of parts, on what comes out when it is unpacked and on the texts kept, and entities are refused."""

from __future__ import annotations

import re
import struct
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from xml.parsers import expat

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # the older container of Office files; Excel puts an encrypted workbook in it
CHUNK = 1 << 18
PARTS = 20_000  # files inside the file
UNPACKED = 2_000_000_000  # bytes that one file may unpack to
TEXTS = 200_000_000  # characters of the texts that a workbook keeps once and uses in many cells
ROW = 50_000_000  # characters of one row
STUCK = 16_000_000  # bytes without the end of one element
CELL = 65_537
COLUMNS = 16_384
LAST_ROW = 2**63 - 1  # the largest number of a row that can be kept

PASSWORD = "it is protected with a password"
BROKEN = "the file is broken"
UNUSUAL = "it is not a usual Excel file"
TOO_LARGE = "it is too large when unpacked"
_TROUBLE = (zipfile.BadZipFile, zlib.error, EOFError, OSError, struct.error, ValueError, NotImplementedError)


class Unreadable(Exception):
    """Why a file or a part of it could not be read, in words for the report. It never holds anything from the file."""


class Other(Exception):
    """A file of another kind: its name for the report."""


def has_password(stream) -> bool:
    """An encrypted workbook lies in the older container under this name."""
    mark, last = "EncryptedPackage".encode("utf-16-le"), b""
    stream.seek(0)
    while chunk := stream.read(1 << 20):
        if mark in last + chunk:
            return True
        last = chunk[-len(mark) :]
    return False


class Sheet:
    def __init__(self, name: str, path: str, hidden: bool):
        self.name, self.path, self.hidden = name, path, hidden
        self.hidden_columns: list[tuple[int, int]] = []  # first and last, counted from 0
        self.hidden_rows = self.merged = self.no_result = 0
        self.lost: Counter = Counter()  # column: numbers of more than 15 digits
        self.no_address = self.no_number = 0  # cells and rows that held something and stand nowhere: skipped
        self.taken = 0  # cells that held something and have the address of another cell: skipped
        self.share = 0.0  # how much of the sheet has been read


class Book:
    most = 0  # bytes that the file may unpack to, when it is not UNPACKED

    def __init__(self, stream, tick: Callable[[], None] = lambda: None, texts: list[str] | None = None):
        """texts: those of an earlier look at the same file, so that they are read once for all its sheets."""
        self.tick, self.unpacked = tick, 0
        self._texts = texts
        if _parts(stream) > PARTS:
            raise Unreadable(UNUSUAL)
        try:
            self.zip = zipfile.ZipFile(stream)
        except _TROUBLE:
            raise Unreadable(BROKEN) from None
        self.parts = {i.filename.replace("\\", "/").lstrip("/").lower(): i for i in self.zip.infolist()}
        if other := _other(self.parts):
            raise Other(other)
        if any(i.flag_bits & 1 for i in self.zip.infolist()):
            raise Unreadable(PASSWORD)
        self.sheets: list[Sheet] = []
        self.charts = 0  # sheets that hold only a chart
        self.since = datetime(1899, 12, 30)
        self._workbook()

    # ------------------------------------------------------------ the parts of the file
    def _chunks(self, part: str) -> Iterator[bytes]:
        info = self.parts[part.lower()]
        try:
            with self.zip.open(info) as f:
                while chunk := f.read(CHUNK):
                    self.unpacked += len(chunk)
                    if self.unpacked > (self.most or UNPACKED):
                        raise Unreadable(TOO_LARGE)
                    self.tick()
                    yield chunk
        except RuntimeError as e:
            if isinstance(e, NotImplementedError) or "password" not in str(e):
                raise Unreadable(BROKEN) from None
            raise Unreadable(PASSWORD) from None
        except _TROUBLE:
            raise Unreadable(BROKEN) from None

    def _parse(self, part: str, start, end=None, data=None) -> Iterator[int]:
        """Read one XML part; after each piece the number of bytes read so far. The names of elements come without prefix."""

        def refuse(*_):
            raise Unreadable(UNUSUAL)  # a workbook has no DOCTYPE; with one, a few lines can unpack to gigabytes

        p, fed = expat.ParserCreate(), 0
        p.buffer_text = True
        p.StartDoctypeDeclHandler = p.EntityDeclHandler = refuse
        p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = start, end, data
        try:
            for chunk in self._chunks(part):
                p.Parse(chunk, False)
                fed += len(chunk)
                if fed - p.CurrentByteIndex > STUCK:
                    raise Unreadable(UNUSUAL)
                yield fed
            p.Parse(b"", True)
        except expat.ExpatError:
            raise Unreadable(BROKEN) from None

    def _all(self, part: str, start, end=None, data=None):
        for _ in self._parse(part, start, end, data):
            pass

    def _links(self, part: str) -> dict[str, tuple[str, str]]:
        """{id: (kind, path)}: which part belongs to which."""
        folder, _, name = part.rpartition("/")
        links, out = f"{folder}/_rels/{name}.rels".lstrip("/"), {}

        def start(tag, a):
            if tag.endswith("Relationship") and a.get("TargetMode") != "External":
                target = a.get("Target", "")
                path = target.lstrip("/") if target.startswith("/") else _join(folder, target)
                out[a.get("Id", "")] = (a.get("Type", "").rpartition("/")[2], path)

        if links.lower() in self.parts:
            self._all(links, start)
        return out

    def _workbook(self):
        main = next((p for k, p in self._links("").values() if k == "officeDocument"), "xl/workbook.xml")
        if main.lower() not in self.parts:
            raise Unreadable(UNUSUAL)
        links, listed = self._links(main), []

        def start(tag, a):
            tag = tag.rpartition(":")[2]
            if tag == "workbookPr" and a.get("date1904") in ("1", "true"):
                self.since = datetime(1904, 1, 1)
            elif tag == "sheet":
                rid = next((v for k, v in a.items() if k.rpartition(":")[2] == "id" and ":" in k), "")
                listed.append((a.get("name", ""), a.get("state", "visible"), rid))

        self._all(main, start)
        for name, state, rid in listed:
            sort, path = links.get(rid, ("", ""))
            if sort == "worksheet" and path.lower() in self.parts:
                self.sheets.append(Sheet(name, path, state != "visible"))
            else:
                self.charts += 1
        by_kind = dict(links.values())
        folder = main.rpartition("/")[0]
        self.texts_part = by_kind.get("sharedStrings", _join(folder, "sharedStrings.xml"))
        self.looks = self._styles(by_kind.get("styles", _join(folder, "styles.xml")))

    def _styles(self, part: str) -> list:
        """What the format of a cell says about its number, for each style: None, ("day", date, time) or ("zeros", n)."""
        if part.lower() not in self.parts:
            return []
        codes: dict[int, str] = {}
        used: list[int] = []
        inside = [False]

        def start(tag, a):
            tag = tag.rpartition(":")[2]
            if tag == "numFmt":
                codes[_int(a.get("numFmtId"))] = a.get("formatCode", "")
            elif tag == "cellXfs":
                inside[0] = True
            elif tag == "xf" and inside[0]:
                used.append(_int(a.get("numFmtId")))

        def end(tag):
            if tag.rpartition(":")[2] == "cellXfs":
                inside[0] = False

        try:
            self._all(part, start, end)
        except Unreadable as e:
            if str(e) != BROKEN:
                raise
        return [_look(n, codes.get(n)) for n in used]

    def texts(self) -> list[str]:
        """The texts that cells share, without the reading aids of Japanese."""
        if self._texts is not None:
            return self._texts
        out: list[str] = []
        parts: list[str] = []
        state = {"on": False, "aid": False, "size": 0, "all": 0}

        def start(tag, a):
            tag = tag.rpartition(":")[2]
            if tag == "si":
                parts.clear()
                state["size"] = 0
            elif tag == "t":
                state["on"] = not state["aid"]
            elif tag == "rPh":
                state["aid"] = True

        def end(tag):
            tag = tag.rpartition(":")[2]
            if tag == "si":
                out.append("".join(parts))
            elif tag == "t":
                state["on"] = False
            elif tag == "rPh":
                state["aid"] = False

        def data(text):
            if state["on"] and state["size"] < CELL:
                parts.append(text[: CELL - state["size"]])
                state["size"] += len(text)
                state["all"] += len(text)
                if state["all"] > TEXTS:
                    raise Unreadable(TOO_LARGE)

        if self.texts_part.lower() in self.parts:
            self._all(self.texts_part, start, end, data)
        self._texts = out
        return out

    # ------------------------------------------------------------ the cells
    def rows(self, sheet: Sheet) -> Iterator[tuple[int, list]]:
        """(number of the row, its cells as text or None), for every row that holds something. What was read before a file
        breaks off comes back first; then Unreadable says why. A cell or a row whose address does not exist is skipped and
        counted: it never takes the place of another one."""
        texts, looks, since = self.texts(), self.looks, self.since
        done: list = []
        row: list = []
        parts: list[str] = []
        names: dict[str, str] = {}
        number = 0
        column, size, wide = -1, 0, 0
        sort = style = None
        on = formula = aid = False
        nowhere = no_row = held = False  # this cell or this row stands nowhere; something of the sheet was read

        def start(tag, a):
            nonlocal row, number, column, size, wide, sort, style, on, formula, aid, nowhere, no_row
            tag = names.get(tag) or names.setdefault(tag, tag.rpartition(":")[2])
            if tag == "c":
                sort, style, where = a.get("t"), a.get("s"), a.get("r")
                place = _column(where) if where else column + 1
                nowhere = bool(where) and not 0 <= place < COLUMNS
                column = column + 1 if nowhere else place
                if column >= COLUMNS and not nowhere:
                    raise Unreadable(UNUSUAL)
                formula, size = False, 0
                parts.clear()
            elif tag == "v" or tag == "t":
                on = not aid
            elif tag == "f":
                formula = True
            elif tag == "row":
                place = _int(a.get("r")) or number + 1
                no_row = abs(place) > LAST_ROW
                number = number if no_row else place
                row, column, wide = [], -1, 0
                sheet.hidden_rows += a.get("hidden") in ("1", "true")
            elif tag == "rPh":
                aid = True
            elif tag == "col" and a.get("hidden") in ("1", "true"):
                sheet.hidden_columns.append((_int(a.get("min")) - 1, _int(a.get("max")) - 1))
            elif tag == "mergeCell":
                sheet.merged += 1

        def end(tag):
            nonlocal on, aid, wide, held
            tag = names[tag]
            if tag == "c":
                if nowhere:
                    if any(map(str.strip, parts)):
                        if no_row:
                            row.append(None)  # the whole row is skipped, and counts once
                        else:
                            sheet.no_address += 1
                elif parts:
                    value = cell("".join(parts))
                    if value is not None:
                        wide += len(value)
                        if wide > ROW:
                            raise Unreadable(TOO_LARGE)
                        if len(row) < column:
                            row.extend([None] * (column - len(row)))
                        if len(row) == column:
                            row.append(value)
                        elif row[column] is None:
                            row[column] = value
                        elif value.strip():
                            sheet.taken += not no_row
                elif formula:
                    sheet.no_result += 1
            elif tag == "v" or tag == "t":
                on = False
            elif tag == "row":
                if row and no_row:
                    sheet.no_number += 1
                elif row:
                    held = held or any(x and x.strip() for x in row)
                    done.append((number, row))
            elif tag == "rPh":
                aid = False

        def data(text):
            nonlocal size
            if on and size < CELL:
                parts.append(text[: CELL - size])
                size += len(text)

        def cell(text):
            if sort == "s":
                at = _int(text, -1)
                return texts[at] or None if 0 <= at < len(texts) else None
            if sort is None or sort == "n":
                look = looks[_int(style)] if style and 0 <= _int(style) < len(looks) else None
                if look is None and len(text) <= 15 and text.isdecimal():
                    return text
                return _number(text, look, since, sheet, column)
            if sort == "b":
                return "true" if text.strip() in ("1", "true") else "false"
            if sort == "e":
                return None
            return text.replace("T", " ") if sort == "d" else text

        total = self.parts[sheet.path.lower()].file_size or 1
        try:
            for fed in self._parse(sheet.path, start, end, data):
                sheet.share = fed / total
                yield from done
                done.clear()
        except Unreadable:
            yield from done
            raise
        yield from done
        sheet.share = 1.0
        if (sheet.no_address or sheet.no_number) and not held:
            raise Unreadable(UNUSUAL)  # it holds something, so it is not an empty sheet

    # ------------------------------------------------------------ what lies beside the cells
    def beside(self) -> list[str]:
        """What the workbook holds that is not read, in words."""
        out = []

        def add(n: int, one: str, many: str):
            if n:
                out.append(f"1 {one}" if n == 1 else f"{n:,} {many}")

        def those(pattern: str) -> list[str]:
            return [p for p in self.parts if re.search(pattern, p)]

        notes = sum(self._many(p, "comment") for p in those(r"/(comments\d*|comments/comment\d+)\.xml$"))
        add(notes, "comment", "comments")
        add(len(those(r"/media/")), "picture", "pictures")
        add(len(those(r"/embeddings/")), "attached file", "attached files")
        add(
            sum(self._many(p, "t") > 0 for p in those(r"/drawings/drawing\d+\.xml$")),
            "drawing with text",
            "drawings with text",
        )
        add(
            len(those(r"/pivotcacherecords\d*\.xml$")),
            "copy of data behind a pivot table",
            "copies of data behind pivot tables",
        )
        add(
            len(those(r"/externallink\d+\.xml$")),
            "copy of cells of another workbook",
            "copies of cells of other workbooks",
        )
        add(self.charts, "sheet without cells", "sheets without cells")
        return out

    def _many(self, part: str, wanted: str) -> int:
        found = [0]

        def start(tag, a):
            found[0] += tag.rpartition(":")[2] == wanted

        try:
            self._all(part, start)
        except Unreadable:
            return max(1, found[0])
        return found[0]

    @property
    def macros(self) -> bool:
        return any(p.endswith("vbaproject.bin") or "/macrosheets/" in p for p in self.parts)


def _parts(stream) -> int:
    """How many files the end of a zip file promises, before the list of them is loaded."""
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(max(0, size - 65_600))
    tail = stream.read()
    at = tail.rfind(b"PK\x05\x06")
    stream.seek(0)
    return struct.unpack("<H", tail[at + 10 : at + 12])[0] if 0 <= at <= len(tail) - 22 else 0


def _other(parts: dict) -> str:
    """The kind of another file that is a zip inside as well, "" for a workbook."""
    if (
        any(p.endswith("workbook.xml") for p in parts)
        or "[content_types].xml" in parts
        and not any(p.startswith(("word/", "ppt/")) or p.endswith("workbook.bin") for p in parts)
    ):
        return ""
    if any(p.endswith("workbook.bin") for p in parts):
        return "Excel files of the binary kind (.xlsb)"
    if any(p.startswith("word/") for p in parts):
        return "Word documents"
    if any(p.startswith("ppt/") for p in parts):
        return "Presentations"
    return "OpenDocument files" if "mimetype" in parts else "Zip and other archives"


def _join(folder: str, target: str) -> str:
    out = folder.split("/") if folder else []
    for piece in target.replace("\\", "/").split("/"):
        if piece == "..":
            out = out[:-1]
        elif piece not in ("", "."):
            out.append(piece)
    return "/".join(out)


def _int(text, otherwise: int = 0) -> int:
    try:
        return int(text)
    except (TypeError, ValueError):
        return otherwise


def _column(where: str) -> int:
    """ "AB12" -> 27. Without capital letters at its start: -1."""
    n = 0
    for c in where[:8]:  # no column has more than three letters
        if "A" <= c <= "Z":
            n = n * 26 + ord(c) - 64
        else:
            break
    return n - 1


def letters(column: int) -> str:
    """27 -> "AB": how Excel calls a column."""
    out, n = "", column + 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


def _look(number: int, code: str | None) -> tuple | None:
    if code is None:
        if 14 <= number <= 17 or 27 <= number <= 31 or number == 36 or 50 <= number <= 58:
            return ("day", True, False)
        if number == 22:
            return ("day", True, True)
        return ("day", False, True) if 18 <= number <= 21 or 32 <= number <= 35 or 45 <= number <= 47 else None
    first = code.split(";")[0]
    if re.fullmatch(r"0[0 /-]*0", first):
        return ("zeros", first.count("0"))  # an account number that keeps its zeros only on the screen
    bare = re.sub(r'"[^"]*"|\\.|_.|\*.|\[(?![hms]+\])[^\]]*\]', "", first, flags=re.I).lower()
    if "general" in bare or not re.search(r"[dmyhs]", bare):
        return None
    clock = bool(re.search(r"[hs]", bare))
    return ("day", bool(re.search(r"[dy]", bare)) or not clock, clock)


def _number(text: str, look, since: datetime, sheet: Sheet, column: int) -> str | None:
    """A number as people write it: 9876543210, never 9.87654321E9. A number with a date format becomes that date."""
    try:
        value = float(text)
        if value != value or abs(value) == float("inf"):
            return text
    except ValueError:
        return text
    if look and look[0] == "day" and 0 <= value < 2_958_466:
        if value < 1 or not look[1]:
            hours, rest = divmod(round(value * 86_400), 3600)
            return f"{hours:02}:{rest // 60:02}:{rest % 60:02}"
        try:
            when = since + timedelta(seconds=round(value * 86_400))
        except OverflowError:  # after the year 9999: it stays a number
            return f"{value:.15g}"
        return when.isoformat(" ") if when.hour or when.minute or when.second else when.date().isoformat()
    if value == int(value):
        if abs(value) >= 1e15:
            try:
                digits = f"{Decimal(text):f}".partition(".")[0]
            except InvalidOperation:
                return text
            sheet.lost[column] += 1  # Excel keeps 15 digits and writes zeros for the rest
            return digits[:15] + "…"
        whole = str(int(value))
        return whole.zfill(look[1]) if look and look[0] == "zeros" else whole
    return f"{value:.15g}"
