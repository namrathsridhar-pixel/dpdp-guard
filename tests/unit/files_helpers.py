"""Made-up files for the tests of the file source (scanners/files.py). Every value is invented here and remembered, and
scan() looks for all of them in everything that a scan gives back: the result, the progress lines and the live findings.
None may ever come out."""

from __future__ import annotations

import csv
import io
import json
import random
import zipfile
from pathlib import Path

import phonenumbers

from dpdp_guard import engine, live
from dpdp_guard.validators import luhn_ok, verhoeff_ok

FIRST = "Asha Ravi Meher Farhan Gurpreet Nandini Savitri Ibrahim Pooja Suresh Anjali Kavya Tenzin Harjot".split()
LAST = "Verma Sharma Hawla Boro Khan Gill Rao Yadav Ansari Das Naik Patel Reddy Lepcha".split()
CITIES = "Pune Kochi Surat Indore Guwahati Mysuru".split()
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"


class Made:
    """Invented values, all of them remembered."""

    def __init__(self, seed: int = 7):
        self.r, self.values = random.Random(seed), set()

    def keep(self, v: str) -> str:
        self.values.add(v)
        return v

    def digits(self, n: int, first: str = "123456789") -> str:
        return self.r.choice(first) + "".join(self.r.choice("0123456789") for _ in range(n - 1))

    def letters(self, n: int) -> str:
        return "".join(self.r.choice(LETTERS) for _ in range(n))

    def aadhaar(self) -> str:
        while not verhoeff_ok(v := self.digits(12, "23456789")):
            pass
        return self.keep(v)

    def card(self) -> str:
        while not luhn_ok(v := "4" + self.digits(15)):
            pass
        return self.keep(v)

    def pan(self) -> str:
        return self.keep(f"{self.letters(3)}P{self.letters(1)}{self.digits(4)}{self.letters(1)}")

    def phone(self) -> str:
        """A mobile number: the phone rule leaves fixed lines out."""
        mobile = (phonenumbers.PhoneNumberType.MOBILE, phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE)
        while phonenumbers.number_type(phonenumbers.parse(v := self.digits(10, "6789"), "IN")) not in mobile:
            pass
        return self.keep(v)

    def account(self) -> str:
        return self.keep(self.digits(14))

    def name(self) -> str:
        return self.keep(f"{self.r.choice(FIRST)} {self.r.choice(LAST)}")

    def email(self) -> str:
        return self.keep(f"{self.r.choice(FIRST).lower()}{self.r.randint(100, 9999)}@gmail.com")

    def day(self, first: int = 2026, last: int = 2026) -> str:
        return f"{self.r.randint(first, last)}-{self.r.randint(1, 12):02}-{self.r.randint(1, 28):02}"

    def people(self, n: int = 60) -> list[list[str]]:
        """A list of customers with its line of names."""
        rows = [[self.name(), self.phone(), self.aadhaar(), self.r.choice(CITIES), self.day()] for _ in range(n)]
        return [["Name", "Mobile No.", "Aadhaar No.", "City", "Joined On"], *rows]


def text(rows: list[list], sep: str = ",", end: str = "\r\n") -> str:
    out = io.StringIO()
    csv.writer(out, delimiter=sep, lineterminator=end).writerows(rows)
    return out.getvalue()


def put(folder: Path, name: str, content) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


def xlsx(sheets: dict[str, list[list]], change=lambda wb: None) -> bytes:
    """A workbook made by openpyxl. change(workbook) may hide, merge or format before it is saved."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    change(wb)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def raw_xlsx(sheets: dict[str, str], extra: dict[str, str | bytes] | None = None, workbook: str = "") -> bytes:
    """A workbook written by hand: {name of the sheet: what stands inside <worksheet>}. extra: more parts, or others."""
    listed = "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1))
    links = "".join(
        f'<Relationship Id="rId{i}" Type="{RELS}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    parts: dict[str, str | bytes] = {
        "_rels/.rels": f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook {MAIN} xmlns:r="{RELS}">{workbook}<sheets>{listed}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{links}</Relationships>',
    }
    for i, inside in enumerate(sheets.values(), 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = f"<worksheet {MAIN}>{inside}</worksheet>"
    return zipped(parts | (extra or {}))


def zipped(parts: dict[str, str | bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return out.getvalue()


def scan(place, made: Made | None = None, **kw) -> dict:
    """The result of a scan, after every invented value was looked for in all that came out of it."""
    from dpdp_guard.scanners import files

    said: list = []
    seen: list = []
    with live.capture(seen.append):
        out = files.scan_files(place, progress=said.append, **kw)
    everything = json.dumps([out, said, seen], default=_plain, ensure_ascii=False)
    for v in sorted(made.values) if made else ():
        assert v not in everything, "a value came out"
    return out


def _plain(x):
    return sorted(x, key=str) if isinstance(x, set | frozenset) else str(x)


def report(out: dict) -> dict:
    """The result as the app keeps it, like the one of a database."""
    r = engine.evaluate({"database": out}, {"database": out["inventory"]["label"]})
    r["inventory"], r["stats"] = {"database": out["inventory"]}, {"database": out["stats"]}
    r["meta"] = {"scan_date": "2026-12-23"}
    return engine.reviewed(r, {})


def outcome(out: dict, rule: str) -> str:
    return engine.evaluate({"database": out}, {"database": "x"})["checks"][rule]["outcome"]


def why(out: dict, rule: str) -> str:
    return " ".join(map(str, engine.evaluate({"database": out}, {"database": "x"})["checks"][rule]["evidence"]))


def tables(out: dict) -> dict[str, list[str]]:
    """{table: its columns}, in the order of the file."""
    found: dict[str, list[str]] = {}
    for c in out["inventory"]["columns"]:
        found.setdefault(c["table"], []).append(c["column"])
    return found


def held(out: dict, table: str, column: str) -> dict:
    """What the result says about one column that holds personal data; {} when it is not among them."""
    t = next((t for t in out["inventory"]["tables"] if t["name"] == table), {"columns": []})
    return next((c for c in t["columns"] if c["name"] == column), {})


def kinds(out: dict, table: str, column: str) -> set[str]:
    """The types whose values were recognised in one column."""
    c = held(out, table, column)
    return {k for k, v in (c.get("values") or {}).items() if v["count"]} | set(c.get("observed") or {})


def read(out: dict, table: str) -> dict:
    """What the result says about the file behind a table."""
    return next(x for x in out["inventory"]["files"]["read"] if x["table"] == table)


def notes(out: dict, table: str) -> str:
    return " ".join(read(out, table)["notes"])
