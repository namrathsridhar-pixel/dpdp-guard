"""Text files as rows: the encoding, the separator, lines that are broken, JSON lines and the time of a log line.

A file is read once, from front to back and in memory only. Nothing is dropped without a word: what cannot be read as it
should be is read as plain text and counted."""

from __future__ import annotations

import codecs
import csv
import json
import re
import threading
import unicodedata
from collections import Counter, deque
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, date, datetime

HEAD = 262_144  # bytes that are looked at before anything is decided
CHUNK = 1 << 20
LONGEST = 4_000_000  # characters of one line: a longer one is cut, so that no line can fill the memory
PIECE = 8_000  # characters of a log line that are read as one text: longer ones take much more time
OPEN = 300  # lines that one cell in quotes may cover: a quote that never ends must not swallow the rest
SEPARATORS = {",": "comma", ";": "semicolon", "\t": "tab", "|": "bar"}
JSON_WHOLE = 50_000_000  # characters of one single value in a JSON file

_count = threading.local()


def _as_windows(e):
    """Bytes that are no UTF-8 are read as Windows-1252, the other encoding that Excel uses."""
    bad = e.object[e.start : e.end]
    _count.odd = getattr(_count, "odd", 0) + len(bad)
    return bad.decode("cp1252", "replace"), e.end


codecs.register_error("dpdp-windows-1252", _as_windows)


def _usual(text: str) -> bool:
    """True when a text looks like one: letters, digits and signs that people write, with spaces or separators."""
    some = text[:4000].lstrip("﻿")
    fine = sum(
        c in "\r\n\t" or " " <= c <= "~" or "\xa0" <= c <= "ʯ" or "ऀ" <= c <= "෿" or c in "–—‘’“”•…₹€\u200c\u200d"
        for c in some
    )
    return bool(some) and fine >= 0.95 * len(some) and any(c in some for c in "\n\r ,;\t")


def encoding(head: bytes) -> tuple[str, str] | None:
    """(codec, its name for people), or None when these bytes are no text."""
    for bom, codec, said in (
        (b"\xef\xbb\xbf", "utf-8", "UTF-8"),
        (b"\xff\xfe\0\0", "utf-32-le", "UTF-32"),
        (b"\xff\xfe", "utf-16-le", "UTF-16"),
        (b"\xfe\xff", "utf-16-be", "UTF-16"),
    ):
        if head.startswith(bom):
            return codec, said
    if b"\0" in head:
        for codec in ("utf-16-le", "utf-16-be"):
            if _usual(head[: min(len(head), 8000) // 2 * 2].decode(codec, "replace")):
                return codec, "UTF-16"
    signs = sum(head.count(bytes([b])) for b in (*range(0, 9), *range(14, 27), *range(28, 32)))
    if signs > 0.02 * len(head) and (signs > 5 or signs > 0.3 * len(head)):
        return None  # a picture, a program or the like; one stray sign in a small text is none
    _count.odd = 0
    text = codecs.getincrementaldecoder("utf-8")("dpdp-windows-1252").decode(head)
    if _count.odd and _beyond_ascii(text) <= _count.odd:
        return "cp1252", "Windows-1252"
    return "utf-8", "UTF-8"


def _beyond_ascii(text: str) -> int:
    return 0 if text.isascii() else len(text) - len(text.encode("ascii", "ignore"))


class Text:
    """A text file as lines without their line ends."""

    def __init__(self, stream, size: int, tick: Callable[[], None] = lambda: None):
        self.stream, self.size, self.tick = stream, size, tick
        self.head = stream.read(HEAD)
        known = encoding(self.head)
        if not known:
            raise ValueError("these bytes are no text")
        self.codec, self.encoding = known
        self.at = 0  # bytes that were read
        self.odd = self.wide = self.lost = self.cut = 0

    @property
    def unread(self) -> int:
        """Signs that could not be read. In a file that is Windows-1252 from its middle on, every sign was read."""
        return self.lost + (self.odd if self.wide > self.odd else 0)

    def first(self, n: int = 200) -> list[str]:
        """The first complete lines that hold something."""
        text = codecs.getincrementaldecoder(self.codec)("replace").decode(self.head).replace("\0", "").lstrip("﻿")
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        if len(self.head) == HEAD and len(lines) > 1:
            lines.pop()
        return [x for x in lines if x.strip()][:n]

    def chunks(self) -> Iterator[str]:
        """The text in the pieces in which it is read."""
        decoder = codecs.getincrementaldecoder(self.codec)("dpdp-windows-1252" if self.codec == "utf-8" else "replace")
        data, start = self.head, True
        while True:
            self.tick()
            self.at += len(data)
            _count.odd = 0
            text = decoder.decode(data, not data)
            self.odd += _count.odd
            self.wide += _beyond_ascii(text)
            self.lost += text.count("\ufffd")
            if start and text:
                text, start = text.removeprefix("\ufeff"), False
            yield text.replace("\0", "")
            if not data:
                break
            data = self.stream.read(CHUNK)
        if self.codec == "utf-8" and self.odd and self.wide <= self.odd:
            self.encoding = "Windows-1252"

    def lines(self) -> Iterator[str]:
        rest = ""
        for text in self.chunks():
            text = rest + text
            held = "\r" if text.endswith("\r") else ""  # the second half of a line end may come next
            if held:
                text = text[:-1]
            if "\r" in text:
                text = text.replace("\r\n", "\n").replace("\r", "\n")
            lines = text.split("\n")
            rest = lines.pop() + held
            yield from lines
            while len(rest) > LONGEST:
                self.cut += 1
                yield rest[:LONGEST]
                rest = rest[LONGEST:]
        if rest := rest.removesuffix("\r"):
            yield rest


# ---------------------------------------------------------------- separated values
class _Endless(Exception):
    """A quote that does not end."""


def records(lines: Iterable[str], sep: str, width: int = 0, broken: Callable[[], None] = lambda: None):
    """(number of the row as Excel counts it, cells). width: how many cells a row usually has. A row in quotes over
    several lines counts only when it has that many cells; otherwise a quote is missing, and each line is read alone."""
    source, back, taken, size, number = iter(lines), deque(), [], [0], 0  # type: ignore[var-annotated]

    def feed():
        while True:
            line = back.popleft() if back else next(source, None)
            if line is None:
                return
            taken.append(line)
            size[0] += len(line)
            if len(taken) > OPEN or (len(taken) > 1 and size[0] > LONGEST):
                raise _Endless
            yield line + "\n"

    reader = csv.reader(feed(), delimiter=sep)
    while True:
        taken.clear()
        size[0] = 0
        row: list[str] | None
        try:
            row = next(reader)
        except StopIteration:
            return
        except (_Endless, csv.Error):
            row = None
        if row is None or (len(taken) > 1 and width and len(row) != width):
            back.extendleft(reversed(taken[1:]))
            row = [c.strip().strip('"') for c in taken[0].split(sep)]
            reader = csv.reader(feed(), delimiter=sep)
            broken()
        number += 1
        yield number, row


def separator(lines: list[str], ending: str = "") -> tuple[str, int, float]:
    """(separator, cells in most lines, share of the lines that have so many)."""
    best, top = (",", 1, 1.0), 0.0
    for sep in SEPARATORS:
        widths = Counter(len(r) for _, r in records(lines, sep) if r)
        several = [(n, w) for w, n in widths.items() if w > 1]
        if not several:
            continue
        n, width = max(several)
        share = n / sum(widths.values())
        score = share * share * min(width, 12) + (1 if ending == "tsv" and sep == "\t" else 0)
        if score > top:
            best, top = (sep, width, share), score
    return best


# ---------------------------------------------------------------- JSON
_BLANK = re.compile(r"[\s,]*")


def is_json_lines(lines: list[str]) -> bool:
    """Most of the first lines are an object of their own."""
    some = [x.strip() for x in lines[:50]]
    fine = sum(map(_is_object, some))
    return bool(fine) and fine >= 0.7 * len(some)


def _is_object(line: str) -> bool:
    if line[:1] != "{":
        return False
    try:
        return isinstance(json.loads(line), dict)
    except RecursionError:  # an object with more inside than this Python can read: its line is read as text
        return True
    except ValueError:
        return False


def _loads(text: str):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


class TooLarge(ValueError):
    """One JSON value that is larger than what is read in one piece."""


def documents(text: Text, by_line: bool) -> Iterator[tuple[int, dict | list | str]]:
    """(number, document). A line that cannot be read comes back as the text that it is. Raises ValueError where a file that
    is not written line by line stops being JSON."""
    if by_line:
        for n, line in enumerate(text.lines(), 1):
            if line.strip():
                doc = _loads(line)
                yield n, doc if isinstance(doc, dict | list) else line
        return
    for n, doc in enumerate(_values(text), 1):
        yield n, doc if isinstance(doc, dict | list) else str(doc)


def _values(text: Text) -> Iterator:
    """The rows of a JSON file, however it is laid out: often a whole export stands in one line."""
    decoder, pieces = json.JSONDecoder(), text.chunks()
    buffer, at, more, step, in_list = "", 0, True, CHUNK, False

    def read_on():
        nonlocal buffer, at, more
        parts, have = [buffer[at:]], 0
        for piece in pieces:
            parts.append(piece)
            have += len(piece)
            if have >= step:
                break
        else:
            more = False
        buffer, at = "".join(parts), 0

    while True:
        at = _BLANK.match(buffer, at).end()  # type: ignore[union-attr]
        if at == len(buffer):
            if more:
                read_on()
                continue
            if in_list:
                raise ValueError("the list has no end")
            return
        if buffer[at] == ("]" if in_list else "["):
            in_list, at = not in_list, at + 1
            continue
        try:
            doc, end = decoder.raw_decode(buffer, at)
        except RecursionError:
            raise ValueError("too many parts inside each other") from None
        except json.JSONDecodeError as e:
            if not more or not (e.pos >= len(buffer) - 20 or e.msg.startswith("Unterminated")):
                raise
            if len(buffer) - at > JSON_WHOLE:
                raise TooLarge("one value is too large") from None
            step = max(step, 2 * (len(buffer) - at))  # not complete yet: more each time, or it would be read too often
            read_on()
            continue
        if end == len(buffer) and more:  # 98 may be the beginning of 9812345678
            read_on()
            continue
        at = end
        yield from [doc] if in_list else _lists(doc)


def _lists(doc) -> list:
    """{"count": 30, "data": [{...}, {...}]} holds a list of objects: its objects. Anything else is one row."""
    if isinstance(doc, dict):
        inside = [v for v in doc.values() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:50])]
        plain = [v for v in doc.values() if not isinstance(v, dict | list)]
        if len(inside) == 1 and len(plain) >= len(doc) - 2:
            return inside[0]
    return [doc]


# ---------------------------------------------------------------- logs
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_CLOCK = r"(?P<H>\d\d):(?P<M>\d\d)(?::(?P<S>\d\d))?"
_TIMES = (
    re.compile(r"(?P<y>\d{4})[-/.](?P<m>\d\d)[-/.](?P<d>\d\d)[T ,_-]{1,2}" + _CLOCK),
    re.compile(r"(?P<d>\d{1,2})[-/. ](?P<n>[A-Za-z]{3})[a-z]*[-/. ](?P<y>\d{4})[: T]" + _CLOCK),
    re.compile(r"(?P<d>\d\d)[-/.](?P<m>\d\d)[-/.](?P<y>\d{4})[T ,]{1,2}" + _CLOCK),
    re.compile(r"^\W{0,2}(?:[A-Za-z]{3} )?(?P<n>[A-Za-z]{3}) {1,2}(?P<d>\d{1,2}) " + _CLOCK + r"(?: (?P<y>\d{4}))?"),
)
_EPOCH = re.compile(r"^\W{0,2}(1[0-9]{9})(?:\d{3})?(?:\.\d+)?\W")


def logged_at(line: str) -> str | None:
    """The time that a log line starts with, or names in a field at its beginning, as ISO text."""
    start = line[:160]
    for rx in _TIMES:
        if m := rx.search(start):
            g = m.groupdict()
            month = int(g["m"]) if g.get("m") else _MONTHS.get((g.get("n") or "").lower(), 0)
            try:
                year = int(g["y"]) if g.get("y") else date.today().year
                when = datetime(year, month, int(g["d"]), int(g["H"]), int(g["M"]), int(g["S"] or 0))
            except ValueError:
                continue
            if not g.get("y") and when.date() > date.today():
                when = when.replace(year=year - 1)
            return when.isoformat(" ")
    if m := _EPOCH.match(start):
        return datetime.fromtimestamp(int(m[1]), UTC).replace(tzinfo=None).isoformat(" ")
    return None


def pieces(line: str) -> list[str]:
    """A long line in parts, cut at spaces so that no number is cut in two."""
    out = []
    while len(line) > PIECE:
        cut = line.rfind(" ", PIECE - 1000, PIECE)
        cut = cut if cut > 0 else PIECE
        out.append(line[:cut])
        line = line[cut:]
    return [*out, line]


def plain(text: str) -> str:
    """One line of text without signs that nobody sees."""
    kept = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in text if c not in "﻿\u200b")
    return " ".join(unicodedata.normalize("NFC", kept).split())
