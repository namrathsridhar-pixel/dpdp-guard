"""Checks that join what a scan saw with what stands in the records. Each only asks: "please look", never "wrong", because one
of the two sides is the word of a person. When there is nothing to ask, nothing is said: it is never a proof.

A vendor without a valid contract is an issue already (POL-005). Here it only gets the systems in which it was seen."""

from __future__ import annotations

from typing import Any

from . import policy, register
from .scanners import published

CHECKS: dict[str, dict[str, Any]] = {
    "REG-004": {
        "title": "The notice and your records name the same time to answer a complaint",
        "severity": "MAJOR",
        "issue": "The notice names another time to answer a complaint than your records",
        "ref": ["s.13(2)", "Rule 14(3)"],
        "remediation": "Decide which time is right, and write the same one in the notice and in your records.",
        "reason": "People may hold you to the time that you publish, and you work with the one in your records.",
    },
    "REG-005": {
        "title": "The notice and your records name the same contact",
        "severity": "MAJOR",
        "issue": "The notice names another contact than your records",
        "ref": ["s.8(9)", "Rule 9"],
        "remediation": "Find out which address is read, and write the same one in the notice and in your records.",
        "reason": "A request that arrives at an old address is not answered in time.",
    },
    "REG-006": {
        "title": "Every service that gets personal data is in your list of vendors",
        "severity": "MAJOR",
        "issue": "A service gets personal data, and your list of vendors does not fit",
        "ref": ["s.8(2)", "s.11(1)(b)"],
        "remediation": "Add the service to your list of vendors with its contract, or correct the entry that names it.",
        "reason": "A company that works for you may do so only under a valid contract (s.8(2)), and people can ask for its name.",
    },
}


def own_contacts(profile: dict) -> dict:
    """What a scan compares with the notice. It is given to the scan of an own website and is not kept there."""
    c = profile.get("contacts") or {}
    return {"dpo": c.get("dpo_email") or "", "grievance": c.get("grievance_email") or ""}


def notice_lines(seen: dict, profile: dict) -> list[tuple[str, str, str]]:
    """[(check, key, what is different)] for the notice of one website. seen: published.compare."""
    if not seen:
        return []
    out, days = [], (profile.get("contacts") or {}).get("response_days")
    if published.differs(seen.get("days") or [], days):
        stated = " and ".join(f"{d:g}" for d in seen["days"])
        out.append(("REG-004", "reply time", f"The notice says {stated} days for a complaint, your records say {days}"))
    for k, what in (("contact", "privacy questions"), ("complaints", "complaints")):
        if seen.get(k) == "other":
            out.append(("REG-005", what, f"The notice names another e-mail address for {what} than your records"))
    return out


def vendor_lines(services, rows: list[dict], profile: dict, aside=()) -> list[tuple[str, str, str]]:
    """[(check, key, what does not fit)] for the services that scans saw. aside: services that somebody said are no vendor."""
    names = policy.processor_names(profile)
    services = [s for s in services if s not in aside]
    if not services:
        return []
    if (profile.get("vendor_terms") or {}).get("uses_vendors") == "No":
        some = ", ".join(sorted(services)[:5]) + (f" and {len(services) - 5} more" if len(services) > 5 else "")
        return [("REG-006", "no vendors", f"Your records say that you have no vendors, and we saw {some}")]
    return [
        ("REG-006", name, f"{name} is named in your data register, but it is not in your list of vendors")
        for name in sorted(services)
        if names and not register.is_declared(name, [], names) and register.is_declared(name, rows, ())
    ]


def of_report(report: dict, rows: list[dict], profile: dict, aside=()) -> list[dict]:
    """The checks for one scan of the organisation, in the shape of register.compare."""
    from . import points

    web = (report.get("inventory") or {}).get("website") or {}
    lines = notice_lines(web.get("published") or {}, profile)
    lines += vendor_lines(register.observed(report)[1], rows, profile, aside)
    out = []
    for rid in CHECKS:
        if found := [text for r, _key, text in lines if r == rid]:
            c = CHECKS[rid]
            words = {k: c[k] for k in ("title", "issue", "ref", "remediation", "reason")}
            it = points.control(rid, "register", "Needs Review", c["severity"], **words, evidence=found)
            it["key"], it["count"], it["decision"] = f"register:{rid}", 0, None
            out.append(it)
    return out


def seen_in(line: str, services: dict[str, list[str]]) -> list[str]:
    """In which systems the vendor of a line such as "Razorpay: No contract" was seen by a scan."""
    name = line.split(":")[0]
    return sorted({s for service, at in services.items() if register.is_declared(service, [], [name]) for s in at})
