"""Builds demo/sample-db/shop.sqlite: a small synthetic database for trying the database scanner.
All values are synthetic test values (valid formats/checksums, not real people)."""
import sqlite3
import sys
from pathlib import Path

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("shop.sqlite")
out.unlink(missing_ok=True)
c = sqlite3.connect(out)
c.executescript("""
CREATE TABLE customers(id INTEGER PRIMARY KEY, full_name TEXT, mobile TEXT, aadhaar_no TEXT, pan_number TEXT, date_of_birth TEXT);
CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT, password_hash TEXT, created_at TEXT);
CREATE TABLE app_logs(id INTEGER PRIMARY KEY, message TEXT, created_at TEXT);
CREATE TABLE students(id INTEGER PRIMARY KEY, student_name TEXT, age_years INTEGER, guardian_name TEXT, created_at TEXT);
CREATE TABLE products(id INTEGER PRIMARY KEY, title TEXT, price INTEGER);
""")
for i in range(40):
    c.execute("INSERT INTO customers(full_name, mobile, aadhaar_no, pan_number, date_of_birth) VALUES(?,?,?,?,?)",
              (f"Test User {i}", "+91 98765 43210", "4987 5632 1010", "ABCPE1234F", "1990-01-01"))
    c.execute("INSERT INTO users(email, password_hash, created_at) VALUES(?,?,?)",
              (f"user{i}@example.in", "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$abc", "2026-01-01"))
    c.execute("INSERT INTO app_logs(message, created_at) VALUES(?,?)", (f"OTP sent to mobile +91 98765 43210 (req {i})", "2026-01-01"))
    c.execute("INSERT INTO students(student_name, age_years, guardian_name, created_at) VALUES(?,?,?,?)", (f"Student {i}", 12, "Guardian", "2026-01-01"))
    c.execute("INSERT INTO products(title, price) VALUES(?,?)", (f"Item {i}", 100 + i))
c.commit()
print(out)
