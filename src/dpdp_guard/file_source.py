"""Files as a source in the app: which folders may be scanned, how much may be uploaded, and the files of an upload.

Two things can be scanned and nothing else: files that a person uploads, and the folders that the owner of this
installation wrote into DPDP_FILE_FOLDERS. The browser never sends a path, only the key of a folder on that list, and no
page shows one. A person or a number in the name of a file or a folder is masked (scanners/files.py, shown).

An upload lives in memory and is never written to a disk. It is gone when the scan ends, also after an error, when it is
refused, and when the scan does not start in time (jobs.py)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import threading

from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

FOLDER, UPLOAD = "files:///", "upload:///"  # how the row of a scan names what it read
MOST = 400_000_000  # bytes: more than this does not fit in the copy that a scan makes (scanners/files.py, ALL_BYTES)
ROOM = 400_000_000  # bytes of all uploads together that wait or are being read
UPLOAD_FILES = 500
UPLOAD_SECONDS = 1800
BESIDE = 1_000_000  # bytes of the other fields of the form and of the lines around each file

NOT_ON_LIST = "This folder is not on the list of folders that DPDP Guard may read."
CLOSED = "This folder cannot be opened now. Check that it exists and that the account of DPDP Guard may read it."


class Refused(Exception):
    """Files or a folder that cannot be scanned. The text is for the person and holds no name and no path."""

    def __init__(self, says: str, code: int = 400):
        super().__init__(says)
        self.code = code


# ---------------------------------------------------------------- the words for a scan of files
def is_files(label: str | None) -> bool:
    """True for the label of a scan that read files, not a database."""
    return (label or "").startswith((FOLDER, UPLOAD))


def is_upload(label: str | None) -> bool:
    return (label or "").startswith(UPLOAD)


def said(label: str | None) -> str:
    """The label as a person reads it: the name of the folder, or of the first uploaded file."""
    return (label or "").removeprefix(FOLDER).removeprefix(UPLOAD) if is_files(label) else label or ""


def upload_name(names: list[str]) -> str:
    """How an upload is called: its first file, with every person and number in the name masked."""
    from .scanners.files import shown

    if not names:
        return "uploaded files"
    first, more = shown(names[0].replace("\\", "/").rpartition("/")[2])[:80], len(names) - 1
    return first + (f" and {more} more file{'s' if more > 1 else ''}" if more else "")


# ---------------------------------------------------------------- the folders on the owner's list
def _listed() -> list[dict]:
    """[{id, name, path, open}] of the folders in DPDP_FILE_FOLDERS, in the order of the list. Several are divided as in
    PATH: by a colon, on Windows by a semicolon. A short path and a whole disk are never accepted."""
    from .scanners.files import shown

    out: list[dict] = []
    for given in os.environ.get("DPDP_FILE_FOLDERS", "").split(os.pathsep):
        given = os.path.expanduser(given.strip().strip('"'))
        path = os.path.realpath(given) if os.path.isabs(given) else ""
        if not path or os.path.dirname(path) == path:
            continue
        key = hashlib.sha256(os.path.normcase(path).encode("utf-8", "surrogateescape")).hexdigest()[:12]
        if key not in {f["id"] for f in out}:
            may = os.path.isdir(path) and os.access(path, os.R_OK | os.X_OK)
            out.append({"id": key, "path": path, "name": shown(os.path.basename(path)), "open": may})
    names = [f["name"].lower() for f in out]
    for f, name in zip(out, names, strict=True):
        if names.count(name) > 1:  # two alike: the folder above tells them apart
            f["name"] = shown(os.path.basename(os.path.dirname(f["path"]))) + "/" + f["name"]
    return out


def folders() -> list[dict]:
    """The folders on the owner's list that can be read now: [{id, name, path}]. The path stays on the server."""
    return [f for f in _listed() if f["open"]]


def folder(key: str | None) -> dict | None:
    """The folder with this key, when it is on the list and can be read now."""
    return next((f for f in folders() if f["id"] == key), None)


def open_folder(key: str | None) -> dict:
    """The folder with this key, ready to be read. Refused, in words, when it left the list or cannot be opened."""
    f = next((f for f in _listed() if f["id"] == key), None)
    if not f:
        raise Refused(NOT_ON_LIST, 409)
    if not f["open"]:
        raise Refused(CLOSED, 409)
    return f


# ---------------------------------------------------------------- the files of an upload
def upload_limit() -> int:
    """Bytes that one upload may hold: DPDP_MAX_UPLOAD_MB, 100 MB when it is not set, never more than a scan can hold."""
    try:
        mb = int(os.environ.get("DPDP_MAX_UPLOAD_MB", ""))
    except ValueError:
        mb = 0
    return min((mb if mb > 0 else 100) * 1_000_000, MOST)


def too_large() -> str:
    return f"These files are too large: up to {upload_limit() // 1_000_000} MB together. Choose fewer or smaller files."


_lock = threading.Lock()
_taken = 0


def room_taken() -> int:
    return _taken


def take_room(size: int) -> int:
    """Keep room in memory for an upload before it is read. Refused when other uploads need it."""
    global _taken
    with _lock:
        if _taken and _taken + size > ROOM:  # one upload alone always fits
            raise Refused("Other uploads are being checked just now. Try again in a few minutes.", 503)
        _taken += size
    return size


def _give_back(size: int):
    global _taken
    with _lock:
        _taken -= size


class Upload:
    """The files of one upload, in memory: [(name, file)]. close() forgets them, and may be called more than once."""

    def __init__(self, files: list, room: int):
        self.files, self._room = files, room
        self.name = upload_name([name for name, _ in files])
        self.queued = False  # the job closes it

    def close(self):
        files, self.files, room, self._room = self.files, [], self._room, 0
        for _, f in files:
            f.close()
        _give_back(room)


class _InMemory(MultiPartParser):
    """Starlette moves a file of more than 1 MB to the disk. Here it stays in memory: the limit is on the whole upload."""

    spool_max_size = max_file_size = 0  # 0: never move it (max_file_size is the older name)

    def close(self):
        for f in getattr(self, "_files_to_close_on_error", ()):
            f.close()


async def receive(request) -> tuple:
    """(the fields of the form, its Upload). The size is checked before anything is read and again while it arrives, so
    that a body which does not say its size, or says a wrong one, stops at the limit too."""
    limit = upload_limit()
    size = request.headers.get("content-length", "")
    size = int(size) if size.isdigit() else 0
    if size > limit + BESIDE:
        raise Refused(too_large(), 413)
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise Refused("The files did not arrive. Choose them again.")
    room = take_room(size or limit)

    async def counted():
        got = 0
        async for chunk in request.stream():
            got += len(chunk)
            if got > limit + BESIDE:
                raise Refused(too_large(), 413)
            yield chunk

    parser = _InMemory(request.headers, counted(), max_files=UPLOAD_FILES)
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            form = await parser.parse()
        files = []
        for name, f in form.multi_items():
            if name == "files" and getattr(f, "filename", ""):
                files.append(f)
            elif hasattr(f, "file"):  # a browser sends one part without a name when nobody chose a file
                f.file.close()
        if sum(f.size or 0 for f in files) > limit:
            raise Refused(too_large(), 413)
        return form, Upload([(f.filename, f.file) for f in files], room)
    except BaseException as e:
        parser.close()
        _give_back(room)
        if isinstance(e, MultiPartException):
            many = "Too many files" in str(getattr(e, "message", e))
            says = f"Up to {UPLOAD_FILES} files at once." if many else "The files did not arrive completely."
            raise Refused(says + " Choose the files again.") from None
        if isinstance(e, TimeoutError | ClientDisconnect):
            raise Refused("The upload took too long or was cut off. Choose the files again.") from None
        raise
