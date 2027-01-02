"""One scan, one process of its own.

What a scan reads comes from other people: pages, code, files. So it runs beside the app and not inside it. The process gets
what it needs for this one scan through a pipe, never as an argument or a setting, and it does not get the keys of the app.
The app can end it at any time, with everything it started. It has a limit of memory and of disk, and its folder is deleted
when it ends. DPDP_SCAN_PROCESS=0 runs the scan inside the app, as before."""

from __future__ import annotations

import base64
import contextlib
import json
import os
import queue
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import childenv

FINISH = 60.0  # seconds: a database or a folder may finish what it reads, and its result says what is missing
START = 180.0  # seconds until the process must say that it has started. A slow disk and a virus scanner need some time
LOOK = 1.0  # seconds between two looks at memory and disk
# Settings of a scan. No secret is among them; test_scan_process.py compares the list with the code.
SETTINGS = """DPDP_ALLOW_PRIVATE DPDP_BROWSER_SANDBOX DPDP_CHROMIUM_ARGS DPDP_DB_MAX_TABLES DPDP_DB_SAMPLE_ROWS
DPDP_DB_TIME_BUDGET DPDP_DEMO_PORT DPDP_DEMO_SITE DPDP_MAX_PAGES DPDP_MAX_REPO_MB DPDP_READ_ALONE DPDP_REPO_WORKERS
DPDP_RULEPACK DPDP_WEB_OBSERVE_MS DPDP_WEB_PAGE_CAP DPDP_WEB_PAGE_TIMEOUT DPDP_WEB_TIME_BUDGET
CHROMIUM_PATH PLAYWRIGHT_BROWSERS_PATH
ORACLE_HOME TNS_ADMIN NLS_LANG ODBCINI ODBCSYSINI PGSSLROOTCERT KRB5_CONFIG KRB5CCNAME""".split()
CALLS = ("progress", "detail", "outcome", "found", "locate", "picture")  # what run_scan tells while it works


class Ended(Exception):
    """The scan was ended and has no result. The text is for the person."""


class Broke(Exception):
    """The scan failed. kind: the name of the fault, never its words, which may hold a piece of what was read."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


STOPPED = "Stopped by you. Nothing of this scan was kept."


def wanted() -> bool:
    return os.environ.get("DPDP_SCAN_PROCESS", "1") != "0"


def _mb(name: str, usual: int) -> int:
    try:
        return max(200, int(os.environ.get(name, usual))) * 1_000_000
    except ValueError:
        return usual * 1_000_000


# ---------------------------------------------------------------- in the app
def run(stop: threading.Event, **given: Any) -> dict:
    """report.run_scan(**given) in a process of its own. Raises Ended or Broke."""
    if stop.is_set():
        raise Ended(STOPPED)
    tell = {k: given.pop(k, None) for k in CALLS}
    files = given.get("files")
    parts: list = []
    if files and not isinstance(files[0], (str, Path)):  # an upload: it goes through the pipe and never to the disk
        parts = list(files[0])
        given["files"] = [None, files[1]]
    elif files:
        given["files"] = [str(files[0]), files[1]]
    may_finish = bool(given.get("db_url") or files) and not (given.get("repo_url") or given.get("site_url"))
    folder = tempfile.mkdtemp(prefix="dpdp-scan-")
    os.chmod(folder, 0o700)
    env = childenv.plain(network=True) | childenv.python()
    env |= {k: os.environ[k] for k in SETTINGS if k in os.environ}
    env |= dict.fromkeys(("TMPDIR", "TEMP", "TMP"), folder)
    group: dict = {"start_new_session": True} if os.name != "nt" else {"creationflags": 0x08000200}  # no window
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "dpdp_guard.scanproc"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            cwd=folder,
            **group,
        )
        try:
            return _talk(proc, stop, tell, given, parts, may_finish, folder)
        finally:
            _end(proc)
    finally:
        _forget(folder)


def _talk(proc, stop, tell, given, parts, may_finish, folder) -> dict:
    said: queue.Queue = queue.Queue()
    threading.Thread(target=_send, args=(proc, tell, given, parts), daemon=True).start()
    threading.Thread(target=_hear, args=(proc, said), daemon=True).start()
    asked_at, looked, room = 0.0, time.monotonic(), _mb("DPDP_SCAN_DISK_MB", 2000)
    began, started = looked, False
    memory = _mb("DPDP_SCAN_MEMORY_MB", 4000)
    while True:
        try:
            line = said.get(timeout=0.25)
        except queue.Empty:
            line = None
        if line == b"":
            raise Broke("the process ended")
        if line:
            what, body = _understood(line)
            started = True
            if what == "report":
                return body
            if what == "broke":
                raise Broke(str(body)[:60])
            if what in CALLS and tell.get(what):
                tell[what](*(_picture(body) if what == "picture" else body))
        now = time.monotonic()
        if not started and now - began > START:
            raise Broke("the process did not start")
        if stop.is_set():
            if not may_finish or (asked_at and now - asked_at > FINISH):
                raise Ended(STOPPED)
            if not asked_at:
                asked_at = now
                with contextlib.suppress(OSError, ValueError):
                    proc.stdin.write(b"stop\n")
                    proc.stdin.flush()
        if now - looked > LOOK:
            looked = now
            if _memory(proc.pid) > memory:
                raise Ended(
                    f"Ended: this scan needed more than {memory // 1_000_000} MB of memory. Choose fewer files or tables, or "
                    "raise DPDP_SCAN_MEMORY_MB on the server."
                )
            if _size(folder, room) > room:
                raise Ended(
                    f"Ended: this scan needed more than {room // 1_000_000} MB on the disk. Scan a part of it, or raise "
                    "DPDP_SCAN_DISK_MB on the server."
                )


def _understood(line: bytes) -> tuple[str, Any]:
    try:
        what, body = json.loads(line)
        return str(what), body
    except (ValueError, TypeError):
        raise Broke("an answer that is not understood") from None


def _picture(body: list) -> list:
    return [{**body[0], "jpeg": base64.b64decode(body[0]["jpeg"])}]


def _send(proc, tell: dict, given: dict, parts: list) -> None:
    sizes, data = [], []
    for name, f in parts:
        f.seek(0)
        b = f.read()
        sizes.append([name, len(b)])
        data.append(b)
    head = {"given": given, "tell": [k for k, v in tell.items() if v], "parts": sizes}
    text = json.dumps(head, default=list).encode()
    with contextlib.suppress(OSError, ValueError):  # it ended already: _hear says so
        proc.stdin.write(struct.pack(">Q", len(text)) + text)
        for b in data:
            proc.stdin.write(b)
        proc.stdin.flush()


def _hear(proc, said: queue.Queue) -> None:
    with contextlib.suppress(OSError, ValueError):
        for line in proc.stdout:
            said.put(line)
    said.put(b"")
    with contextlib.suppress(OSError, ValueError):  # only here: another thread would wait for the end of this reading
        proc.stdout.close()


def _below(pid: int) -> dict[int, int]:
    """{process: bytes of its own memory} for a process and everything it started. Linux only; else {}."""
    parent, size, page = {}, {}, os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    try:
        ids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        return {}
    for n in ids:
        try:
            stat = Path(f"/proc/{n}/stat").read_text(errors="replace").rpartition(")")[2].split()
            used = Path(f"/proc/{n}/statm").read_text().split()
        except (OSError, ValueError):
            continue
        parent[n], size[n] = int(stat[1]), (int(used[1]) - int(used[2])) * page  # without what it shares with others
    out, more = {}, [pid]
    while more:
        n = more.pop()
        if n in size and n not in out:
            out[n] = size[n]
            more += [c for c, p in parent.items() if p == n]
    return out


def _runs(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text(errors="replace").rpartition(")")[2].split()[0] != "Z"
    except OSError:
        return False


def _memory(pid: int) -> int:
    return sum(_below(pid).values())  # on Windows the system itself keeps the limit (limit_job)


def _size(folder: str, enough: int) -> int:
    total = 0
    for at, _, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(at, name)).st_size
        if total > enough:
            break
    return total


def _end(proc) -> None:
    """The process and everything it started: Git, the readers, the browser."""
    if os.name == "nt":  # its job ends everything in it; taskkill is for the moment before the job was there
        if proc.poll() is None:
            kill = ["taskkill", "/T", "/F", "/PID", str(proc.pid)]
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                subprocess.run(kill, capture_output=True, timeout=20, env=childenv.plain())
    else:
        family = [*_below(proc.pid)]
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        for pid in family:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
        end = time.monotonic() + 5  # they are ended, and not only told to end: the folder is deleted next
        while any(p != proc.pid and _runs(p) for p in family) and time.monotonic() < end:
            time.sleep(0.02)
    with contextlib.suppress(OSError):
        proc.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(20)
    with contextlib.suppress(OSError, ValueError):
        proc.stdin.close()


def _forget(folder: str) -> None:
    def again(do: Callable, path: str, _):  # Git makes its files read-only, and Windows then refuses to delete them
        with contextlib.suppress(OSError):
            os.chmod(path, 0o700)
            do(path)

    for _ in range(5):
        shutil.rmtree(folder, onerror=again)
        if not os.path.exists(folder):
            return
        time.sleep(0.3)


def clear_old(hours: float = 24) -> None:
    """Folders of scans that the server did not finish, for example after a power cut."""
    for p in Path(tempfile.gettempdir()).glob("dpdp-scan-*"):
        with contextlib.suppress(OSError):
            if p.is_dir() and not p.is_symlink() and time.time() - p.stat().st_mtime > hours * 3600:
                _forget(str(p))


# ---------------------------------------------------------------- in the process of the scan
def _own_pipe():
    """The pipe from the app, for this process alone. What we load or start finds an empty input instead. On Windows that is
    more than tidy: a library or a program that looks at an input on which another thread waits, waits with it for ever."""
    mine = os.fdopen(os.dup(0), "rb")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    return mine


def main() -> None:
    told = os.fdopen(os.dup(1), "wb", buffering=0)  # the pipe to the app. Whatever a library prints goes elsewhere
    os.dup2(2, 1)
    lock = threading.Lock()

    def say(what: str, body: Any) -> None:
        line = json.dumps([what, body], default=list).encode() + b"\n"
        with lock:
            told.write(line)

    read = _own_pipe()
    head = json.loads(read.read(struct.unpack(">Q", read.read(8))[0]))
    given, stop = head["given"], threading.Event()
    if head["parts"]:
        import io

        given["files"][0] = [(name, io.BytesIO(read.read(size))) for name, size in head["parts"]]
    if given.get("files"):
        given["files"] = tuple(given["files"])
    for k in ("left_out",):
        if given.get(k) is not None:
            given[k] = set(given[k])

    def wait() -> None:
        for line in read:
            if line.strip() == b"stop":
                stop.set()
        os._exit(3)  # the app is gone: nobody waits for this scan any more

    threading.Thread(target=wait, daemon=True).start()
    from .scanners.documents import limit_job

    limit_job(_mb("DPDP_SCAN_MEMORY_MB", 4000))
    calls: dict[str, Callable] = {k: (lambda *a, k=k: say(k, a)) for k in head["tell"] if k != "picture"}
    if "picture" in head["tell"]:
        calls["picture"] = lambda p: say("picture", [{**p, "jpeg": base64.b64encode(p["jpeg"]).decode()}])
    try:
        from .report import run_scan
        from .scanners.repo import read_alone

        say("started", None)
        with read_alone():
            say("report", run_scan(**given, **calls, stop=stop))
    except Exception as e:
        say("broke", type(e).__name__)
    told.close()
    os._exit(0)  # no thread of a library may hold it


if __name__ == "__main__":
    main()
