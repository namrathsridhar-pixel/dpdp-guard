"""Data register: what the organisation declares, compared with what its scans found (specs/08-criteria.md §4).

Finding personal data is never a violation by itself. It becomes a gap when it is undeclared, or declared without
a purpose, a legal basis or a retention period. Only organisation scans are compared: a public check of someone
else's website says nothing about this organisation's register.

Nothing here reads or stores personal values: only categories, field names, page or file locations, and service names.
"""
from __future__ import annotations

from . import points, rulepack

# Website form categories (website_v1.yaml) -> register categories (pii_fields.yaml).
WEB_CATEGORY = {"email": ["EMAIL"], "phone": ["PHONE"], "name": ["NAME"], "address": ["ADDRESS"],
                "date_of_birth": ["DOB"], "government_id": ["AADHAAR", "PAN", "PASSPORT", "VOTER_ID", "DRIVING_LICENSE"],
                "financial": ["BANK", "CARD", "UPI"]}
NOT_REGISTERED = {"CREDENTIAL"}  # sign-in secrets are a security matter, not a purpose to declare
BASES = ["Consent (s.6)", "Legitimate use (s.7)", "Legal obligation (s.7)", "Employment (s.7(i))"]

CHECKS = {
    "REG-001": {"title": "Every type of personal data found is declared in the data register", "severity": "MAJOR",
                "issue": "Personal data collected but not declared", "ref": ["s.5(1)", "s.6(1)", "Rule 3(b)"],
                "remediation": "Declare each type of personal data in the data register with its purpose, legal basis "
                               "and retention period, or stop collecting it.",
                "reason": "The Act requires a specified purpose for personal data and a notice that names it. "
                          "Data that nobody has declared usually has no stated purpose, notice or retention."},
    "REG-002": {"title": "Each declared type has a purpose, a legal basis and a retention period", "severity": "MINOR",
                "issue": "Declared data is missing its purpose, legal basis or retention", "ref": ["s.5(1)(i)", "s.8(7)", "Rule 3(b)", "Rule 8"],
                "remediation": "Complete the purpose, legal basis and retention period for each row of the data register.",
                "reason": "Purpose and legal basis decide whether processing is lawful; retention decides when data "
                          "must be erased (s.8(7), Rule 8)."},
    "REG-003": {"title": "Every third-party service receiving data is declared", "severity": "MAJOR",
                "issue": "Third-party services not declared", "ref": ["s.8(2)", "s.6(1)"],
                "remediation": "Add each analytics, advertising or processing service to 'Shared with' for the data "
                               "it receives, with a processor contract, or remove the service.",
                "reason": "Personal data may be shared with a processor only under a valid contract, and people must "
                          "be told who receives their data."},
}


def options():
    """Register categories, in a stable order, with labels."""
    cats = rulepack.load()["pii"]["categories"]
    return [(k, v["label"], bool(v.get("sensitive"))) for k, v in cats.items() if k not in NOT_REGISTERED]


def observed(report):
    """Categories and services the scan saw, with where. Never values."""
    cats, services = {}, {}

    def add(cat, where):
        if cat in NOT_REGISTERED:
            return
        cats.setdefault(cat, [])
        if where not in cats[cat] and len(cats[cat]) < 6:
            cats[cat].append(where)

    inv = report.get("inventory") or {}
    web = inv.get("website") or {}
    for f in web.get("forms") or []:
        for c in f.get("pii") or []:
            group = WEB_CATEGORY.get(c)
            if group:  # a form asking for "government ID" is declared if any ID type is declared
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


def compare(report, rows):
    """Data-register checks for one organisation scan, in the shape of points.control items."""
    meta = report.get("meta") or {}
    if meta.get("scan_type") == "public" or rows is None:
        return []
    labels = {k: v for k, v, _ in options()}
    labels.update({"|".join(g): n for n, g in (("Government ID", WEB_CATEGORY["government_id"]),
                                               ("Financial details", WEB_CATEGORY["financial"]))})
    cats, services = observed(report)
    declared, shared = _declared(rows)
    out = []

    def item(rid, outcome, evidence):
        c = CHECKS[rid]
        it = points.control(rid, "register", outcome, c["severity"], title=c["title"], issue=c["issue"], ref=c["ref"],
                            remediation=c["remediation"], reason=c["reason"], evidence=evidence)
        it["key"], it["count"], it["decision"] = f"register:{rid}", 0, None
        return it

    if cats:
        missing = [k for k in cats if not set(k.split("|")) & declared]
        if missing:
            out.append(item("REG-001", "Failed", [f"{labels.get(k, k)} found but not declared · {'; '.join(cats[k])}"
                                                 for k in missing]))
        else:
            out.append(item("REG-001", "Passed", [f"{labels.get(k, k)} declared · found at {cats[k][0]}" for k in cats]))
    if rows:
        incomplete = [r for r in rows if not (r.get("purpose") and r.get("basis") and r.get("retention"))]
        if incomplete:
            out.append(item("REG-002", "Failed", [
                f"{labels.get(r['category'], r['category'])}: missing " + ", ".join(
                    n for n, k in (("purpose", "purpose"), ("legal basis", "basis"), ("retention", "retention")) if not r.get(k))
                for r in incomplete]))
        else:
            out.append(item("REG-002", "Passed", [f"{labels.get(r['category'], r['category'])}: {r['purpose']} · "
                                                 f"{r['basis']} · kept {r['retention']}" for r in rows[:8]]))
    if services:
        undeclared = [n for n in services if n.lower() not in shared]
        if undeclared:
            out.append(item("REG-003", "Failed", [f"{n} receives data but is not declared · {services[n]}" for n in undeclared]))
        else:
            out.append(item("REG-003", "Passed", [f"{n} declared · seen at {services[n]}" for n in services]))
    return out
