"""Databases without a readable personal value that came out as Fix, and beside each the real case that must stay a Fix.
Found by a search for faults and repeated by a second reader. Each case: (table, {column: maker}, rows). Made-up values."""

import random
import re
import sqlite3

import pytest

from dpdp_guard.engine import evaluate
from dpdp_guard.scanners.database import scan_database
from dpdp_guard.scenarios import aadhaar_like, mobile_like, pan_like

COPY = {"non_production": True}


def digits(r, n, first="123456789"):
    return r.choice(first) + "".join(r.choice("0123456789") for _ in range(n - 1))


def letters(r, n):
    return "".join(r.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(n))


def company_pan(r):
    return letters(r, 3) + r.choice("CFTH") + letters(r, 1) + digits(r, 4) + letters(r, 1)


def account(r, i):
    return digits(r, 14)


def failed(tmp_path, table, columns, rows=60, policy=None):
    """The checks that came out Failed, in two scans of different made-up data."""
    out = set()
    for seed in (11, 12):
        r, path = random.Random(seed), tmp_path / f"{seed}.db"
        con = sqlite3.connect(path)
        con.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, {', '.join(columns)}, created_at TEXT)")
        for i in range(rows):
            line = [i + 1, *(make(r, i) for make in columns.values()), f"2026-0{1 + i % 9}-1{i % 9}"]
            con.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(line))})", line)
        con.commit()
        con.close()
        d = scan_database(f"sqlite:///{path}", policy=policy)
        assert not d["errors"]
        got = {
            k for k, c in evaluate({"database": d}, {"database": "demo"})["checks"].items() if c["outcome"] == "Failed"
        }
        out |= {(seed, k) for k in got}
    return out


def text(form):
    """A sentence with a made-up number: {12} is replaced by twelve digits, {pan} by a PAN of a company, and so on."""

    def make(r, i):
        say = form.replace("{i}", str(i)).replace("{pan}", company_pan(r))
        return re.sub(r"\{(\d+)\}", lambda m: digits(r, int(m[1]), "23456789"), say)

    return make


IFSC = {"ifsc": lambda r, i: "SBIN0001234"}
NOT_PERSONAL = {
    # companies, tokens, masks
    "PANs of companies, every row searched": ("vendors", {"vendor_pan": lambda r, i: company_pan(r)}, 150),
    "PANs of companies in notes": ("purchase_notes", {"note": text("TDS certificate issued, PAN {pan}")}, 150),
    "random tokens": ("members", {"aadhaar_token": text("{12}")}, 100),
    "random badge numbers": ("visitors", {"access_card_number": text("{16}")}, 100),
    "masked UPI IDs": (
        "payments",
        {"upi_id": lambda r, i: f"{letters(r, 2).lower()}****{letters(r, 2).lower()}@okaxis"},
        90,
    ),
    "masked in capitals": ("payments", {"upi_id": lambda r, i: f"98XXXXXX{digits(r, 2)}@ybl"}, 90),
    "masked mail in a log": (
        "mail_log",
        {"mail": lambda r, i: f"{letters(r, 2).lower()}*****{letters(r, 2).lower()}@gmail.com"},
        60,
    ),
    "accounts of vendors": (
        "vendors",
        {"company": lambda r, i: f"Vendor {i} Pvt Ltd", "bank_account_no": account} | IFSC,
        60,
    ),
    "payment codes of shops": ("qr_codes", {"qr": lambda r, i: f"upi://pay?pa=mybrand{i:03d}@icici&pn=MyBrand"}, 60),
    # numbers of things
    "memory of a server": ("server_metrics", {"mem_total": lambda r, i: 8589934592}, 60),
    "dockets": ("courier_log", {"docket": lambda r, i: digits(r, 10, "98")}, 60),
    "an ID named contact": ("crm_sync_log", {"contact_id": lambda r, i: digits(r, 10, "98")}, 60),
    "codes with a counter": ("tickets", {"ticket_no": lambda r, i: f"HELPD{1000 + i}{letters(r, 1)}"}, 90),
    "uid inside fluid": ("app_log", {"line": text("fluid container {12} filled")}, 90),
    "uid of a request": ("app_log", {"line": text("request from uid {12}")}, 90),
    "card inside cardboard": ("app_log", {"line": text("cardboard roll {16}")}, 90),
    "a name before a date": (
        "desk_notes",
        {"note": lambda r, i: f"Approved by Abha 202603{10 + i % 18}{digits(r, 6)}"},
        60,
    ),
    "a time beside an IFSC": ("bank_branches", {"account_opened_ts": lambda r, i: 1700000000 + i * 1000} | IFSC, 60),
    "a phone in a bank table": ("bank_branches", {"account_limit_paise": lambda r, i: digits(r, 11)} | IFSC, 60),
    "a ledger": ("gl_accounts", {"bank_account_code": lambda r, i: 110200000 + i * 10}, 60),
    "a time of a health check": (
        "uptime_checks",
        {"health_check_id": lambda r, i: f"202603{10 + i % 18}{digits(r, 6)}"},
        60,
    ),
    "a planning tool": ("epics", {"epic_key": lambda r, i: f"PRJ{i:07d}"}, 60),
    "Delhi in a document number": ("dispatch_notes", {"dl_no": lambda r, i: f"DL01-2024-{digits(r, 7)}"}, 60),
    # sentences
    "an IMPS reference": ("desk_notes", {"note": text("your a/c no. XXXXXXXX1234 is credited (IMPS Ref no {12})")}, 90),
    "a NEFT number": ("desk_notes", {"note": text("NEFT {12} received at HDFC")}, 90),
    "a cloud account": ("desk_notes", {"note": text("AWS account {12} billed, paid by bank transfer")}, 90),
    "a payment number": ("desk_notes", {"note": text("payment {12} deposited in our account")}, 90),
    "a cover for a passport": (
        "desk_notes",
        {"note": lambda r, i: f"Passport cover P{digits(r, 7)} leather brown"},
        90,
    ),
    "a licence of a factory": (
        "desk_notes",
        {"note": lambda r, i: f"Factory licence KA052014{digits(r, 7)} renewed"},
        90,
    ),
    # one value of the organisation on every row
    "the own helpline": ("sms_log", {"body": text("Bill {i} is due. Questions? Call 9845012345")}, 80),
    "three own helplines": ("sms_log", {"body": lambda r, i: f"Bill {i} is due. Call 98450123{45 + i % 3}"}, 90),
    "the own UPI ID": ("sms_log", {"body": text("Bill {i} is due. Pay to mybrand@icici today")}, 80),
    "the own UPI ID in JSON": (
        "webhook_log",
        {"payload": lambda r, i: f'{{"merchant_vpa":"mybrand@icici","n":{i}}}'},
        80,
    ),
    # tables that are no logs, and machines
    "managers of warehouses": ("warehouse_managers", {"mobile": lambda r, i: mobile_like(r)}, 60),
    "audit firms": ("audit_firms", {"contact_email": lambda r, i: f"{letters(r, 6).lower()}@firm{i}.in"}, 60),
    "message numbers": (
        "mail_log",
        {"message_id": lambda r, i: f"<2026.{i}.{letters(r, 8).lower()}@mail.mybrand.in>"},
        60,
    ),
    "a service account": ("gcp_audit_log", {"principal": lambda r, i: f"job{i}@proj.iam.gserviceaccount.com"}, 60),
    "a mailbox of a team": (
        "mail_log",
        {"sender": lambda r, i: f"{('customercare', 'hello', 'bookings')[i % 3]}@mybrand.in"},
        60,
    ),
    "a server over SSH": ("deploy_log", {"remote": lambda r, i: f"release{i}@host{i}.mybrand.in:/srv/app"}, 60),
    "addresses inside a network": ("user_metrics", {"ip_address": lambda r, i: f"10.0.{i % 9}.{i + 1}"}, 60),
    "the network card of a router": (
        "network_metrics",
        {"mac_address": lambda r, i: f"3C:5A:B4:0{i % 9}:1F:2{i % 7}"},
        60,
    ),
    "a weather station": (
        "weather_log",
        {"location": lambda r, i: f"{r.uniform(9, 30):.5f}, {r.uniform(70, 90):.5f}"},
        60,
    ),
    "birth dates of cattle": ("cattle_log", {"dob": lambda r, i: f"2021-0{1 + i % 9}-1{i % 9}"}, 60),
    "the age of a cache": ("cache_metrics", {"age": lambda r, i: 20 + i}, 60),
}
MADE_UP = {  # in a copy for tests, where made-up data is what we advise
    "a counter as a mailbox": ("users", {"email": lambda r, i: f"user{i:05d}@test.mybrand.in"}, 60),
    "phones that follow each other": ("users", {"phone": lambda r, i: 9000000000 + i}, 60),
    "a hash as a mailbox": ("users", {"email": lambda r, i: f"{r.getrandbits(128):032x}@hashed.mybrand.in"}, 60),
    "only the year of birth": ("users", {"dob": lambda r, i: f"{1970 + i % 30}-01-01"}, 60),
}
PEOPLE = ("asha", "ravi", "meena", "imran", "farhan", "lakshmi")
mail = lambda r, i: f"{r.choice(PEOPLE)}.{letters(r, 4).lower()}{i}@gmail.com"  # noqa: E731
PERSONAL = {
    "six persons among 500 vendors": (
        "vendors",
        {"pan": lambda r, i: pan_like(r) if i % 80 == 0 else company_pan(r)},
        500,
    ),
    "Aadhaar numbers with typing errors": (
        *("members", {"aadhaar_no": lambda r, i: aadhaar_like(r) if i % 5 > 1 else digits(r, 12, "23456789")}, 90),
    ),
    "a token column with real numbers": ("members", {"aadhaar_token": lambda r, i: aadhaar_like(r)}, 60),
    "Aadhaar after its word": ("desk_notes", {"note": lambda r, i: f"aadhaar {aadhaar_like(r)} seen"}, 60),
    "a UPI ID": ("payments", {"upi_id": lambda r, i: f"{letters(r, 6).lower()}@okaxis"}, 60),
    "an address in bold": ("chat_log", {"line": lambda r, i: f"write to *{mail(r, i)}* please"}, 60),
    "an address in a mail header": ("mail_log", {"header": lambda r, i: f"From: Asha Rao <{mail(r, i)}>"}, 60),
    "a mailbox that is a phone number": ("mail_log", {"recipient": lambda r, i: f"{mobile_like(r)}@gmail.com"}, 60),
    "a phone column": ("sms_log", {"msisdn": lambda r, i: mobile_like(r)}, 60),
    "the receiver of an SMS": ("sms_log", {"recipient": lambda r, i: mobile_like(r)}, 60),
    "phones in text": ("app_log", {"line": lambda r, i: f"OTP sent to {mobile_like(r)}"}, 60),
    "one receiver on every row": ("app_log", {"line": text("OTP sent to 9845012345, try {i}")}, 60),
    "phones in a column with a Hindi name": ("call_log", {"फ़ोन": lambda r, i: mobile_like(r)}, 60),
    "PANs in a column of codes": ("customers", {"ref_code": lambda r, i: pan_like(r)}, 60),
    "one PAN on every row": ("app_log", {"line": lambda r, i: f"kyc retry {i} for PAN ABCPK1234F"}, 60),
    "bank accounts of customers": ("customers", {"bank_account_no": account} | IFSC, 60),
    "accounts for a payout": ("payouts", {"payee_acct": account, "amount": lambda r, i: i} | IFSC, 60),
    "a bank account in text": ("desk_notes", {"note": text("salary to bank account no {12} please")}, 60),
    "places of a ride": (
        "ride_log",
        {"user_id": lambda r, i: i, "location": lambda r, i: f"{r.uniform(9, 30):.5f}, {r.uniform(70, 90):.5f}"},
        60,
    ),
    "the address of a visitor": (
        "web_analytics",
        {"visitor_ip": lambda r, i: f"49.37.{r.randint(1, 250)}.{r.randint(1, 250)}"},
        60,
    ),
    "birth dates in a log": ("error_log", {"dob": lambda r, i: f"{1960 + i % 40}-0{1 + i % 9}-1{i % 9}"}, 60),
    "phones in an audit log": ("audit_log", {"mobile": lambda r, i: mobile_like(r)}, 60),
    "phones in an archive of a log": ("sms_log_archive_2025", {"mobile": lambda r, i: mobile_like(r)}, 60),
}


@pytest.mark.parametrize("name", NOT_PERSONAL)
def test_this_is_no_personal_value_so_it_is_no_fix(name, tmp_path):
    assert not failed(tmp_path, *NOT_PERSONAL[name])


@pytest.mark.parametrize("name", MADE_UP)
def test_made_up_data_in_a_copy_for_tests_is_a_question(name, tmp_path):
    assert not failed(tmp_path, *MADE_UP[name], policy=COPY)


@pytest.mark.parametrize("name", PERSONAL)
def test_the_real_case_beside_it_stays_a_fix(name, tmp_path):
    assert {seed for seed, _ in failed(tmp_path, *PERSONAL[name])} == {11, 12}


def test_real_looking_people_in_a_copy_for_tests_stay_a_fix(tmp_path):
    assert {seed for seed, _ in failed(tmp_path, "users", {"email": mail}, 60, COPY)} == {11, 12}
