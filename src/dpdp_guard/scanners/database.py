"""Database scanner (Step 17): find personal data in a database safely.

Design (docs/strategy/database-scan-performance.md):
  pass 1  metadata   - tables and columns from the catalogue (no row reads)
  pass 2  statistics - row-count estimates from the catalogue (no COUNT(*) on big tables)
  pass 3  sample     - mode limits with optional lower DPDP_DB_SAMPLE_ROWS cap
  pass 4  aggregate  - counts per category; no sample values are kept

Safety: read-only session, statement and lock timeouts, a table budget and a time budget,
low concurrency, and a stop flag. Raw values never leave this module; only masked examples do.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from .. import datatypes, gazetteer, protection, rulepack
from ..points import digest
from ..validators import CONTEXT, context_words, detect_all, proven_entities
from . import jsonwalk, linkage, rowlocators, sampling

SAMPLE_ROWS = int(os.environ.get("DPDP_DB_SAMPLE_ROWS", "100"))
MAX_VALUES = 100  # per column
MAX_TABLES = int(os.environ.get("DPDP_DB_MAX_TABLES", "500"))
TIME_BUDGET_S = int(os.environ.get("DPDP_DB_TIME_BUDGET", "1800"))  # the installation cap; a mode may set less
DEFAULT_BUDGET_S = 600  # when the caller names no mode
STATEMENT_TIMEOUT_MS = 5000
LOCK_TIMEOUT_MS = 1000
CONCURRENCY = 2
MAX_COUNTED = 40  # flagged columns whose matching rows are counted by the database
FILE_COLUMN = re.compile(
    r"(photo|scan|image|picture|selfie|signature|kyc|document|proof|aadhaar|aadhar|passport|certificate)", re.I
)
SYSTEM_SCHEMAS = {"information_schema", "pg_catalog", "pg_toast", "mysql", "performance_schema", "sys"}
PARENT_DECISION = re.compile(r"(?:parent(?:al)?|guardian)[_-]?consent(?:[_-]?(?:given|status|granted))?", re.I)
AFFIRMATIVE = {"yes", "true", "1", "granted", "approved"}
ENCRYPTED_HINTS = ("enc", "encrypted", "hash", "hashed", "cipher", "token", "masked", "digest")
# Rule 14(5): an "identifier" is a sequence issued by the Data Fiduciary to identify the person (enrolment ID,
# application reference, customer identification file number, licence number ...). Text columns only: an integer
# foreign key named enrolment_id points at a row, it is not issued to a person.
ISSUED_ID = re.compile(
    r"^(?:(employee|emp|staff|enrol?|enrol?ment|enrollment|application|applicant|customer_file|cif|member|membership|"
    r"roll|registration|licen[cs]e|learner|student|candidate|beneficiary|admission|matriculation|hall_ticket|"
    r"karmchari|vidyarthi|chhatra|panjikaran|namankan)_?(code|no|num|number|ref|reference|id|sankhya|kramank)|anukramank)$",
    re.I,
)
TEXT_TYPES = ("CHAR", "TEXT", "CLOB", "STRING")
WITHDRAW_COLS = (
    "withdrawn_at",
    "withdrawn_on",
    "withdrawal_date",
    "withdrawal_at",
    "revoked_at",
    "revoked_on",
    "opted_out_at",
    "unsubscribed_at",
    "consent_withdrawn_at",
)
PROCESS_TIME_COLS = (
    "scheduled_at",
    "sent_at",
    "queued_at",
    "processed_at",
    "run_at",
    "delivered_at",
    "executed_at",
    "dispatched_at",
    "send_at",
    "created_at",
)
AGE_COLS = (
    "last_activity_at",
    "last_active_at",
    "last_login_at",
    "created_at",
    "created_on",
    "created_date",
    "creation_date",
    "registered_at",
    "collected_at",
)
PARENT_WORDS = ("guardian", "parent", "parental")
STATUS_COLS = ("status", "state", "delivery_status", "queue_status")
STOPPED = (
    "cancelled",
    "canceled",
    "suppressed",
    "skipped",
    "blocked",
    "withdrawn",
    "deleted",
    "void",
    "expired",
    "revoked",
    "opted_out",
    "stopped",
    "discarded",
)


def safe_label(url: str) -> str:
    """Connection label with no user name or password, e.g. 'postgresql://db.internal:5432/shop'."""
    from sqlalchemy.engine import make_url

    u = make_url(url)
    host = f"{u.host}:{u.port}" if u.host and u.port else (u.host or "")
    drv = u.get_backend_name()
    if drv == "sqlite":
        return f"sqlite:///{os.path.basename(u.database or '')}"
    return f"{drv}://{host}/{u.database or ''}"


def _engine(url: str):
    from sqlalchemy import create_engine, event
    from sqlalchemy.engine import make_url

    u = make_url(url)
    backend = u.get_backend_name()
    if backend == "sqlite":
        path = u.database or ""
        if not path or path == ":memory:" or not os.path.exists(path):
            raise ValueError("SQLite file not found")
        eng = create_engine(f"sqlite:///file:{path}?mode=ro&uri=true", pool_size=CONCURRENCY)
    elif backend == "postgresql":
        if u.drivername == "postgresql":
            u = u.set(drivername="postgresql+pg8000")
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True)

        @event.listens_for(eng, "connect")
        def _pg(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            cur.execute(f"SET statement_timeout = {STATEMENT_TIMEOUT_MS}")
            cur.execute(f"SET lock_timeout = {LOCK_TIMEOUT_MS}")
            cur.execute("SET application_name = 'dpdp-guard'")
            cur.close()
            dbapi_conn.commit()
    elif backend in ("mysql", "mariadb"):
        if u.drivername in ("mysql", "mariadb"):
            u = u.set(drivername="mysql+pymysql")
        eng = create_engine(u, pool_size=CONCURRENCY, max_overflow=0, pool_pre_ping=True)

        @event.listens_for(eng, "connect")
        def _my(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            try:
                cur.execute(f"SET SESSION max_execution_time = {STATEMENT_TIMEOUT_MS}")
            except Exception:  # MariaDB has its own name for the statement time limit, in seconds
                cur.execute(f"SET SESSION max_statement_time = {STATEMENT_TIMEOUT_MS / 1000}")
            cur.execute(f"SET SESSION innodb_lock_wait_timeout = {max(1, LOCK_TIMEOUT_MS // 1000)}")
            cur.close()
    else:
        raise ValueError(f"Unsupported database type: {backend}. Supported: PostgreSQL, MySQL/MariaDB, SQLite")
    return eng, backend


def _row_estimates(conn, backend, insp, tables):
    """Pass 2: row counts from catalogue statistics, never COUNT(*) on large tables."""
    from sqlalchemy import text

    est = {}
    try:
        if backend == "postgresql":
            for s, t, n in conn.execute(
                text(
                    "SELECT n.nspname, c.relname, c.reltuples::bigint FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p')"
                )
            ):
                est[(s, t)] = max(int(n), 0)
        elif backend in ("mysql", "mariadb"):
            for s, t, n in conn.execute(
                text(
                    "SELECT table_schema, table_name, table_rows FROM information_schema.tables "
                    "WHERE table_type='BASE TABLE'"
                )
            ):
                est[(s, t)] = int(n or 0)
        else:
            for s, t in tables:  # SQLite files are local and small enough for a bounded count
                q = f"SELECT COUNT(*) FROM (SELECT 1 FROM {conn.dialect.identifier_preparer.quote(t)} LIMIT 1000001)"
                est[(s, t)] = int(conn.execute(text(q)).scalar() or 0)
    except Exception:
        pass
    return est


CREDENTIAL_NAME = re.compile(r"(passw|passwd|pwd|secret|token|otp|pin$|^pin|api_?key|private_?key|salt|hash)", re.I)


BUSINESS_ID = re.compile(
    r"(employee|emp_|staff|order|invoice|ref|sku|txn|transaction|ticket|tracking|serial|batch|"
    r"voucher|coupon|booking|shipment|receipt)",
    re.I,
)
CATEGORY_WORDS = {
    "AADHAAR": ("aadhaar", "aadhar", "uid"),
    "PHONE": ("phone", "mobile", "contact", "msisdn", "whatsapp"),
    "PAN": ("pan",),
    "CARD": ("card",),
    "PASSPORT": ("passport",),
    "VOTER_ID": ("voter", "epic"),
    "BANK": ("iban", "bank", "account", "acct"),
}


def column_supports(column: str, category: str, value: str = "", match: str = "") -> bool:
    """Column context (owner brief §5): a bare number in a business-identifier column (employee_id, order_number, ...)
    is that business identifier, not a government ID, phone or card, unless the column name names the category.
    Values that carry their own context ("Card 4111 ...") are still inspected."""
    name = (column or "").lower()
    if (category == "PAN" and name.endswith(("_hash", "_token"))) or name == "kyc_ref":
        return True
    if not BUSINESS_ID.search(name) or any(w in name for w in CATEGORY_WORDS.get(category, ())):
        return True
    bare = re.sub(r"[\s-]", "", value or "") == re.sub(r"[\s-]", "", match or "")
    return not bare


# Numbers that pass a checksum by luck: the shape of the number, and how often a random one passes.
# A mobile number has no checksum, so most numbers of that length must be one; only cells that hold nothing else count.
LUCK = {
    "AADHAAR": (re.compile(r"(?<![\d-])\d{4}[ -]?\d{4}[ -]?\d{4}(?![\d-])"), 0.1),
    "CARD": (re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])"), 0.1),
    "BANK": (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), 0.01),
    "PHONE": (re.compile(r"\s*\+?\d(?:[ -]?\d){9}(?:(?:[ -]?\d){2})?\s*\Z"), None),
}


def by_chance(column: str, values: list[str]) -> set[str]:
    """Number types that a column only seems to hold. One in ten random 12-digit references passes the Aadhaar checksum
    and one in ten 16-digit keys the card checksum; a counter such as 7000000001, 7000000002 looks like phone numbers.
    Unless the column name or the words just before a number name the type, a type is believed only when at least half
    of the numbers of that shape fit it, or clearly more than luck explains."""
    out, name = set(), (column or "").lower()
    for cat, (shape, luck) in LUCK.items():
        words = CATEGORY_WORDS[cat]
        if any(w in name for w in words):
            continue
        same = [
            m.group()
            for v in values
            for m in ([shape.match(v)] if luck is None else shape.finditer(v[:4096]))
            if m
            if not any(w in v[max(0, m.start() - 40) : m.start()].lower() for w in words)
        ]
        n = len(same)
        fits = sum(1 for d in same if any(h[0] == cat for h in detect_all(d)))
        if not fits:
            continue
        if luck is None:
            numbers = sorted({int(re.sub(r"\D", "", d)) for d in same})
            counter = len(numbers) > 2 and (numbers[-1] - numbers[0]) / len(numbers) < 1000
            believed = fits >= 0.7 * n and not counter
        else:
            believed = fits >= 0.5 * n or fits > 1 + luck * n + 4 * (luck * n) ** 0.5
        if not believed:
            out.add(cat)
    return out


# Sign-in secrets: never read, whatever else the name says ("mobile_otp" is a secret, "aadhaar_vault_token" is not).
SECRET_NAME = re.compile(
    r"(passw|passwd|pwd|secret|otp|pin$|^pin|api_?key|private_?key|salt|auth|session|refresh|access|csrf|jwt|bearer|"
    r"reset|login|device_?token|push)",
    re.I,
)


def is_credential(column: str, category: str | None = None) -> bool:
    """True for columns that look like passwords, tokens or keys; these are never sampled.

    category: the personal-data type the name shows. "card_token" or "aadhaar_hash" then names a protected identifier,
    not a sign-in secret: its shape is checked, because a column called "token" that holds real numbers must not pass."""
    name = re.sub(r"([a-z])([A-Z])", r"\1_\2", column or "").lower()
    if not CREDENTIAL_NAME.search(name.replace("footprint", "")):
        return False
    if SECRET_NAME.search(name) or category == "CREDENTIAL":
        return True
    identifier = re.fullmatch(r"(?:kyc|customer_ref|customer_id|user_ref|client_ref)_(?:hash|token)", name)
    return not (identifier or category)


BINARY_TYPES = ("BLOB", "BYTEA", "BINARY", "IMAGE")


def matched_rows(column: dict, cats=()) -> int:
    """How many sampled values hold at least one of these types. One value can hold several, so types are not added up;
    the largest count is used when only some types are asked for."""
    counts = {k: (v or {}).get("count", 0) for k, v in (column.get("values") or column.get("hits") or {}).items()}
    if not cats or set(counts) <= set(cats):
        counts["any"] = min((column.get("states") or {}).get("readable", 0), sum(counts.values()))
    return max((n for k, n in counts.items() if k == "any" or not cats or k in cats), default=0)


def _file_types(conn, backend, table, column) -> dict:
    try:
        return sampling.file_types(conn, backend, table, column)
    except Exception:
        conn.rollback()
        return {}


def _normalise_cell(v):
    if isinstance(v, dict | list):
        return json.dumps(v, default=str, ensure_ascii=False)
    if isinstance(v, Decimal):
        return format(v, "f")
    s = str(v)
    if not s.isascii():
        s = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s)
    return s


_TEST_CARDS = {"4242" * 4, "4" + "1" * 15, "5555" * 3 + "4444", "4012888888881881", "378282246310005"}
_ACCOUNT_PREFIX = re.compile(r"(?i)\barn:aws(?:-[a-z-]+)?:[^:\s]+:[^:\s]*:$")


def _nonpersonal(cat, raw, text, start, end):
    if cat == "PAN":
        return len(raw) >= 4 and raw[3].upper() != "P"
    if cat == "CARD":
        return re.sub(r"\D", "", raw) in _TEST_CARDS
    return (
        cat == "AADHAAR"
        and text[end : end + 1] == ":"
        and _ACCOUNT_PREFIX.search(text[max(0, start - 100) : start]) is not None
    )


PENDING_RULES = {"DB-UID-001"}
_VID_FIELD = re.compile(r"(?:aadhaa?r_?(?:vid|virtual_?id)|uidai_?vid|vid)", re.I)


def read_column(column, named, values, ctx, clf, own_patterns, free_text=False, expired=lambda: False) -> dict | None:
    """Read the sampled values of one column and keep counts only: which types were recognised, the protection the values
    show, where personal data sits inside JSON, and statistics. None when the time budget ran out."""
    proven = proven_entities()
    vals = [_normalise_cell(v) for v in values if v is not None]
    clipped = any(len(v) > 65536 for v in vals)
    vals = [v[:65536] for v in vals]
    vals = [protection.readable_encoding(v.strip()) or v for v in vals]
    docs = {v: doc for v in vals if (doc := jsonwalk.parse(v)) is not None}
    json_keys = jsonwalk.key_counts(list(docs.values())) if docs else {}
    out: dict = {
        "clipped": clipped,
        "sampled": len(vals),
        "profile": linkage.profile(vals, len(values)),
        "minors": 0,
        "json": {},
    }
    hits, inventory, states, possible = {}, {}, {}, {}
    out["prose"] = False
    if _VID_FIELD.fullmatch(column):
        out["vid_count"] = sum(bool(re.fullmatch(r"\d{4}(?:[ -]?\d{4}){3}", v.strip())) for v in vals)
    chance = by_chance(column, vals)
    # Compare in memory only. Never return a value or its digest.
    first_match = {}

    def look(text, name, words, whole, seen):
        """Count each type once per row; returns the types seen in this text."""
        here = set()
        for cat, raw, _s, _e, entity, certain in detect_all(_normalise_cell(text), words):
            if _nonpersonal(cat, raw, text, _s, _e) or not column_supports(name, cat, text, raw):
                continue
            if cat in chance and name == column and (cat != "PHONE" or LUCK["PHONE"][0].match(text)):
                continue
            if not certain and entity in CONTEXT:
                continue  # the format alone: an invoice number shaped like a licence is not a licence
            here.add(cat)
            if cat in seen:
                continue
            seen.add(cat)
            if entity not in proven or not certain:  # inventory: listed, never a failed check on its own
                inventory[cat] = inventory.get(cat, 0) + 1
            else:
                hit = hits.setdefault(cat, {"count": 0, "inside": 0})
                canonical = re.sub(r"[\s-]", "", raw).casefold()
                hit["multiple"] = hit.get("multiple", False) or first_match.setdefault(cat, canonical) != canonical
                hit["count"] += 1
                hit["inside"] += raw.strip() != whole.strip()  # part of a longer text, as in a log message
        return here

    for v in vals:
        if expired():
            return None
        seen, looks = set(), protection.shape(v, column, named or "")
        if looks in ("hashed", "encrypted", "token"):  # the whole value is cipher text: nothing to read
            states[looks] = states.get(looks, 0) + 1
            continue
        if v in docs:
            for path, leaf in jsonwalk.leaves(docs[v]):
                key = next((k for k in reversed(path) if k != "[]"), column)
                kind = clf.classify(key)
                if is_credential(key, kind):
                    continue  # a password or token inside JSON is not read either
                types = look(leaf, key, context_words(key), v, seen)
                if kind and leaf.strip() and not types and not protection.shape(leaf[:4096], key, kind):
                    types = {kind}  # known by its field name: listed
                    if kind not in seen:
                        seen.add(kind)
                        inventory[kind] = inventory.get(kind, 0) + 1
                if types:
                    place = out["json"].setdefault(jsonwalk.shown(path, json_keys, clf.classify), [])
                    place += [t for t in sorted(types) if t not in place]
        else:
            look(v, column, ctx, v, seen)
        age = datatypes.age_shown(column, v) if named == "DOB" else None
        if age is not None and "DATE_OF_BIRTH" in proven:
            seen.add("DOB")
            out["minors"] += age < 18
            birth = hits.setdefault("DOB", {"count": 0, "inside": 0})
            birth["count"] += 1
            birth["multiple"] = birth.get("multiple", False) or first_match.setdefault("DOB", v) != v
        for own, rx in own_patterns.items():
            if datatypes.own_match(rx, v):
                seen.add(own)
                inventory[own] = inventory.get(own, 0) + 1
        if free_text and not v.isdigit() and v not in docs:
            if re.search(r"[^\W\d_]{2,}\s+[^\W\d_]", v):
                out["prose"] = True
            if "EMAIL" not in seen and re.search(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", v):
                possible["EMAIL"] = possible.get("EMAIL", 0) + 1
            if re.search(r"(?i)\b(?:diabetes|insulin|pregnant|diagnosed|hypertension|hiv)\b", v):
                possible["HEALTH"] = possible.get("HEALTH", 0) + 1
            if re.search(r"[\u0900-\u097f]{2,}\s+[\u0900-\u097f]{2,}", v):
                possible["INDIC_TEXT"] = possible.get("INDIC_TEXT", 0) + 1
        if free_text and not v.isdigit() and v not in docs:  # no format to check: a small offline list
            for cat, test in (("NAME", gazetteer.has_name), ("ADDRESS", gazetteer.has_address)):
                if test(v):
                    possible[cat] = possible.get(cat, 0) + 1
        state = "readable" if seen else looks or ("unclear" if v.strip() else "")
        if state:
            states[state] = states.get(state, 0) + 1
    if named == "HEALTH" and vals and states.get("unclear"):
        possible["HEALTH"] = states["unclear"]
    out |= {"free_text": free_text, "is_json": bool(docs)}
    return {**out, "hits": hits, "inventory": inventory, "states": states, "possible": possible}


def issued_identifier(column: str, coltype: str) -> bool:
    """True for text columns named like issued identifiers (Aadhaar, PAN, passport...)."""
    return bool(ISSUED_ID.match(column or "")) and any(w in (coltype or "").upper() for w in TEXT_TYPES)


def consent_links(cols: dict, configured=None) -> list[dict]:
    """Where to compare consent withdrawals with later processing (DB-CON-001).

    configured : per-connection links set by the data owner (saved connection settings). They are checked against the
                 catalogue and are Confirmed evidence of the organisation's own semantics.
    otherwise  : auto-detected, Likely. A consent table with a withdrawal time; a processing table that shares the
                 person key and a purpose column, with a time column. Without a shared purpose the link is ambiguous
                 (a support ticket after a marketing withdrawal is lawful) and nothing is inferred.
    """
    names = {(t or "").lower(): (s, t) for s, t in cols}
    colset = {k: {c.lower(): c for c, _ in v} for k, v in cols.items()}
    out = []
    for link in configured or []:
        ck, pk = (
            names.get(str(link.get("consent_table", "")).lower()),
            names.get(str(link.get("processing_table", "")).lower()),
        )
        if not ck or not pk:
            continue
        cc, pc = colset[ck], colset[pk]
        need = [
            (cc, link.get("subject")),
            (cc, link.get("withdrawn_at")),
            (pc, link.get("processing_subject") or link.get("subject")),
            (pc, link.get("processing_time")),
        ]
        if any(not n or str(n).lower() not in d for d, n in need):
            continue
        purpose = link.get("purpose")
        ok_purpose = purpose and purpose.lower() in cc and purpose.lower() in pc
        if not ok_purpose:
            continue
        out.append(
            {
                "consent": ck,
                "processing": pk,
                "subject": cc[link["subject"].lower()],
                "processing_subject": pc[(link.get("processing_subject") or link["subject"]).lower()],
                "withdrawn_at": cc[link["withdrawn_at"].lower()],
                "time": pc[link["processing_time"].lower()],
                "purpose": (cc[purpose.lower()], pc[purpose.lower()]) if ok_purpose else None,
                "statuses": [str(x)[:60] for x in (link.get("statuses") or [])][:10],
                "status": pc.get(str(link.get("status_column", "status")).lower()) if link.get("statuses") else None,
                "stopped_status": next(
                    (
                        pc[c]
                        for c in ((str(link["status_column"]).lower(),) if link.get("status_column") else STATUS_COLS)
                        if c in pc
                    ),
                    None,
                ),
                "configured": True,
            }
        )
    if configured:
        return out
    for ck, cc in colset.items():
        if "consent" not in (ck[1] or "").lower():
            continue
        wcol = next((cc[w] for w in WITHDRAW_COLS if w in cc), None)
        history = not wcol and "status" in cc and "changed_at" in cc
        if history:
            wcol = cc["changed_at"]
        if not wcol or "purpose" not in cc:
            continue
        keys = [
            c for low, c in cc.items() if low.endswith("_id") and low not in ("notice_id", "purpose_id", "consent_id")
        ]
        for pk, pc in colset.items():
            if pk == ck or "purpose" not in pc:
                continue
            subject = next((k for k in keys if k.lower() in pc), None)
            tcol = next((pc[w] for w in PROCESS_TIME_COLS if w in pc), None)
            if subject and tcol:
                out.append(
                    {
                        "consent": ck,
                        "processing": pk,
                        "subject": subject,
                        "processing_subject": pc[subject.lower()],
                        "withdrawn_at": wcol,
                        "event": cc["status"] if history else None,
                        "time": tcol,
                        "purpose": (cc["purpose"], pc["purpose"]),
                        "statuses": [],
                        "status": None,
                        "configured": False,
                        "stopped_status": next((pc[c] for c in STATUS_COLS if c in pc), None),
                    }
                )
    return out[:20]


def _children(table, cl, types, ordered, rows):
    """Keep only per-row decision counts. Never treat cookie consent or another person's consent as a grant."""
    decisions = [ordered.index(c) for c in ordered if PARENT_DECISION.fullmatch(c)]
    ages = [c for c, _ in cl if types[c] == "DOB"]
    school = bool(re.search(r"(?:^|_)(?:pupils?|schools?|students?|kids?|children|child)(?:_|$)", table, re.I))
    hint = school or (
        not re.fullmatch(r"(parent|guardian)_consents?", table, re.I) and any(k == "CHILD" for k in types.values())
    )
    minors = missing = 0
    unknown = any(c not in ordered for c in ages)
    for row in rows:
        years = [datatypes.age_shown(c, row[ordered.index(c)]) for c in ages if c in ordered]
        if None in years:
            unknown = True
        if any(age is not None and age < 18 for age in years):
            minors += 1
            if not decisions or any(str(row[i]).strip().lower() not in AFFIRMATIVE for i in decisions):
                missing += 1
    return {
        "minors": minors,
        "missing": missing,
        "hint": hint and not ages,
        "unknown": unknown,
        "decision": bool(decisions),
    }


def parental_link(key, cols) -> bool:
    """A child record counts as linked to parental consent when a guardian/parent consent table shares a key with it."""
    s, t = key
    mine = {c.lower() for c, _ in cols.get(key, [])}
    ref = f"{(t or '').lower().rstrip('s')}_id"
    for other, cl in cols.items():
        if other == key:
            continue
        names = {c.lower() for c, _ in cl}
        label = (other[1] or "").lower() + " " + " ".join(names)
        if not any(w in label for w in PARENT_WORDS) or not any(w in label for w in ("consent", "verif")):
            continue
        if ref in names or any(n.endswith("_id") and n in mine for n in names if n != "id"):
            return True
    return False


def _fq(q, key):
    s, t = key
    return f"{q(s)}.{q(t)}" if s else q(t)


def withdrawal_sql(link, q, select="COUNT(*)"):
    """One aggregate COUNT: rows processed after the person withdrew consent for that purpose. No values are read.
    select may name the primary key of p instead, for the encrypted fix list."""
    c, p = _fq(q, link["consent"]), _fq(q, link["processing"])
    who, subject = q(link["processing_subject"]), q(link["subject"])
    cp, pp = map(q, link["purpose"])
    when, withdrawn = q(link["time"]), q(link["withdrawn_at"])
    event = link.get("event")

    def match(alias):
        return f"p.{who} = {alias}.{subject} AND LOWER(TRIM(p.{pp})) = LOWER(TRIM({alias}.{cp}))"

    # Count processing rows once, even if multiple withdrawals match.
    sql = (
        f"SELECT {select} FROM {p} p WHERE EXISTS (SELECT 1 FROM {c} c WHERE {match('c')} AND p.{when} > c.{withdrawn}"
    )
    if event:
        sql += f" AND LOWER(TRIM(c.{q(event)})) IN ('withdrawn','revoked')"
    if link.get("given"):
        grant = q(link["given"])
        sql += (
            f" AND NOT EXISTS (SELECT 1 FROM {c} r WHERE {match('r')} "
            f"AND r.{grant} > c.{withdrawn} AND r.{grant} <= p.{when}"
        )
        if event:
            sql += f" AND LOWER(TRIM(r.{q(event)})) IN ('granted','given','accepted')"
        sql += ")"
    sql += ")"
    params = {}
    if link["status"] and link["statuses"]:  # the owner named the statuses that mean "will be or was processed"
        names = [f":st{i}" for i in range(len(link["statuses"]))]
        sql += f" AND p.{q(link['status'])} IN ({', '.join(names)})"
        params = {f"st{i}": v for i, v in enumerate(link["statuses"])}
    elif link.get("stopped_status"):  # rows marked cancelled or suppressed were stopped, not processed
        names = [f":st{i}" for i in range(len(STOPPED))]
        sql += f" AND (p.{q(link['stopped_status'])} IS NULL OR LOWER(p.{q(link['stopped_status'])}) NOT IN ({', '.join(names)}))"
        params = {f"st{i}": v for i, v in enumerate(STOPPED)}
    return sql, params


def _date_value(value):
    from datetime import UTC, datetime

    s = str(value).strip()
    try:
        if re.fullmatch(r"\d{10}|\d{13}", s):
            return datetime.fromtimestamp(int(s) / (1000 if len(s) == 13 else 1), UTC).date()
        return datetime.fromisoformat(s).date()
    except (OverflowError, ValueError, OSError):
        return None


def _retention_expr(backend, cl, q):
    """Use actual activity then creation. An edit timestamp can be a nightly rewrite."""
    by_name = {c.lower(): (c, ty.upper()) for c, ty in cl}
    parts = []
    for name in AGE_COLS:
        if name not in by_name:
            continue
        c, ty = by_name[name]
        if backend == "sqlite":
            parts.append(f"NULLIF(TRIM({q(c)}),'')")
        elif ty.startswith(("DATE", "TIMESTAMP")):
            parts.append(q(c))
        else:
            return None
    if not parts:
        return None
    raw = parts[0] if len(parts) == 1 else f"COALESCE({', '.join(parts)})"
    if backend != "sqlite":
        return raw
    return (
        f"CASE WHEN {raw} NOT GLOB '*[^0-9]*' AND length({raw}) IN (10,13) "
        f"THEN date(CAST({raw} AS INTEGER)/(CASE length({raw}) WHEN 13 THEN 1000 ELSE 1 END),'unixepoch') "
        f"WHEN {raw} GLOB '????-??-??*' AND date({raw},'+0 days')=substr({raw},1,10) THEN date({raw}) END"
    )


def age_column(columns) -> str | None:
    """The column that holds a date of birth or age, if any."""
    low = {c.lower(): c for c, _ in columns}
    return next((low[w] for w in AGE_COLS if w in low), None)


def _incomplete_link(link, backend, q, count):
    """A null join key or unreadable timestamp cannot establish a clean result."""
    for side, key, col, purpose in (
        ("consent", "subject", "withdrawn_at", link["purpose"][0]),
        ("processing", "processing_subject", "time", link["purpose"][1]),
    ):
        table = _fq(q, link[side])
        stamp = q(link[col])
        invalid = f"{q(link[key])} IS NULL OR NULLIF(TRIM({q(purpose)}),'') IS NULL"
        if side == "processing" or link.get("event"):
            invalid += f" OR {stamp} IS NULL"
        if backend == "sqlite":
            invalid += (
                f" OR ({stamp} IS NOT NULL AND (date({stamp},'+0 days') IS NULL "
                f"OR date({stamp},'+0 days')<>substr({stamp},1,10)))"
            )
        if count(f"SELECT 1 FROM {table} WHERE {invalid} LIMIT 1", {}):
            return True
    return False


def _aggregates(eng, backend, cols, clf, policy, q, deadline, stop):
    """Pass 4b: aggregate COUNT checks across tables. Each statement returns one number; no value leaves the database."""
    from datetime import date, timedelta

    from sqlalchemy import text

    out = {"withdrawal": [], "retention": [], "errors": [], "links": 0, "retention_tables": 0}

    def count(sql, params):
        with eng.connect() as c:  # a fresh connection: one failed statement never poisons the next
            return int(c.execute(text(sql), params).scalar() or 0)

    links = consent_links(cols, policy.get("consent_links"))
    out["links"] = len(links)
    out["missing_link"] = len(policy.get("consent_links") or []) > len(links)
    for link in links:
        if stop.is_set() or time.monotonic() > deadline:
            out["errors"].append("Time budget reached before every consent link was checked")
            break
        cc = {name.lower(): name for name, _ in cols[link["consent"]]}
        link["given"] = (
            link["withdrawn_at"]
            if link.get("event")
            else next((cc[x] for x in ("given_at", "granted_at", "consented_at", "accepted_at") if x in cc), None)
        )
        sql, params = withdrawal_sql(link, q)
        try:
            if _incomplete_link(link, backend, q, count):
                out["missing_link"] = True
            total = count(sql, params)
            # A confirmed link alone does not establish the basis for processing.
            # Leave anything outside explicit promotional purposes for review.
            pp = q(link["purpose"][1])
            other = (
                total
                and link["configured"]
                and count(
                    sql
                    + f" AND LOWER(TRIM(p.{pp})) NOT IN ('marketing','offers','advertising','promotions')"
                    + f" AND LOWER(TRIM(p.{pp})) NOT LIKE '% offers'",
                    params,
                )
            )
            link["confirmed"] = link["configured"] and not other and not out["missing_link"]
            out["withdrawal"].append({**link, "count": total})
            if out["withdrawal"][-1]["count"]:
                from .. import live

                live.emit(
                    "DB-CON-001",
                    f"{link['processing'][1]}: {out['withdrawal'][-1]['count']:,} rows after withdrawal",
                    "database",
                    confirmed=link["confirmed"],
                )
        except Exception as e:
            out["errors"].append(
                f"Could not compare {link['consent'][1]} with {link['processing'][1]}: {type(e).__name__}"
            )
    days = {
        str(k).upper(): int(v)
        for k, v in (policy.get("retention_days") or {}).items()
        if str(v).isdigit() and int(v) > 0
    }
    if days:
        for key, cl in cols.items():
            if stop.is_set() or time.monotonic() > deadline:
                out["errors"].append("Time budget reached before every retention period was checked")
                break
            cats = {clf.classify(c) for c, _ in cl} & set(days)
            col = age_column(cl)
            if not cats:
                continue
            expr = _retention_expr(backend, cl, q)
            if not col or not expr:
                out["errors"].append("Missing or unsupported retention date")
                continue
            keep = max(days[c] for c in cats)
            try:
                cut = date.today() - timedelta(days=keep)
                with eng.connect() as c:
                    query = f"SELECT COUNT(*), COUNT(dt), COUNT(CASE WHEN dt < :cut THEN 1 END) FROM (SELECT {expr} AS dt FROM {_fq(q, key)}) age_check"
                    total, valid, n = c.execute(
                        text(query), {"cut": cut.isoformat() if backend == "sqlite" else cut}
                    ).one()
                if not total or total != valid or len({days[c] for c in cats}) > 1:
                    out["errors"].append("Some retention dates or periods could not be resolved")
            except Exception as e:
                out["errors"].append(f"Could not check retention of {key[1]}: {type(e).__name__}")
                continue
            out["retention_tables"] += 1
            out["retention"].append({"table": key, "column": col, "categories": sorted(cats), "days": keep, "count": n})
    return out


PEOPLE_WORDS = {
    *("user", "customer", "client", "person", "people", "member", "employee", "staff", "student", "learner", "patient"),
    *("contact", "profile", "account", "applicant", "candidate", "beneficiary", "guardian", "parent", "child", "kyc"),
    *("payment", "bank", "card", "order", "invoice", "lead", "subscriber", "voter", "citizen", "consent", "identity"),
}
FREE_TEXT = {"note", "remark", "comment", "message", "payload", "description", "info", "detail", "data", "body", "json"}


def _named(words: set[str], name: str) -> bool:
    """True when a name holds one of the words, alone or as a plural."""
    return any(w in words or w.removesuffix("s") in words for w in protection._words(name))


def _about_people(table: str) -> bool:
    return _named(PEOPLE_WORDS, table) or protection.place(table) != "app"


def reading_order(tables: list, cols: dict, clf) -> list:
    """The order in which values are read, so a limit never leaves the riskiest table unread: IDs, money, health and
    children first, then other personal data, then tables about people and logs, then free text, then the rest."""

    def rank(key) -> int:
        names = [c for c, _ in cols.get(key) or []]
        kinds = {k for c in names if (k := clf.classify(c, key[1])) and not is_credential(c, k)}
        if any(protection.default_tier(k) != "C" for k in kinds):
            return 0
        if kinds:
            return 1
        if _about_people(key[1]):
            return 2
        return 3 if any(_named(FREE_TEXT, c) for c in names) else 4

    return sorted(tables, key=rank)  # a stable sort: the catalogue's own order within a group


def scan_database(
    url: str,
    progress=lambda m: None,
    stop: threading.Event | None = None,
    max_values: int = MAX_VALUES,
    max_cells: int | None = None,
    time_budget_s: int | None = None,
    policy: dict | None = None,
    locate=None,
) -> dict:
    """max_values 0 is Quick mode: schema and metadata only, no row value is read (spec DB-02, T10).

    policy (organisation scans only): {"retention_days": {CATEGORY: days}, "consent_links": [...]} from the data
    register, the policy profile and the saved connection. Used for aggregate COUNT checks; no values are fetched.

    locate: optional callback that receives the primary keys of rows to fix. They are never part of the result. The app
    passes it only for an In-depth scan of an organisation source (storage.locators_wanted)."""
    policy = policy or {}
    tiers = policy.get("protection") or {}  # stricter tiers the organisation chose; never looser than the default
    test_copy = bool(policy.get("non_production"))
    declared = None if policy.get("declared") is None else set(policy["declared"])
    from .. import live

    live_cb = live.current()  # sampling runs in worker threads: pass the callback explicitly
    from sqlalchemy import inspect

    stop = stop or threading.Event()
    t0 = time.monotonic()
    errors, signals = [], []
    custom = policy.get("custom_types") or []  # the organisation's own types: listed or Needs review, never Failed
    clf = datatypes.ColumnClassifier(custom)
    meta = datatypes.categories(custom)
    own_patterns = datatypes.own_patterns(custom)
    progress("Connecting to database")
    eng, backend = _engine(url)
    label = safe_label(url)
    try:
        with eng.connect() as conn:
            progress("Reading database structure")
            insp = inspect(conn)
            schemas = [None] if backend == "sqlite" else [s for s in insp.get_schema_names() if s not in SYSTEM_SCHEMAS]
            tables = []
            for s in schemas:
                for t in insp.get_table_names(schema=s):
                    tables.append((s, t))
            skipped_tables = max(0, len(tables) - MAX_TABLES)
            if skipped_tables:  # over the limit: leave out the tables whose names say least about people
                keep = set(sorted(tables, key=lambda k: not _about_people(k[1]))[:MAX_TABLES])
                tables = [k for k in tables if k in keep]
            cols, keys, declared_links = {}, {}, {}
            for s, t in tables:
                try:
                    cols[(s, t)] = [(c["name"], str(c["type"])) for c in insp.get_columns(t, schema=s)]
                except Exception as e:
                    errors.append(f"Could not read columns of {t}: {type(e).__name__}")
            # Foreign keys are schema evidence, never proof of identity or a violation.
            for schema, table in cols:
                try:
                    keys[(schema, table)] = (
                        insp.get_pk_constraint(table, schema=schema).get("constrained_columns") or []
                    )
                    for fk in insp.get_foreign_keys(table, schema=schema):
                        parent = (fk.get("referred_schema") or schema, fk.get("referred_table"))
                        for col in fk["constrained_columns"]:
                            declared_links[((schema, table), col)] = parent
                except Exception:
                    continue
            person = {k for k, cl in cols.items() if {clf.classify(c, k[1]) for c, _ in cl} & linkage.PERSON_TYPES}
            links = linkage.paths(linkage.edges(cols, declared_links, keys), person)
            est = _row_estimates(conn, backend, insp, tables) if max_values else {}
        q = eng.dialect.identifier_preparer.quote

        progress("Sampling columns" if max_values else "Reading metadata only (Quick mode)")

        counts, methods, files, rows_read = {}, {}, {}, {}
        budget_s = min(TIME_BUDGET_S, time_budget_s or DEFAULT_BUDGET_S)
        cells = {"used": 0, "capped": False}

        reserve = threading.Lock()
        row_cap = max(1, int(os.getenv("DPDP_DB_SAMPLE_ROWS", str(max_values))))

        child_counts = {}

        def sample(key):
            s, t = key
            if not max_values:
                return key, {}, "metadata"
            if max_cells is not None and cells["used"] >= max_cells:
                cells["capped"] = True
                return key, {}, "cells"
            if stop.is_set() or time.monotonic() - t0 > budget_s:
                return key, None, "budget"
            cl = cols.get(key) or []
            types_by_name = {c: clf.classify(c, t) for c, _ in cl}
            text_cols = [
                c
                for c, ty in cl
                if (
                    any(
                        w in ty.upper()
                        for w in ("CHAR", "TEXT", "CLOB", "STRING", "JSON", "DECIMAL", "NUMERIC", "BIGINT", "INT")
                    )
                    or (backend == "sqlite" and c.lower() in AGE_COLS and ty.upper().startswith(("DATE", "TIMESTAMP")))
                    or (types_by_name[c] == "DOB" and "DATE" in ty.upper())  # to see whether children are included
                )
                and not is_credential(c, types_by_name[c])
            ]  # never read password, token or secret values (spec DB-02)
            bank_table = any("ifsc" in c.lower() for c, _ in cl)  # an account number next to an IFSC is a bank account
            blobs = [
                c
                for c, ty in cl
                if any(w in ty.upper() for w in BINARY_TYPES) and not is_credential(c, types_by_name[c])
            ]
            if blobs:  # stored files: only the first bytes of a few rows
                with eng.connect() as c2:
                    files.update({(key, c): _file_types(c2, backend, _fq(q, key), q(c)) for c in blobs})
            if not text_cols:
                return key, {}, None
            text_cols.sort(key=lambda c: not types_by_name[c])  # personal-looking columns first if the limit cuts in
            # Reserve before SELECT, including NULLs. No second fetch outside the budget.
            nrows = min(row_cap, max_values)
            with reserve:
                if max_cells is not None:
                    remaining = max_cells - cells["used"]
                    if remaining < nrows * len(text_cols):
                        cells["capped"] = True
                        text_cols = text_cols[:remaining]
                        if not text_cols:
                            return key, {}, "cells"
                        nrows = remaining // len(text_cols)
                cells["used"] += nrows * len(text_cols)
            try:
                with eng.connect() as c2:
                    pk = keys.get(key) or []
                    jump = q(pk[0]) if len(pk) == 1 else "rowid" if backend == "sqlite" else None
                    rows, methods[key] = sampling.fetch(
                        c2, backend, _fq(q, key), [q(c) for c in text_cols], est.get(key, 0), nrows, jump
                    )
                with reserve:
                    cells["used"] -= (nrows - len(rows)) * len(text_cols)
            except Exception as e:
                return key, None, type(e).__name__
            found = {}
            child_counts[key] = _children(t, cl, types_by_name, text_cols, rows)
            rows_read[key] = len(rows)
            counts[key] = 0
            for i, col in enumerate(text_cols):
                named = types_by_name[col]
                values = [r[i] for r in rows[:max_values]]
                got = read_column(
                    col,
                    named,
                    values,
                    context_words(col) + (["ifsc"] if bank_table else []),  # the column name helps read each value
                    clf,
                    own_patterns,
                    free_text=not named and not gazetteer.reads_as_place_or_thing(col, t),
                    expired=lambda: stop.is_set() or time.monotonic() - t0 > budget_s,
                )
                if got is None:
                    return key, None, "budget"
                if col.lower() in AGE_COLS:
                    got["usable_date"] = any(_date_value(v) for v in values)
                counts[key] += got["sampled"]
                found[col] = got
                elsewhere = protection.place(t) != "app"
                if got["hits"] and (elsewhere or any(protection.tier(c, tiers) != "C" for c in got["hits"])):
                    live.emit(
                        "DB-SEC-003" if elsewhere else "DB-SEC-001",
                        f"{t}.{col}: {matched_rows(got)} of {got['sampled']} sampled values",
                        "database",
                        cb=live_cb,
                        confirmed=not protection.place_is_ambiguous(t)
                        and any(v["multiple"] for v in got["hits"].values()),
                    )
            return key, found, None

        def count_exactly():
            """Ask the database how many rows of each flagged column match, within a quarter of the time left."""
            end = time.monotonic() + max(0, t0 + budget_s - time.monotonic()) / 4
            flagged = [(k, c, d) for k, (f, _) in sampled.items() for c, d in (f or {}).items() if d["hits"]]
            for key, col, d in flagged[:MAX_COUNTED]:
                for cat, hit in d["hits"].items():
                    if methods.get(key) == "all":
                        hit["exact"] = hit["count"]  # every row was read
                        continue
                    left = min(end - time.monotonic(), STATEMENT_TIMEOUT_MS / 1000)
                    if stop.is_set() or left <= 0:
                        return
                    with eng.connect() as c2:
                        n = sampling.exact_count(c2, backend, _fq(q, key), q(col), cat, left)
                    hit["exact"] = n if n is not None and n >= hit["count"] else None

        with ThreadPoolExecutor(max_workers=1 if backend == "sqlite" else CONCURRENCY) as ex:
            sampled = {k: (f, err) for k, f, err in ex.map(sample, reading_order(tables, cols, clf))}
        if max_values and not stop.is_set():
            progress("Counting matching rows")
            count_exactly()
        aggregates = None
        if max_values and not stop.is_set():  # Quick mode reads metadata only: no aggregate either
            progress("Comparing consent withdrawals and retention periods")
            aggregates = _aggregates(eng, backend, cols, clf, policy, q, t0 + budget_s, stop)
    finally:
        eng.dispose()

    progress("Checking database findings")
    inv_tables, pii_cols, budget_hit = [], 0, False
    child_unknown = False
    minors_checked = 0
    for key in tables:
        s, t = key
        name = f"{s}.{t}" if s else t
        found, err = sampled.get(key, ({}, None))
        if err == "budget":
            budget_hit = True
        elif err in ("metadata", "cells"):
            pass  # the mode's advertised scope: recorded in stats, not an error
        elif err:
            errors.append(f"Could not sample {name}: {err}")
        cl = cols.get(key, [])
        place = protection.place(t)
        by_name = {c: clf.classify(c, t) for c, _ in cl}
        child = child_counts.get(key, {})
        young, missing = child.get("minors", 0), child.get("missing", 0)
        guarded = bool(young and not missing and not child.get("unknown"))
        linked = parental_link(key, cols)
        if child.get("unknown"):
            child_unknown = True
        if linked and missing and not child.get("decision"):
            child_unknown = True
        elif missing or child.get("hint"):
            reason = (
                f"{young} of {rows_read[key]} sampled dates of birth or ages are under 18. {missing} lack a confirmed parental yes"
                if young
                else f"{rows_read[key]} rows inspected. School or child fields were found but age and parental consent could not be verified"
            )
            signals.append(
                {
                    "rule_id": "DB-CHD-001",
                    "confidence": "Possible",
                    "evidence": {
                        "file": f"{label}/{name}",
                        "table": name,
                        "categories": ["CHILD"],
                        "weak": True,
                        "reason": "Confirm parental permission for the relevant children or document any applicable exception.",
                        "snippet": reason,
                        **({"count": missing} if young else {}),
                    },
                }
            )
        minors_checked += young
        columns = []
        for c, ty in cl:
            cat_n = by_name.get(c)
            vh = (found or {}).get(c, {}).get("hits", {})
            if _VID_FIELD.fullmatch(c) and "DB-UID-001" in rulepack.load()["rules"]:
                n_vid = (found or {}).get(c, {}).get("vid_count", 0)
                why = f"A Virtual ID field has {n_vid} format matches in {rows_read[key]} sampled rows, but its use is unverified."
                signals.append(
                    {
                        "rule_id": "DB-UID-001",
                        "confidence": "Possible",
                        "evidence": {
                            "file": f"{label}/{name}",
                            "table": name,
                            "column": c,
                            "categories": [],
                            "count": n_vid,
                            "weak": True,
                            "snippet": why,
                            "reason": why,
                        },
                    }
                )
            link = links.get(((s, t), c)) or {}
            related = " → ".join(".".join(filter(None, k)) for k in link.get("path", []))
            extra = (found or {}).get(c, {}).get("inventory", {})
            if not cat_n and issued_identifier(c, ty):
                cat_n = "ISSUED_ID"  # Rule 14(5): issued to the person, so personal data; inventory only
            if not cat_n:
                cat_n = next((k for k in extra if k in own_patterns), None)  # one of your own types, by its pattern
            possible = dict((found or {}).get(c, {}).get("possible", {}))
            stats = (found or {}).get(c, {}).get("profile", {})
            n_sampled = (found or {}).get(c, {}).get("sampled", 0)
            kinds = files.get((key, c)) or {}
            about_a_person = key in person or any(k[0] == key and len(v["path"]) == 1 for k, v in links.items())
            if (
                not (cat_n or vh or extra or possible or related)
                and about_a_person
                and c not in keys.get(key, [])
                and not {"hashed", "encrypted", "token", "masked"} & set((found or {}).get(c, {}).get("states", {}))
                and linkage.possible_identifier(c, ty, stats, n_sampled)
            ):
                possible["IDENTIFIER"] = n_sampled
            if kinds and (about_a_person or related or FILE_COLUMN.search(c)):
                possible["FILE"] = sum(kinds.values())
            if not cat_n and not vh and not related and not extra and not possible:
                continue
            protected = any(h in c.lower().split("_") or c.lower().endswith(h) for h in ENCRYPTED_HINTS)
            columns.append(
                {
                    "name": c,
                    "type": ty,
                    "related": related or None,
                    "link_declared": bool(link.get("declared")),
                    "profile": stats,  # statistics only: percentages, lengths and a shape such as "2 letters, 4 digits"
                    "observed": extra,
                    "category": cat_n,
                    "label": meta.get(cat_n, {}).get("label") if cat_n else None,
                    "sensitive": bool(cat_n and meta[cat_n].get("sensitive")),
                    "child": bool(cat_n and meta[cat_n].get("child")),
                    # counts only, never values; exact is None when the database could not count in time
                    "values": {
                        k: {
                            "count": v["count"],
                            "exact": v.get("exact"),
                            "multiple": v.get("multiple", False)
                            or (
                                v["count"] > 1
                                and k != "DOB"
                                and (
                                    k == cat_n
                                    or (place != "app" and not protection.place_is_ambiguous(t))
                                    or any(k in hints for hints in (found or {})[c]["json"].values())
                                )
                            ),
                        }
                        for k, v in vh.items()
                    },
                    "json": (found or {}).get(c, {}).get("json", {}),  # field paths and types only
                    "files": kinds,
                    "inside": sum(v["inside"] for v in vh.values()),
                    "sampled": (found or {}).get(c, {}).get("sampled", 0),
                    "states": (found or {}).get(c, {}).get("states", {}),
                    "possible": possible,
                    "minors": (found or {}).get(c, {}).get("minors", 0),
                    "guarded": guarded,
                    "protected": protected,
                }
            )
            columns[-1]["protection"] = protection.verdict(
                columns[-1], place, protection.place_is_ambiguous(t), test_copy, tiers, declared, meta
            )
        if not columns:
            continue
        pii_cols += len(columns)
        rows = est.get(key, 0)
        inv_tables.append(
            {
                "name": name,
                "rows_estimate": rows,
                "rows_read": rows_read.get(key, 0),
                "columns": columns,
                "place": place,
                "sampling": sampling.METHODS.get(methods.get(key, ""), ""),
            }
        )
        where = {"file": f"{label}/{name}", "table": name}
        issued = [c["name"] for c in columns if c["category"] == "ISSUED_ID"]
        if issued:
            signals.append(
                {
                    "rule_id": "DB-INV-002",
                    "evidence": {
                        **where,
                        "column": issued[0],
                        "snippet": f"{name}: {', '.join(issued[:4])} identif{'ies' if len(issued) == 1 else 'y'} people "
                        "(an identifier issued by you, Rule 14(5))",
                        "categories": ["ISSUED_ID"],
                    },
                }
            )
        for c in columns:
            for cat, n in c["possible"].items():
                kind = {
                    "NAME": "a person's name",
                    "ADDRESS": "a postal address",
                    "HEALTH": "possible health information",
                    "EMAIL": "an unverified contact address",
                    "INDIC_TEXT": "unclassified Devanagari text",
                }.get(cat)
                stored = " and ".join(sorted(f"{k}s" for k in c["files"]))
                signals.append(
                    {
                        "rule_id": "DB-INV-003",
                        "confidence": "Possible",
                        "evidence": {
                            **where,
                            "weak": True,
                            "reason": f"{n} of {c['sampled']} values matched a clue but the data type is unverified.",
                            "column": c["name"],
                            "snippet": f"{c['name']} stores {stored}, which may be scans of ID documents. Files are never opened"
                            if cat == "FILE"
                            else f"{c['name']}: {n} of {c['sampled']} sampled values seem to contain {kind}"
                            if kind
                            else f"{c['name']}: {c['profile']['unique']}% of {n} sampled values are different and share one "
                            f"shape ({c['profile']['shape']}), in a table about people: it may identify a person",
                            "categories": [cat],
                        },
                    }
                )
        together = linkage.combination(columns)
        inv_tables[-1]["combination"] = together
        if together:
            signals.append(
                {
                    "rule_id": "DB-INV-003",
                    "evidence": {
                        **where,
                        "snippet": f"{name}: {' + '.join(together)} are kept together and can single out one person",
                        "categories": sorted(
                            {c["category"] for c in columns if c["name"] in together and c["category"]}
                        ),
                        "why": "Each field alone is ordinary, but together they can point to one person even without a name "
                        "or an ID number, so a person must confirm that all of them are needed.",
                    },
                }
            )
        clues = [c for c in columns if c["possible"].keys() & {"HEALTH", "ADDRESS", "NAME", "INDIC_TEXT", "EMAIL"}]
        if clues:
            for rid, applies in (("DB-SEC-003", place != "app"), ("DB-SEC-004", test_copy)):
                if applies and not any(c["values"] for c in columns):
                    reason = f"Unverified personal data clues appeared in {len(clues)} text columns across {rows_read[key]} sampled rows."
                    signals.append(
                        {
                            "rule_id": rid,
                            "confidence": "Possible",
                            "evidence": {
                                **where,
                                "column": clues[0]["name"],
                                "weak": True,
                                "reason": reason,
                                "snippet": reason,
                                "categories": sorted({k for c in clues for k in c["possible"]}),
                            },
                        }
                    )
        if not any((c["category"] and c["category"] != "ISSUED_ID") or c["values"] for c in columns):
            continue  # inventory-only additions never create retention or exposure findings
        # Rule: identifiers that must be protected are stored readable (values validated in the sample). Tier C types
        # (a phone number, a name) may be readable in an application table: they are judged by place below.
        for col in columns:
            for cat, v in col["values"].items():
                tier = protection.tier(cat, tiers)
                if v["count"] and tier != "C":  # a column name cannot outweigh observed readable values
                    signals.append(
                        {
                            "rule_id": "DB-SEC-001",
                            "confidence": "Confirmed" if v["multiple"] else "Possible",
                            "severity": protection.severity(tier),
                            "evidence": {
                                **where,
                                "column": col["name"],
                                **(
                                    {}
                                    if v["multiple"]
                                    else {
                                        "weak": True,
                                        "reason": f"Only one distinct match appeared in {col['sampled']} sampled values and it may be a business reference.",
                                        "why": "Check that this single match identifies a person.",
                                    }
                                ),
                                "snippet": f"{col['name']}: {v['count']} of {col['sampled']} sampled values look like a valid {meta.get(cat, {}).get('label', cat.title())}",
                                "categories": [cat],
                            },
                        }
                    )
        # Rule: sensitive-by-name column, no protection hint, but no readable value was confirmed
        for col in columns:
            must_protect = col["sensitive"] or (
                col["category"] not in (None, "CHILD") and protection.tier(col["category"], tiers) != "C"
            )
            looks = protection.dominant(col["states"])  # what the sampled values themselves show
            weak = must_protect and (
                protection.weak(col["category"], looks)
                or (looks == "none" and protection.weak(col["category"], "hashed") and "hash" in col["name"].lower())
            )
            shown = looks in protection.PROTECTED and not col["states"].get("unclear")
            if must_protect and not col["values"] and col["category"] != "CREDENTIAL" and (weak or not shown):
                signals.append(
                    {
                        "rule_id": "DB-SEC-002",
                        "evidence": {
                            **where,
                            "column": col["name"],
                            "weak": True,
                            "reason": "A name or hash alone cannot confirm protection. Verify how the data is protected.",
                            "snippet": f"{col['name']} ({col['label']}) appears hashed. A plain hash alone is weak. Verify the safeguard."
                            if weak
                            else f"{col['name']} ({col['label']}) needs review. The column name cannot establish protection",
                            "categories": [col["category"]],
                        },
                    }
                )
            if col["category"] == "CREDENTIAL":
                signals.append(
                    {
                        "rule_id": "DB-SEC-002",
                        "evidence": {
                            **where,
                            "column": col["name"],
                            "weak": True,
                            "reason": "A credential column was found but its values were not read.",
                            "snippet": f"{col['name']} may contain credentials. Values were not inspected",
                            "categories": ["CREDENTIAL"],
                        },
                    }
                )

        # Rules by place: personal data readable in a log, audit, error or analytics table (DB-SEC-003), or anywhere in
        # a copy marked non-production (DB-SEC-004). Recognised values are Confirmed; a column name alone needs a person.
        def plain_label(k):
            return meta.get(k, {}).get("label") or k.replace("_", " ").lower()

        for rid, on, what in (
            ("DB-SEC-003", place != "app", f"{'Log-like' if place == 'log' else place.title()} table {name}"),
            ("DB-SEC-004", test_copy, f"Non-production table {name}"),
        ):
            if not on:
                continue
            here = {
                c["name"]: {
                    k
                    for k, v in c["values"].items()
                    if v["count"] and (rid == "DB-SEC-004" or not protection.expected_in(k, place))
                }
                for c in columns
            }
            read = [c for c in columns if here[c["name"]]]
            named = [c for c in columns if c not in read and protection.readable_by_name(c, place, rid == "DB-SEC-004")]
            if read:
                kinds = sorted({k for c in read for k in here[c["name"]]})
                # "events" can be a list of courses: a phone number filling the cell of a plain column needs a person
                unsure = not any(c["values"][k]["multiple"] for c in read for k in here[c["name"]]) or (
                    rid == "DB-SEC-003"
                    and protection.place_is_ambiguous(t)
                    and all(protection.tier(k, tiers) == "C" for k in kinds)
                    and (not any(c["inside"] for c in read) or place == "log")
                )
                signals.append(
                    {
                        "rule_id": rid,
                        "confidence": "Likely" if unsure else "Confirmed",
                        "evidence": {
                            **where,
                            **(
                                {
                                    "weak": True,
                                    "reason": f"Readable contact details appeared in {rows_read[key]} sampled rows but the table's purpose is uncertain.",
                                }
                                if unsure
                                else {}
                            ),
                            "snippet": f"{what} holds readable personal identifiers",
                            "categories": kinds,
                        },
                    }
                )
            elif named:
                kinds = sorted({c["category"] for c in named})
                signals.append(
                    {
                        "rule_id": rid,
                        "confidence": "Possible",
                        "evidence": {
                            **where,
                            "weak": True,
                            "reason": f"Column names suggest personal data in {rows_read[key]} sampled rows but the contents are unconfirmed.",
                            "column": named[0]["name"] if len(named) == 1 else "",
                            "snippet": f"{what} has columns named like {', '.join(plain_label(k).lower() for k in kinds)}, "
                            "with values that are not masked",
                            "categories": kinds,
                        },
                    }
                )
        # Rule: no timestamp -> retention and erasure cannot be applied
        has_date = any(
            c.lower() in AGE_COLS
            and (
                ty.upper().startswith(("DATE", "TIMESTAMP"))
                and backend != "sqlite"
                or (found or {}).get(c, {}).get("usable_date")
            )
            for c, ty in cl
        )
        if not has_date:
            signals.append(
                {
                    "rule_id": "DB-RET-001",
                    "evidence": {
                        **where,
                        "weak": True,
                        "reason": "Personal fields were found but no usable activity or creation date could be verified.",
                        "snippet": f"{name} has personal data indicators but no recognised retention timestamp",
                        "categories": sorted(
                            {col["category"] for col in columns if col["category"] and col["category"] != "ISSUED_ID"}
                        ),
                    },
                }
            )
    if aggregates:  # a failed COUNT leaves its check Not tested; it does not make the whole scan partial
        for link in aggregates["withdrawal"]:
            if link["count"]:
                ptab, ctab = link["processing"][1], link["consent"][1]
                signals.append(
                    {
                        "rule_id": "DB-CON-001",
                        "confidence": "Confirmed" if link["confirmed"] else "Likely",
                        "evidence": {
                            **(
                                {}
                                if link["confirmed"]
                                else {
                                    "weak": True,
                                    "reason": "Processing followed withdrawal for a matching purpose, but the link and any authority under another law need verification.",
                                }
                            ),
                            "file": f"{label}/{ptab}",
                            "table": ptab,
                            "column": link["time"],
                            "count": link["count"],
                            "snippet": f"{link['count']:,} rows in {ptab} are dated after the person withdrew consent"
                            + (" for the same purpose" if link["purpose"] else "")
                            + f" ({ctab}.{link['withdrawn_at']} < {ptab}.{link['time']})"
                            + (
                                ""
                                if link["configured"]
                                else ". Link detected automatically: confirm it on the saved connection"
                            ),
                            "categories": [],
                        },
                    }
                )
        for r in aggregates["retention"]:
            if r["count"]:
                tname = r["table"][1]
                signals.append(
                    {
                        "rule_id": "DB-RET-002",
                        "evidence": {
                            "file": f"{label}/{tname}",
                            "table": tname,
                            "column": r["column"],
                            "count": r["count"],
                            "snippet": f"{r['count']:,} rows in {tname} are older than the declared retention of "
                            f"{r['days']} days for {', '.join(r['categories'])} (by {r['column']})",
                            "weak": True,
                            "reason": "Confirm the purpose end date and any required retention or legal hold before deciding whether to erase these rows.",
                            "categories": r["categories"],
                        },
                    }
                )
    # Inventory only
    for tb in inv_tables:
        signals.append(
            {
                "rule_id": "DB-INV-001",
                "evidence": {
                    "file": f"{label}/{tb['name']}",
                    "table": tb["name"],
                    "snippet": f"{tb['name']}: {len(tb['columns'])} personal-data columns, about {tb['rows_estimate']:,} rows",
                    "categories": sorted({c["category"] or next(iter(c["values"]), "") for c in tb["columns"]}),
                },
            }
        )
    if budget_hit:
        errors.append(
            "Stopped by user; some tables were not sampled"
            if stop.is_set()
            else f"Time budget of {budget_s}s reached; some tables were not sampled"
        )
    if skipped_tables:
        errors.append(f"Table budget reached: {skipped_tables} tables were not scanned (limit {MAX_TABLES})")
    elapsed = round(time.monotonic() - t0, 2)
    executed = {}
    if (
        sum(counts.values()) and not errors and not cells["capped"]
    ):  # a bounded sample: "no matches in N inspected values", never "safe"
        n_values = sum(counts.values())
        allowed = sorted(
            {k for tb in inv_tables if tb["place"] == "app" for c in tb["columns"] for k, v in c["values"].items() if v}
        )
        executed["DB-SEC-001"] = (
            f"No identifier that needs protection is readable in {n_values} sampled values. Readable "
            f"{', '.join((meta.get(k, {}).get('label') or k).lower() for k in allowed)} is allowed in application "
            "tables with access controls"
            if allowed
            else f"No validated identifiers in {n_values} sampled values"
        )
        logs = sum(n for (_, t), n in counts.items() if protection.place(t) != "app")
        if logs:
            executed["DB-SEC-003"] = f"No validated identifiers in {logs} log-table values"
        executed["DB-INV-003"] = f"Every column with personal data in {n_values} sampled values has a clear type"
        if test_copy:
            executed["DB-SEC-004"] = f"No validated identifiers in {n_values} sampled values of this test copy"
    skipped = (
        set() if max_values else {"DB-INV-003", "DB-SEC-001", "DB-SEC-003", "DB-SEC-004", "DB-CON-001", "DB-RET-002"}
    )
    inapplicable, inapplicable_reasons = set(), {}
    if not test_copy:
        skipped.add("DB-SEC-004")
        inapplicable.add("DB-SEC-004")
        inapplicable_reasons["DB-SEC-004"] = "This source is not marked as a non-production copy."
    if aggregates is not None:
        checked = list(aggregates["withdrawal"])
        if checked and not any(x["count"] for x in checked) and len(checked) == aggregates["links"]:
            executed["DB-CON-001"] = (
                f"No rows dated after a consent withdrawal in {len(checked)} consent-to-processing "
                f"link{'s' if len(checked) != 1 else ''}"
            )
        if not aggregates["links"]:
            skipped.add("DB-CON-001")  # no consent table with a withdrawal time: nothing to compare
        if (
            aggregates["retention_tables"]
            and not any(x["count"] for x in aggregates["retention"])
            and not any("retention" in e for e in aggregates["errors"])
        ):
            executed["DB-RET-002"] = (
                f"No rows older than the declared retention in {aggregates['retention_tables']} tables"
            )
        if not (policy.get("retention_days")):
            skipped.add("DB-RET-002")  # retention periods come from the data register (organisation scans)
    # A table-level rule that ran on every table with personal data and raised nothing has passed; say so rather than
    # leave it "Not tested". Only when the whole catalogue was read (no budget stop, no table limit).
    fired = {s["rule_id"] for s in signals}
    if (
        inv_tables and not errors and sum(counts.values()) and not cells["capped"]
    ):  # only when values were really read: an empty table proves nothing
        n_tab = len(inv_tables)
        if "DB-RET-001" not in fired:
            executed["DB-RET-001"] = (
                f"Every one of the {n_tab} tables with personal data has a date to apply retention to"
            )
        if "DB-SEC-002" not in fired and max_values:
            executed["DB-SEC-002"] = f"Inspected protection indicators in {n_tab} tables with personal data"
    unproven = {}
    if "DB-CON-001" not in fired and (
        not aggregates
        or not aggregates["links"]
        or aggregates.get("missing_link")
        or len(aggregates["withdrawal"]) != aggregates["links"]
    ):
        executed.pop("DB-CON-001", None)
        unproven["DB-CON-001"] = "The scan could not match person, purpose and time for every required processing link."
    if (
        policy.get("retention_days")
        and (
            not aggregates
            or not aggregates["retention_tables"]
            or errors
            or any("retention" in e for e in aggregates["errors"])
        )
        and "DB-RET-002" not in fired
    ):
        executed.pop("DB-RET-002", None)
        unproven["DB-RET-002"] = (
            "A retention period was declared but usable dates were not available for every relevant row."
        )
    for rid in fired:
        executed.pop(rid, None)
    if "DB-SEC-001" in fired:
        executed.pop("DB-SEC-002", None)
        if "DB-SEC-002" not in fired:
            unproven["DB-SEC-002"] = "A readable identifier was found, so the scan could not confirm protection."
    gaps = []
    for key, cl in cols.items():
        found, err = sampled.get(key, ({}, None))
        read = rows_read.get(key, 0)
        total = f"about {est[key]:,}" if est.get(key) else "an unknown number of"
        if methods.get(key) != "all" or err:
            gaps.append(f"{read:,} of {total} rows were read in one table")
        elif any(d["clipped"] for d in (found or {}).values()):
            gaps.append(f"{read:,} rows were sampled but text exceeded the inspection limit")
        elif any(c not in (found or {}) and "DATE" not in ty.upper() and "TIME" not in ty.upper() for c, ty in cl):
            gaps.append(f"{read:,} rows were sampled but some columns could not be inspected")
    if errors or cells["capped"]:
        gaps.append("The database scan was incomplete")
    for key, (data, _) in sampled.items():
        if not any(cell.get("prose") or "HEALTH" in cell.get("possible", {}) for cell in (data or {}).values()):
            continue
        for rid in ("DB-SEC-001", "DB-SEC-002", "DB-SEC-003", "DB-SEC-004", "DB-INV-003"):
            if rid in fired or rid in inapplicable or (rid == "DB-SEC-003" and protection.place(key[1]) == "app"):
                continue
            executed.pop(rid, None)
            unproven[rid] = (
                f"Free text in {rows_read[key]} sampled rows could contain information with no recognisable format."
            )
    if gaps:
        for rid in ("DB-SEC-001", "DB-SEC-002", "DB-INV-003", "DB-SEC-003", "DB-SEC-004"):
            if rid not in fired and rid not in inapplicable:
                executed.pop(rid, None)
                unproven[rid] = gaps[0] + ", so this check could not be confirmed."
    if "DB-CHD-001" not in fired:
        if not max_values or gaps or child_unknown or not sum(rows_read.values()):
            unproven["DB-CHD-001"] = "The scan could not verify all ages and linked parental decisions."
        elif minors_checked:
            executed["DB-CHD-001"] = (
                f"All {minors_checked} records identified as minors had an affirmative parental consent field."
            )
        else:
            skipped.add("DB-CHD-001")
            inapplicable.add("DB-CHD-001")
            inapplicable_reasons["DB-CHD-001"] = (
                f"No child data indicators in the schema and {sum(rows_read.values()):,} inspected rows."
            )
    signals = explain(signals, label, inv_tables, meta)
    if locate and max_values and not stop.is_set():  # the caller decides which scans: see locate above
        progress("Listing rows to fix")
        items = _rows_to_fix(signals, inv_tables, tables, (aggregates or {}).get("withdrawal", []), q)

        def is_personal(name, value):
            if clf.classify(name) not in (None, "", "ISSUED_ID"):
                return True
            return any(
                ok and column_supports(name, c, value, raw)
                for c, raw, _s, _e, _n, ok in detect_all(value, context_words(name))
            )

        try:
            left = t0 + budget_s - time.monotonic()
            locate(rowlocators.collect(eng, backend, q, items, keys, is_personal, stop, left))
        except Exception as e:
            if aggregates is not None:  # a missing list never makes the scan partial
                aggregates["errors"].append(f"Rows to fix could not be listed: {type(e).__name__}")
        finally:
            eng.dispose()
    return {
        "executed": executed,
        "unproven": unproven,
        "signals": signals,
        "errors": errors,
        "skipped": skipped,
        "inapplicable": inapplicable,
        "inapplicable_reasons": inapplicable_reasons,
        "inventory": {
            "label": label,
            "backend": backend,
            "tables": inv_tables,
            "types": {t["key"]: t["name"] for t in custom},  # names of your own types, for the report
            "personal_data_found": personal_data_found(signals, inv_tables, meta),
        },
        "stats": {
            "mode_values_per_column": max_values,
            "sampling": "metadata only" if not max_values else "bounded sample",
            "sampling_methods": {
                label: n for m, label in sampling.METHODS.items() if (n := sum(1 for x in methods.values() if x == m))
            },
            # what was looked at, for the coverage box: "nothing found" is not "not looked at"
            "columns_total": sum(len(cl) for cl in cols.values()),
            "columns_read": sum(1 for f, _ in sampled.values() for d in (f or {}).values() if d["sampled"]),
            "columns_unread": sum(is_credential(c, clf.classify(c, t)) for (_, t), cl in cols.items() for c, _ in cl),
            "free_text_columns": sum(d["free_text"] for f, _ in sampled.values() for d in (f or {}).values()),
            "json_columns": sum(d["is_json"] for f, _ in sampled.values() for d in (f or {}).values()),
            "linked_columns": sum(1 for t in inv_tables for c in t["columns"] if c.get("related")),
            "tables_skipped": skipped_tables,
            "binary_columns": len(files),
            "file_columns": sum(1 for k in files.values() if k),
            "cells_limit": max_cells,
            "cells_capped": cells["capped"],
            "tables_unsampled": sum(1 for _, err in sampled.values() if err == "cells"),
            "scope_hash": digest(
                [
                    "tiers-v2",
                    [[t["key"], t.get("pattern"), t.get("words")] for t in custom],
                    sorted(tiers.items()),
                    test_copy,
                    row_cap,
                    max_values,
                    max_cells,
                    sorted((s or "", t, cols.get((s, t), [])) for s, t in tables),
                ]
            ),
            "values_sampled": sum(counts.values()),
            "tables_scanned": len(tables),
            "tables_with_personal_data": len(inv_tables),
            "personal_data_columns": pii_cols,
            "seconds": elapsed,
            "complete": not errors,
            "consent_links": [
                {
                    "consent": l["consent"][1],
                    "processing": l["processing"][1],
                    "configured": l["configured"],
                    "rows_after_withdrawal": l["count"],
                }
                for l in (aggregates or {}).get("withdrawal", [])
            ],
            "aggregate_notes": (aggregates or {}).get("errors", []),
        },
    }


WHY = {
    "DB-SEC-001": "Values that look like a valid {what} are stored readable, so anyone who can read the table can read them.",
    "DB-SEC-002": "The column name suggests {what} and nothing shows it is encrypted or masked, so a person must confirm.",
    "DB-SEC-003": "A log-like table holds readable personal identifiers, and logs are copied and kept widely.",
    "DB-SEC-004": "Test and development copies are seen by more people and protected less, so {what} should be masked there.",
    "DB-RET-001": "Check how the retention period is applied when no usable date is visible.",
    "DB-RET-002": "These rows are older than the retention period declared for this data.",
    "DB-CHD-001": "Child-related data has no linked parental-consent record.",
    "DB-CON-001": "These rows were processed after the person withdrew consent.",
    "DB-INV-003": "This looks like {what}, but there is no format to prove it, so a person must confirm and declare it.",
    "DB-INV-001": "Listed for your data inventory; this is not a failed check.",
    "DB-INV-002": "An identifier you issue to people is personal data; listed for your data inventory.",
}


def _rows_to_fix(signals, inv_tables, tables, withdrawals, q) -> list[dict]:
    """The flagged columns whose values were read, and the rows processed after consent was withdrawn."""
    by_name = {(f"{s}.{t}" if s else t): (s, t) for s, t in tables}
    items, seen = [], set()
    for sig in signals:
        if sig["rule_id"] not in ("DB-SEC-001", "DB-SEC-003", "DB-SEC-004"):
            continue
        ev = sig.get("evidence") or {}
        for tb in inv_tables:
            for c in tb["columns"]:
                place = f"{tb['name']}.{c['name']}"
                flagged = c["values"] and c["protection"]["state"] in ("failed", "review")
                if (
                    not flagged
                    or place in seen
                    or not (place in (ev.get("where") or []) or ev.get("table") == tb["name"] and not ev.get("column"))
                ):
                    continue
                seen.add(place)
                items.append(
                    {
                        "key": by_name[tb["name"]],
                        "table": tb["name"],
                        "column": c["name"],
                        "categories": list(c["values"]),
                        "check": sig["rule_id"],
                    }
                )
    for link in withdrawals:
        if link["count"]:
            _, params = withdrawal_sql(link, q)
            s, t = link["processing"]
            items.append(
                {
                    "key": (s, t),
                    "table": f"{s}.{t}" if s else t,
                    "column": link["time"],
                    "categories": [],
                    "check": "DB-CON-001",
                    "sql": lambda select, link=link: withdrawal_sql(link, q, select)[0],
                    "params": params,
                }
            )
    return items


def explain(signals: list, label: str, inv_tables: list, meta: dict) -> list:
    """v3 (brief 2.7): each database finding says what was found, where (database and table.column), how much
    (counts only) and why it is not passed, in plain words. Never a value: only labels, names and counts."""
    by_table = {t["name"]: t for t in inv_tables}
    for t in inv_tables:  # short names too: some evidence carries the table without its schema
        by_table.setdefault(t["name"].split(".")[-1], t)

    def plain(cat):
        return (meta.get(cat) or {}).get("label") or str(cat).replace("_", " ").lower()

    for sig in signals:
        ev = sig.get("evidence") or {}
        rid, table, column = sig.get("rule_id", ""), ev.get("table") or "", ev.get("column") or ""
        tb = by_table.get(table) or {}
        cats = [c for c in ev.get("categories") or [] if c]
        cols = [
            c
            for c in tb.get("columns", [])
            if not cats or c.get("category") in cats or set(c.get("values") or {}) & set(cats)
        ]
        if column:
            where = [f"{table}.{column}"]
        elif cols:
            where = [f"{table}.{c['name']}" for c in cols[:12]]
        else:
            where = [table] if table else []
        what = ", ".join(dict.fromkeys(plain(c) for c in cats if c not in ("IDENTIFIER", "FILE"))) or (
            {"IDENTIFIER": "an identifier", "FILE": "documents or images"}.get(cats[0]) if cats else "personal data"
        )
        rows = tb.get("rows_estimate") or 0
        if ev.get("count") is not None:
            how = f"{int(ev['count']):,} row{'s' if int(ev['count']) != 1 else ''}"
        elif rid == "DB-SEC-001":
            col = next((c for c in tb.get("columns", []) if c["name"] == column), {})
            n = matched_rows(col, cats)
            how = f"{n:,} of {col.get('sampled', 0):,} sampled values matched"
            exact = [
                v["exact"] for k, v in (col.get("values") or {}).items() if v.get("exact") and (not cats or k in cats)
            ]
            if exact and tb.get("sampling") != sampling.METHODS["all"]:
                how += f"; {max(exact):,} rows in the whole table have this format"
        elif rid == "DB-INV-001":
            how = f"{len(tb.get('columns', []))} personal-data columns, about {rows:,} rows"
        else:
            how = f"about {rows:,} rows" if rows else "row count not known"
        if "rows_read" in tb and rid not in ("DB-CON-001", "DB-RET-002"):
            read = tb["rows_read"]
            total = f"{rows:,}" if rows else "an unknown number of"
            how += f" ({read:,} of {total} rows read)"
        if "CARD" in cats:
            ev["why"] = (
                "For online payments, verify issuer or network status. Other merchants should remove the full number and keep only a token or the last four digits."
            )
        ev.update(
            database=label,
            what=what,
            where=where,
            how_much=how,
            why=ev.get("why") or WHY.get(rid, "This check did not pass on the evidence found.").format(what=what),
        )
    return signals


def personal_data_found(signals: list, inv_tables: list, meta: dict) -> list:
    """The "Personal data found" table (v3): type, table.column, count and the checks that used it. Counts only."""
    used: dict[str, list[str]] = {}
    for sig in signals:
        for w in (sig.get("evidence") or {}).get("where") or []:
            rid = sig.get("rule_id", "")
            if rid not in used.setdefault(w, []):
                used[w].append(rid)
    rows = []
    for t in inv_tables:
        for c in t["columns"]:
            where = f"{t['name']}.{c['name']}"
            types = [c["label"]] if c.get("label") else []
            types += [(meta.get(k) or {}).get("label") or k.replace("_", " ").lower() for k in c.get("values") or {}]
            matched = sum(v.get("count", 0) for v in (c.get("values") or {}).values())
            if c.get("sampled"):
                count = f"{matched:,} of {c['sampled']:,} sampled values matched"
            else:
                count = f"about {t.get('rows_estimate') or 0:,} rows (column name only, no values sampled)"
            rows.append(
                {
                    "type": ", ".join(dict.fromkeys(x for x in types if x)) or "personal data",
                    "where": where,
                    "count": count,
                    "checks": sorted(used.get(where, [])),
                }
            )
    return rows
