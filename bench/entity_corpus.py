"""Per-type proof for identifiers recognised by value: true values and look-alikes, scanned by the real database scanner.

    python -m bench.entity_corpus            one line per type: found of true, false alarms of look-alikes

A type may make a check fail only when it raises no false alarm on 50 or more look-alikes (rulepack
dictionaries/code_patterns.yaml, identifiers.proven). Synthetic values only; tuning data, never the blind set.
A look-alike is what an ordinary column really holds: order references, versions, codes, bank-domain emails.
"""

from __future__ import annotations

import random
import sqlite3
import tempfile
from pathlib import Path

from bench.corpus import aadhaar, pan, phone

N_TRUE = 25
STATES = ("KA", "MH", "TN", "DL", "UP", "GJ", "RJ", "WB", "KL", "TS")
NAMES = ("asha.rao", "ravi", "meena_k", "imran.s", "joseph87", "kavya", "deepak.n", "farah", "gurpreet", "lata.m")


def luhn(body: str) -> str:
    """body plus its Luhn check digit."""
    total = 0
    for i, ch in enumerate(reversed(body)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d - 9 if d > 9 else d
    return body + str((10 - total % 10) % 10)


def not_luhn(body: str) -> str:
    good = luhn(body)
    return good[:-1] + str((int(good[-1]) + 1) % 10)


def iban(country: str, bban: str) -> str:
    """An IBAN with valid check digits (ISO 7064 mod 97-10)."""
    digits = "".join(str(int(ch, 36)) for ch in bban + country + "00")
    return f"{country}{98 - int(digits) % 97:02d}{bban}"


def digits(rng, n: int, first: str = "123456789") -> str:
    return rng.choice(first) + "".join(str(rng.randint(0, 9)) for _ in range(n - 1))


def cases(seed: int = 20261222) -> dict[str, dict]:
    """{type: {"category": ..., "true": {column: [values]}, "alike": {column: [values]}}}"""
    r = random.Random(seed)
    many = lambda f, n: [f() for _ in range(n)]
    hexpair = lambda: f"{r.randint(0, 255):02X}"
    mac = lambda sep=":": sep.join(["3C", "5A", *(hexpair() for _ in range(4))])
    dl = lambda: f"{r.choice(STATES)}{r.randint(1, 60):02d} {r.randint(1995, 2024)}{digits(r, 7)}"
    abha = lambda: f"{digits(r, 2)}-{digits(r, 4)}-{digits(r, 4)}-{digits(r, 4)}"
    imei = lambda: luhn(r.choice(("35", "86", "01")) + digits(r, 12, "0123456789"))
    geo = lambda: f"{r.uniform(8.1, 34.9):.5f}, {r.uniform(68.2, 96.9):.5f}"
    ip = lambda: f"{r.choice((49, 103, 117, 182))}.{r.randint(0, 255)}.{r.randint(0, 255)}.{r.randint(1, 254)}"
    card = lambda: luhn("4" + digits(r, 14, "0123456789"))
    version = lambda: f"{r.randint(1, 20)}.{r.randint(0, 30)}.{r.randint(0, 40)}.{r.randint(0, 60)}"
    return {
        "UPI ID": {
            "category": "UPI",
            "also": {"EMAIL"},  # an address at a bank's domain really is an email
            "true": {
                "upi_id": many(
                    lambda: f"{r.choice(NAMES)}{r.randint(1, 99)}@{r.choice(('okaxis', 'ybl', 'paytm', 'oksbi'))}", 15
                ),
                "note": many(lambda: f"refund sent to {phone(r)[:9]}@{r.choice(('upi', 'ibl', 'axl'))} today", 10),
            },
            "alike": {
                "contact": many(
                    lambda: (
                        f"branch{r.randint(1, 999)}@{r.choice(('sbi.co.in', 'icici.com', 'kotak.com', 'paytm.com', 'upi.example'))}"
                    ),
                    24,
                ),
                "ssh_target": many(
                    lambda: f"deploy@{r.choice(('build', 'staging', 'web', 'cache'))}{r.randint(1, 9)}", 12
                ),
                "package": many(lambda: f"@{r.choice(('acme', 'paytm', 'jio'))}/ui-kit", 8),
                "asset": many(lambda: f"icon-{r.randint(1, 99)}@2x.png", 8),
            },
        },
        "IFSC code": {
            "category": "BANK",
            "true": {
                "ifsc": many(
                    lambda: f"{r.choice(('SBIN', 'HDFC', 'ICIC', 'UTIB', 'CNRB'))}0{digits(r, 6, '0123456789')}", N_TRUE
                )
            },
            "alike": {
                "product_code": many(
                    lambda: f"{r.choice(('ITEM', 'PROD', 'BOOK', 'UNIT'))}0{digits(r, 6, '0123456789')}", 30
                ),
                "batch": many(lambda: f"{r.choice(('LOTA', 'LOTB', 'TEST'))}0{digits(r, 6, '0123456789')}", 25),
            },
        },
        "Driving licence": {
            "category": "DRIVING_LICENSE",
            "true": {
                "driving_licence_no": many(dl, 12),
                "dl_number": many(lambda: dl().replace(" ", ""), 8),
                "remarks": many(lambda: f"Driving licence {dl()} checked at the counter", 5),
            },
            "alike": {
                "invoice_no": many(lambda: dl().replace(" ", "-"), 18),
                "plant_document": many(lambda: dl().replace(" ", ""), 18),
                "remarks": many(lambda: f"Goods receipt {dl()} posted by the {r.choice(STATES)} depot", 18),
            },
        },
        "ABHA number": {
            "category": "HEALTH",
            "true": {
                "abha_number": many(abha, 12),
                "health_id": many(lambda: abha().replace("-", ""), 8),
                "summary": many(lambda: f"ABHA {abha()} linked", 5),
            },
            "alike": {
                "voucher": many(abha, 18),
                "bank_reference": many(lambda: digits(r, 14), 18),
                "summary": many(lambda: f"Settlement {digits(r, 14)} credited", 18),
            },
        },
        "IMEI": {
            "category": "DEVICE_ID",
            "true": {"imei": many(imei, 15), "handset": many(lambda: f"IMEI {imei()}", 10)},
            "alike": {
                "meter_reading_key": many(imei, 18),
                "device_serial": many(lambda: luhn(digits(r, 14)), 18),
                "imei_check": many(lambda: not_luhn("35" + digits(r, 12)), 18),
            },
        },
        "IP address": {
            "category": "DEVICE_ID",
            "true": {
                "client_ip": many(ip, 12),
                "details": many(lambda: f"signed in from ip {ip()}", 8),
                "visitor": [f"2405:0201:e00{i}:1a2b:3c4d:5e6f:7a8b:9c0d" for i in range(5)],
            },
            "alike": {
                "app_version": many(version, 18),
                "client_version": many(version, 12),
                "clause": many(version, 12),
                "ssh_fingerprint": [":".join(hexpair() for _ in range(8)) for _ in range(12)],
                "details": many(lambda: f"upgraded to {version()} on the server", 14),
            },
        },
        "MAC address": {
            "category": "DEVICE_ID",
            "true": {"mac_address": many(mac, 15), "router": many(lambda: mac("-"), 10)},
            "alike": {
                "cert_fingerprint": [":".join(hexpair() for _ in range(20)) for _ in range(20)],
                "slot_times": many(lambda: ":".join(f"{r.randint(0, 59):02d}" for _ in range(6)), 18),
                "batch_stamp": many(
                    lambda: (
                        f"26-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}-{r.randint(0, 23):02d}-{r.randint(0, 59):02d}-{r.randint(0, 59):02d}"
                    ),
                    18,
                ),
            },
        },
        "IBAN": {
            "category": "BANK",
            "true": {
                "iban": many(lambda: iban("DE", digits(r, 18)), 15),
                "payout_note": many(lambda: "pay to " + iban("GB", "NWBK" + digits(r, 14)), 10),
            },
            "alike": {
                "iban_draft": many(
                    lambda: (lambda v: v[:2] + f"{(int(v[2:4]) + 1) % 90 + 2:02d}" + v[4:])(iban("DE", digits(r, 18))),
                    18,
                ),
                "contract_no": many(lambda: f"DE{digits(r, 20)}", 18),
                "tracking_no": many(lambda: f"GB{digits(r, 9)}IN", 18),
            },
        },
        "GPS location": {
            "category": "LOCATION",
            "true": {
                "gps_location": many(geo, 12),
                "lat_lng": many(geo, 8),
                "details": many(lambda: f"location {geo()} shared by the rider", 5),
            },
            "alike": {
                "price_band": many(lambda: f"{r.uniform(10, 40):.4f}, {r.uniform(41, 90):.4f}", 18),
                "chart_point": many(geo, 18),
                "details": many(lambda: f"rates {r.uniform(10, 40):.4f}, {r.uniform(41, 90):.4f} applied", 18),
            },
        },
        "Email": {
            "category": "EMAIL",
            "true": {
                "email": many(
                    lambda: (
                        f"{r.choice(NAMES)}{r.randint(1, 99)}@{r.choice(('gmail.com', 'yahoo.co.in', 'tarang.in'))}"
                    ),
                    15,
                ),
                "message": many(lambda: f"mail bounced for {r.choice(NAMES)}{r.randint(1, 99)}@gmail.com", 10),
            },
            "alike": {
                "sender": many(
                    lambda: (
                        f"{r.choice(('noreply', 'no-reply', 'support', 'info', 'alerts', 'postmaster', 'billing'))}@acme.in"
                    ),
                    18,
                ),
                "package": many(lambda: f"{r.choice(('react', 'vite', 'lodash'))}@{version()[:5]}", 12),
                "remote": many(lambda: f"git@github.com:acme/app{r.randint(1, 99)}.git", 12),
                "asset": many(lambda: f"logo{r.randint(1, 99)}@3x.png", 6),
                "sample": many(lambda: f"user{r.randint(1, 99)}@example.com", 8),
            },
        },
        "Aadhaar number": {
            "category": "AADHAAR",
            "true": {
                "aadhaar_no": many(lambda: aadhaar(r), 15),
                "remarks": many(lambda: f"aadhaar {aadhaar(r)} received", 10),
            },
            "alike": {
                "rrn": many(
                    lambda: digits(r, 12, "23456789"), 40
                ),  # bank retrieval references: 1 in 10 passes the checksum
                "aadhaar_no": many(lambda: aadhaar(r, valid=False), 20),
            },
        },
        "PAN": {
            "category": "PAN",
            "true": {"pan_number": many(lambda: pan(r), 15), "remarks": many(lambda: f"PAN {pan(r)} verified", 10)},
            "alike": {
                "coupon": many(lambda: f"SAVE{digits(r, 1)}{digits(r, 4)}X", 25),
                "part": many(lambda: f"{r.choice(('ABCDE', 'QWERT'))}-{digits(r, 4)}-F", 25),
            },
        },
        "Card number": {
            "category": "CARD",
            "true": {"card_number": many(card, 15), "message": many(lambda: f"declined for card {card()}", 10)},
            "alike": {
                "ledger_key": many(lambda: digits(r, 16), 40),  # 1 in 10 passes the checksum by chance
                "card_token": many(lambda: not_luhn("4" + digits(r, 14)), 20),
            },
        },
        "Phone": {
            "category": "PHONE",
            "true": {"mobile": many(lambda: phone(r), 15), "message": many(lambda: f"OTP sent to {phone(r)}", 10)},
            "alike": {
                "customer_no": [str(7000000000 + i) for i in range(30)],  # a counter, not phone numbers
                "ledger_id": many(lambda: digits(r, 10), 30),
            },
        },
        "Date of birth": {
            "category": "DOB",
            "true": {
                "dob": many(lambda: f"{r.randint(1945, 2015)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}", 10),
                "janm_tithi": many(
                    lambda: f"{r.randint(1, 28):02d}/{r.randint(1, 12):02d}/{r.randint(1945, 2015)}", 10
                ),
                "age": many(lambda: str(r.randint(5, 90)), 5),
            },
            "alike": {
                "joined_on": many(lambda: f"{r.randint(1990, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}", 18),
                "dob_verified_at": many(lambda: f"2026-{r.randint(1, 11):02d}-{r.randint(1, 28):02d}", 12),
                "dob_status": ["verified", "pending", "missing"] * 4,
                "page_age": many(lambda: str(r.randint(1, 90)), 12),
            },
        },
        "Bank account": {
            "category": "BANK",
            "true": {
                "bank_account_no": many(lambda: digits(r, r.choice((11, 12, 14, 16))), 15),
                "note": many(lambda: f"refund to bank A/c no {digits(r, r.choice((11, 12, 14)))} by NEFT", 10),
            },
            "alike": {
                "ledger_account": many(lambda: digits(r, 9), 18),
                "meter_account_no": many(lambda: digits(r, 13), 18),
                "note": many(lambda: f"account {digits(r, 11)} opened for the electricity board", 18),
            },
        },
        "Passport": {
            "category": "PASSPORT",
            "true": {"passport_no": many(lambda: f"{r.choice('JKLMNPRSTUVZ')}{digits(r, 7)}", N_TRUE)},
            "alike": {
                "seat_batch": many(lambda: f"{r.choice('JKLMNPRSTUVZ')}{digits(r, 7)}", 25),
                "locker": many(lambda: f"{r.choice('ABCDEFGH')}{digits(r, 7)}", 25),
            },
        },
        "Voter ID": {
            "category": "VOTER_ID",
            "true": {"voter_id": many(lambda: f"{r.choice(('ABC', 'XYZ', 'KLR'))}{digits(r, 7)}", N_TRUE)},
            "alike": {
                "flight_batch": many(lambda: f"{r.choice(('BLR', 'DEL', 'BOM'))}{digits(r, 7)}", 25),
                "sku": many(lambda: f"{r.choice(('TSH', 'JNS', 'CAP'))}{digits(r, 7)}", 25),
            },
        },
    }


def database(path: Path, tables: dict[str, list[str]]) -> Path:
    """One table per column, so that columns never influence each other."""
    with sqlite3.connect(path) as c:
        for column, values in tables.items():
            c.execute(f'CREATE TABLE t_{column} (id INTEGER PRIMARY KEY, "{column}" TEXT, created_at TEXT)')
            c.executemany(f"INSERT INTO t_{column} VALUES (?,?,'2026-01-01')", list(enumerate(values)))
    return path


def measure(seed: int = 20261222) -> list[dict]:
    """Scan each type's true values and look-alikes. A false alarm is any value counted as an identifier that can fail."""
    from dpdp_guard.scanners.database import scan_database

    out = []
    for name, spec in cases(seed).items():
        row = {"type": name, "category": spec["category"]}
        for side in ("true", "alike"):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                res = scan_database(f"sqlite:///{database(Path(tmp) / 'e.db', spec[side])}")
            cols = [c for t in res["inventory"]["tables"] for c in t["columns"]]
            counts = [
                n
                for c in cols
                for k, n in (
                    *((k, v["count"]) for k, v in c["values"].items()),
                    *((c["observed"] or {}).items() if side == "true" else ()),
                )
                if (side == "alike" and k not in spec.get("also", ())) or k == spec["category"]
            ]
            row[side], row[f"{side}_n"] = sum(counts), sum(len(v) for v in spec[side].values())
            if side == "true":
                row["can_fail"] = any(spec["category"] in c["values"] for c in cols)
        out.append(row)
    return out


if __name__ == "__main__":
    print(f"{'Type':<18}{'Found':>10}{'False alarms':>15}  Can fail a check")
    for m in measure():
        found, false = f"{m['true']} of {m['true_n']}", f"{m['alike']} of {m['alike_n']}"
        print(f"{m['type']:<18}{found:>10}{false:>15}  {'yes' if m['can_fail'] else 'no (inventory)'}")
