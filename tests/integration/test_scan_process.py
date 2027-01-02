"""One scan, one process (scanproc.py; SPEC 4, C5; M8 and M9 of the review): the same result, a real Stop, and limits."""

import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
import safety_net
from helpers import as_user, member

import dpdp_guard
from dpdp_guard import childenv, report, scanproc

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def own_place(tmp_path, monkeypatch):
    """The folders of the scans of this test, so that we see what is left of them."""
    at = tmp_path / "places"
    at.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(at))
    yield at
    assert list(at.glob("dpdp-scan-*")) == []  # nothing is left of any scan


def in_order(x):
    """The same content in one order, without the times. The order of some lists changes with each start of Python, inside
    the app too: it comes from sets."""
    if isinstance(x, dict):
        gone = re.compile(r"(at|seconds|duration|started|finished|scanned_at|created_at|elapsed|took)\b.*")
        return {k: in_order(v) for k, v in x.items() if not gone.match(k)}
    if isinstance(x, list):
        return sorted((in_order(v) for v in x), key=lambda v: json.dumps(v, sort_keys=True))
    return x


# ---------------------------------------------------------------- the same result
@pytest.mark.parametrize("name", safety_net.FAST)
def test_the_result_is_the_same_as_inside_the_app(name, tmp_path, monkeypatch):
    from dpdp_guard import scenarios

    monkeypatch.setattr(scenarios, "ROWS", dict.fromkeys(scenarios.ROWS, 60))
    asked = {}
    real = report.run_scan
    monkeypatch.setattr(report, "run_scan", lambda **k: asked.update(k) or {})
    safety_net.scan(name, tmp_path / "x")
    monkeypatch.setattr(report, "run_scan", real)
    heard = {k: [] for k in ("progress", "detail", "outcome", "found", "locate")}
    calls = {k: (lambda *a, k=k: heard[k].append(a)) for k in heard}
    there = scanproc.run(threading.Event(), **asked, **calls)
    told = {k: list(v) for k, v in heard.items()}
    for v in heard.values():
        v.clear()
    here = json.loads(json.dumps(real(**asked, **calls), default=list))
    results = lambda r: {k: (c["outcome"], c["severity"]) for k, c in r["checks"].items()}  # noqa: E731
    assert results(there) == results(here) and len(here["checks"]) > 8
    if name.startswith("database"):  # it reads rows by chance, so the counts differ between any two scans
        of = lambda r: {(t["name"], c["name"]) for t in r["inventory"]["database"]["tables"] for c in t["columns"]}  # noqa: E731
        assert of(there) == of(here) and len(of(here)) > 5
    else:
        a, b = in_order(there), in_order(here)
        assert {k for k in {*a, *b} if a.get(k) != b.get(k)} == set()
    assert [a[0] for a in told["progress"]] == [a[0] for a in heard["progress"]]
    assert [list(a) for a in told["outcome"]] == [list(a) for a in heard["outcome"]]
    assert sorted(x[0]["rule_id"] for x in told["found"]) == sorted(x[0]["rule_id"] for x in heard["found"])


def test_an_upload_goes_through_the_pipe_and_never_to_the_disk(tmp_path, own_place, monkeypatch):
    """The names and the numbers are made up."""
    rows = "name,pan\n" + "\n".join(f"Person {i},ABCPK{1000 + i}F" for i in range(80))
    wrote = []
    real = scanproc._size
    monkeypatch.setattr(scanproc, "LOOK", 0)
    monkeypatch.setattr(
        scanproc, "_size", lambda f, n: wrote.extend(p.name for p in Path(f).rglob("*") if p.is_file()) or real(f, n)
    )
    r = scanproc.run(
        threading.Event(), files=([("list.csv", io.BytesIO(rows.encode()))], "upload: list.csv"), mode="standard"
    )
    assert r["meta"]["run_state"] == "complete" and "PAN" in json.dumps(r["inventory"])
    assert not [n for n in wrote if "list" in n]


# ---------------------------------------------------------------- what the process knows
def test_no_key_of_the_app_reaches_the_process(monkeypatch):
    seen = {}
    real = subprocess.Popen

    def popen(cmd, **kw):
        if "dpdp_guard.scanproc" in cmd:
            seen.update(kw["env"], cmd=" ".join(cmd))
        return real(cmd, **kw)

    for k in (
        "DPDP_SECRET_KEY",
        "DPDP_PASSWORD",
        "DPDP_OIDC_CLIENT_SECRET",
        "DPDP_SESSION_SECRET",
        "AWS_SECRET_ACCESS_KEY",
    ):
        monkeypatch.setenv(k, "a-made-up-secret")
    monkeypatch.setattr(scanproc.subprocess, "Popen", popen)
    scanproc.run(threading.Event(), repo_url="https://", token="made-up-token")
    assert seen and "a-made-up-secret" not in str(seen) and "made-up-token" not in str(seen)


def test_every_setting_of_a_scan_is_on_the_list():
    """A new setting that a scan reads must be added to SETTINGS, or it would count only inside the app."""
    used = set()
    src = Path(dpdp_guard.__file__).parent
    for f in [*src.glob("scanners/*.py"), src / "modes.py", src / "rulepack.py"]:
        used |= set(
            re.findall(r"""(?:environ(?:\.get\(|\[)|env\()\s*["'](DPDP_\w+)["']""", f.read_text(encoding="utf-8"))
        )
    assert len(used) > 10 and used - set(scanproc.SETTINGS) == set()
    assert not [k for k in scanproc.SETTINGS if re.search("SECRET|PASSWORD|TOKEN|KEY", k)]


# ---------------------------------------------------------------- Stop
def child(monkeypatch, code):
    """A made-up scan in the place of the real one."""
    real = subprocess.Popen

    def popen(cmd, **kw):
        if "dpdp_guard.scanproc" in cmd:
            cmd = [sys.executable, "-c", code]
        return real(cmd, **kw)

    monkeypatch.setattr(scanproc.subprocess, "Popen", popen)


BUSY = """
import subprocess, sys, time, json
kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(json.dumps(["progress", [str(kid.pid)]]), flush=True)
time.sleep(120)
"""


def alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] != "Z"
    except OSError:
        return False


@pytest.mark.parametrize("given", [{"repo_url": "https://github.com/example/x"}, {"site_url": "https://example.in"}])
def test_stop_ends_a_scan_of_code_or_a_website_with_all_it_started(given, monkeypatch):
    child(monkeypatch, BUSY)
    stop, kids = threading.Event(), []
    threading.Timer(1.5, stop.set).start()
    t = time.monotonic()
    with pytest.raises(scanproc.Ended, match="Stopped by you"):
        scanproc.run(stop, **given, progress=lambda m: kids.append(int(m)))
    assert time.monotonic() - t < 15 and kids
    if sys.platform == "linux":
        assert not alive(kids[0])


def test_a_database_finishes_its_table_and_says_what_is_missing(tmp_path):
    import sqlite3

    at = tmp_path / "many.db"
    with sqlite3.connect(at) as c:
        for i in range(150):
            c.execute(f"CREATE TABLE t{i} (id INTEGER, email TEXT)")
            c.executemany(f"INSERT INTO t{i} VALUES(?,?)", [(n, f"p{n}@example.in") for n in range(50)])
    stop = threading.Event()
    r = scanproc.run(
        stop,
        db_url=f"sqlite:///{at}",
        mode="standard",
        progress=lambda m: stop.set() if m == "Sampling columns" else None,
    )
    (said,) = r["meta"]["target_status"].values()
    assert r["meta"]["run_state"] == "partial" and "Stopped by user" in said["reason"]


def test_a_database_that_does_not_finish_is_ended(monkeypatch):
    child(monkeypatch, BUSY)
    monkeypatch.setattr(scanproc, "FINISH", 1)
    stop = threading.Event()
    with pytest.raises(scanproc.Ended):
        scanproc.run(stop, db_url="sqlite:///x.db", progress=lambda m: stop.set())


def test_a_waiting_scan_can_be_stopped(env, monkeypatch):
    import dpdp_guard.app as app_mod

    _, _, storage = env
    asha = member(storage, "asha", [])
    ran = []
    monkeypatch.setattr(app_mod, "run_scan", lambda *a, **k: ran.append(1))
    storage.create_scan("w1", "https://github.com/example/x", "", "X", initiated_by=asha["id"], scan_type="org")
    c = as_user(env, asha["id"])
    assert 'id="stopbtn"' in c.get("/scan/w1").text
    assert c.post("/scan/w1/stop").json() == {"stopping": True}
    app_mod._work("w1", "https://github.com/example/x", None, None)
    row = storage.get_scan("w1")
    assert not ran and row["status"] == "error" and row["error"] == scanproc.STOPPED
    assert "Scan stopped" in c.get("/scan/w1").text or c.get("/scan/w1/status").json()["phase"] == "Stopped"
    assert c.post("/scan/w1/stop").json() == {"stopping": False}


# ---------------------------------------------------------------- limits
@pytest.mark.skipif(sys.platform != "linux", reason="the app looks at the memory itself only on Linux")
def test_a_scan_that_needs_too_much_memory_is_ended(monkeypatch):
    child(monkeypatch, "import time; x = bytearray(400_000_000); time.sleep(60)")
    monkeypatch.setenv("DPDP_SCAN_MEMORY_MB", "200")
    with pytest.raises(scanproc.Ended, match="more than 200 MB of memory"):
        scanproc.run(threading.Event(), repo_url="x")


def test_a_scan_that_fills_the_disk_is_ended(monkeypatch):
    child(monkeypatch, "import os, time; f = open('big', 'wb'); f.truncate(300_000_000); f.close(); time.sleep(60)")
    monkeypatch.setenv("DPDP_SCAN_DISK_MB", "200")
    with pytest.raises(scanproc.Ended, match="more than 200 MB on the disk"):
        scanproc.run(threading.Event(), repo_url="x")


@pytest.mark.parametrize(
    "code", ["import os; os._exit(9)", "print('hello')", "print('[1, 2, 3]')", "print('{\"a\": 1}')"]
)
def test_a_process_that_breaks_gives_no_result(code, monkeypatch):
    child(monkeypatch, code)
    with pytest.raises(scanproc.Broke):
        scanproc.run(threading.Event(), repo_url="x")


def test_what_a_library_prints_does_not_disturb(tmp_path):
    """Some drivers print. Their words go elsewhere, and the result arrives."""
    code = "import dpdp_guard.report as r\nreal = r.run_scan\ndef f(**k):\n    print('noise' * 1000)\n    import os; os.system('echo noise')\n    return {'fine': 1}\nr.run_scan = f\nfrom dpdp_guard import scanproc\nscanproc.main()"
    with pytest.MonkeyPatch.context() as m:
        child(m, code)
        assert scanproc.run(threading.Event(), repo_url="x") == {"fine": 1}


def test_a_process_that_does_not_start_is_given_up(monkeypatch):
    """It must never keep the next scans waiting for ever."""
    child(monkeypatch, "import time; time.sleep(60)")
    monkeypatch.setattr(scanproc, "START", 1)
    t = time.monotonic()
    with pytest.raises(scanproc.Broke, match="did not start"):
        scanproc.run(threading.Event(), repo_url="x")
    assert time.monotonic() - t < 15


def test_what_a_scan_starts_does_not_get_the_pipe_of_the_app():
    """The process waits for "stop" on its input. A program that inherits this input waits too, and on Windows even a library
    that only looks at it: then the scan never ends."""
    code = "import subprocess, sys\nimport dpdp_guard.report as r\ndef f(**k):\n    kid = subprocess.run([sys.executable, '-c', 'import sys; print(len(sys.stdin.read()))'], stdout=subprocess.PIPE, timeout=30)\n    return {'read': kid.stdout.decode().strip()}\nr.run_scan = f\nfrom dpdp_guard import scanproc\nscanproc.main()"
    with pytest.MonkeyPatch.context() as m:
        child(m, code)
        assert scanproc.run(threading.Event(), repo_url="x") == {"read": "0"}


@pytest.mark.skipif(sys.platform != "linux", reason="looks into /proc")
def test_a_scan_does_not_outlive_the_app(tmp_path):
    """The app is killed in the middle of a scan."""
    code = "import subprocess, sys, threading\nfrom dpdp_guard import scanproc\nimport sqlite3\nscanproc.run(threading.Event(), site_url='http://10.255.255.1', detail=print, progress=lambda m: print('here', flush=True))"
    app = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env=childenv.python() | {"DPDP_ALLOW_PRIVATE": "1", "TMPDIR": str(tmp_path)} | {k: os.environ[k] for k in ("PLAYWRIGHT_BROWSERS_PATH",) if k in os.environ})  # fmt: skip
    app.stdout.readline()
    family = [p for p in scanproc._below(app.pid) if p != app.pid]
    assert family
    app.kill()
    app.wait(10)
    end = time.monotonic() + 15
    while any(map(alive, family)) and time.monotonic() < end:
        time.sleep(0.2)
    assert not [p for p in family if alive(p)]


def test_old_folders_are_cleared_and_others_are_not(own_place):
    old, new, other = own_place / "dpdp-scan-old", own_place / "dpdp-scan-new", own_place / "mine"
    for p in (old, new, other):
        p.mkdir()
        (p / "x").write_text("x")
    for p in (old, other):
        os.utime(p, (1, 1))
    scanproc.clear_old()
    assert not old.exists() and new.exists() and other.exists()
    scanproc._forget(str(new))
