"""Data register: what the organisation declares, compared with what its scans found (specs/08-criteria.md §4).

Finding personal data is never a violation by itself. It becomes a gap when it is undeclared, or declared without
a purpose, a legal basis or a retention period. Only organisation scans are compared: a public check of someone
else's website says nothing about this organisation's register.

Nothing here reads or stores personal values: only categories, field names, page or file locations, and service names.
"""

from __future__ import annotations

from typing import Any

from . import datatypes, points

# Website form categories (website_v1.yaml) -> register categories (pii_fields.yaml).
WEB_CATEGORY = datatypes.WEB_CATEGORY
NOT_REGISTERED = {"CREDENTIAL"}  # sign-in secrets are a security matter, not a purpose to declare
BASES = ["Consent (s.6)", "Legitimate use (s.7)", "Legal obligation (s.7)", "Employment (s.7(i))"]

CHECKS = {
    "REG-001": {
        "title": "Every type of personal data found is declared in the data register",
        "severity": "MAJOR",
        "issue": "Personal data collected but not declared",
        "ref": ["s.5(1)", "s.6(1)", "Rule 3(b)"],
        "remediation": "Declare each type of personal data in the data register with its purpose, legal basis "
        "and retention period, or stop collecting it.",
        "reason": "The Act requires a specified purpose for personal data and a notice that names it. "
        "Data that nobody has declared usually has no stated purpose, notice or retention.",
    },
    "REG-002": {
        "title": "Each declared type has a purpose, a legal basis and a retention period",
        "severity": "MINOR",
        "issue": "Declared data is missing its purpose, legal basis or retention",
        "ref": ["s.5(1)(i)", "s.8(7)", "Rule 3(b)", "Rule 8"],
        "remediation": "Complete the purpose, legal basis and retention period for each row of the data register.",
        "reason": "Purpose and legal basis decide whether processing is lawful; retention decides when data "
        "must be erased (s.8(7), Rule 8).",
    },
    "REG-003": {
        "title": "Every third-party service receiving data is declared",
        "severity": "MAJOR",
        "issue": "Third-party services not declared",
        "ref": ["s.8(2)", "s.6(1)"],
        "remediation": "Add each analytics, advertising or processing service to 'Shared with' for the data "
        "it receives, with a processor contract, or remove the service.",
        "reason": "Personal data may be shared with a processor only under a valid contract, and people must "
        "be told who receives their data.",
    },
}


def options(custom=()):
    """Register categories, in a stable order, with labels. custom: the organisation's own types."""
    cats = datatypes.categories(custom)
    return [(k, v["label"], bool(v.get("sensitive"))) for k, v in cats.items() if k not in NOT_REGISTERED]


def observed(report):
    """Categories and services the scan saw, with where. Never values."""
    cats: dict[str, Any] = {}
    services: dict[str, Any] = {}

    def add(cat, where):
        if cat in NOT_REGISTERED:
            return
        cats.setdefault(cat, [])
        if where not in cats[cat] and len(cats[cat]) < 6:
            cats[cat].append(where)

    inv = report.get("inventory") or {}
    web = inv.get("website") or {}
    for f in web.get("forms") or []:
        exact = set(f.get("types") or [])  # each field in the shared list of types; absent in older reports
        for t in sorted(exact):
            add(t, "Website form · " + _short(f.get("url", "")))
        for c in f.get("pii") or []:
            group = WEB_CATEGORY.get(c)
            if group and not exact & set(
                group
            ):  # a form asking for "government ID" is declared if any ID type is declared
                add(group[0] if len(group) == 1 else "|".join(group), "Website form · " + _short(f.get("url", "")))
    for t in web.get("trackers") or []:
        services.setdefault(t["name"], "Website · " + (t.get("host") or ""))
    repo = inv.get("repo") or {}
    for f in repo.get("pii_fields") or []:
        add(f["category"], "Code · " + ", ".join(sorted(f.get("files") or [])[:2]))
    for s in repo.get("sdks") or []:
        services.setdefault(s["name"], "Code · " + s.get("manifest", ""))
    db = inv.get("database") or {}
    for t in db.get("tables") or []:
        for c in t.get("columns") or []:
            # the column name, and identifiers found in sampled values (category names only, never the values)
            for cat in ([c["category"]] if c.get("category") else []) + sorted(c.get("values") or {}):
                add(cat, f"Database · {t['name']}.{c['name']}")
    return cats, services


def _short(url):
    return url.split("?")[0].split("#")[0].replace("https://", "").replace("http://", "")


def _declared(rows):
    cats = {r["category"] for r in rows}
    shared = " ".join((r.get("shared_with") or "") for r in rows).lower()
    return cats, shared


def compare(report, rows, processors=(), custom=()):
    """Data-register checks for one organisation scan, in the shape of points.control items.

    processors: names from the policy profile; a service named there counts as declared (REG-003)."""
    meta = report.get("meta") or {}
    if meta.get("scan_type") == "public" or rows is None:
        return []
    labels = {k: v for k, v, _ in options(custom)}
    labels.update(
        {
            "|".join(g): n
            for n, g in (
                ("Government ID", WEB_CATEGORY["government_id"]),
                ("Financial details", WEB_CATEGORY["financial"]),
            )
        }
    )
    cats, services = observed(report)
    declared, shared = _declared(rows)
    shared = (shared + " " + " ".join(processors)).lower()
    out = []

    def item(rid, outcome, evidence):
        c = CHECKS[rid]
        it = points.control(
            rid,
            "register",
            outcome,
            c["severity"],
            title=c["title"],
            issue=c["issue"],
            ref=c["ref"],
            remediation=c["remediation"],
            reason=c["reason"],
            evidence=evidence,
        )
        it["key"], it["count"], it["decision"] = f"register:{rid}", 0, None
        return it

    if cats:
        missing = [k for k in cats if not set(k.split("|")) & declared]
        if missing:
            it = item(
                "REG-001",
                "Failed",
                [f"{labels.get(k, k)} found but not declared · {'; '.join(cats[k])}" for k in missing],
            )
            it["declare"] = [{"key": k, "label": labels.get(k, k), "focus": k.split("|")[0]} for k in missing]
            out.append(it)
        else:
            out.append(
                item("REG-001", "Passed", [f"{labels.get(k, k)} declared · found at {cats[k][0]}" for k in cats])
            )
    if rows:
        incomplete = [r for r in rows if not (r.get("purpose") and r.get("basis") and r.get("retention"))]
        if incomplete:
            out.append(
                item(
                    "REG-002",
                    "Failed",
                    [
                        f"{labels.get(r['category'], r['category'])}: missing "
                        + ", ".join(
                            n
                            for n, k in (("purpose", "purpose"), ("legal basis", "basis"), ("retention", "retention"))
                            if not r.get(k)
                        )
                        for r in incomplete
                    ],
                )
            )
        else:
            out.append(
                item(
                    "REG-002",
                    "Passed",
                    [
                        f"{labels.get(r['category'], r['category'])}: {r['purpose']} · "
                        f"{r['basis']} · kept {r['retention']}"
                        for r in rows[:8]
                    ],
                )
            )
    if services:
        undeclared = [n for n in services if n.lower() not in shared]
        if undeclared:
            out.append(
                item(
                    "REG-003", "Failed", [f"{n} receives data but is not declared · {services[n]}" for n in undeclared]
                )
            )
        else:
            out.append(item("REG-003", "Passed", [f"{n} declared · seen at {services[n]}" for n in services]))
    return out


# ---------------------------------------------------------------- import from a record of processing (brief §9)
COLUMNS = {
    "category": ("category", "type of personal data", "data category", "personal data", "data"),
    "purpose": ("purpose", "purposes", "why"),
    "basis": ("legal basis", "basis", "lawful basis"),
    "retention": ("retention", "retention period", "how long", "kept for"),
    "shared_with": ("shared with", "recipients", "processors", "third parties"),
    "collected_at": ("where collected", "collected at", "source", "collection point"),
}
SYNONYMS = {
    "email address": "EMAIL",
    "e-mail": "EMAIL",
    "mobile number": "PHONE",
    "phone": "PHONE",
    "mobile": "PHONE",
    "full name": "NAME",
    "name": "NAME",
    "aadhaar": "AADHAAR",
    "pan": "PAN",
    "date of birth": "DOB",
    "dob": "DOB",
    "address": "ADDRESS",
    "ip address": "DEVICE_ID",
    "device id": "DEVICE_ID",
    "bank account": "BANK",
    "card number": "CARD",
    "employee code": "ISSUED_ID",
    "enrolment id": "ISSUED_ID",
    "location": "LOCATION",
    "health": "HEALTH",
    "gender": "GENDER",
    "upi": "UPI",
    "passport": "PASSPORT",
    "ration card": "GOV_ID",
}


def _basis(text):
    t = (text or "").lower()
    if not t:
        return ""
    for b in BASES:
        if b.lower().split(" (")[0] in t:
            return b
    return "Legitimate use (s.7)" if "legitimate" in t else ("Consent (s.6)" if "consent" in t else "")


def parse_rows(table: list[list[str]], custom=()):
    """A record of processing as rows of cells (CSV or the first sheet of an .xlsx). Returns (rows, problems).

    Categories are matched by key, label or common synonyms. Unknown categories and invalid legal bases are reported,
    never guessed."""
    if not table:
        return [], ["The file is empty"]
    head = [str(h or "").strip().lower() for h in table[0]]
    idx = {}
    for field, names in COLUMNS.items():
        for i, h in enumerate(head):
            if h in names:
                idx[field] = i
                break
    if "category" not in idx:
        return [], [
            "No 'Category' column found. Use the headings: Category, Purpose, Legal basis, Retention, Shared with"
        ]
    labels = {label.lower(): k for k, label, _ in options(custom)}
    keys = {k for k, _, _ in options(custom)}
    out, problems = [], []
    for n, row in enumerate(table[1:], start=2):
        cell = lambda f: str(row[idx[f]] or "").strip() if f in idx and idx[f] < len(row) else ""
        raw = cell("category")
        if not raw:
            continue
        cat = raw.upper() if raw.upper() in keys else labels.get(raw.lower()) or SYNONYMS.get(raw.lower())
        if not cat:
            problems.append(f"Row {n}: '{raw[:40]}' is not a known type of personal data")
            continue
        basis = _basis(cell("basis"))
        if cell("basis") and not basis:
            problems.append(f"Row {n}: legal basis '{cell('basis')[:40]}' is not one of {', '.join(BASES)}")
        out.append(
            {
                "category": cat,
                "purpose": cell("purpose")[:300],
                "basis": basis,
                "retention": cell("retention")[:120],
                "shared_with": cell("shared_with")[:300],
                "collected_at": cell("collected_at")[:300],
            }
        )
    return out[:200], problems[:50]


def read_table(filename: str, data: bytes):
    """CSV (UTF-8, with or without BOM) or Excel .xlsx: the first sheet. Formulas are read as stored values."""
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        import io

        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True, max_row=500)]
    import csv
    import io

    text = data.decode("utf-8-sig", errors="replace")
    return list(csv.reader(io.StringIO(text)))[:500]


def suggest_purposes(report) -> dict:
    """Purpose wording from the website's own privacy notice, per category (brief §9: 'suggest purposes').
    Only sentences the scan already kept as evidence; a suggestion is pre-filled for a person to confirm."""
    words = {
        "EMAIL": ("email",),
        "PHONE": ("phone", "mobile"),
        "NAME": ("name",),
        "ADDRESS": ("address",),
        "DOB": ("date of birth", "age"),
        "AADHAAR": ("aadhaar",),
        "PAN": ("pan ",),
    }
    rules = ((report or {}).get("website") or {}).get("rules") or {}
    sentences = []
    for inst in (rules.get("WEB-NOT-002") or {}).get("instances") or []:
        ev = inst.get("evidence")
        for e in [ev] if isinstance(ev, str) else ev or []:
            sentences += [
                x.strip()
                for x in str(e).replace("“", "").replace("”", "").split(".")
                if "purpose" in x.lower() or " to " in x.lower()
            ]
    out = {}
    for cat, ws in words.items():
        hit = next((x for x in sentences if any(w in x.lower() for w in ws)), None)
        if hit:
            out[cat] = hit[:200]
    return out
