"""PDF and Word documents as a source: their text, with the place of every line ("page 3", "paragraph 12").

A document can be made to crash or to hang its reader. So each one is read by a process of its own:
`python -m dpdp_guard.scanners.documents pdf`, with the file on stdin and the lines on stdout. It has a limit of time,
memory, pages and text, gets no secret of the app, and works the same on Windows. Nothing is written to a disk.

Never done: macros, links to the outside, files inside the file, pictures. What was not read is said."""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from .. import rulepack
from .xlsx_reader import BROKEN, PARTS, PASSWORD, TOO_LARGE, Book, Unreadable, _parts

FILE_BYTES = 50_000_000
PAGES = 500
CHARS = 5_000_000  # of the text of one document
LINE = 20_000
UNPACKED = 200_000_000
SECONDS = 60.0
MEMORY = 1_500_000_000
WORKER = ["-m", "dpdp_guard.scanners.documents"]  # after sys.executable; tests replace it to break the reader

UNUSUAL = "it is not a usual Word file"
NO_TEXT = "it holds no text, so it may be a scanned picture"
SLOW = "it took too long to read"
HEAVY = "it needs too much memory"
FAILED = "the reader stopped"
_KNOWN = {BROKEN, PASSWORD, TOO_LARGE, UNUSUAL, NO_TEXT, HEAVY}
WORD = "docx docm dotx dotm".split()


# ---------------------------------------------------------------- in the app
def read(stream: BinaryIO, size: int, kind: str, tick: Callable[[], None] = lambda: None, seconds: float = 0) -> dict:
    """{"lines": [(place, text)], "missed": [what was not read], "notes": [...]}. kind: pdf or word.

    Raises Unreadable with the reason. tick is called while it waits, and may raise to stop."""
    if size > FILE_BYTES:
        raise Unreadable(f"it is larger than {FILE_BYTES // 1_000_000} MB")
    proc = subprocess.Popen(
        [sys.executable, *WORKER, kind],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=_environment(),
    )
    out: list[bytes] = []

    def talk():
        try:
            out.append(proc.communicate(stream.read(FILE_BYTES + 1))[0])
        except (OSError, ValueError):
            pass

    worker = threading.Thread(target=talk, daemon=True)
    worker.start()
    left = seconds or SECONDS
    try:
        while worker.is_alive() and left > 0:
            worker.join(0.1)
            left -= 0.1
            tick()
        slow = worker.is_alive()
    finally:
        if proc.poll() is None:
            proc.kill()
        worker.join(5)
    if slow:
        raise Unreadable(SLOW)
    try:
        told = json.loads(out[0])
        why = told.get("why")
    except (IndexError, ValueError, AttributeError):
        raise Unreadable(FAILED) from None
    if why:
        raise Unreadable(why if why in _KNOWN else FAILED)
    return told


def _environment() -> dict[str, str]:
    """What Python needs to start, and nothing else: no key of the app, no password of a mail server."""
    keep = "PATH PYTHONHOME SYSTEMROOT SYSTEMDRIVE WINDIR TEMP TMP TMPDIR LANG LC_ALL VIRTUAL_ENV HOME".split()
    keep += "USERPROFILE APPDATA LOCALAPPDATA PYTHONUSERBASE".split()  # where pip puts packages without admin rights
    here = str(Path(__file__).resolve().parents[2])  # this running copy of the app first, never another installed one
    path = [here, *(x for x in os.environ.get("PYTHONPATH", "").split(os.pathsep) if x and x != here)]
    mine = {k: v for k, v in os.environ.items() if k.upper() in keep}
    return mine | {"PYTHONPATH": os.pathsep.join(path), "PYTHONUTF8": "1"}


# ---------------------------------------------------------------- a privacy notice in a file
# The checks of a website that read the notice alone. The others need a page, a form or a browser.
NOTICE_RULES = (
    *(f"WEB-NOT-{n:03}" for n in (2, 3, 4, 5, 7, 8, 9, 10, 11, 14)),
    *("WEB-DPO-001", "WEB-GRV-001", "WEB-DPR-004", "WEB-CON-009", "WEB-CON-010"),
)
PUBLISHED = ("WEB-DPO-001",)  # section 8(9): the contact must be published. A file shows only that it was written
NOT_PUBLISHED = {
    "outcome": "Needs Review",
    "reason": "in_a_file",
    "confidence": "Medium",
    "observed": "The document names a contact. A file does not show that it is published where people see it",
}
_MENTION = re.compile(r"\b(read|agree|accept|see|refer|according|consent to|per|under|visit|available)\b", re.I)


def is_notice(stem: str, lines: list[str]) -> bool:
    """True when the name of the file or one of its first lines says that it is a privacy notice. A form that only
    mentions one is none."""
    words = rulepack.load()["website_v1"]
    if sum(map(len, lines)) < 200:
        return False
    if any(k in re.sub(r"[-_.]+", " ", stem).lower() for k in words["notice_heading"]):
        return True
    heads = [x.lower() for x in lines[:15] if len(x) <= 90 and not _MENTION.search(x)]
    return any(k in x for x in heads for k in words["notice_heading"])


def notice_result(notices: list[tuple[str, str]]) -> dict:
    """The checks of a notice, for [(name of the file, its text)], in the form that the engine reads for a website. Each
    notice is judged alone: what one says never fills a gap in another."""
    from . import website_rules

    rp = rulepack.load()
    rules: dict[str, dict] = {rid: {"instances": []} for rid in NOTICE_RULES if rid in rp["rules"]}
    pages = []
    for name, text in notices:
        plain = sum(c.isascii() for c in text[:2000]) / max(1, len(text[:2000])) > 0.9
        page = {"url": name, "path": name, "ok": True, "text": text, "kind": "notice", "forms": [], "links": []}
        doc = {"url": name, "kind": "linked", "inspected": True, "text": text, "lang": "en" if plain else ""}
        seen = {"start": {"ok": True, "url": name}, "pages": [page], "notice_docs": [doc]}
        got = website_rules.evaluate(seen | {"scope": {}, "banner": {}, "journeys": {}})["rules"]
        for rid, r in rules.items():
            r["instances"] += [
                i
                | {"observed": i["observed"].replace("the 1 page(s) of this site", "any page of this document")}
                | (NOT_PUBLISHED if rid in PUBLISHED and i["outcome"] == "Passed" else {})
                for i in got[rid]["instances"]
            ]
        pages.append({"url": name, "path": name, "ok": True, "kind": "notice"})
    for r in rules.values():
        r["summary"] = website_rules.summarise(r["instances"])
    result = {
        "rules": rules,
        "reviews": [i for r in rules.values() for i in r["instances"] if i["outcome"] == "Needs Review"],
        "rule_counts": {o: sum(r["summary"]["outcome"] == o for r in rules.values()) for o in website_rules.OUTCOMES},
    }
    signals, skipped = website_rules.to_engine(result, {})
    section = {
        "schema": "website-v1",
        "run_state": "Completed",
        "run_reason": "",
        "versions": {"rulepack": rp["version"], "dictionary": rp["website_v1"]["version"]},
        "from_files": True,
        "observations": {"pages": pages, "notice_docs": [], "scope": {}, "journeys": {}},
        **result,
    }
    return {"signals": signals, "skipped": skipped, "website": section}


# ---------------------------------------------------------------- in the process of its own
class _Text:
    """The lines, up to the limit."""

    def __init__(self):
        self.lines: list[tuple[str, str]] = []
        self.missed: list[str] = []
        self.notes: list[str] = []
        self.size, self.full = 0, False

    def add(self, place: str, text: str):
        for line in text.splitlines():
            line = " ".join(line.split())
            for i in range(0, len(line), LINE):
                if self.size >= CHARS:
                    self.full = True
                    return
                self.size += len(line[i : i + LINE])
                self.lines.append((place, line[i : i + LINE]))

    def told(self) -> dict:
        if not self.lines:
            return {"why": NO_TEXT}
        if self.full:
            self.missed.append(f"Only the first {CHARS:,} characters were read")
        return {"lines": self.lines, "missed": self.missed, "notes": self.notes}


def _pages(numbers: list[int]) -> str:
    some = ", ".join(f"{n:,}" for n in numbers[:5]) + (f" and {len(numbers) - 5:,} more" if len(numbers) > 5 else "")
    return f"{'Page' if len(numbers) == 1 else 'Pages'} {some}"


def pdf(data: bytes) -> dict:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    out, empty, broken, pictures = _Text(), [], [], False
    asked: set[str] = set()  # the fields of a form that were read with their page
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not _opens(reader):
            return {"why": PASSWORD}
        total = len(reader.pages)
        names = reader.root_object.get("/Names")
        attached = bool(names and "/EmbeddedFiles" in names.get_object())
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        return {"why": BROKEN}
    for n in range(1, min(total, PAGES) + 1):
        try:
            page = reader.pages[n - 1]
            text, filled = page.extract_text() or "", [*_filled(page, asked), *_comments(page)]
            pictures = pictures or _has_pictures(page)
        except MemoryError:
            raise
        except Exception:  # one damaged page never hides the others, and it is said
            broken.append(n)
            continue
        if not text.strip() and not filled:
            empty.append(n)
        out.add(f"page {n:,}", text)
        for line in filled:
            out.add(f"page {n:,}", line)
        if out.full:
            break
    if not out.full:
        try:
            for line in _unplaced(reader, asked):
                out.add("the form", line)
        except MemoryError:
            raise
        except Exception:
            out.missed.append("The answers of its form could not be read")
    if broken and not out.lines:
        return {"why": BROKEN}
    if broken:
        out.missed.append(f"{_pages(broken)} could not be read")
    if empty and out.lines:
        out.missed.append(f"{_pages(empty)} {'has' if len(empty) == 1 else 'have'} no text: may be a picture")
    if total > PAGES:
        out.missed.append(f"Only the first {PAGES:,} of {total:,} pages were read")
    if pictures and len(empty) < min(total, PAGES):
        out.missed.append("It holds pictures (not read)")
    if attached:
        out.missed.append("It holds attached files (not read)")
    return out.told()


def _of(thing, key: str):
    """One entry of a dictionary of the file, also when it only points to another place in it. None when there is none."""
    value = thing.get(key)
    return value.get_object() if hasattr(value, "get_object") else value


def _has_pictures(page) -> bool:
    things = _of(_of(page, "/Resources") or {}, "/XObject") or {}
    return any((_of(things, k) or {}).get("/Subtype") == "/Image" for k in things)


def _opens(reader) -> bool:
    """Many files only forbid printing or changes: every viewer opens them without a question, so they are read."""
    try:
        return bool(reader.decrypt(""))
    except Exception:  # a kind of lock that this reader does not know
        return False


def _comments(page) -> list[str]:
    """What somebody wrote on a page as a note."""
    notes = [a.get_object() for a in _of(page, "/Annots") or []]
    return [x for a in notes if a.get("/Subtype") != "/Widget" and isinstance(x := _of(a, "/Contents"), str)]


def _unplaced(reader, asked: set[str]) -> list[str]:
    """The answers of a form whose fields stand on no page: a viewer may not show them, but they are in the file."""
    from . import mongo

    out = []
    for name, f in (reader.get_fields() or {}).items():
        value = f.get("/V")
        known = name in asked or name.rpartition(".")[2] in asked
        hidden = int(f.get("/Ff") or 0) & (1 << 13) or mongo._is_secret(name)
        if not known and not hidden and isinstance(value, str) and value and not value.startswith("/"):
            out.append(f"{name}: {value}")
    return out


def _filled(page, asked: set[str]) -> list[str]:
    """The answers in the fields of a form: they are no part of the text of the page."""
    from . import mongo

    out = []
    for a in _of(page, "/Annots") or []:
        a = a.get_object()
        if a.get("/Subtype") != "/Widget":
            continue
        up = _of(a, "/Parent") or {}
        name, value = str(_of(a, "/T") or _of(up, "/T") or ""), _of(a, "/V") or _of(up, "/V")
        asked.add(name)
        flags = int(_of(a, "/Ff") or _of(up, "/Ff") or 0)
        if not isinstance(value, str) or value.startswith("/") or flags & (1 << 13) or mongo._is_secret(name):
            continue  # empty, a box that is ticked, or a password: never copied
        out.append(f"{name}: {value}")
    return out


class _Word(Book):
    """The parts of a Word file, read with the limits of the Excel reader."""

    most = UNPACKED

    def __init__(self, data: bytes):
        stream = io.BytesIO(data)
        self.tick, self.unpacked = lambda: None, 0
        if _parts(stream) > PARTS:
            raise Unreadable(UNUSUAL)
        try:
            self.zip = zipfile.ZipFile(stream)
        except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
            raise Unreadable(BROKEN) from None
        self.parts = {i.filename.replace("\\", "/").lstrip("/").lower(): i for i in self.zip.infolist()}
        if any(i.flag_bits & 1 for i in self.zip.infolist()):
            raise Unreadable(PASSWORD)
        if "word/document.xml" not in self.parts:
            raise Unreadable(UNUSUAL)

    def text(self, part: str, out: _Text, called: str = ""):
        """Every paragraph with text; a row of a table is one line. A paragraph inside another (a text box) is its own."""
        open_: list[list[str]] = []  # the paragraphs that are open, the innermost last
        tables: list[dict] = []  # the tables that are open
        n, count, skip = 0, 0, 0

        def start(tag, _):
            nonlocal skip, count
            tag = tag.rpartition(":")[2]
            if tag == "Fallback" or skip:  # the same text box once more, for older programs
                skip += 1
            elif tag == "p":
                open_.append([])
            elif tag == "tbl":
                count += 1
                tables.append({"no": count, "row": 0, "cells": []})
            elif tag == "tr" and tables:
                tables[-1]["row"] += 1
                tables[-1]["cells"] = []
            elif tag in ("t", "delText"):
                writing.append(tag)
            elif tag in ("tab", "ptab") and open_:
                open_[-1].append(" ")
            elif tag in ("br", "cr") and open_:
                open_[-1].append("\n")

        def end(tag):
            nonlocal skip, n
            tag = tag.rpartition(":")[2]
            if skip:
                skip -= 1
            elif tag in ("t", "delText") and writing:
                writing.pop()
            elif tag == "p" and open_:
                text = "".join(open_.pop())
                if not text.strip():
                    return
                if tables:
                    tables[-1]["cells"].append(" ".join(text.split()))
                else:
                    n += 1
                    out.add(called or f"paragraph {n:,}", text)
            elif tag == "tr" and tables:
                t = tables[-1]
                if t["cells"]:
                    out.add(called or f"table {t['no']:,}, row {t['row']:,}", " | ".join(t["cells"]))
                t["cells"] = []
            elif tag == "tbl" and tables:
                tables.pop()

        def data(text):
            if writing and open_ and not skip:
                open_[-1].append(text)

        writing: list[str] = []
        for _ in self._parse(part, start, end, data):
            if out.full:
                break


def word(data: bytes) -> dict:
    out = _Text()
    try:
        file = _Word(data)
        file.text("word/document.xml", out)
        for part in sorted(file.parts):
            for name, called in (
                ("header", "the header"),
                ("footer", "the footer"),
                ("footnotes", "a note"),
                ("endnotes", "a note"),
                ("comments", "a comment"),
            ):
                rest = part.removeprefix(f"word/{name}")
                if rest != part and rest.endswith(".xml") and rest[:-4].isdigit() | (rest == ".xml"):
                    file.text(part, out, called)
    except Unreadable as e:
        return {"why": UNUSUAL if "usual" in str(e) else str(e)}
    if any(p.startswith("word/embeddings/") for p in file.parts):
        out.missed.append("It holds other files (not read)")
    if any(p.startswith("word/media/") for p in file.parts):
        out.missed.append("It holds pictures (not read)")
    if file.macros:
        out.notes.append("Macros were not run")
    return out.told()


def _limit_memory(most: int = MEMORY) -> None:
    """The system ends this process, or refuses it more memory, when it needs more than this."""
    if sys.platform == "win32":
        _limit_on_windows(most)
        return
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (most, most))
    except (ValueError, OSError):  # macOS knows no such limit: the limits of time, size and text still count
        pass


def _limit_on_windows(most: int) -> None:
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Limits(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    limits = Limits()
    limits.Basic.LimitFlags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limits.ProcessMemoryLimit = most
    job = k.CreateJobObjectW(None, None)
    k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    k.AssignProcessToJobObject(job, k.GetCurrentProcess())


def main() -> None:
    _limit_memory()
    try:
        told = {"pdf": pdf, "word": word}[sys.argv[1]](sys.stdin.buffer.read())
    except MemoryError:
        told = {"why": HEAVY}
    except Exception:  # its words may hold a piece of the text: only that it failed is said
        told = {"why": BROKEN}
    sys.stdout.buffer.write(json.dumps(told).encode())


if __name__ == "__main__":
    main()
