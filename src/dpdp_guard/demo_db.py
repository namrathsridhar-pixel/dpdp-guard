"""A demo database at the press of a button: a private PostgreSQL server filled with the fictional Academy data.

The server belongs to the demo alone. It lives in the demo folder next to the app's own data, listens on this computer
only, on a port of its own, and is stopped when the app stops. A PostgreSQL server somebody already runs is never
started, stopped, read or changed. Only the programs of an installed PostgreSQL are used (initdb and pg_ctl).

A demo must not fail in front of an audience: when PostgreSQL is not installed or will not start, the same data is
scanned from a database file instead, and the page says so. Demo mode only.
"""

from __future__ import annotations

import atexit
import glob
import io
import json
import logging
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

from . import childenv, scenarios

log = logging.getLogger("dpdp_guard")
READER = "academy_reader"
FIRST_PORT = 55433  # 55432 is where people run their own server
NAMES = {"negative": "Academy demo database (with problems)", "positive": "Academy demo database (well protected)"}
HOST_NOTE = "Demo database on this computer"
DATABASES = {"negative": "academy_with_problems", "positive": "academy_protected"}
_lock = threading.Lock()
_state: dict = {"state": "idle"}
_started: list[Path] = []  # servers started by this process, to stop with it


def state() -> dict:
    """What the page shows while the database is prepared: never a password."""
    return dict(_state)


def _say(step: str):
    _state.update(state="working", step=step)


def start(scenario: str, actor: str, org_id: str = "default", records: bool = True) -> dict:
    """Prepare one scenario in the background. A second press while it is being prepared changes nothing."""
    if scenario not in scenarios.SCENARIOS:
        raise ValueError(scenario)
    with _lock:
        if _state.get("state") == "working":
            return state()
        _state.clear()
        _state.update(state="working", scenario=scenario, step="Preparing the fictional data")
    threading.Thread(target=_run, args=(scenario, actor, org_id, records), daemon=True).start()
    return state()


def _run(scenario, actor, org_id, records):
    try:
        done = prepare(scenario, actor, org_id, records)
        _state.clear()
        _state.update(state="ready", scenario=scenario, **done)
    except Exception as e:  # the message never holds a password or a connection string
        log.error("demo database failed: %s", type(e).__name__)
        _state.clear()
        _state.update(state="failed", step="The demo database could not be prepared. Please try again.")


def prepare(scenario: str, actor: str, org_id: str = "default", records: bool = True) -> dict:
    """Build the data, start the server, fill it and save it as a source. Returns what the page shows."""
    from . import demo, demo_company, demo_data, scenario_records, storage, vault

    t0 = time.monotonic()
    file = scenarios.ensure_database(scenario)
    link = {"consent_links": [scenarios.CONSENT_LINK], "demo_db": scenario}
    note = ""
    try:
        port, password = _serve(scenario, file)
        where = f"PostgreSQL on 127.0.0.1, port {port}"
        db = DATABASES[scenario]
        settings = {"db_kind": "postgresql", "host": "127.0.0.1", "port": str(port), "database": db, "user": READER}
        target, secret = f"postgresql://127.0.0.1:{port}/{db}", vault.seal(password)
    except Exception as e:
        log.warning("demo database: PostgreSQL not used (%s)", e if isinstance(e, _NoServer) else type(e).__name__)
        reason = str(e) if isinstance(e, _NoServer) else "PostgreSQL could not start on this computer"
        note = f"{reason}, so the same data is used from a built-in database file."
        where = "Built-in database file"
        settings = {"db_kind": "sqlite", "host": "", "port": "", "database": file.name, "user": ""}
        target, secret = f"sqlite:///{file.name}", None
    page = scenario_records.notice_page() if records and scenario == "positive" else ""
    with storage.together() as conn:  # the source, the host and the entries: all of it, or nothing
        if secret:
            demo_data.put_host(conn, HOST_NOTE, actor, org_id)
        known = [s for s in storage.as_it_stands(conn, "sources", org_id) if s["kind"] == "database"]
        old = next((s for s in known if json.loads(s["settings"] or "{}").get("demo_db") == scenario), None)
        sid = demo_data.put_source(conn, NAMES[scenario], target, settings | link, actor, secret, org_id, old)
        demo.give_to_team(conn, sid, actor, org_id)
        filled = _records(conn, scenario, sid, actor, org_id, page) if records else None
        storage.audit_put(conn, actor, "demo.database", NAMES[scenario], where)
    if filled:
        demo_company.read_notices(filled["read"], org_id)
    tables, rows = _size(file)
    shown = {k: settings[k] for k in ("db_kind", "host", "port", "database", "user")}
    if not secret:  # a file has no server or user: say what stands in for them
        shown |= {"host": "This computer", "port": "-", "user": "read-only"}
    return {
        "source_id": sid,
        "fields": shown,  # to show in the form; the password is never sent to the page
        "name": NAMES[scenario],
        "where": where,
        "tables": tables,
        "rows": rows,
        "note": note,
        "remove": "Remove demo data",  # the page writes its button only now: before, there was nothing to remove
        "records": filled is not None,
        "seconds": round(time.monotonic() - t0, 1),
    }


def _size(file: Path) -> tuple[int, int]:
    # "with connect(...)" alone does not close it, and Windows does not delete a file that is open
    with closing(sqlite3.connect(f"file:{file}?mode=ro", uri=True)) as c:
        n = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    return n, scenarios.rows_in(file)


def _records(conn, scenario, system, actor, org_id, link="") -> dict | None:
    """Fill the data register and the policies to match, only when they are empty or hold the other scenario. Anything a
    person entered is left alone, and then the answer is None. A policy changed during a demo keeps its facts, while the rest
    of the demo makes way."""
    from . import demo_data, scenario_records, storage

    loads, ours = storage.demo_loads(conn, org_id), scenario_records.names()
    was = {(x["kind"], x["item"]): x["loaded"] for x in loads}
    untouched = lambda kind, item, now: bool(was.get((kind, item))) and demo_data._same(kind, now, was[(kind, item)])
    have = [(k, i, now) for k, all_ in demo_data._records(conn, org_id).items() for i, now in all_.items()]
    if any((k, now["name"]) not in ours or not untouched(k, i, now) for k, i, now in have):
        return None  # records of a person, or of the school
    plain = lambda rows: sorted(tuple(str(r.get(k) or "") for k in scenarios._KEYS) for r in rows)
    same = lambda a, b: json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    mine = storage.as_it_stands(conn, "data_register", org_id)
    if mine and plain(mine) not in [plain(scenarios.register_rows(s)) for s in scenarios.SCENARIOS]:
        return None
    rows = {r["section"]: r for r in storage.as_it_stands(conn, "policy_profile", org_id)}
    said = {k: json.loads(r["value"]) for k, r in rows.items()}
    demo_says = lambda k, v: (
        untouched("policy", k, rows[k]) or any(same(v, p.get(k)) for p in scenarios.POLICY.values())
    )
    edited = {k for k, v in said.items() if not demo_says(k, v)}
    facts = demo_data._facts(conn, org_id)
    changed = {k for k, v in facts.items() if not untouched(demo_data.FACTS, k, v)}
    if (edited or changed) and not (have or mine):
        return None
    return scenario_records.put(conn, scenario, system, actor, org_id, keep=(edited, changed), link=link)


# ---------------------------------------------------------------- the private server
class _NoServer(Exception):
    """Why no PostgreSQL server is used, in words for the page."""


def tools() -> Path | None:
    """The bin folder of an installed PostgreSQL: DPDP_DEMO_PG_HOME, the PATH, or a usual place."""
    exe = ".exe" if os.name == "nt" else ""
    home = os.environ.get("DPDP_DEMO_PG_HOME")
    places = [Path(home) / "bin"] if home else []
    if found := shutil.which("initdb"):
        places.append(Path(found).parent)
    places.append(Path.home() / "pgsql" / "bin")
    for pattern in (
        r"C:\Program Files\PostgreSQL\*\bin",
        "/usr/lib/postgresql/*/bin",
        "/opt/homebrew/opt/postgresql*/bin",
    ):
        places += [Path(p) for p in sorted(glob.glob(pattern), reverse=True)]
    return next((p for p in places if (p / f"initdb{exe}").exists() and (p / f"pg_ctl{exe}").exists()), None)


def folder() -> Path:
    """Where the demo server keeps its data."""
    from .demo import data_dir

    return data_dir() / "postgres"


def _call(program: str, *args, timeout=120) -> int:
    """Run initdb or pg_ctl quietly. No pipes: the server would inherit them and the call would never end."""
    env = childenv.plain()
    extra = {"creationflags": 0x08000200} if os.name == "nt" else {}  # no window; its own Ctrl+C group
    quiet = subprocess.DEVNULL
    cmd = [str(tools() / program), *map(str, args)]
    return subprocess.run(cmd, env=env, stdin=quiet, stdout=quiet, stderr=quiet, timeout=timeout, **extra).returncode


def _free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _password(name: str) -> str:
    """A password made for this server alone, kept sealed next to it. Both demo databases share the reader's."""
    from . import vault

    path = folder() / f"{name}.key"
    if not path.exists():  # letters, digits, - and _ only: safe inside quotes
        path.write_text(vault.seal(secrets.token_urlsafe(24)), encoding="utf-8")
    return vault.open_sealed(path.read_text(encoding="utf-8"))


def _serve(scenario: str, file: Path) -> tuple[int, str]:
    """Create the server once, start it, and fill this scenario's database. Returns its port and the reader's password."""
    if not tools():
        raise _NoServer("PostgreSQL is not installed on this computer")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise _NoServer("PostgreSQL refuses to run as the root user")
    home = folder()
    if not (home / "demo.key").exists():
        _say("Setting up a private PostgreSQL server (first time only)")
        _create(home)
    if port := _running_port(home):
        _started[:] = {*_started, home}  # left running by an app that was cut off: ours to stop now
    else:
        port = _start(home)
    _say(f"Filling the database with {scenarios.rows_in(file):,} fictional rows")
    return port, _fill(port, scenario, file)


def _create(home: Path):
    from . import vault

    shutil.rmtree(home, ignore_errors=True)  # an unfinished earlier attempt: demo.key is written last
    home.mkdir(parents=True)
    password, given = secrets.token_urlsafe(24), home / "pw.txt"
    given.write_text(password, encoding="utf-8")
    try:
        args = ["-D", home / "data", "-U", "postgres", "-A", "scram-sha-256", f"--pwfile={given}"]
        code = _call("initdb", *args, "--encoding=UTF8", "--locale=C", "--no-sync")
    finally:
        given.unlink(missing_ok=True)
    if code:
        raise _NoServer("PostgreSQL could not be set up on this computer")
    with (home / "data" / "postgresql.conf").open("a", encoding="utf-8") as f:
        f.write("\ninclude = 'demo.conf'\n")
    (home / "demo.key").write_text(vault.seal(password), encoding="utf-8")


def _running_port(home: Path) -> int | None:
    if _call("pg_ctl", "-D", home / "data", "status") != 0:
        return None
    lines = (home / "data" / "postmaster.pid").read_text(encoding="utf-8").splitlines()
    return int(lines[3])  # the fourth line of postmaster.pid is the port


def _start(home: Path) -> int:
    _say("Starting the database server")
    port = next((p for p in range(FIRST_PORT, FIRST_PORT + 30) if _free(p)), None)
    if port is None:
        raise _NoServer("No free port was found for PostgreSQL")
    settings = {"port": port, "listen_addresses": "'127.0.0.1'", "fsync": "off", "max_connections": 40}
    if os.name != "nt":
        settings["unix_socket_directories"] = "''"
    text = "".join(f"{k} = {v}\n" for k, v in settings.items())
    (home / "data" / "demo.conf").write_text(text, encoding="utf-8")
    if _call("pg_ctl", "-D", home / "data", "-l", home / "server.log", "-w", "-t", 60, "start"):
        raise _NoServer("PostgreSQL could not start on this computer")
    _started.append(home)
    return port


def stop():
    """Stop the server this app started. Runs when the app shuts down; does nothing when no server was started."""
    while _started:
        home = _started.pop()
        if tools() and _call("pg_ctl", "-D", home / "data", "status") == 0:
            _call("pg_ctl", "-D", home / "data", "-m", "fast", "-w", "-t", 20, "stop")


atexit.register(stop)


def stop_for_good() -> bool:
    """Stop the demo server before its folder is deleted, also one that another run of the app left behind. False when
    nobody can say that it has stopped; then its files must stay."""
    home = folder()
    if not (home / "data" / "postmaster.pid").exists():  # the server deletes this file when it stops
        return True
    if not tools():
        return False
    if _running_port(home):
        _started[:] = {*_started, home}
        stop()
    return _running_port(home) is None


def forget():
    """The demo database was removed: the page offers to load it again."""
    _state.clear()
    _state["state"] = "idle"


def _connect(port: int, database: str):
    import pg8000.dbapi

    c = pg8000.dbapi.connect(
        "postgres", password=_password("demo"), host="127.0.0.1", port=port, database=database, timeout=120
    )
    c.autocommit = True
    return c


def _fill(port: int, scenario: str, file: Path) -> str:
    """Copy the scenario into PostgreSQL unless this version is already there. The scan signs in as a user who can
    only read, so it could not change anything even if it tried. Returns that user's password."""
    name, version = DATABASES[scenario], f"dpdp-guard demo v{scenarios.DATA_VERSION}"
    password = _password("reader")
    con = _connect(port, "postgres")
    cur = con.cursor()
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER,))
    verb = "ALTER" if cur.fetchone() else "CREATE"
    cur.execute(f"{verb} ROLE {READER} LOGIN PASSWORD '{password}'")
    cur.execute(f"ALTER ROLE {READER} SET default_transaction_read_only = on")
    cur.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s", (name,))
    if (cur.fetchone() or [None])[0] != version:
        cur.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        cur.execute(f"CREATE DATABASE {name}")
        target = _connect(port, name)
        try:
            _copy(target.cursor(), file)
        finally:
            target.close()
        cur.execute(f"COMMENT ON DATABASE {name} IS '{version}'")  # last: an unfinished copy is built again
    con.close()
    return password


def _copy(cur, file: Path):
    src = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
    try:
        made = src.execute("SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY rowid").fetchall()
        for kind, name, sql in made:
            if kind == "table":
                cur.execute(sql.replace(" BLOB", " BYTEA"))
                rows = src.execute(f'SELECT * FROM "{name}"')
                data = io.BytesIO("".join("\t".join(map(_text, r)) + "\n" for r in rows).encode())
                cur.execute(f'COPY "{name}" FROM STDIN', stream=data)
        for kind, _, sql in made:
            if kind == "index":
                cur.execute(sql)
    finally:
        src.close()
    cur.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
    cur.execute(f"GRANT USAGE ON SCHEMA public TO {READER}")
    cur.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}")
    cur.execute("ANALYZE")


def _text(v) -> str:
    """One value in PostgreSQL's COPY text format."""
    if v is None:
        return r"\N"
    if isinstance(v, bytes):
        return r"\\x" + v.hex()
    return str(v).replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
