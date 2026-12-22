# Scanner accuracy

## Current results (22 December 2026, rule pack 1.13.0)

`python -m bench.accuracy --split all --modes quick,standard,deep` (run with `PYTHONPATH=src`, so the checkout and not
an installed copy is measured): every split (tuning, held-out, real-world, identifiers) in all three modes.

| Source | Cases | Found (TP) | False failures (FP) | Missed (FN) | False passes | Precision | Recall |
|---|---|---|---|---|---|---|---|
| Website | 816 | 144 | 0 | 24 | 0 | 100% | 85.7% |
| Repository | 516 | 123 | 0 | 3 | 0 | 100% | 97.6% |
| Database | 606 | 114 | 0 | 57 | 0 | 100% | 66.7% |
| **All** | **1,938** | **381** | **0** | **84** | **0** | **100%** | **81.9%** |

Per mode: Standard and Deep find 146 of 155 (94.2%), Quick 89 of 155 (57.4%). Before 122 new cases were added
(rule pack 1.11.0) it was 129 of 138 (93.5%) and 89 of 138: the older cases give the same results as before. The overall
figure moved from 83.8% to 81.9% only because the 17 new problems need values, and Quick reads none.

`python -m bench.entity_corpus` measures each identifier type against 50 or more look-alikes; a type may fail a check only
after 0 false alarms there.

Database recall is lower by design: Quick reads no values, so value-based checks are Not checked there. The blind set
is measured once and never tuned against. The sections below describe how the corpus is built and scored (written
for iteration 2; the method is unchanged, the corpus has grown).

All figures come from running the real engine on synthetic data. Reproduce:

```bash
python -m bench.accuracy --split all --modes quick,standard,deep
```

```bash
python -m bench.academy <Academy.db> <remediation.sql> --repeat 3
```

## 1. Labelled corpus (`bench/corpus.py`)

The corpus has 256 deterministic scenarios across eight sectors.

| | Website | Repository | Database | Total |
|---|---|---|---|---|
| Positive (a confirmed failure is required) | 40 | 40 | 32 | 112 |
| Clean (Passed or Not Applicable is required) | 40 | 40 | 40 | 120 |
| Inconclusive by design (Needs Review or Not Tested is required) | 24 | 8 | 0 | 32 |

How it is built:
- **Split:** development sectors are e-commerce, healthcare, financial services and SaaS. Held-out sectors are education, government, recruitment and children's services.
- **Website scenarios:** mutations of the website observation contract, run through the real rule engine and the full run path (`report.run_scan`). The browser collection layer is not exercised here; it is covered by the browser tests.
- **Repository and database scenarios:** real files and real SQLite databases, scanned end to end.
- **Leak check:** every report is searched for the identifier values planted in its input.

How results are scored:
- **Needs Review never counts as a confirmed detection.** For a positive scenario, it counts as a false negative.
- **False pass:** a Passed result where Needs Review or Not Tested was expected.

## 2. Results

| Run | n | TP | FP | FN | TN | Precision | Recall | F1 | Inconclusive | Leaks | False passes | Duplicates |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Baseline**, Standard (PR #4 head) | 264 | 103 | 26 | 9 | 126 | 79.8% | 92.0% | 85.5% | 15.2% | 0 | 0 | 0 |
| **After**, Standard | 264 | 103 | 0 | 9 | 152 | 100% | 92.0% | 95.8% | 18.2% | 0 | 0 | 0 |
| After, Deep | 264 | 103 | 0 | 9 | 152 | 100% | 92.0% | 95.8% | 18.2% | 0 | 0 | 0 |
| After, Quick | 264 | 71 | 0 | 41 | 152 | 100% | 63.4% | 77.6% | 42.4% | 0 | 0 | 0 |
| After, held-out sectors (Standard) | 132 | 52 | 0 | 4 | 76 | 100% | 92.9% | 96.3% | 18.2% | 0 | 0 | 0 |
| After, development sectors (Standard) | 132 | 51 | 0 | 5 | 76 | 100% | 91.1% | 95.3% | 18.2% | 0 | 0 | 0 |

Each scenario counts once per mode, and some count for a second rule, which is why n is 264 rather than 256. Quick's lower recall is by design: Quick reads no database values, so value-based checks are Not Tested.

### By source (Standard, after)

| Source | Precision | Recall |
|---|---|---|
| Website | 100% | 80.0% |
| Repository | 100% | 97.5% |
| Database | 100% | 100% |

### By rule (all modes, after)

| Rule | TP | FP | FN | TN | Note |
|---|---|---|---|---|---|
| WEB-SEC-001 | 24 | 0 | 0 | 24 | |
| WEB-CON-001 | 24 | 0 | 0 | 48 | Unclassified services stay Needs Review |
| WEB-CON-003 | 24 | 0 | 0 | 48 | "Remember me" is correctly Not Applicable |
| WEB-CON-004 | 24 | 0 | 0 | 48 | Unconfirmed Reject stays Needs Review |
| WEB-CON-005 | 0 | 0 | 24 | 24 | See section 3 |
| CODE-SEC-001 | 117 | 0 | 3 | 96 | |
| CODE-SEC-002 | heuristic | 0 | — | 48 | Always Needs Review or Passed, never a confirmed failure |
| DB-SEC-001 | 48 | 0 | 24 | 120 | Every FN is Quick mode (no values read) |
| DB-SEC-003 | 16 | 0 | 8 | 0 | Every FN is Quick mode |

### What was fixed

The fixes are in the shared detectors, not tailored to any scenario. They removed all 26 baseline false positives.

1. **Placeholders:** values such as `9999999999` or `1234567890` are no longer read as phone, Aadhaar or card numbers.
2. **References:** a number joined to another token, such as `ORD-9876543210`, is treated as a reference, not an identifier.
3. **Database column context:** a bare number in a column named like a business identifier (`employee_id`, `order_number`, invoice, reference and similar) no longer yields a government ID, phone or card finding. The exception is when the column's own name names that category. A value with its own context, such as "Card 4111 …", is still inspected.
4. **Deep mode sampling:** Deep now actually reads its larger sample, spread across each table. Before this, it sampled exactly what Standard did.

**Disclosure.** I saw the held-out errors in the baseline run. The fixes are general, but the held-out split was not perfectly blind, and its results should be read with that in mind. A fresh held-out set written by someone else is recommended.

## 3. False negatives remaining (Standard)

- **WEB-CON-005, 8 cases (a banner with no reject route):** the engine returns Needs Review, never Failed, because a missing reject control cannot be proven from button text alone. This is a deliberate, conservative choice; it was not tuned away.
- **CODE-SEC-001, 1 case:** the +91 number `7711178002` in a TypeScript file is not a number the phone library classifies as mobile. This is a real limit of the detector.

## 4. Academy dataset (dpdp-guard-test-datasets, release v1.0.0)

- **Dataset:** 8,246,638 rows in 34 tables. SHA-256 verified against `SHA256SUMS.txt`.
- **Handling:** scanned read-only. Remediation was applied to a temporary copy only.
- **Integrity:** the original's checksum was unchanged after every run, and no write statement was issued.

| Expected case (dataset README) | Quick | Standard | Deep | After remediation (Standard and Deep) |
|---|---|---|---|---|
| Test-card pattern in `training_claims` (200 rows): DB-SEC-001 | Not Tested (no values read) | Detected | Detected | Gone (Passed) |
| Same pattern in `claim_audit_logs` (200 rows): DB-SEC-003 | Not Tested | Detected | Detected | Gone (Passed) |
| Rare pattern in `import_errors`, 1 row ("a sample may miss it") | Not Tested | Missed | **Detected** | Gone |
| Newsletter contacts with no time fields, `legacy_contacts` (500 rows): DB-RET-001 | Needs Review | Needs Review | Needs Review | Still Needs Review (expected) |
| Legacy `otp` field with a disabled marker: DB-SEC-002 | Needs Review | Needs Review, never sampled | Needs Review, never sampled | Still Needs Review (expected) |
| Recommendations queued after withdrawal (857 rows) | Not supported | Not supported | Not supported | Manual check in `checks.sql`. Cross-source correlation is deferred. |

Also observed:
- **Gate:** Fail before remediation (a Critical failure). After remediation it is Insufficient evidence, because coverage is 40%, below the 80% needed for a rating.
- **No leaks:** the raw card number appears in no report.
