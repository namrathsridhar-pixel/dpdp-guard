"""Use after withdrawal (DB-CON-001): was someone's data processed for a purpose after they withdrew consent for it?

Person, purpose and time must all match. Purposes are compared without regard to capital letters or spaces. A new consent
between the withdrawal and the use ends the finding. Everything is counted inside the database: no value is read."""

from __future__ import annotations

from . import dialects

WITHDRAW_COLS = (
    *("withdrawn_at", "withdrawn_on", "withdrawal_date", "withdrawal_at", "revoked_at", "revoked_on", "opted_out_at"),
    *("unsubscribed_at", "consent_withdrawn_at"),
)
PROCESS_TIME_COLS = (
    *("scheduled_at", "sent_at", "queued_at", "processed_at", "run_at", "delivered_at", "executed_at", "dispatched_at"),
    *("send_at", "created_at"),
)
GIVEN_COLS = ("given_at", "granted_at", "consented_at", "accepted_at", "agreed_at", "consent_given_at")
STATE_COLS = ("decision", "status", "state", "consent_status", "action", "event")
STATE_TIME_COLS = ("changed_at", "recorded_at", "event_at", "updated_at", "created_at")
STATUS_COLS = ("status", "state", "delivery_status", "queue_status")
STOPPED = (
    *(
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
    ),
    *("opted_out", "stopped", "discarded"),
)
WITHDRAWN = (
    *("withdrawn", "withdraw", "revoked", "opted_out", "opted-out", "opted out", "optout", "opt_out", "opt-out"),
    *("unsubscribed", "cancelled", "canceled"),
)
GRANTED = ("granted", "given", "accepted", "agreed", "active", "opted_in", "opted-in", "opted in", "yes", "subscribed")
OTHER_STATES = ("pending", "requested", "expired", "declined", "denied", "refused", "rejected", "no", "not given")
# After a withdrawal the use must stop, unless a law requires it (s.6(6)). Purposes with these words may be such a case,
# for example tax records, so a person decides about them.
OTHER_LAW = (
    *(
        "tax",
        "gst",
        "invoice",
        "billing",
        "account",
        "statutory",
        "legal",
        "law",
        "regulat",
        "complian",
        "audit",
        "fraud",
    ),
    *(
        "kyc",
        "aml",
        "court",
        "dispute",
        "claim",
        "payment",
        "refund",
        "payroll",
        "record",
        "filing",
        "safety",
        "security",
    ),
)
MAX_LINKS = 20


def links(cols: dict, configured=None) -> list[dict]:
    """Where to compare withdrawals with later processing.

    configured : links set by the data owner on the saved connection, checked against the catalogue
    otherwise  : found by name. A consent table with a withdrawal time (or a history of decisions) and a table that shares
                 the person key and a purpose column and has a time. Without a shared purpose nothing is inferred: a
                 support ticket after a marketing withdrawal is lawful."""
    names = {(t or "").lower(): (s, t) for s, t in cols}
    colset = {k: {c.lower(): c for c, _ in v} for k, v in cols.items()}
    if configured:
        return [link for given in configured if (link := _configured(given, names, colset))]
    out = []
    for ck, cc in colset.items():
        if "consent" not in (ck[1] or "").lower() or "purpose" not in cc:
            continue
        when, state = next((cc[w] for w in WITHDRAW_COLS if w in cc), None), None
        if not when:  # one row for each decision: "withdrawn" on a date
            state = next((cc[w] for w in STATE_COLS if w in cc), None)
            when = next((cc[w] for w in STATE_TIME_COLS if w in cc), None) if state else None
        if not when:
            continue
        keys = [
            c for low, c in cc.items() if low.endswith("_id") and low not in ("notice_id", "purpose_id", "consent_id")
        ]
        for pk, pc in colset.items():
            if pk == ck or "purpose" not in pc:
                continue
            subject = next((k for k in keys if k.lower() in pc), None)
            time = next((pc[w] for w in PROCESS_TIME_COLS if w in pc), None)
            if subject and time:
                out.append(
                    _link(ck, pk, cc, subject, pc[subject.lower()], when, time, (cc["purpose"], pc["purpose"]))
                    | {"event": state, "stopped_status": next((pc[c] for c in STATUS_COLS if c in pc), None)}
                )
    return out[:MAX_LINKS]


def _link(consent, processing, cc, subject, processing_subject, withdrawn_at, time, purpose) -> dict:
    given = next((cc[c] for c in GIVEN_COLS if c in cc), None)
    state = next((cc[c] for c in STATE_COLS if c in cc), None)
    # without a "given" date, a later row that says "granted" is a new consent
    recorded = next((cc[c] for c in STATE_TIME_COLS if c in cc), None) if state else None
    return {
        "consent": consent,
        "processing": processing,
        "subject": subject,
        "processing_subject": processing_subject,
        "withdrawn_at": withdrawn_at,
        "time": time,
        "purpose": purpose,
        "given": given or recorded,
        "given_state": None if given else state,
        "event": None,
        "statuses": [],
        "status": None,
        "stopped_status": None,
        "configured": False,
    }


def _configured(given: dict, names: dict, colset: dict) -> dict | None:
    """One link of the data owner, or None when the catalogue does not have its tables and columns."""
    ck, pk = (
        names.get(str(given.get("consent_table", "")).lower()),
        names.get(str(given.get("processing_table", "")).lower()),
    )
    if not ck or not pk:
        return None
    cc, pc = colset[ck], colset[pk]
    who, purpose = given.get("processing_subject") or given.get("subject"), given.get("purpose")
    need = [(cc, given.get("subject")), (cc, given.get("withdrawn_at")), (cc, purpose)]
    need += [(pc, who), (pc, given.get("processing_time")), (pc, purpose)]
    if any(not n or str(n).lower() not in have for have, n in need):
        return None
    own = given.get("status_column")
    return _link(
        *(ck, pk, cc, cc[given["subject"].lower()], pc[who.lower()], cc[given["withdrawn_at"].lower()]),
        *(pc[given["processing_time"].lower()], (cc[purpose.lower()], pc[purpose.lower()])),
    ) | {
        "statuses": [str(x)[:60] for x in (given.get("statuses") or [])][:10],
        "status": pc.get(str(given.get("status_column", "status")).lower()) if given.get("statuses") else None,
        "stopped_status": next((pc[c] for c in ((str(own).lower(),) if own else STATUS_COLS) if c in pc), None),
        "configured": True,
    }


def _in(expression: str, prefix: str, words, params: dict) -> str:
    params.update({f"{prefix}{i}": w for i, w in enumerate(words)})
    return f"LOWER(TRIM({expression})) IN ({', '.join(f':{prefix}{i}' for i in range(len(words)))})"


def used_after_withdrawal(link: dict, q, fq, select="COUNT(*)", other_law=False):
    """(sql, params): rows processed after the person withdrew consent for that purpose. Each row counts once.

    Every withdrawal opens a period that ends with the next consent or the next withdrawal of the same person and purpose,
    so periods never overlap. The periods are worked out once and then joined, which stays fast on large tables.

    select: the primary key of p instead of a count, for the encrypted fix list. other_law: only rows whose
    purpose another law may require."""
    params: dict = {}
    c, p = fq(q, link["consent"]), fq(q, link["processing"])
    who, their = q(link["subject"]), q(link["purpose"][1])
    when, withdrawn = q(link["time"]), q(link["withdrawn_at"])
    purpose = f"LOWER(TRIM({q(link['purpose'][0])}))"
    ended = f"{withdrawn} IS NOT NULL"
    if link.get("event"):
        ended += " AND " + _in(q(link["event"]), "wd", WITHDRAWN, params)
    events = f"SELECT {who} AS who, {purpose} AS what, {withdrawn} AS t, 0 AS given FROM {c} WHERE {ended}"
    if link.get("given"):
        given = q(link["given"])
        agreed = f"{given} IS NOT NULL"
        if link.get("given_state"):
            agreed += " AND " + _in(q(link["given_state"]), "gr", GRANTED, params)
        events += f" UNION ALL SELECT {who}, {purpose}, {given}, 1 FROM {c} WHERE {agreed}"
    periods = (
        "SELECT w.who, w.what, w.t, MIN(CASE WHEN e.given = 1 THEN e.t END) AS agreed_again, "
        "MIN(CASE WHEN e.given = 0 THEN e.t END) AS next_withdrawal "
        f"FROM (SELECT DISTINCT {who} AS who, {purpose} AS what, {withdrawn} AS t FROM {c} WHERE {ended}) w "
        f"LEFT JOIN ({events}) e ON e.who = w.who AND e.what = w.what AND e.t > w.t GROUP BY w.who, w.what, w.t"
    )
    sql = (
        f"SELECT {select} FROM {p} p JOIN ({periods}) x ON p.{q(link['processing_subject'])} = x.who "
        f"AND LOWER(TRIM(p.{their})) = x.what WHERE p.{when} > x.t "
        f"AND (x.agreed_again IS NULL OR p.{when} < x.agreed_again) "
        f"AND (x.next_withdrawal IS NULL OR p.{when} <= x.next_withdrawal)"
    )
    if link["status"] and link["statuses"]:  # the owner named the statuses that mean "will be or was processed"
        names = {f"st{i}": v for i, v in enumerate(link["statuses"])}
        sql += f" AND p.{q(link['status'])} IN ({', '.join(':' + n for n in names)})"
        params |= names
    elif link.get("stopped_status"):  # rows marked cancelled or suppressed were stopped, not processed
        state = f"p.{q(link['stopped_status'])}"
        sql += f" AND ({state} IS NULL OR NOT {_in(state, 'no', STOPPED, params)})"
    if other_law:
        likes = [f"LOWER(p.{their}) LIKE :ol{i}" for i in range(len(OTHER_LAW))]
        sql += f" AND ({' OR '.join(likes)})"
        params |= {f"ol{i}": f"%{word}%" for i, word in enumerate(OTHER_LAW)}
    return sql, params


def unmatched(link: dict, types: dict, backend: str, q, fq):
    """[(sql, params)]: each asks for one row that cannot be matched, because the person, the purpose or a readable time is
    missing or the state is a word the scan does not know. types: {table key: {column: type}}. None when the times are
    kept as text in a database that does not check them."""
    from . import db_dates

    out = []
    for side, key, stamp, purpose, needed in (
        ("consent", "subject", "withdrawn_at", link["purpose"][0], bool(link.get("event"))),
        ("processing", "processing_subject", "time", link["purpose"][1], True),
    ):
        when = q(link[stamp])
        as_date = db_dates.as_date_sql(when, types[link[side]].get(link[stamp], ""), backend)
        if not as_date:
            return None
        bad, params = [f"{q(link[key])} IS NULL", f"NULLIF(TRIM({q(purpose)}),'') IS NULL"], {}
        if side == "consent" and not needed:  # rows without a withdrawal are not part of the comparison
            bad = [f"({when} IS NOT NULL AND ({' OR '.join(bad)}))"]
        bad.append(f"({as_date}) IS NULL" if needed else f"({when} IS NOT NULL AND ({as_date}) IS NULL)")
        if side == "consent" and link.get("event"):
            state = q(link["event"])
            known = _in(state, "kn", (*WITHDRAWN, *GRANTED, *OTHER_STATES), params)
            bad.append(f"{state} IS NULL OR NOT {known}")
        out.append((dialects.limit(backend, f"SELECT 1 FROM {fq(q, link[side])} WHERE {' OR '.join(bad)}", 1), params))
    return out
