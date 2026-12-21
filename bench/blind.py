"""Blind held-out set (owner request, 20 Dec 2026). Written and committed BEFORE it was ever run.

The earlier "held-out" sectors were not blind: their results were seen while the engine was tuned. This set uses six
new sectors, new vocabulary (table, field and file names), new vendors and rephrased notice text. Expected outcomes
come from the product specification (what a correct scanner must say), not from the engine's behaviour.

Rules for this file: it is run once per release with `python -m bench.accuracy --split blind --publish-blind`, its
result is published as measured, and the engine is never tuned against it. If a release changes the engine in a
way that this set would inform, a new blind set is written first.
"""

from __future__ import annotations

import json
import random

from bench.corpus import Scenario, _db, _repo, _svc, _web, aadhaar, pan, phone

BLIND_SECTORS = ["insurance", "travel", "telecom", "logistics", "media", "agritech"]
VOCAB = {
    "insurance": ("policyholder", "claim"),
    "travel": ("traveller", "booking"),
    "telecom": ("subscriber", "recharge"),
    "logistics": ("consignee", "shipment"),
    "media": ("viewer", "subscription"),
    "agritech": ("farmer", "harvest"),
}

# A privacy notice written in different words from every phrase list the engine was tuned on.
REPHRASED = (
    "Your privacy at a glance\n\n"
    "When you sign up we record your full name, mobile number and email ID. These are used only so that we "
    "can manage your {thing} and send you service alerts.\n\n"
    "Changed your mind? You may revoke your consent whenever you like through Consent Settings at /consent, "
    "or by emailing dataprotection@{sector}.example.\n\n"
    "You are entitled to obtain a summary of the personal data we hold about you, to have it corrected and "
    "to have it erased. Write to dataprotection@{sector}.example and we will act on your request.\n\n"
    "Someone you trust can be nominated to exercise these rights for you if you die or become incapacitated; "
    "email dataprotection@{sector}.example.\n\n"
    "Our Grievance Officer, reachable at grievance@{sector}.example, will respond to complaints within 30 days.\n\n"
    "Should our response not satisfy you, you can file a complaint with the Data Protection Board of India "
    "online at https://www.dpb.gov.in.\n"
)


def _rephrase(sector, thing):
    def m(o):
        text = REPHRASED.format(sector=sector, thing=thing)
        for d in o["notice_docs"]:
            d["text"] = text
        for pg in o["pages"]:
            if pg.get("url", "").endswith("privacy.html"):
                pg["text"] = text

    return m


def website(sector):
    who, thing = VOCAB[sector]
    out = []
    pos = {
        "WEB-CON-001": lambda o: o["journeys"]["before_choice"].update(
            services=[_svc("TikTok Pixel", "advertising", host="analytics.tiktok.com")]
        ),
        "WEB-CON-004": lambda o: o["journeys"]["reject"].update(
            services=[_svc("Criteo", "advertising", phase="reload", host="static.criteo.net")]
        ),
        "WEB-CON-003": lambda o: o["pages"][3]["forms"][0].update(
            checkboxes=[{"label": f"Yes, share my details with partner companies for {thing} offers", "checked": True}]
        ),
        "WEB-SEC-001": lambda o: o["pages"][3]["forms"][0].update(action_scheme="http"),
    }
    for rid, m in pos.items():
        out.append(Scenario(f"blind-web-{sector}-{rid}-pos", "website", sector, rid, "Failed", build=_web(m)))
    for rid in ("WEB-NOT-003", "WEB-NOT-004", "WEB-NOT-005", "WEB-GRV-001"):  # rephrased but complete notice
        out.append(
            Scenario(
                f"blind-web-{sector}-{rid}-rephrased",
                "website",
                sector,
                rid,
                "Passed",
                build=_web(_rephrase(sector, thing)),
            )
        )
    out.append(
        Scenario(
            f"blind-web-{sector}-tagmanager",
            "website",
            sector,
            "WEB-CON-001",
            "Needs Review",
            limitation="a tag manager's purpose is unknown",
            build=_web(
                lambda o: o["journeys"]["before_choice"].update(
                    services=[_svc("Google Tag Manager", "unclassified", host="www.googletagmanager.com")]
                )
            ),
        )
    )
    out.append(
        Scenario(
            f"blind-web-{sector}-keeplogged",
            "website",
            sector,
            "WEB-CON-003",
            "Not Applicable",
            build=_web(
                lambda o: o["pages"][3]["forms"][0].update(
                    checkboxes=[{"label": "Keep me logged in on this device", "checked": True}]
                )
            ),
        )
    )
    return out


def repository(sector, rng):
    who, thing = VOCAB[sector]
    out = []
    pos = {
        "java": {
            f"src/main/java/com/{sector}/{thing.title()}Fixtures.java": f'class {thing.title()}Fixtures {{\n  private static final String SAMPLE_UID = "{aadhaar(rng)}";\n}}\n'
        },
        "go": {f"internal/{thing}/seed.go": f'package {thing}\n\nconst testPAN = "{pan(rng)}"\n'},
        "yaml": {
            f"deploy/{thing}-values.yaml": f'{who}:\n  kyc:\n    permanent_account_number: {pan(rng)}\n    uid: "{aadhaar(rng)}"\n'
        },
    }
    for k, files in pos.items():
        out.append(Scenario(f"blind-repo-{sector}-{k}", "repo", sector, "CODE-SEC-001", "Failed", build=_repo(files)))
    neg = {
        "jsbadcheck": {f"web/{thing}.js": f"export const sampleUid = '{aadhaar(rng, valid=False)}';\n"},
        "goinvoice": {
            f"internal/{thing}/invoice.go": f'package {thing}\n\nconst invoiceSeries = "INV{rng.randint(10**9, 10**10 - 1)}"\n'
        },
        "javamasked": {
            f"src/main/java/com/{sector}/Masking.java": f'class Masking {{ static final String EXAMPLE = "XXXXXXXX{rng.randint(1000, 9999)}"; }}\n'
        },
    }
    for k, files in neg.items():
        out.append(Scenario(f"blind-repo-{sector}-{k}", "repo", sector, "CODE-SEC-001", "Passed", build=_repo(files)))
    return out


def database(sector, rng):
    who, thing = VOCAB[sector]
    ts = "2026-03-01"
    out = []
    pos = {
        "uid": (
            "DB-SEC-001",
            [
                (
                    f"CREATE TABLE {who}_profiles (id INTEGER, uid_number TEXT, joined_on TEXT)",
                    [(i, aadhaar(rng), ts) for i in range(30)],
                )
            ],
        ),
        "msisdn": (
            "DB-SEC-001",
            [
                (
                    f"CREATE TABLE {who}_lines (id INTEGER, msisdn TEXT, activated_on TEXT)",
                    [(i, phone(rng), ts) for i in range(30)],
                )
            ],
        ),
        "journal": (
            "DB-SEC-003",
            [
                (
                    f"CREATE TABLE {thing}_event_journal (id INTEGER, note TEXT, logged_on TEXT)",
                    [(i, f"{who} called from {phone(rng)} about {thing}", ts) for i in range(30)],
                )
            ],
        ),
        "kyc": (
            "DB-SEC-001",
            [
                (
                    f"CREATE TABLE {who}_kyc (id INTEGER, permanent_account_no TEXT, verified_on TEXT)",
                    [(i, pan(rng), ts) for i in range(30)],
                )
            ],
        ),
    }
    for k, (rid, spec) in pos.items():
        out.append(Scenario(f"blind-db-{sector}-{k}", "database", sector, rid, "Failed", build=_db(spec)))
    neg = {
        "ticketref": [
            (
                f"CREATE TABLE {thing}_tickets (id INTEGER, ticket_ref TEXT, opened_on TEXT)",
                [(i, f"TKT{phone(rng)}", ts) for i in range(30)],
            )
        ],
        "empno": [
            (
                "CREATE TABLE field_staff (id INTEGER, emp_no TEXT, joined_on TEXT)",
                [(i, str(rng.randint(10**11, 10**12 - 1)), ts) for i in range(30)],
            )
        ],
    }
    for k, spec in neg.items():
        out.append(Scenario(f"blind-db-{sector}-{k}", "database", sector, "DB-SEC-001", "Passed", build=_db(spec)))
    return out


def scenarios():
    out = []
    for n, sector in enumerate(BLIND_SECTORS):
        rng = random.Random(90210 + n)
        out += website(sector) + repository(sector, rng) + database(sector, rng)
    return out


assert json  # keep the import list stable for reviewers
