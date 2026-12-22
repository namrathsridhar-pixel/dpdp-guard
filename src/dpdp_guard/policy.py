"""Organisation policy used by scans (brief §9).

What the organisation declares is compared with what scans find. This module turns declarations into the small,
value-free inputs the scanners need (retention periods in days per category, confirmed consent-to-processing links).
"""

from __future__ import annotations

import re

from . import storage

UNITS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30, "year": 365, "years": 365}
RETENTION = re.compile(r"(\d{1,4})\s*(days?|weeks?|months?|years?)\b", re.I)


def retention_days(text: str | None) -> int | None:
    """'3 years after the account closes' -> 1095. None when the period is not a plain number of days, weeks, months
    or years (e.g. 'as long as needed'): such a period cannot be checked and is reported by REG-002/POL checks."""
    m = RETENTION.search(text or "")
    if not m:
        return None
    return int(m.group(1)) * UNITS[m.group(2).lower()]


def declared_retention(rows) -> dict[str, int]:
    """Longest declared retention, in days, for each data category."""
    out = {}
    for r in rows or []:
        days = retention_days(r.get("retention"))
        if days:
            out[r["category"]] = max(days, out.get(r["category"], 0))
    return out


def database_policy(src: dict, org_id: str = "default") -> dict:
    """Inputs for the database scan of one saved connection (organisation scans only)."""
    settings = (src or {}).get("settings") or {}
    links = [l for l in settings.get("consent_links") or [] if isinstance(l, dict)]
    rows, own = storage.register_rows(org_id), own_types(org_id)
    return {
        "retention_days": declared_retention(rows),
        "consent_links": links[:10],
        "declared": sorted({r["category"] for r in rows}) if rows else None,
        # a type of your own marked sensitive is protected like a PAN; it can need review but never fails a check
        "protection": {**stricter_tiers(storage.policy_get(org_id)), **{t["key"]: "B" for t in own if t["sensitive"]}},
        "custom_types": own,
        "non_production": bool(settings.get("non_production")),
    }


def own_types(org_id: str = "default") -> list[dict]:
    """The organisation's own data types, as the scanners need them."""
    return [{k: t[k] for k in ("key", "name", "sensitive", "pattern", "words")} for t in storage.custom_types(org_id)]


def stricter_tiers(profile: dict) -> dict[str, str]:
    """The types this organisation protects more strictly than the default ({CATEGORY: tier}); never looser."""
    from . import protection

    chosen = profile.get("protection") or {}
    return {
        k: v
        for k, v in chosen.items()
        if k in protection.types() and protection.tighten(k, v) != protection.default_tier(k)
    }


# ---------------------------------------------------------------- the policy profile (brief §9)
CONTRACT = ["Signed", "In negotiation", "No contract"]
YESNO = ["Yes", "No", "Not sure"]
SECTIONS = ("processors", "purposes", "contacts", "breach", "children", "sdf", "protection")

CHECKS = {
    "POL-001": {
        "title": "Grievances are answered within 90 days",
        "severity": "MAJOR",
        "criterion": "rights",
        "issue": "Grievance response time is longer than 90 days or not set",
        "ref": ["s.13", "Rule 14(3)"],
        "remediation": "Set a grievance response time of 90 days or less in the policy profile and publish it.",
        "reason": "Rule 14(3) requires a grievance to be responded to within a period not exceeding 90 days.",
    },
    "POL-002": {
        "title": "A Data Protection Officer or privacy contact and a grievance route are named",
        "severity": "MAJOR",
        "criterion": "rights",
        "issue": "No privacy contact or grievance route declared",
        "ref": ["s.8(9)", "s.8(10)", "Rule 9"],
        "remediation": "Name the person who answers privacy questions (the DPO for a Significant Data Fiduciary) "
        "with a business email, and the grievance contact.",
        "reason": "The business contact information of that person must be published and included in every response.",
    },
    "POL-003": {
        "title": "A breach plan names an owner and a detailed Board report within 72 hours",
        "severity": "MAJOR",
        "criterion": "breach",
        "issue": "Breach plan has no owner or misses the 72-hour report",
        "ref": ["s.8(6)", "Rule 7(2)(b)"],
        "remediation": "Name the breach owner and commit to the detailed report to the Board within 72 hours.",
        "reason": "Rule 7(2)(b): a detailed report to the Board within 72 hours of becoming aware of a breach.",
    },
    "POL-004": {
        "title": "Children's data has a verifiable parental-consent method",
        "severity": "CRITICAL",
        "criterion": "children",
        "issue": "Children's data is processed with no verification method declared",
        "ref": ["s.9(1)", "Rule 10"],
        "remediation": "Declare how a parent's identity and age are verified before a child's data is processed "
        "(Rule 10(1): reliable details already held, or a virtual token from an authorised entity).",
        "reason": "Verifiable consent of the parent is required before processing a child's personal data.",
    },
    "POL-005": {
        "title": "Every processor has a signed contract",
        "severity": "MAJOR",
        "criterion": "sharing",
        "issue": "Processors without a signed or current contract",
        "ref": ["s.8(2)", "Rule 6(1)(f)"],
        "remediation": "Sign a contract with each processor that requires Rule 6 safeguards, breach notice and erasure.",
        "reason": "A processor may process personal data only under a valid contract.",
    },
    "POL-006": {
        "title": "Consent purposes are tied to a notice version",
        "severity": "MINOR",
        "criterion": "notice",
        "issue": "Consent purposes without a notice version",
        "ref": ["s.5(1)", "s.6(10)", "Rule 3"],
        "remediation": "Record which notice version each consent purpose was collected under.",
        "reason": "To prove consent you must show the notice that accompanied the request (s.6(10)).",
    },
    "POL-007": {
        "title": "Significant Data Fiduciary status is declared",
        "severity": "MINOR",
        "criterion": "governance",
        "issue": "Significant Data Fiduciary status not declared",
        "ref": ["s.10", "Rule 13"],
        "remediation": "Record whether the Central Government has notified you as a Significant Data Fiduciary. "
        "If yes, the DPIA, audit and DPO duties apply.",
        "reason": "Additional duties apply to a Significant Data Fiduciary (s.10, Rule 13).",
    },
}


def _clean(v, n=200):
    return str(v or "").strip()[:n]


def normalise(section: str, form) -> object:
    """Form fields to a stored section. Only labels and contacts: never personal data about customers."""
    get = form.get
    if section == "processors":
        names = form.getlist("name") if hasattr(form, "getlist") else form.get("name", [])
        rows = []
        for i, name in enumerate(names):
            if not _clean(name):
                continue
            pick = lambda k, d="": (
                (form.getlist(k) if hasattr(form, "getlist") else form.get(k, []))[i]
                if i < len(form.getlist(k) if hasattr(form, "getlist") else form.get(k, []))
                else d
            )
            contract = _clean(pick("contract"), 40)
            rows.append(
                {
                    "name": _clean(name, 120),
                    "service": _clean(pick("service"), 160),
                    "country": _clean(pick("country"), 60) or "India",
                    "contract": contract if contract in CONTRACT else "No contract",
                    "expires": _clean(pick("expires"), 10),
                    "categories": _clean(pick("categories"), 200),
                }
            )
        return rows[:100]
    if section == "purposes":
        names = form.getlist("purpose") if hasattr(form, "getlist") else form.get("purpose", [])
        out = []
        for i, p in enumerate(names):
            if not _clean(p):
                continue
            nv = form.getlist("notice_version") if hasattr(form, "getlist") else form.get("notice_version", [])
            opt = form.getlist("optional") if hasattr(form, "getlist") else form.get("optional", [])
            out.append(
                {
                    "purpose": _clean(p, 160),
                    "notice_version": _clean(nv[i] if i < len(nv) else "", 40),
                    "optional": (opt[i] if i < len(opt) else "") in ("Yes", "yes", "on", "1"),
                }
            )
        return out[:50]
    if section == "contacts":
        days = _clean(get("response_days"), 4)
        return {
            "dpo_name": _clean(get("dpo_name"), 120),
            "dpo_email": _clean(get("dpo_email"), 120),
            "grievance_email": _clean(get("grievance_email"), 120),
            "grievance_url": _clean(get("grievance_url"), 200),
            "response_days": int(days) if days.isdigit() else None,
        }
    if section == "breach":
        hours = _clean(get("board_report_hours"), 4)
        return {
            "owner": _clean(get("owner"), 120),
            "board_report_hours": int(hours) if hours.isdigit() else None,
            "plan": _clean(get("plan"), 200),
            "tested": _clean(get("tested"), 10),
        }
    if section == "children":
        v = _clean(get("processes_children"), 10)
        return {"processes_children": v if v in YESNO else "Not sure", "method": _clean(get("method"), 300)}
    if section == "sdf":
        v = _clean(get("status"), 10)
        return {"status": v if v in YESNO else "Not sure", "notified_on": _clean(get("notified_on"), 10)}
    if section == "protection":  # only stricter choices are kept: the default can never be loosened
        from . import protection

        picked = {k: _clean(get(f"tier_{k}"), 1).upper() for k in protection.types()}
        return {k: v for k, v in picked.items() if v and protection.tighten(k, v) != protection.default_tier(k)}
    raise ValueError(section)


def protection_rows(profile: dict) -> list[dict]:
    """The Protection policy section: each type, the default tier, the tier that applies and what may be chosen."""
    from . import protection, rulepack

    cats = rulepack.load()["pii"]["categories"]
    chosen = stricter_tiers(profile)
    out = []
    for k, spec in protection.types().items():
        t = protection.tier(k, chosen)
        out.append(
            {
                "key": k,
                "label": (cats.get(k) or {}).get("label", k),
                "default": protection.default_tier(k),
                "tier": t,
                "required": protection.required_text(k, t),
                "options": [(o, protection.tier_label(o)) for o in protection.allowed_tiers(k)],
                "sector": spec.get("sector", ""),
            }
        )
    return out


def checks(profile: dict, today=None) -> list[dict]:
    """Policy against the law: POL-001..007 in the shape of points.control items. On a scan of the organisation's own
    saved source they count in the Compliance score with their severity weights (app.org_checks, points.compute)."""
    from datetime import date

    from . import points

    today = today or date.today()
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
        it["key"], it["count"], it["decision"], it["policy"] = f"policy:{rid}", 0, None, True
        return it

    contacts = profile.get("contacts") or {}
    days = contacts.get("response_days")
    if days is None:
        out.append(item("POL-001", "Needs Review", ["No grievance response time declared"]))
    else:
        out.append(
            item(
                "POL-001", "Passed" if days <= 90 else "Failed", [f"Grievances answered within {days} days (limit 90)"]
            )
        )
    has_contact = bool(contacts.get("dpo_email") or contacts.get("dpo_name"))
    has_route = bool(contacts.get("grievance_email") or contacts.get("grievance_url"))
    out.append(
        item(
            "POL-002",
            "Passed" if has_contact and has_route else "Failed" if contacts else "Needs Review",
            [
                f"Privacy contact: {'declared' if has_contact else 'missing'} · grievance route: "
                f"{'declared' if has_route else 'missing'}"
            ],
        )
    )
    breach = profile.get("breach") or {}
    if not breach:
        out.append(item("POL-003", "Needs Review", ["No breach plan declared"]))
    else:
        hours = breach.get("board_report_hours")
        ok = bool(breach.get("owner")) and hours is not None and hours <= 72
        out.append(
            item(
                "POL-003",
                "Passed" if ok else "Failed",
                [
                    f"Owner: {'named' if breach.get('owner') else 'missing'} · detailed Board report within "
                    f"{hours if hours is not None else '?'} hours (limit 72)"
                ],
            )
        )
    kids = profile.get("children") or {}
    if kids.get("processes_children") == "Yes":
        out.append(
            item(
                "POL-004",
                "Passed" if kids.get("method") else "Failed",
                [f"Verification method: {kids['method']}" if kids.get("method") else "No verification method declared"],
            )
        )
    elif kids.get("processes_children") == "No":
        out.append(item("POL-004", "Not Applicable", ["You declared that you do not process children's data"]))
    else:
        out.append(item("POL-004", "Needs Review", ["Children's data: not declared"]))
    procs = profile.get("processors") or []
    if procs:
        bad = []
        for p in procs:
            exp = p.get("expires")
            expired = False
            try:
                expired = bool(exp) and date.fromisoformat(exp) < today
            except ValueError:
                pass
            if p.get("contract") != "Signed" or expired:
                bad.append(
                    f"{p['name']}: {'contract expired ' + exp if expired else (p.get('contract') or 'No contract')}"
                )
        out.append(
            item(
                "POL-005",
                "Failed" if bad else "Passed",
                bad or [f"{len(procs)} processor{'s' if len(procs) != 1 else ''}, all with signed contracts"],
            )
        )
    purposes = profile.get("purposes") or []
    if purposes:
        loose = [p["purpose"] for p in purposes if not p.get("notice_version")]
        out.append(
            item(
                "POL-006",
                "Failed" if loose else "Passed",
                [f"{p}: no notice version" for p in loose]
                or [f"{len(purposes)} purposes, each tied to a notice version"],
            )
        )
    sdf = (profile.get("sdf") or {}).get("status")
    out.append(
        item(
            "POL-007",
            "Passed" if sdf in ("Yes", "No") else "Needs Review",
            [f"Significant Data Fiduciary: {sdf or 'not declared'}"],
        )
    )
    return out


def processor_names(profile: dict) -> list[str]:
    """Names of the processors declared in the policy profile."""
    return [p["name"] for p in profile.get("processors") or [] if p.get("name")]


def transfers(profile: dict) -> list[dict]:
    """Processors outside India (s.16, Rule 15). No country is restricted yet; listed so it can be monitored."""
    return [p for p in profile.get("processors") or [] if (p.get("country") or "India").lower() != "india"]
