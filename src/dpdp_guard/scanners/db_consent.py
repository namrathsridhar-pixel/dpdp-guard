"""Use after withdrawal (DB-CON-001): was someone's data processed for a purpose after they withdrew consent for it?

Person, purpose and time must all match. Purposes are compared without regard to capital letters or spaces. A new consent
between the withdrawal and the use ends the finding. Everything is counted inside the database: no value is read."""

from __future__ import annotations

import re

from . import dialects

WITHDRAW_COLS = (
    *("withdrawn_at", "withdrawn_on", "withdrawal_date", "withdrawal_at", "revoked_at", "revoked_on", "opted_out_at"),
    *("unsubscribed_at", "consent_withdrawn_at"),
)
# when it was used, when it is planned, and the times that only stand in for these two
USE_TIME_COLS = ("sent_at", "processed_at", "executed_at", "dispatched_at", "run_at", "delivered_at")
PLAN_TIME_COLS = ("scheduled_at", "send_at")
OTHER_TIME_COLS = ("queued_at", "created_at")
# Whose consent it is. Two tables can also share the shop, the sender or the campaign, and those are nobody's consent.
PERSON_KEYS = (
    *("data_principal", "principal", "customer", "consumer", "patient", "student", "learner", "member", "subscriber"),
    *("employee", "candidate", "applicant", "beneficiary", "guest", "visitor", "contact", "lead", "client", "person"),
    *("recipient", "user", "account", "profile", "email", "mobile", "phone"),
)
NOT_A_PERSON = (
    *("notice", "purpose", "consent", "tenant", "org", "organisation", "organization", "company", "campaign", "agent"),
    *(
        "branch",
        "store",
        "shop",
        "school",
        "batch",
        "template",
        "channel",
        "vendor",
        "partner",
        "app",
        "site",
        "region",
    ),
    *(
        "message",
        "product",
        "order",
        "event",
        "device",
        "session",
        "status",
        "type",
        "created_by",
        "updated_by",
        "sender",
    ),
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
    *("opted_out", "stopped", "discarded", "no_consent", "blocked_no_consent", "dnd", "not_sent", "removed", "draft"),
)
# Only these words say that the data was or will be used. Any other word ("failed", "bounced") is a question.
USED = (
    *("sent", "delivered", "processed", "completed", "complete", "done", "success", "successful", "succeeded", "ok"),
    *("read", "opened", "clicked", "seen", "finished", "executed", "dispatched", "shipped", "accepted", "active"),
    *("queued", "scheduled", "pending", "ready", "running", "sending", "processing", "in_progress", "new", "open"),
)
WITHDRAWN = (
    *("withdrawn", "withdraw", "revoked", "opted_out", "opted-out", "opted out", "optout", "opt_out", "opt-out"),
    *("unsubscribed", "cancelled", "canceled"),
)
GRANTED = ("granted", "given", "accepted", "agreed", "active", "opted_in", "opted-in", "opted in", "yes", "subscribed")
OTHER_STATES = ("pending", "requested", "expired")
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
    *("deliver", "supply", "shipment", "shipping", "fulfil"),  # s.6(5): goods already ordered and paid for
)
REFUSED = (
    "declined",
    "denied",
    "refused",
    "rejected",
    "no",
    "not given",
    "inactive",
    "false",
    "disabled",
    "ended",
    "stopped",
)
EVERY = ("all", "any", "*", "allpurposes", "everything")  # a consent or a withdrawal for every purpose at once
MAX_LINKS = 60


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
        ended, state = [c for w in WITHDRAW_COLS if (c := _column(cc, w))], None
        if not ended:  # one row for each decision: "withdrawn" on a date
            state = next((c for w in STATE_COLS if (c := _column(cc, w))), None)
            ended = [c for w in STATE_TIME_COLS if (c := _column(cc, w))][:1] if state else []
        for pk, pc in colset.items():
            if pk == ck or "purpose" not in pc or not (subject := _person(cc, pc)):
                continue
            stopped = next((pc[c] for c in STATUS_COLS if c in pc), None)
            for when in ended:
                for time, unless in _times(pc):
                    out.append(
                        _link(ck, pk, cc, subject, pc[subject.lower()], when, time, (cc["purpose"], pc["purpose"]))
                        | {"event": state, "stopped_status": stopped, "unless": unless}
                        | {"planned": next((t for t, u in _times(pc) if u == time), None)}
                        | {"other_ends": [e for e in ended if e != when]}
                    )
    return out


def _column(have: dict, name: str) -> str | None:
    """The column of that name, also when it is written withdrawnAt."""
    return have.get(name) or have.get(name.replace("_", ""))


def _person(cc: dict, pc: dict) -> str | None:
    """The column that names the person in both tables. Of several, the one that is most surely a person: customer_id before
    user_id, and never tenant_id or campaign_id."""
    shared = {}
    for low, c in cc.items():
        about = re.sub(r"_?(id|uuid|no|number|ref)$", "", low)
        if low in pc and about != low and about not in NOT_A_PERSON:
            shared[about] = c
        elif low in pc and low in ("email", "mobile", "phone", "customer_email", "user_email"):
            shared["email"] = shared.get("email", c)
    ranked = sorted(shared, key=lambda a: PERSON_KEYS.index(a) if a in PERSON_KEYS else len(PERSON_KEYS))
    return shared[ranked[0]] if ranked else None


def _times(pc: dict) -> list[tuple]:
    """[(time column, the column that must be empty)]: when data was used, and for rows that wait, when it is planned."""
    used = next((c for w in USE_TIME_COLS if (c := _column(pc, w))), None)
    planned = next((c for w in PLAN_TIME_COLS if (c := _column(pc, w))), None)
    if used and planned:
        return [(used, None), (planned, used)]
    one = used or planned or next((c for w in OTHER_TIME_COLS if (c := _column(pc, w))), None)
    return [(one, None)] if one else []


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
        "state": state,
        "unless": None,  # this row counts only while that column is empty
        "other_ends": [],  # more columns that hold a withdrawal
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
    # One row for each decision, with the time of the decision: then only the rows that say "withdrawn" are withdrawals.
    # A column with a name of its own, such as optout_date, is what the owner says it is.
    history = given["withdrawn_at"].lower() in STATE_TIME_COLS
    state = next((cc[c] for c in STATE_COLS if c in cc), None) if history else None
    return _link(
        *(ck, pk, cc, cc[given["subject"].lower()], pc[who.lower()], cc[given["withdrawn_at"].lower()]),
        *(pc[given["processing_time"].lower()], (cc[purpose.lower()], pc[purpose.lower()])),
    ) | {
        "statuses": [str(x)[:60] for x in (given.get("statuses") or [])][:10],
        "status": pc.get(str(given.get("status_column", "status")).lower()) if given.get("statuses") else None,
        "stopped_status": next((pc[c] for c in ((str(own).lower(),) if own else STATUS_COLS) if c in pc), None),
        "event": state,
        "configured": True,
    }


def _in(expression: str, prefix: str, words, params: dict) -> str:
    params.update({f"{prefix}{i}": w for i, w in enumerate(words)})
    return f"LOWER(TRIM({expression})) IN ({', '.join(f':{prefix}{i}' for i in range(len(words)))})"


def _purpose(expression: str) -> str:
    """A purpose without capital letters, spaces, hyphens and underscores: "E-mail marketing" is email_marketing."""
    plain = f"LOWER(TRIM({expression}))"
    for mark in (" ", "-", "_"):
        plain = f"REPLACE({plain}, '{mark}', '')"
    return plain


def used_after_withdrawal(
    link: dict,
    q,
    fq,
    select="COUNT(*)",
    other_law=False,
    types: dict | None = None,
    backend="sqlite",
    proven=False,
    other_words=False,
):
    """(sql, params): rows processed after the person withdrew consent for that purpose. Each row counts once.

    Every withdrawal opens a period that ends with the next consent or the next withdrawal of the same person and purpose,
    so periods never overlap. The periods are worked out once and then joined, which stays fast on large tables.

    proven: only rows that leave no doubt. The day of use is later than the day of the withdrawal (s.6(6) allows "a
    reasonable time", and a day has no hour to compare), nothing unclear stands between the two, and the status, if there
    is one, says that the data was used. Without it, use on the same day and unknown words count too: a question.
    select: the primary key of p instead of a count, for the encrypted fix list. other_law: only rows whose purpose
    another law may require. other_words: only rows whose purpose no consent record names, so the two tables may use
    different words for the same purpose. types: {table key: {column: type}}."""
    from . import db_dates

    params: dict = {}
    c, p = fq(q, link["consent"]), fq(q, link["processing"])
    who, their = q(link["subject"]), q(link["purpose"][1])

    def time_of(side, column, table=""):
        coltype = ((types or {}).get(link[side]) or {}).get(column, "")
        name = f"{table}{q(column)}"
        return db_dates.as_time_sql(name, coltype, backend) or (name, "0")

    readable = all(
        db_dates.as_time_sql(q(link[n]), ((types or {}).get(link[side]) or {}).get(link[n], ""), backend)
        for side, n in (("consent", "withdrawn_at"), ("processing", "time"))
    )
    if proven and not readable:
        return f"SELECT {select} FROM {p} p WHERE 1=0", {}  # times kept as text, which this database does not check
    (used, used_hour), (withdrawn, hour) = (
        time_of("processing", link["time"], "p."),
        time_of("consent", link["withdrawn_at"]),
    )
    purpose = _purpose(q(link["purpose"][0]))
    ended = f"({withdrawn}) IS NOT NULL"
    if link.get("event"):
        # "no" or "declined" on a later date ends a consent too, but may also be a first answer: a question
        ended += " AND " + _in(q(link["event"]), "wd", WITHDRAWN if proven else (*WITHDRAWN, *REFUSED), params)
    events = f"SELECT {who} AS who, {purpose} AS what, {withdrawn} AS t, 0 AS given FROM {c} WHERE {ended}"
    if link.get("given"):
        given, _ = time_of("consent", link["given"])
        agreed = f"({given}) IS NOT NULL"
        state = link.get("given_state")
        if state:
            agreed += " AND " + _in(q(state), "gr", GRANTED, params)
        events += f" UNION ALL SELECT {who}, {purpose}, {given}, 1 FROM {c} WHERE {agreed}"
        if state and link.get("event"):  # a word that the scan does not know, such as "renewed"
            known = _in(q(state), "kn", (*WITHDRAWN, *REFUSED, *GRANTED, *OTHER_STATES), params)
            events += f" UNION ALL SELECT {who}, {purpose}, {given}, 2 FROM {c} WHERE ({given}) IS NOT NULL AND ({q(state)} IS NULL OR NOT {known})"
    every = _in("e.what", "ev", EVERY, params)
    periods = (
        "SELECT w.who, w.what, w.t, w.h, MIN(CASE WHEN e.given = 1 THEN e.t END) AS agreed_again, "
        "MIN(CASE WHEN e.given = 0 THEN e.t END) AS next_withdrawal, MIN(CASE WHEN e.given = 2 THEN e.t END) AS unclear "
        f"FROM (SELECT DISTINCT {who} AS who, {purpose} AS what, {withdrawn} AS t, {hour} AS h FROM {c} WHERE {ended}) w "
        f"LEFT JOIN ({events}) e ON e.who = w.who AND (e.what = w.what OR (e.given = 1 AND {every})) AND e.t > w.t GROUP BY w.who, w.what, w.t, w.h"
    )
    same = f"{_purpose('p.' + their)} = x.what"
    if other_words:
        same = f"{_purpose('p.' + their)} NOT IN (SELECT {purpose} FROM {c} WHERE {q(link['purpose'][0])} IS NOT NULL)"
    elif not proven:  # consent for everything was withdrawn: which purposes it covers is for a person to say
        same = f"({same} OR {_in('x.what', 'xe', EVERY, params)})"
    if readable:
        day = lambda x: db_dates.day_sql(x, backend)  # noqa: E731
        later = f"{day(used)} > {day('x.t')}"
        after = (
            later
            if proven
            else f"({later} OR ({day(used)} = {day('x.t')} AND ({used} > x.t OR {used_hour} = 0 OR x.h = 0)))"
        )
    else:
        after = f"{used} > x.t"
    sql = (
        f"SELECT {select} FROM {p} p JOIN ({periods}) x ON p.{q(link['processing_subject'])} = x.who "
        f"AND {same} WHERE {after} "
        f"AND (x.agreed_again IS NULL OR {used} < x.agreed_again) "
        f"AND (x.next_withdrawal IS NULL OR {used} <= x.next_withdrawal)"
    )
    if link.get("unless"):
        sql += f" AND p.{q(link['unless'])} IS NULL"
    kind = str(((types or {}).get(link["processing"]) or {}).get(link["processing_subject"], "")).upper()
    if proven:
        sql += f" AND (x.unclear IS NULL OR {used} < x.unclear)"
        if any(w in kind for w in ("INT", "NUM", "DEC")):
            sql += f" AND p.{q(link['processing_subject'])} <> 0"  # shops write 0 for every guest
    if link["status"] and link["statuses"]:  # the owner named the statuses that mean "will be or was processed"
        names = {f"st{i}": v for i, v in enumerate(link["statuses"])}
        sql += f" AND p.{q(link['status'])} IN ({', '.join(':' + n for n in names)})"
        params |= names
    elif link.get("stopped_status"):  # rows marked cancelled or suppressed were stopped, not processed
        state = f"p.{q(link['stopped_status'])}"
        says = _in(state, "us", USED, params) if proven else f"NOT {_in(state, 'no', STOPPED, params)}"
        sql += f" AND ({state} IS NULL OR {says})"
    if other_law:
        likes = [f"LOWER(p.{their}) LIKE :ol{i}" for i in range(len(OTHER_LAW))]
        sql += f" AND ({' OR '.join(likes)})"
        params |= {f"ol{i}": f"%{word}%" for i, word in enumerate(OTHER_LAW)}
    return sql, params


def comparable(link: dict, types: dict, backend: str, q, fq) -> list[tuple[str, str, dict, bool]]:
    """[(what stays open, sql, params, expected)]: each asks for one row. A comparison that had nothing to compare is no
    pass: the consent table is empty, or no person stands in both tables, or the two tables name purposes in different words."""
    c, p = fq(q, link["consent"]), fq(q, link["processing"])
    one = lambda sql: dialects.limit(backend, sql, 1)  # noqa: E731
    names = f"{link['consent'][1]} with {link['processing'][1]}"
    same = f"p.{q(link['processing_subject'])} = c.{q(link['subject'])}"
    sql, words = used_after_withdrawal(link, q, fq, select="1", types=types, backend=backend, other_words=True)
    return [
        (f"{link['consent'][1]} is empty, so there was nothing to compare", one(f"SELECT 1 FROM {c}"), {}, True),
        (f"No person was found in both tables ({names})", one(f"SELECT 1 FROM {p} p JOIN {c} c ON {same}"), {}, True),
        (
            f"After a withdrawal, data was used for a purpose that no consent record names ({names})",
            one(sql),
            words,
            False,
        ),
    ]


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
        waits = link.get("unless") if side == "processing" else None
        planned = link.get("planned")
        if waits:  # rows that were used are judged by the time of use
            bad = [f"({q(waits)} IS NULL AND ({' OR '.join([*bad, f'({as_date}) IS NULL'])}))"]
        elif side == "processing" and planned:  # not used yet: judged by the planned time
            bad.append(f"(({as_date}) IS NULL AND ({when} IS NOT NULL OR {q(planned)} IS NULL))")
        else:
            bad.append(f"({as_date}) IS NULL" if needed else f"({when} IS NOT NULL AND ({as_date}) IS NULL)")
        if side == "consent" and not link.get("event") and link.get("state"):  # "withdrawn", and no date says when
            no_date = " AND ".join(f"{q(c)} IS NULL" for c in (link["withdrawn_at"], *link.get("other_ends", ())))
            bad.append(f"({no_date} AND {_in(q(link['state']), 'wd', WITHDRAWN, params)})")
        if side == "consent" and link.get("event"):
            state = q(link["event"])
            known = _in(state, "kn", (*WITHDRAWN, *REFUSED, *GRANTED, *OTHER_STATES), params)
            bad.append(f"{state} IS NULL OR NOT {known}")
        out.append((dialects.limit(backend, f"SELECT 1 FROM {fq(q, link[side])} WHERE {' OR '.join(bad)}", 1), params))
    return out
