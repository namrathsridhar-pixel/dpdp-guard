"""The first start with an empty database, with many requests at the same moment: no request meets a missing table."""

import subprocess
import sys

STORM = """
import os, sys, threading
from pathlib import Path
from dpdp_guard import storage
errors = []
for n in range(20):
    storage._db, storage.DB_PATH = None, Path(sys.argv[1]) / f"{n}.db"
    go = threading.Barrier(16)
    def ask():
        go.wait()
        try:
            storage.audit_log(1); storage.due_sources()
        except Exception as e:
            errors.append(type(e).__name__ + ": " + str(e))
    ts = [threading.Thread(target=ask) for _ in range(16)]
    [t.start() for t in ts]; [t.join() for t in ts]
print(len(errors), sorted(set(errors))[:3])
"""


def test_many_requests_on_an_empty_database(tmp_path):
    r = subprocess.run([sys.executable, "-c", STORM, str(tmp_path)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
    assert r.stdout.split()[0] == "0", r.stdout


MOMENT = """
import sqlite3, sys, threading
from pathlib import Path
from dpdp_guard import storage

class Slow(sqlite3.Connection):  # holds the first request at the moment before the tables are made
    here, go = threading.Event(), threading.Event()
    def executescript(self, sql):
        Slow.here.set(); Slow.go.wait(10)
        return super().executescript(sql)

def conn():
    c = sqlite3.connect(storage.DB_PATH, check_same_thread=False, factory=Slow)
    c.row_factory = sqlite3.Row
    return c

said = []
def ask(fn):
    try:
        fn(); said.append("ok")
    except Exception as e:
        said.append(type(e).__name__ + ": " + str(e))

storage.DB_PATH, storage._db, storage._conn = Path(sys.argv[1]) / "a.db", None, conn
first = threading.Thread(target=ask, args=(storage.db,)); first.start(); Slow.here.wait(10)
second = threading.Thread(target=ask, args=(storage.due_sources,)); second.start(); second.join(1)
Slow.go.set(); first.join(); second.join()
print(said)
"""


def test_a_second_request_waits_until_the_tables_exist(tmp_path):
    r = subprocess.run([sys.executable, "-c", MOMENT, str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    assert r.stdout.strip() == "['ok', 'ok']", r.stdout


READY = STORM.replace("    go = threading.Barrier(16)", "    storage.db()\n    go = threading.Barrier(16)").replace(
    "storage.audit_log(1); storage.due_sources()",
    "[(storage.audit_log(1), storage.due_sources(), storage.products(), storage.policy_get()) for _ in range(5)]",
)


def test_many_requests_on_a_ready_database(tmp_path):
    assert READY.count("storage.db()") == 1 and "storage.policy_get()" in READY
    r = subprocess.run([sys.executable, "-c", READY, str(tmp_path)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
    assert r.stdout.split()[0] == "0", r.stdout


def test_the_shared_connection_is_only_used_with_its_lock():
    """One connection serves every request, so each use needs the lock, and nobody asks for the lock while holding it."""
    import ast
    from pathlib import Path

    from dpdp_guard import storage

    held = {
        "_grants",
        "_with_roles",
        "_active_admins",
        "_set_roles",
        "_lasting_admins",
    }  # called only by functions that hold the lock
    opens = {"db", "create_scan"}  # create_scan only opens the database before it writes
    tree = ast.parse(Path(storage.__file__).read_text(encoding="utf-8"))
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef)]
    calls = lambda node: [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    locks = lambda f: [
        w
        for w in ast.walk(f)
        if isinstance(w, ast.With) and any(ast.unparse(i.context_expr) == "_lock" for i in w.items)
    ]
    takes = {f.name for f in functions if locks(f)}
    while more := {f.name for f in functions if any(c.func.id in takes for c in calls(f))} - takes:
        takes |= more
    for f in functions:
        inside = {id(c) for w in locks(f) for c in calls(w)}
        for c in calls(f):
            if c.func.id in {"db", *held} and f.name not in held | opens:
                assert id(c) in inside, f"{f.name} uses {c.func.id}() without the lock"
            if id(c) in inside:
                assert c.func.id not in takes, f"{f.name} calls {c.func.id}() while it holds the lock"
