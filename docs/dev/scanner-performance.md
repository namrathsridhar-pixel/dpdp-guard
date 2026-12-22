# Scanner performance

## v3: two-minute scans

**Targets:** a Quick website or code scan finishes within 45 seconds and an In-depth scan within 2 minutes, wall time from start to saved report. Since 22 Dec 2026 an In-depth website scan of a large or slow site goes on until its 50 pages are read, at most 5 minutes: www.tarento.com took 73 seconds for 50 pages from a cloud machine, where 33 fitted before. `tests/e2e/test_scan_budgets.py` (marked slow, local fixtures only) fails if either budget is broken.

**Hardware:** a Windows 11 laptop, Python 3.13, the pinned Chromium build, with antivirus scanning on. Each figure is one run. Public repositories were measured by hand, never in tests.

| Target | Mode | Before v3 | v3 | Rule results |
|---|---|---|---|---|
| Demo website (before version, 6 pages) | Quick | 28.9 s | 16.1 s | identical |
| Demo website (before version) | In-depth | 23.9 s | 23.8 s | identical |
| Demo website (after version, 7 pages) | Quick | 20.8 s | 20.8 s | identical |
| Demo website (after version) | In-depth | 42.7 s | 42.8 s | identical |
| Demo learner-portal repository (local) | Quick / In-depth | 3.1 s / 1.1 s | 3.2 s / 1.1 s | identical |
| Synthetic repository, 3,000 dense Python files (local) | Quick (500 files read) | 56.5 s | 41.9 s, then 22 s with the threaded copy | identical |
| Synthetic repository, 3,000 files (local) | In-depth | 102.6 s | 45.5 s, then 26 s with the threaded copy | identical |
| razorpay/razorpay-python (182 files read) | Quick / In-depth | 5.0 s / 3.6 s | 7.0 s / 5.0 s | identical |
| pallets/flask (96 files read) | Quick / In-depth | 9.5 s / 7.8 s | 8.7 s / 7.1 s | identical |

"Identical" means the same status for each of the 56 rules. Small differences on the public repositories are network time.

**What changed:**

- **Time limits:**
  - Quick allows 40 seconds for a website and for code (it was 60 and 90).
  - In-depth allows 110 seconds (it was 180 and 300).
  - The time limit was lowered, never raised.
- **One deadline:** a website page can no longer run past the deadline, because its page timeout is cut to the time left.
- **Consent journeys need time left:** a journey (reject, accept, withdraw, preferences) starts only with at least 10 seconds left. Otherwise it is "not run: time budget reached" and the run is Partly checked.
- **Pages left out by time:** pages left out by the time limit, not the page limit, make the run Partly checked. They are listed as omitted, never as passed.
- **The site's own media:** the site's own images, video and fonts are recorded and then not downloaded. Other hosts load as before, because whether a known service "loaded" or "was requested" is evidence.
- **Code, one deadline for the whole scan:**
  - The clone may use up to two thirds of the time.
  - File reading gets what is left.
  - Gitleaks runs beside the reading with the same limit. If Gitleaks runs out of time, secret checks are Not checked and the report says so.
- **Shallow clone:** a code scan clones with `--depth 1 --filter=blob:limit=1m`. The checkout still fetches the files it needs, so the files scanned are the same.
- **Skipped files:** `node_modules`, `dist`, `build`, `.venv`, `vendor` and other generated folders, minified bundles, lock files and files over 1 MB are skipped, as before.
- **Worker processes:**
  - A checkout with 300 files or more is read by up to 4 worker processes (`DPDP_REPO_WORKERS`; 1 switches this off).
  - The main scan replays each file's results in file order, so findings are identical to a one-by-one read. `tests/integration/test_repo_parallel.py` checks this.
  - Workers run `python -m dpdp_guard.scanners.repo_worker`, not multiprocessing. On Windows, multiprocessing re-runs the calling script in every worker.
  - Identifier values are masked inside the worker and never returned.
- **Faster file listing and masking:** file sizes and link status come from the folder listing, and masked field names are cached. The results are the same.
- **Local folder copy:** a local folder (command line and tests only) is copied with 8 threads.

**Not done, and why:**

- **Parallel browser tabs.** The website scanner drives one tab at a time. Visiting pages in parallel changes which pages fit within the page limit on a large site, because links found on one page re-order the queue. That would change results, which v3 must not do. The deadline above enforces the budget instead, and the demo site already meets it.
- **A file prefilter that skips "uninteresting" files.** Every code file feeds the personal-data inventory, route detection and control evidence, so skipping files would change results. The existing per-line quick check before the identifier detector stays.
- **Database scan budgets are unchanged.** The two-minute promise covers website and code scans. Lowering database limits would sample fewer values and change results.

## Iteration 2

All runs used synthetic data. Each was a fresh process, so peak memory is measured per scan.

**Hardware:** a cloud Linux container with 4 vCPUs and 15 GiB of RAM, Python 3.13 and the pinned Chromium build. This is close to, but not exactly, the specified 4 vCPU / 8 GiB profile. No result here is a claim for other environments.

Reproduce:

```bash
python -m bench.perf db --rows 100000,1000000,8240000 --modes quick,standard,deep --repeat 3
```

```bash
python -m bench.perf repo --files 100,1000,10000 --modes quick,standard,deep --repeat 3
```

```bash
python -m bench.perf web --pages 10,50,100 --modes quick,standard,deep --repeat 1
```

```bash
python -m bench.academy <Academy.db> <remediation.sql> --repeat 3
```

## Database: Academy dataset (release v1.0.0, 8,246,638 rows, 34 tables, SQLite)

Each figure is the median of 3 runs.

| Mode | Time (median / max) | Peak memory | Queries | Values sampled | Write statements | Coverage | Gate |
|---|---|---|---|---|---|---|---|
| Quick | 0.25 s / 0.25 s | 52 MB | 34 | 0 | 0 | 0% | Insufficient evidence |
| Standard | 1.05 s / 1.06 s | 123 MB | 68 | 12,188 | 0 | 40% | Fail (planted card data) |
| Deep | 2.03 s / 2.39 s | 125 MB | 68 | 105,528 | 0 | 40% | Fail |

The original file's SHA-256 was unchanged after all runs and after remediation testing.

## Database: Academy-shaped synthetic generator (34 tables)

Each figure is the median of 3 runs.

| Rows | Quick | Standard | Deep | Peak memory (Deep) | Values sampled (Standard / Deep) |
|---|---|---|---|---|---|
| 99,984 | 0.14 s | 0.92 s | 2.06 s | 126 MB | 11,100 / 111,000 |
| 999,999 | 0.16 s | 0.96 s | 2.22 s | 126 MB | 11,100 / 111,000 |
| 8,239,994 | 0.28 s | 1.09 s | 2.38 s | 126 MB | 11,100 / 111,000 |

Time is almost flat with size, because sampling is bounded per column and never sorts randomly.

## Repository

Synthetic Python, JS and TS files. Gitleaks was disabled. Each figure is the median of 3 runs.

| Files | Quick (500-file cap) | Standard | Deep | Peak memory |
|---|---|---|---|---|
| 100 | 0.31 s | 0.30 s | 0.30 s | 36 MB |
| 1,000 | 1.04 s (500 read) | 1.94 s | 1.95 s | 36 MB |
| 10,000 | 1.52 s (500 read) | 17.8 s | 18.0 s | 42 MB |

## Website

A local generated site served over loopback. Real sites are slower. Each figure is one run.

| Pages on site | Quick (10-page cap) | Standard (50-page cap) | Deep (250-page cap) | Peak memory |
|---|---|---|---|---|
| 10 (+ start page) | 12.3 s, 10 inspected | 13.4 s, 11 inspected | 13.5 s, 11 inspected | 45 MB |
| 50 | 12.3 s, 10 inspected, 41 omitted | 58.9 s, 50 inspected, 1 omitted | 60.2 s, 51 inspected | 46 MB |
| 100 | 12.4 s, 10 inspected, 91 omitted | 58.7 s, 50 inspected, 51 omitted | 118.9 s, 101 inspected | 48 MB |

Omitted pages are listed in the report as over the page limit; they are never counted as failures.

## Not measured

- CPU utilisation as a percentage. CPU seconds are recorded in the raw JSON.
- PostgreSQL and MySQL. Only SQLite was available; the dataset's Docker PostgreSQL lab needs a local machine.
- Live websites.
- Cancellation latency.
