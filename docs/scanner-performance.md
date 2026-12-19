# Scanner performance (iteration 2)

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
