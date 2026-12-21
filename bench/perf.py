"""Performance benchmark on synthetic data only (owner brief §9).

    python -m bench.perf db --rows 100000,1000000,8240000 --modes quick,standard,deep --repeat 3
    python -m bench.perf repo --files 100,1000,10000 --repeat 3
    python -m bench.perf web --pages 10,50,100 --repeat 1

The database generator reproduces the shape of the Academy learning-platform dataset (34 tables; officials,
enrolments, module progress; ~8.24 million rows at full scale) with synthetic values. Files are created under a
temporary folder and never committed. Each run happens in a fresh subprocess so peak memory is measured per run.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ACADEMY_FULL = {"officials": 120_000, "enrolments": 995_654, "module_progress": 3_940_000}
SMALL_TABLES = 31  # departments, courses, modules, ... to reach 34 tables


def make_academy(path: Path, total_rows: int, seed=7):
    """Academy-shaped SQLite database scaled so the total row count is about total_rows."""
    full = 8_240_000
    k = total_rows / full
    n_off, n_enr, n_mod = (max(10, int(v * k)) for v in ACADEMY_FULL.values())
    rest = max(SMALL_TABLES, total_rows - n_off - n_enr - n_mod)
    rng = random.Random(seed)
    c = sqlite3.connect(path)
    c.execute("PRAGMA journal_mode=OFF")
    c.execute("PRAGMA synchronous=OFF")
    c.execute(
        "CREATE TABLE officials (id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, mobile TEXT, employee_id TEXT, "
        "department_id INTEGER, date_of_birth TEXT, created_at TEXT)"
    )
    c.execute(
        "CREATE TABLE enrolments (id INTEGER PRIMARY KEY, official_id INTEGER, course_id INTEGER, status TEXT, enrolled_at TEXT)"
    )
    c.execute(
        "CREATE TABLE module_progress (id INTEGER PRIMARY KEY, enrolment_id INTEGER, module_id INTEGER, percent INTEGER, updated_at TEXT)"
    )
    c.execute("CREATE TABLE login_audit_log (id INTEGER PRIMARY KEY, message TEXT, created_at TEXT)")
    first = ["Asha", "Ravi", "Meena", "Arjun", "Kavya", "Imran", "Neha", "Suresh"]

    def batches(n, make, size=50_000):
        for s in range(0, n, size):
            yield [make(i) for i in range(s, min(n, s + size))]

    for b in batches(
        n_off,
        lambda i: (
            i,
            f"{rng.choice(first)} {i}",
            f"user{i}@example.in",
            f"{rng.choice('6789')}{rng.randint(100000000, 999999999)}",
            f"{rng.randint(10**11, 10**12 - 1)}",
            i % 40,
            "1990-01-01",
            "2025-01-01",
        ),
    ):
        c.executemany("INSERT INTO officials VALUES (?,?,?,?,?,?,?,?)", b)
    for b in batches(n_enr, lambda i: (i, i % n_off, i % 200, "active", "2025-02-01")):
        c.executemany("INSERT INTO enrolments VALUES (?,?,?,?,?)", b)
    for b in batches(n_mod, lambda i: (i, i % n_enr, i % 900, i % 100, "2025-03-01")):
        c.executemany("INSERT INTO module_progress VALUES (?,?,?,?,?)", b)
    c.executemany(
        "INSERT INTO login_audit_log VALUES (?,?,?)",
        [(i, f"login from official {i}", "2025-04-01") for i in range(min(5000, rest))],
    )
    per = max(1, (rest - min(5000, rest)) // (SMALL_TABLES - 1))
    for t in range(SMALL_TABLES - 1):
        c.execute(f"CREATE TABLE ref_table_{t:02} (id INTEGER PRIMARY KEY, code TEXT, label TEXT)")
        c.executemany(f"INSERT INTO ref_table_{t:02} VALUES (?,?,?)", [(i, f"C{i}", f"Item {i}") for i in range(per)])
    c.commit()
    total = sum(
        c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    )
    tables = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    c.close()
    return {"rows": total, "tables": tables}


def make_repo(root: Path, files: int, seed=3):
    for i in range(files):
        d = root / f"pkg{i % 50:02}"
        d.mkdir(parents=True, exist_ok=True)
        if i % 3 == 0:
            (d / f"m{i}.py").write_text(
                "import logging\nlogger = logging.getLogger(__name__)\n"
                + "".join(
                    f"def f{j}(user):\n    logger.info('ok %s', user.id)\n    return user.email\n" for j in range(20)
                )
            )
        elif i % 3 == 1:
            (d / f"m{i}.js").write_text(
                "".join(f"export function f{j}(u) {{ console.log(u.id); return u.phone; }}\n" for j in range(30))
            )
        else:
            (d / f"m{i}.ts").write_text(
                "".join(f"export const c{j} = {{ name: 'x{j}', city: 'y' }};\n" for j in range(30))
            )
    return {"files": files}


def make_site(root: Path, pages: int):
    root.mkdir(parents=True, exist_ok=True)
    links = " ".join(f'<a href="/p{i}.html">Page {i}</a>' for i in range(1, pages))
    (root / "index.html").write_text(
        f"<html lang=en><body><h1>Home</h1><a href='/privacy.html'>Privacy notice</a> {links}</body></html>"
    )
    (root / "privacy.html").write_text(
        "<html lang=en><body><h1>Privacy notice</h1><p>We collect your name and email for the purpose "
        "of providing classes. You may withdraw consent at any time from Settings.</p></body></html>"
    )
    for i in range(1, pages):
        (root / f"p{i}.html").write_text(f"<html lang=en><body><h1>Page {i}</h1><a href='/'>Home</a></body></html>")


def _child(kind, target, mode):
    """Runs inside a fresh process: one scan, then prints measurements as JSON."""
    from dpdp_guard import report
    from dpdp_guard.scanners import repo as repo_mod

    repo_mod.run_gitleaks = lambda root, **_: []
    queries = {"n": 0}
    if kind == "db":
        import sqlalchemy

        real = sqlalchemy.engine.Connection.execute

        def counted(self, *a, **k):
            queries["n"] += 1
            return real(self, *a, **k)

        sqlalchemy.engine.Connection.execute = counted
    t0, c0 = time.time(), time.process_time()
    if kind == "db":
        r = report.run_scan(db_url=f"sqlite:///{target}", mode=mode)
        st = r["stats"].get("database", {})
        work = {"tables": st.get("tables_scanned"), "values_sampled": st.get("values_sampled"), "queries": queries["n"]}
    elif kind == "repo":
        r = report.run_scan(str(target), allow_local=True, mode=mode)
        st = r["stats"].get("repo", {})
        work = {"files": st.get("files_scanned"), "over_limit": st.get("files_over_limit"), "lines": st.get("lines")}
    else:
        os.environ["DPDP_ALLOW_PRIVATE"] = "1"
        r = report.run_scan(site_url=target, mode=mode)
        sc = (r.get("inventory", {}).get("website") or {}).get("scope") or {}
        work = {
            "pages_inspected": sc.get("inspected"),
            "discovered": sc.get("discovered"),
            "omitted": sc.get("omitted") if isinstance(sc.get("omitted"), int) else len(sc.get("omitted") or []),
        }
    snap = r.get("assessment_snapshot", {})
    print(
        json.dumps(
            {
                "seconds": round(time.time() - t0, 2),
                "cpu_seconds": round(time.process_time() - c0, 2),
                "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                "run_state": r["meta"]["run_state"],
                "coverage": snap.get("coverage"),
                "findings": len(r.get("findings", [])),
                "errors": len(r.get("errors", [])),
                **work,
            }
        )
    )


def measure(kind, target, mode, repeat):
    runs = []
    for _ in range(repeat):
        out = subprocess.run(
            [sys.executable, "-m", "bench.perf", "_child", kind, str(target), mode],
            capture_output=True,
            text=True,
            timeout=3600,
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")},
        )
        line = [l for l in out.stdout.splitlines() if l.startswith("{")]
        runs.append(json.loads(line[-1]) if line else {"error": out.stderr[-300:]})
    ok = [r for r in runs if "seconds" in r]
    secs = sorted(r["seconds"] for r in ok)
    return {
        "mode": mode,
        "repeat": repeat,
        "median_s": secs[len(secs) // 2] if secs else None,
        "max_s": max(secs) if secs else None,
        "peak_rss_mb": max((r["peak_rss_mb"] for r in ok), default=None),
        "last": runs[-1],
    }


def hardware():
    mem = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    return {
        "cpus": os.cpu_count(),
        "memory_gib": round(mem, 1),
        "python": platform.python_version(),
        "platform": platform.platform(),
    }


def main():
    if sys.argv[1] == "_child":
        return _child(*sys.argv[2:5])
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["db", "repo", "web"])
    ap.add_argument("--rows", default="100000,1000000")
    ap.add_argument("--files", default="100,1000")
    ap.add_argument("--pages", default="10,50")
    ap.add_argument("--modes", default="standard")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--json")
    a = ap.parse_args()
    results = {"hardware": hardware(), "runs": []}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sizes = {"db": a.rows, "repo": a.files, "web": a.pages}[a.kind]
        for size in (int(x) for x in sizes.split(",")):
            if a.kind == "db":
                path = tmp / f"academy_{size}.db"
                t0 = time.time()
                shape = make_academy(path, size)
                shape["generate_s"] = round(time.time() - t0, 1)
                target = path
            elif a.kind == "repo":
                target = tmp / f"repo_{size}"
                shape = make_repo(target, size)
            else:
                import functools
                import http.server
                import socket
                import threading

                site = tmp / f"site_{size}"
                make_site(site, size)
                s = socket.socket()
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
                s.close()

                class Q(http.server.SimpleHTTPRequestHandler):
                    def log_message(self, *x):
                        pass

                srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Q, directory=str(site)))
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                target, shape = f"http://localhost:{port}/", {"pages": size}
            for mode in a.modes.split(","):
                res = {"size": size, "shape": shape, **measure(a.kind, target, mode, a.repeat)}
                results["runs"].append(res)
                print(json.dumps(res))
            if a.kind == "db":
                path.unlink()
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
