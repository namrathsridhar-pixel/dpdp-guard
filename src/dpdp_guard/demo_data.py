"""What the demo loaded, and how it goes away again: the button "Remove demo data" and `dpdp-guard demo clear`.

Every way of loading a demo writes down what it loaded and what stood there before (table demo_loads), in the same save.
Removing works backwards through that list: an entry that is still exactly as loaded goes and what the owner had comes
back, an entry that somebody changed stays unless it is ticked, and everything without a line in the list is the owner's.
Demo data from before the list existed is only named ("This looks like demo data") and stays unless it is ticked.

Nothing here takes the storage lock twice: loading and removing run inside storage.together() and use only the functions
that take its connection (conn)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from . import demo, demo_db, policy, records, register, scenarios, storage, topics, vendors

HOST = "127.0.0.1"
PARTS = ("all", "register", "policy")
RECORDS = ("activity", "vendor", "notice")  # the records of activities.py, vendors.py and notices.py: part "register"
FACTS, CASE = "facts", "case"  # the facts of a policy (topics.py), and a request of a person or a breach
RUNNING = "A scan of the demo database is running. Stop it first."
PREPARING = "The demo database is being prepared. Wait until it is ready."
LOAD_ACTIONS = ("register.demo_data", "policy.demo_data", "demo.scenario", "demo.database")
LOAD_SECONDS = 120  # an older load wrote its entries at most this long before its line in the audit log


class Refused(Exception):
    """Why nothing was removed, in words for the page."""


# ---------------------------------------------------------------- loading: remember what, and what stood there
def _fields(row: dict) -> dict:
    return {k: str(row.get(k) or "").strip()[:300] for k in storage.REGISTER_FIELDS}


def _entry(row: dict) -> dict:
    return {**_fields(row), **{k: row[k] for k in ("id", "updated_by", "updated_at")}}


def _answer(row: dict) -> dict:
    return {k: row[k] for k in ("value", "updated_by", "updated_at")}


def _first(conn, loads: list[dict], kind: str, item: str, now: dict | None) -> dict | None:
    """What the owner had there. A demo over an untouched demo hands on what the first one found; anything else that
    stands there, also a demo entry that somebody changed, is the owner's."""
    load = next((x for x in reversed(loads) if x["kind"] == kind and x["item"] == item), None)
    if not (load and now and load["loaded"] and _same(kind, now, load["loaded"])):
        return now
    storage.demo_load_close(conn, load["id"])
    return load["before"]


def _same(kind: str, now: dict, loaded: dict) -> bool:
    if kind in RECORDS:
        return records.mark(now) == records.mark(loaded)
    if kind == "register":
        return _fields(now) == _fields(loaded)
    if kind in (FACTS, CASE):
        return now == loaded
    return now["value"] == loaded["value"]


def remember(conn, kind: str, item: str, body: dict, actor: str, org_id: str):
    """An activity, a vendor or a notice belongs to the demo. body: as the demo made it. When a person changed it since,
    it counts as changed: it stays, and the page asks."""
    storage.demo_load_add(conn, kind, item, body, None, actor, org_id)


def _facts(conn, org_id: str) -> dict[str, dict]:
    """{topic: the facts as a person said them} of the policies. Who said them and when is no part of the comparison."""
    rows = conn.execute("SELECT topic, facts FROM policy_facts WHERE org_id=?", (org_id,)).fetchall()
    plain = lambda facts: {k: {x: y for x, y in v.items() if x not in ("by", "at")} for k, v in facts.items()}
    return {r["topic"]: plain(records.load(r["facts"], {})) for r in rows}


def _facts_row(conn, topic: str, org_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM policy_facts WHERE org_id=? AND topic=?", (org_id, topic)).fetchone()
    return dict(row) if row else None


def put_facts(conn, topic: str, given: dict, actor: str, org_id: str):
    """Load the facts of one policy. What the owner had said there is kept for "Remove demo data"."""
    now = _facts(conn, org_id).get(topic)
    if now == given:
        return
    before = _facts_row(conn, topic, org_id)
    load = next(
        (x for x in reversed(storage.demo_loads(conn, org_id)) if (x["kind"], x["item"]) == (FACTS, topic)), None
    )
    if load and now == load["loaded"]:  # a demo over an untouched demo hands on what the first one found
        before = load["before"]
        storage.demo_load_close(conn, load["id"])
    topics.put(conn, topic, given, actor, org_id)
    storage.demo_load_add(conn, FACTS, topic, _facts(conn, org_id)[topic], before, actor, org_id)


def _put_back_facts(conn, topic: str, before: dict | None, org_id: str):
    conn.execute("DELETE FROM policy_facts WHERE org_id=? AND topic=?", (org_id, topic))
    if before:
        records.write(conn, "policy_facts", before)


def _cases(conn, org_id: str) -> dict[str, dict]:
    """{ID: a request or a breach as it stands, with the number of its steps and messages}."""
    out = {}
    for r in conn.execute("SELECT * FROM cases WHERE org_id=?", (org_id,)).fetchall():
        n = lambda table: conn.execute(f"SELECT COUNT(*) FROM {table} WHERE case_id=?", (r["id"],)).fetchone()[0]  # noqa: B023
        now = {k: r[k] for k in ("type", "title", "status", "opened_at", "due_at", "data", "closed_at")}
        out[r["id"]] = {**now, "events": n("case_events"), "outbox": n("outbox")}
    return out


def put_case(cid: str, when: list[float], actor: str, org_id: str):
    """A request or a breach exercise of the demo. when: the time of each line in its own history. The audit log keeps the
    time at which the demo was loaded."""
    with storage.together() as conn:
        lines = conn.execute("SELECT rowid FROM case_events WHERE case_id=? ORDER BY rowid", (cid,)).fetchall()
        for line, at in zip(lines, when, strict=True):
            conn.execute("UPDATE case_events SET at=? WHERE rowid=?", (at, line[0]))
        storage.demo_load_add(conn, CASE, cid, _cases(conn, org_id)[cid], None, actor, org_id)


def _called(now: dict) -> str:
    if (
        now.get("name") and isinstance(now.get("version"), str) and now["version"]
    ):  # a notice: its versions have the same name
        return f"{now['name']}, {now['version']}"
    return str(now.get("name") or now.get("title") or now.get("purpose") or "No name")


def _records(conn, org_id: str) -> dict[str, dict]:
    """{kind: {ID: what a person said}} of the records, as the demo compares them."""
    from . import activities, notices

    return {
        "activity": {a["id"]: activities.said_only(a) for a in activities._read(conn, org_id)},
        "vendor": {v["id"]: vendors.said_only(v) for v in vendors._read(conn, org_id)},
        "notice": {n["id"]: notices.said_only(n) for n in notices._read(conn, org_id)},
    }


def _drop(conn, kind: str, item: str, actor: str, org_id: str):
    from . import activities, notices

    if kind == CASE:
        for table, key in (("case_events", "case_id"), ("outbox", "case_id"), ("cases", "id")):
            conn.execute(f"DELETE FROM {table} WHERE {key}=?", (item,))
        return
    {"activity": activities.drop, "vendor": vendors.drop, "notice": notices.drop}[kind](conn, item, actor, org_id)
    if kind == "activity":  # what stands in the place of its demo entries afterwards is the owner's, and counts
        conn.execute("DELETE FROM register_moved WHERE org_id=? AND activity_id=?", (org_id, item))


def _make_way(conn, actor: str, org_id: str):
    """Another demo comes: the records of the one before go, when nobody changed them. The owner's own ones stay."""
    own, facts = _records(conn, org_id), _facts(conn, org_id)
    for x in storage.demo_loads(conn, org_id):
        if x["kind"] == FACTS:
            if facts.get(x["item"]) == x["loaded"]:
                _put_back_facts(conn, x["item"], x["before"], org_id)
            storage.demo_load_close(conn, x["id"])
        if x["kind"] in RECORDS:
            if (now := own[x["kind"]].get(x["item"])) and _same(x["kind"], now, x["loaded"]):
                _drop(conn, x["kind"], x["item"], actor, org_id)
            storage.demo_load_close(conn, x["id"])


def put_answer(conn, section: str, value, actor: str, org_id: str):
    """Load the answers of one step. Answers that are the same already are the owner's and are not remembered."""
    rows = storage.as_it_stands(conn, "policy_profile", org_id)
    now = next((_answer(r) for r in rows if r["section"] == section), None)
    if storage.policy_put(conn, section, value, actor, org_id):
        before = _first(conn, storage.demo_loads(conn, org_id), "policy", section, now)
        loaded = {"value": json.dumps(value, sort_keys=True)}
        storage.demo_load_add(conn, "policy", section, loaded, before, actor, org_id)
        if section == "processors":
            vendors.forget(conn, org_id)


def fill(conn, rows: list[dict], answers: dict, actor: str, org_id: str):
    """Load a whole register and the answers. The rows that make way are kept in the list, each with the new entry of
    the same type; one without such an entry gets a line of its own."""
    _make_way(conn, actor, org_id)
    loads, waiting = storage.demo_loads(conn, org_id), []
    for r in storage.as_it_stands(conn, "data_register", org_id):
        if first := _first(conn, loads, "register", r["id"], _entry(r)):
            waiting.append(first)
        storage.register_drop(conn, r["id"], actor, org_id)
    for rec in rows:
        before = next((w for w in waiting if w["category"] == rec["category"]), None)
        waiting = [w for w in waiting if w is not before]
        rid = storage.register_put(conn, rec, actor, org_id)
        storage.demo_load_add(conn, "register", rid, _fields(rec), before, actor, org_id)
    for left in waiting:
        storage.demo_load_add(conn, "register", left["id"], None, left, actor, org_id)
    for section, value in answers.items():
        put_answer(conn, section, value, actor, org_id)


def clear_answers(conn, sections, actor: str, org_id: str):
    """Another demo says these things in the facts of the policies. The older answers make way, each kept as it stood."""
    rows = {r["section"]: _answer(r) for r in storage.as_it_stands(conn, "policy_profile", org_id)}
    for section in [s for s in sections if s in rows]:
        before = _first(conn, storage.demo_loads(conn, org_id), "policy", section, rows[section])
        storage.policy_restore(conn, section, None, org_id)
        if before:
            storage.demo_load_add(conn, "policy", section, None, before, actor, org_id)


_AS_SAVED = ("name", "target", "settings", "version")
_AS_SEEDED = (*_AS_SAVED, "owner_name", "owner_team", "product_id", "every", "enabled")


def _source(row: dict, keys=_AS_SAVED) -> dict:
    row = {**row, "settings": json.loads(row["settings"]) if isinstance(row["settings"], str) else row["settings"]}
    return {k: row[k] for k in keys}


def put_source(conn, name: str, target: str, settings: dict, actor: str, secret, org_id: str, old: dict | None) -> str:
    """Load the source of a demo database. old: the same demo from an earlier load. When a person changed it, their name
    stays and it counts as changed from then on."""
    changed = False
    if old:
        load = next((x for x in storage.demo_loads(conn, org_id) if x["item"] == old["id"]), None)
        changed = not (_as_loaded(conn, old, load["loaded"]) if load else old["name"] == name)
        if load:
            storage.demo_load_close(conn, load["id"])
    title = old["name"] if old and changed else name
    sid = storage.source_put(conn, old and old["id"], "database", title, target, settings, actor, secret, org_id)
    storage.source_switch(conn, sid, True, actor, org_id)
    row = next(r for r in storage.as_it_stands(conn, "sources", org_id) if r["id"] == sid)
    loaded = {**_source(row), "name": name} | ({"version": 0} if changed else {})
    storage.demo_load_add(conn, "source", sid, loaded, None, actor, org_id)
    return sid


def put_seeded(conn, sid: str, actor: str, org_id: str):
    """Remember a source of `demo seed` as it stands now, with its owner, product and schedule."""
    row = next(r for r in storage.as_it_stands(conn, "sources", org_id) if r["id"] == sid)
    storage.demo_load_add(conn, "source", sid, {**_source(row, _AS_SEEDED), "scans": []}, None, actor, org_id)


def add_scan(sid: str, scan_id: str, org_id: str = "default"):
    """A scan that `demo seed` ran itself belongs to the seeded source."""
    with storage.together() as conn:
        for x in storage.demo_loads(conn, org_id):
            if x["item"] == sid:
                loaded = {**x["loaded"], "scans": [*x["loaded"].get("scans", []), scan_id]}
                storage.demo_load_change(conn, x["id"], loaded)


def put_host(conn, note: str, actor: str, org_id: str):
    """Allow this computer as a database host. An entry that is there already is the owner's and is not touched."""
    if storage.db_host_put(conn, HOST, note, actor):
        storage.demo_load_add(conn, "host", HOST, {"note": note, "added_by": actor}, None, actor, org_id)


# ---------------------------------------------------------------- what would happen
def _as_loaded(conn, row: dict, loaded: dict) -> bool:
    """True when nobody changed this source. One made by `demo seed` must also have only its own scans, and no decision
    of a person on any of them."""
    if _source(row, [k for k in loaded if k != "scans"]) != {k: v for k, v in loaded.items() if k != "scans"}:
        return False
    if "scans" not in loaded:
        return True
    n = lambda sql, *a: conn.execute("SELECT COUNT(*) FROM " + sql, a).fetchone()[0]
    scans, sid = _scans(conn, row["id"]), row["id"]
    said = n("column_answers WHERE source_id=?", sid) + n("place_work WHERE target=?", "source:" + sid)
    made_up = [sub for sub, *_ in demo.PEOPLE]  # the seed shares its own systems with its own people: no decision
    said += n(
        "grants WHERE scope_type='source' AND scope_id=? AND user_id NOT IN "
        f"(SELECT id FROM users WHERE sub IN ({','.join('?' * len(made_up))}))",
        sid,
        *made_up,
    )
    said += n("schedules WHERE source_id=?", sid)
    for table in ("place_checks", "finding_reviews", "resolutions"):
        said += sum(n(f"{table} WHERE scan_id=?", s) for s in scans)
    return sorted(scans) == sorted(loaded["scans"]) and not said


def _scans(conn, sid: str) -> list[str]:
    return [r[0] for r in conn.execute("SELECT id FROM scans WHERE source_id=?", (sid,)).fetchall()]


def _key(kind: str, item: str, now: dict) -> str:
    """What a tick stands for: this entry with the text the person saw. A text changed since then does not count."""
    seen = {k: v for k, v in now.items() if k not in ("updated_at", "next_at", "secret", "enabled")}
    text = json.dumps(seen, sort_keys=True, default=str)
    return f"{kind}:{item}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"


def _work(conn, org_id: str, what: str, changed, looks) -> dict[str, Any]:
    """Work backwards through what was loaded, without changing anything. Removing does exactly what this returns."""
    loads = storage.demo_loads(conn, org_id)
    had = {r["id"]: _entry(r) for r in storage.as_it_stands(conn, "data_register", org_id)}
    said = {r["section"]: _answer(r) for r in storage.as_it_stands(conn, "policy_profile", org_id)}
    sources = {r["id"]: r for r in storage.as_it_stands(conn, "sources", org_id)}
    rows, answers = dict(had), dict(said)
    w: dict[str, Any] = {"close": [], "changed": [], "looks": [], "sources": [], "newer": 0, "hosts": []}
    part = {**dict.fromkeys(RECORDS, "register"), FACTS: "policy"}
    wanted = lambda kind: what in ("all", part.get(kind, kind))
    own = {**_records(conn, org_id), FACTS: _facts(conn, org_id), CASE: _cases(conn, org_id)}
    w["records"], w["facts"] = [], []

    w["vendors"] = any(x["item"] == "processors" and x["loaded"] for x in loads)  # the demo wrote a list of its own
    ours, stays, back = {x["item"] for x in loads if x["kind"] == "register"}, set(), set()

    def put_back(before, at=0.0):
        """at: when the demo took its place. Another use of the same type that was there then does not stand in the way."""
        own = lambda r: r["id"] in stays or r["id"] not in ours | back and (r["updated_at"] or 0) > at
        if any(r["category"] == before["category"] and own(r) for r in rows.values()):
            w["newer"] += 1  # a new entry of the person's own: it stays, and nothing is written over it
        else:
            rows[before["id"]] = before
            back.add(before["id"])

    for x in reversed(loads):
        kind, item = x["kind"], x["item"]
        if kind == "host" or not wanted(kind):
            continue
        now = ({"register": rows, "policy": answers, "source": sources} | own)[kind].get(item)
        if now and x["loaded"]:
            same = _as_loaded(conn, now, x["loaded"]) if kind == "source" else _same(kind, now, x["loaded"])
            if not same and _key(kind, item, now) not in changed:
                w["changed"].append({"key": _key(kind, item, now), "kind": kind, "item": item, "now": now})
                stays.add(item)
                continue
        w["close"].append(x["id"])
        if kind == "source" and now:
            w["sources"].append(sources.pop(item))
        elif kind == "register":
            rows.pop(item, None)
            if x["before"]:
                put_back(x["before"], x["at"] or 0.0)
        elif kind == FACTS:
            w["facts"].append((item, x["before"]))
        elif kind in (*RECORDS, CASE) and now:
            own[kind].pop(item)
            w["records"].append({"kind": kind, "item": item, "name": _called(now)})
        elif kind == "policy" and not x["loaded"] and item in answers:
            w["newer"] += 1  # the demo only took the older answers away, and a person gave new ones since: they stay
        elif kind == "policy" and x["before"]:
            answers[item] = x["before"]
        elif kind == "policy":
            answers.pop(item, None)

    open_ = {(c["kind"], c["item"]) for c in w["changed"]} | {
        (x["kind"], x["item"]) for x in loads if x["id"] not in w["close"]
    }
    older = _Older(conn, org_id)
    for kind, state in (("register", rows), ("policy", answers), ("source", sources)):
        for item, now in list(state.items()) if wanted(kind) else []:
            if (kind, item) in open_ or not older.looks(kind, item, now):
                continue
            before, earlier = older.before(kind, item, now)
            key = _key(kind, item, now)
            if key not in looks:
                w["looks"].append({"key": key, "kind": kind, "item": item, "now": now, "earlier": earlier})
            elif kind == "source":
                w["sources"].append(sources.pop(item))
            else:
                state.pop(item)
                if before and kind == "policy":
                    answers[item] = before
                elif before:
                    put_back(before)

    named = {x["item"] for x in w["looks"]}
    w["register"] = [r for k, r in had.items() if rows.get(k) != r]
    w["policy"] = [k for k, r in said.items() if answers.get(k) != r]
    w["put_register"] = {k: rows.get(k) for k in {**had, **rows} if rows.get(k) != had.get(k)}
    w["put_policy"] = {k: answers.get(k) for k in {**said, **answers} if answers.get(k) != said.get(k)}
    w["back_register"] = [r for k, r in w["put_register"].items() if r and k not in named]
    w["back_policy"] = [k for k, r in w["put_policy"].items() if r and k not in named]
    w["scans"] = {s["id"]: len(_scans(conn, s["id"])) for s in w["sources"]}
    ids = [s["id"] for s in w["sources"]]
    w["running"] = any(
        conn.execute("SELECT 1 FROM scans WHERE source_id=? AND status='running'", (sid,)).fetchone() for sid in ids
    )
    marks = ",".join("?" * len(ids))
    w["left"] = [dict(r) for r in conn.execute(f"SELECT * FROM sources WHERE id NOT IN ({marks})", ids).fetchall()]
    _host(conn, w, loads if what == "all" else [], looks, older)
    w["also"] = _also(conn, org_id) if what == "all" else []
    return w


def _host(conn, w: dict, loads: list[dict], looks, older):
    """127.0.0.1 goes only when a demo added it, nobody changed it, and no source that stays uses it."""
    row = conn.execute("SELECT * FROM db_hosts WHERE host=?", (HOST,)).fetchone()
    mine = [x for x in loads if x["kind"] == "host"]
    w["host_kept"] = False
    if not row:
        w["close"] += [x["id"] for x in mine]
        return
    used = any(HOST in (s["target"] or "") + (s["settings"] or "") for s in w["left"])
    if mine:
        if any((row["note"], row["added_by"]) == (x["loaded"]["note"], x["loaded"]["added_by"]) for x in mine):
            w["host_kept"] = used
            if used:
                return
            w["hosts"].append(HOST)
        w["close"] += [x["id"] for x in mine]
    elif (
        w["sources"]
        and row["note"] in (demo.HOST_NOTE, demo_db.HOST_NOTE)
        and not used
        and any(k.startswith("source:") for k in looks)
    ):
        w["hosts"].append(HOST)  # added by the older demo whose source goes now


def _also(conn, org_id: str) -> list[str]:
    """What `demo seed` made and nobody can be sure is still only a demo. It is named and always stays."""
    out = []
    one = lambda sql, *a: [r[0] for r in conn.execute(sql, a).fetchall()]
    if one("SELECT name FROM orgs WHERE id=?", org_id) == [demo.ORG]:
        out.append(f"Organisation name: {demo.ORG}")
    seeded = {(name, email) for _, name, email, _ in demo.PEOPLE}
    people = conn.execute("SELECT name, email FROM users WHERE org_id=? ORDER BY name", (org_id,)).fetchall()
    products = conn.execute("SELECT name, description FROM products WHERE org_id=? ORDER BY name", (org_id,)).fetchall()
    for word, names in (
        ("People", [r["name"] for r in people if (r["name"], r["email"]) in seeded]),
        ("Products", [r["name"] for r in products if (r["name"], r["description"]) in demo.PRODUCTS]),
        (
            "Documents",
            [
                title
                for title, note in (demo.DOCUMENT, *demo.ACCEPTED)
                if one("SELECT title FROM evidence WHERE org_id=? AND title=? AND note=?", org_id, title, note)
            ],
        ),
    ):
        if names:
            out.append(f"{word}: {', '.join(names)}")
    return out


class _Older:
    """Demo data from before the list existed. It is recognised only by exactly the same content, written together with
    a line in the audit log that says a demo was loaded. An honest "No" of the owner is therefore never called a demo."""

    def __init__(self, conn, org_id: str):
        self.conn, self.org = conn, org_id
        marks = ",".join("?" * len(LOAD_ACTIONS))
        found = conn.execute(f"SELECT at, actor FROM audit WHERE action IN ({marks})", LOAD_ACTIONS).fetchall()
        self.loads = [(r["at"], r["actor"]) for r in found]
        lists = [demo.demo_register_rows(), *(scenarios.register_rows(s) for s in scenarios.SCENARIOS)]
        self.entries = [_fields(r) for rows in lists for r in rows]
        self.answers = [
            (section, json.dumps(value, sort_keys=True))
            for p in (demo.POLICY, *scenarios.POLICY.values())
            for section, value in p.items()
        ]

    def looks(self, kind: str, item: str, now: dict) -> bool:
        if kind == "source":
            return self._source(now)
        if not any(by == now["updated_by"] and 0 <= at - now["updated_at"] <= LOAD_SECONDS for at, by in self.loads):
            return False
        return self._demo(kind, item, now)

    def _demo(self, kind, item, now) -> bool:
        return _fields(now) in self.entries if kind == "register" else (item, now["value"]) in self.answers

    def _source(self, row: dict) -> bool:
        if (json.loads(row["settings"] or "{}")).get("demo_db") in scenarios.SCENARIOS:
            return True
        ours = {f"sqlite:///{scenarios.db_file(s).name}" for s in scenarios.SCENARIOS}
        return row["target"] in ours or any(
            row["name"] == name and re.fullmatch(target, row["target"] or "")
            for name, target in [*demo.SEEDED, *demo.SEEDED_BEFORE]
        )

    def before(self, kind: str, item: str, now: dict) -> tuple[dict | None, str]:
        """(what stood there before, "") only when the history is clear about it; else (None, "history") when there was an
        entry, and (None, "") when there was none."""
        if kind == "source":
            return None, ""
        if kind == "policy":
            sql = "SELECT value, updated_by, updated_at FROM policy_history WHERE org_id=? AND section=? ORDER BY rowid"
            past = [dict(r) for r in self.conn.execute(sql, (self.org, item)).fetchall()]
            own = [p for p in past if not self._demo("policy", item, p)]
            return (past[-1], "") if past and past[-1] in own else (None, "history" if own else "")
        sql = "SELECT * FROM register_history WHERE org_id=? AND (entry_id=? OR category=?) ORDER BY rowid"
        past = [dict(r) for r in self.conn.execute(sql, (self.org, item, now["category"])).fetchall()]
        read = lambda v: _fields(json.loads(v)) if v else None
        mine = [p for p in past if p["entry_id"] == item]
        made = next((p for p in reversed(mine) if read(p["became"]) == _fields(now)), None)
        was = read(made["was"]) if made else None
        if was and was not in self.entries:
            at = next((p for p in reversed(mine) if read(p["became"]) == was), None)
            if at:
                return {**was, "id": item, "updated_by": at["changed_by"], "updated_at": at["changed_at"]}, ""
        own = [p for p in past if (o := read(p["was"])) and o not in self.entries]
        return None, "history" if own else ""


# ---------------------------------------------------------------- the words
def _titles() -> dict[str, str]:
    out: dict[str, str] = {"profile": "Organisation profile"}
    for st in policy.STEPS:
        for section in (st["key"], *(q["section"] for q in st["questions"] if q.get("section"))):
            out.setdefault(section, st["title"])
    return out


RECORD_WORDS = {
    "activity": ("activity", "activities"),
    "vendor": ("vendor", "vendors"),
    "notice": ("notice", "notices"),
    "case": ("request or breach", "requests and breaches"),
}


def count(n: int, one: str, many: str = "") -> str:
    """ "1 entry", "2 entries": the number with the right word."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def _named(w: dict, org_id: str) -> dict:
    """The same in names and numbers, for the dialog, the command line and the message afterwards."""
    labels = {k: v for k, v, _ in register.options(storage.custom_types(org_id))}
    titles, topic = _titles(), {key: t["title"] for key, t in topics.TOPIC.items()}
    entry = lambda r: register.name_of(r["category"], labels)
    about = lambda sections, facts: list(
        dict.fromkeys([*(titles.get(s, s) for s in sections), *(topic[t] for t in facts)])
    )

    def name(x):
        if x["kind"] == "register":
            return entry(x["now"])
        if x["kind"] == FACTS:
            return topic[x["item"]]
        return titles.get(x["item"], x["item"]) if x["kind"] == "policy" else _called(x["now"])

    by_name = lambda items: sorted(items, key=lambda x: x["name"])
    out = {
        "register": sorted(map(entry, w["register"])),
        "policy": about(w["policy"], [t for t, _ in w["facts"]]),
        "records": {k: sorted(x["name"] for x in w["records"] if x["kind"] == k) for k in RECORD_WORDS},
        "sources": [{"name": s["name"], "scans": w["scans"][s["id"]], "kind": s["kind"]} for s in w["sources"]],
        "back_register": sorted(map(entry, w["back_register"])),
        "back_policy": about(w["back_policy"], [t for t, before in w["facts"] if before]),
        "changed": by_name({"key": x["key"], "name": name(x)} for x in w["changed"]),
        "looks": by_name({"key": x["key"], "name": name(x), "earlier": x["earlier"]} for x in w["looks"]),
        "own_newer": w["newer"],
        "host_kept": w["host_kept"],
        "running": w["running"],
        "also": w["also"],
    }
    scans = sum(s["scans"] for s in out["sources"])
    db = all(s["kind"] == "database" for s in out["sources"])
    gone = [
        out["register"] and count(len(out["register"]), "register entry", "register entries"),
        *(
            n and count(len(n), one, many)
            for n, one, many in ((out["records"][k], *RECORD_WORDS[k]) for k in RECORD_WORDS)
        ),
        out["policy"] and "answers about " + count(len(out["policy"]), "topic"),
        out["sources"]
        and count(len(out["sources"]), "demo database" if db else "demo source")
        + (f" with {count(scans, 'scan')}" if scans else ""),
    ]
    back = [
        out["back_register"] and f"{len(out['back_register'])} of your register entries",
        out["back_policy"] and "your answers about " + count(len(out["back_policy"]), "topic"),
    ]
    out["gone"], out["back"] = [x for x in gone if x], [x for x in back if x]
    out["scans"], out["stay"] = scans, len(out["changed"]) + len(out["looks"])
    out["any"] = bool(out["gone"] or out["back"] or out["changed"] or out["looks"])
    return out


def plan(org_id: str = "default", what: str = "all") -> dict:
    """What "Remove demo data" would do now. Nothing is changed."""
    with storage.together() as conn:
        w = _work(conn, org_id, what, (), ())
    return _named(w, org_id)


# ---------------------------------------------------------------- removing
def remove(actor: str, org_id: str = "default", what: str = "all", changed=(), looks=()) -> dict:
    """Remove the demo data of one page or all of it. changed and looks: the keys of plan() that the person ticked.

    One save: when anything fails, nothing is changed. The files of the demo are deleted last."""
    if what not in PARTS:
        raise ValueError(what)
    with demo_db._lock:  # nobody starts another demo meanwhile
        if demo_db.state().get("state") == "working":
            raise Refused(PREPARING)
        with storage.together() as conn:
            w = _work(conn, org_id, what, set(changed), set(looks))
            if w["running"]:
                raise Refused(RUNNING)
            for sid in [s["id"] for s in w["sources"]]:
                storage.source_drop(conn, sid, org_id)
            for rid, row in sorted(w["put_register"].items(), key=lambda x: x[1] is not None):  # first make room
                storage.register_restore(conn, rid, row, actor, org_id)
            for topic, before in w["facts"]:
                _put_back_facts(conn, topic, before, org_id)
            for x in w["records"]:
                _drop(conn, x["kind"], x["item"], actor, org_id)
            for section, row in w["put_policy"].items():
                storage.policy_restore(conn, section, row, org_id)
            if w["vendors"]:
                vendors.forget(conn, org_id)
            for host in w["hosts"]:
                conn.execute("DELETE FROM db_hosts WHERE host=?", (host,))
            for load_id in w["close"]:
                storage.demo_load_close(conn, load_id)
            done = [len(w["register"]), len(w["policy"]) + len(w["facts"]), len(w["sources"]), sum(w["scans"].values())]
            if any(done) or w["close"] or w["records"]:
                back = len(w["back_register"]) + len(w["back_policy"]) + sum(1 for _, before in w["facts"] if before)
                words = ("register entries", "policy sections", "sources", "scans", "restored", "kept")
                numbers = [*done, back, len(w["changed"]) + len(w["looks"])]
                line = ", ".join(f"{n} {word}" for n, word in zip(numbers, words, strict=True))
                storage.audit_put(conn, actor, "demo.removed", what, line)
        files_left = _delete_files(w["left"]) if w["sources"] else []
        if w["sources"]:
            demo_db.forget()
    return {**_named(w, org_id), "files_left": files_left}


def _delete_files(left: list[dict]) -> list[str]:
    """Delete the files of the demo that no source uses any more. Only names we know, only inside the demo folder, and
    never through a link. Returns the names that could not be deleted."""
    base = demo.data_dir()
    settings = [json.loads(s["settings"] or "{}") for s in left]
    targets = {s["target"] for s in left}
    names = [scenarios.db_file(s).name for s in scenarios.SCENARIOS] + ["academy-reporting.db"]
    unused = [base / n for n in names if f"sqlite:///{n}" not in targets]
    unused += [base / n for n in ("learner-app", "learner-api", "academy-portal") if f"demo:{n}" not in targets]
    if not any(s.get("demo_db") and s.get("db_kind") == "postgresql" for s in settings):
        unused.append(demo_db.folder())
    out = []
    for path in unused:
        if not path.exists() and not path.is_symlink():
            continue
        if not _inside(path, base) or (path == demo_db.folder() and not demo_db.stop_for_good()):
            out.append(path.name)
            continue
        try:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        except OSError:
            out.append(path.name)
    return out


def _inside(path: Path, base: Path) -> bool:
    """True when this really is a file or folder of the demo folder, not a link to somewhere else."""
    if base.is_symlink() or path.is_symlink():
        return False
    return path.resolve().parent == base.resolve()
