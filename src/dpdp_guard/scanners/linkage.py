"""Personal data with no pattern of its own: links to a person, column statistics and combinations of fields.

  links          order_items -> orders -> customers: an order line is about a customer. Declared foreign keys first,
                 then a column named after a table (customer_id -> customers). Up to three steps, safe with cycles.
  statistics     how many values differ, how many are empty, their length and shape ("2 letters, -, 4 digits"). Never a value.
  combinations   date of birth + address + gender can single out one person even with no name or ID number.

Everything here is a hint: it lists a column or asks a person to look, and can never fail a check."""

from __future__ import annotations

import re
from collections import Counter, deque
from functools import lru_cache

from .. import categories
from .repo import split_ident

MAX_HOPS = 3
PERSON_TYPES = {"NAME", "EMAIL", "PHONE", "AADHAAR", "PAN", "PASSPORT", "VOTER_ID"}
_KEY_WORDS = {"id", "no", "num", "number", "code", "ref", "key"}
# "Who edited this row" links the row to staff, not to the person it is about: it never carries a longer path.
_EDITOR = re.compile(
    r"(created|updated|modified|edited|changed|entered|inserted|approved|verified|deleted|assigned|reviewed|uploaded)_?by|^(owner|author|editor)_id",
    re.I,
)
# Key names that many tables share (entity-attribute tables, generic records): a column named like another table's
# own key of this kind links nothing on its name alone (file 16: product_attr was linked to customers by accident)
GENERIC_KEYS = ("entity_id", "object_id", "record_id", "row_id", "item_id", "ref_id", "key_id", "rec_id", "node_id")
_TABLE_NOISE = {"tbl", "table", "master", "mst", "data", "info", "details", "detail", "records", "record", "list"}


def _singular(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _stem(words: list[str]) -> str:
    kept = [w for w in words if w not in _TABLE_NOISE] or words
    return "_".join([*kept[:-1], _singular(kept[-1])]) if kept else ""


def edges(cols: dict, declared: dict, keys: dict) -> dict:
    """{table: {column: (parent table, declared?)}}.

    cols: {(schema, table): [(column, type)]}; declared: {(table key, column): parent key}; keys: {table key: [pk columns]}."""
    by_stem: dict = {}
    for key in cols:
        by_stem.setdefault((key[0], _stem(split_ident(key[1]))), []).append(key)
    by_pk: dict = {}
    for key, pk in keys.items():
        if len(pk) == 1 and pk[0].lower() not in ("id", "uuid", "pk", *GENERIC_KEYS):
            by_pk.setdefault((key[0], pk[0].lower()), []).append(key)
    out: dict = {key: {} for key in cols}
    for (key, column), parent in declared.items():
        if parent in cols and parent != key and key in out:
            out[key][column] = (parent, True)
    for key, columns in cols.items():
        for column, _ in columns:
            if column in out[key]:
                continue
            words = split_ident(column)
            if len(words) < 2 or words[-1] not in _KEY_WORDS:
                continue
            found = by_stem.get((key[0], _stem(words[:-1])), []) or [
                k for k in by_pk.get((key[0], column.lower()), []) if [column] != keys.get(key)
            ]
            found = [k for k in found if k != key]
            if len(found) == 1:  # an ambiguous name links nothing
                out[key][column] = (found[0], False)
    return out


def paths(links: dict, person: set) -> dict:
    """{(table key, column): {"path": [table names], "declared": bool}}: the shortest way from a column to a person."""
    out = {}
    for start, columns in links.items():
        for column, (parent, declared) in columns.items():
            queue, seen = deque([([parent], declared)]), {start, parent}
            while queue:
                path, sure = queue.popleft()
                if path[-1] in person:
                    out[(start, column)] = {"path": path, "declared": sure}
                    break
                if len(path) >= MAX_HOPS or _EDITOR.search(column):
                    continue
                for onward, (nxt, d) in links.get(path[-1], {}).items():
                    if nxt not in seen and not _EDITOR.search(onward):
                        seen.add(nxt)
                        queue.append(([*path, nxt], sure and d))
    return out


def shape_of(value: str) -> str:
    """The character shape of a value, for comparing values: AB12-x -> AA99-a. Never store it: the shape of 9999999999
    is 9999999999. Store shape_in_words, which can never equal a value."""
    return "".join(
        "9" if c.isdigit() else "A" if c.isupper() else "a" if c.isalpha() else c if c in "-/_. :" else "?"
        for c in value
    )


def shape_in_words(shape: str) -> str:
    """AA-9999 -> "2 letters, -, 4 digits"."""
    names = {"9": "digit", "A": "letter", "a": "small letter", " ": "space", "?": "other character"}
    parts = []
    for run in re.finditer(r"(.)\1*", shape):
        kind, n = names.get(run.group(1)), len(run.group())
        parts.append(f"{n} {kind}{'s' if n > 1 else ''}" if kind else run.group())
    return ", ".join(parts)


def profile(values: list, total: int) -> dict:
    """Statistics of one sampled column: percent different, percent empty, length range and common shape."""
    if not total:
        return {}
    texts = [str(v) for v in values]
    out = {
        "unique": round(100 * len(set(texts)) / len(texts)) if texts else 0,
        "empty": round(100 * (total - len(texts)) / total),
    }
    if texts:
        out["length"] = [min(map(len, texts)), max(map(len, texts))]
        shape, n = Counter(shape_of(t[:40]) for t in texts).most_common(1)[0]
        same = n >= 0.9 * len(texts) and len(shape) <= 24
        out["shape"] = shape_in_words(shape) if same else "mixed"
        out["digits"] = shape.count("9") if same else 0
    return out


_NOT_AN_ID = re.compile(
    r"(url|uri|link|slug|path|file|hash|checksum|token|uuid|guid|amount|price|total|paise|rupee|balance|date|time|_at$|_on$|"
    r"status|version|order|invoice|txn|transaction|sku|product|item|ticket|tracking|batch|voucher|coupon|booking|"
    r"shipment|receipt|payment|session|request|trace|event|course|note|description|comment|message|title|color|colour)",
    re.I,
)


def possible_identifier(column: str, coltype: str, stats: dict, sampled: int) -> bool:
    """A column of a table about a person whose values are nearly all different and share one short shape: it may be an
    identifier nobody named. Business references, amounts, dates and long text are left out."""
    if sampled < 20 or stats.get("unique", 0) < 95 or _NOT_AN_ID.search(column or ""):
        return False
    shape, (low, high) = stats.get("shape", ""), stats.get("length", (0, 0))
    if shape == "mixed" or not 5 <= low <= high <= 20 or stats.get("digits", 0) < 3 or "space" in shape or ":" in shape:
        return False
    numeric = not any(w in (coltype or "").upper() for w in ("CHAR", "TEXT", "CLOB", "STRING"))
    return not numeric or split_ident(column)[-1:][0] in _KEY_WORDS


COMBINATIONS = (("DOB", "ADDRESS", "GENDER"), ("NAME", "DOB"))


def combination(columns: list[dict]) -> list[str]:
    """The columns of one table that together can single out a person, or an empty list."""
    held: dict = {}
    for c in columns:
        for kind in [c.get("category"), *(c.get("values") or {}), *(c.get("observed") or {})]:
            if kind and not c.get("protected"):
                held.setdefault(kind, c["name"])
    best = max((combo for combo in COMBINATIONS if all(k in held for k in combo)), key=len, default=())
    return [held[k] for k in best]


# ---------------------------------------------------------------- account for every column (specs/16, stage C1)
# Not "is this column on our list?" but "is this table about a person?". In a table about a person every column is
# personal unless a technical reason is proven by its name AND its values; a table that cannot be placed is asked about,
# one question per table, and tables that look like things go into one list per database. Never silenced by a name.
STATE_PROVEN = "Proven"
STATE_LIKELY = "Likely"
STATE_ABOUT = "About a person, type not known"
STATE_NOT = "Not personal"
STATE_UNCHECKED = "Not checked"
STATES = (STATE_PROVEN, STATE_LIKELY, STATE_ABOUT, STATE_NOT, STATE_UNCHECKED)
PERSONAL_STATES = (STATE_PROVEN, STATE_LIKELY, STATE_ABOUT)
# s.2(t): the date a person's row was written is "in relation to" that person. Whether the Board reads it so is for a
# lawyer (file 16, section 6); change it here only.
RECORD_DATES_ARE_PERSONAL = True

PERSON_WORDS = set(
    """person people human individual customer cust client consumer user usr member subscriber employee emp staff worker
labour labourer student pupil learner patient applicant candidate beneficiary borrower debtor debitor guarantor nominee
tenant occupant resident guest visitor passenger driver rider donor donee voter elector citizen farmer teacher doctor
nurse agent officer contact lead prospect participant attendee player artist author survivor victim inmate accused
witness child children kid parent guardian family household profile account subject insured policyholder holder owner
grahak karmchari vidyarthi chhatra chhatr nagrik mareez marij bimar rogi kisan karzdar sadasya labharthi yatri matdata
bacche shramik majdoor bhakt devotee ग्राहक कर्मचारी छात्र मरीज़ मरीज किसान सदस्य लाभार्थी यात्री मतदाता""".split()
)
# A table whose last noun is one of these describes a thing, even when a person is mentioned in it. It is never
# silenced: its columns wait in the database's one list of "tables that look like things".
THING_WORDS = set(
    """product item sku stock inventory catalog catalogue menu dish category genre brand model plan scheme tariff band
rule config configuration setting option flag feature translation country state district city pincode holiday calendar
currency rate fx warehouse branch store shop department dept location site building room ward bed bus vehicle truck
machine device server host rack tower station node port deployment job queue release template lesson course chapter
book movie film song club team company vendor supplier manufacturer ledger gl budget grant log logs metric weather
reading sensor question form page icon sticker lift fridge drug medicine post title attr attribute event events
error errors audit migration""".split()
)
ROLE_WORDS = set(
    "contact manager owner incharge director president head author reporter signatory representative poc deployed "
    "created approved".split()
)
_NOT_A_PERSON_NOUN = {"account", "profile", "subject", "contact", "household", "family", "card"}
_CONTEXT_TYPES = {"ADDRESS", "LOCATION", "DOB", "GENDER", "DEVICE_ID", "BANK", "CREDENTIAL"}  # also describe things
# A hash of the row itself. "patient_sha256" or "face_digest" is a hash of something about the person: still personal.
ROW_HASH = re.compile(
    r"^((row|record|rec|line|data|content|file|version|etl|src|source|load|change|diff)_?)?"
    r"(hash|checksum|sha_?\d*|md5|digest)(_?(key|value|val|diff))?$",
    re.I,
)
# Exact names of sync, version and load markers. Bare batch, partition, version and is_deleted are NOT here: in a
# table about people they can say something about the person (file 16, technical exclusions).
TECH_NAME = re.compile(
    r"^(row_?version|row_?ver|etl_batch(_id)?|etl_run(_id)?|sync_status|is_synced|synced|sync_flag|lsn|shard_id|"
    r"tenant_db|schema_ver(sion)?|loaded_at|load_dt|load_ts|replicated_at|replication_id|etag|is_test|"
    r"cdc_(op|operation|lsn|start_lsn|end_lsn|seq|seqval|ts|time|timestamp|version|offset|deleted))$",
    re.I,
)
WRITE_TIME = re.compile(
    r"^(created|updated|modified|inserted|changed|last_updated|last_modified)(_?(at|on|dt|date|ts|time))?$|"
    r"^(row_)?(ins|upd|crt|mod)_(dt|ts)$|^lst_upd_(dt|ts)$",
    re.I,
)
WORD_SETS = {
    "religion": {"hindu", "muslim", "sikh", "christian", "jain", "parsi", "buddhist", "isai"},
    "caste or category": {"obc", "sc", "st", "gen", "general", "ews"},
    "blood group": {"a+", "b+", "o+", "ab+", "a-", "b-", "o-", "ab-"},
    "gender": {"m", "f", "o", "male", "female", "other", "t"},
    "marital status": {"single", "married", "divorced", "widowed", "widow", "unmarried"},
    "food habit": {"veg", "nonveg", "non-veg", "egg", "jain"},
    "mental health condition": {
        *("depression", "anxiety", "anxiety disorder", "bipolar", "bipolar disorder", "schizophrenia", "ptsd", "ocd"),
        *("adhd", "panic disorder", "eating disorder", "psychosis"),
    },
}
# The word lists that name one of the types that need extra care (feat/more-checks, stage A): only in tables about people
WORD_SET_TYPES = {"religion": "RELIGION", "caste or category": "CASTE", "mental health condition": "MENTAL_HEALTH"}
# Column names in Indian scripts for those types: the name classifier reads Latin letters only
SCRIPT_NAMES = {
    **dict.fromkeys(("जाति", "जात", "उपजाति", "गोत्र", "जात_प्रवर्ग"), "CASTE"),
    **dict.fromkeys(("धर्म", "मज़हब", "मजहब"), "RELIGION"),
    **dict.fromkeys(("वेतन", "आय", "तनख्वाह", "तनख़्वाह", "मासिक_आय", "वार्षिक_आय", "मजदूरी", "मज़दूरी"), "INCOME"),
    **dict.fromkeys(("गर्भावस्था", "गर्भवती", "प्रसव", "प्रसूति"), "PREGNANCY"),
    **dict.fromkeys(("मानसिक_स्वास्थ्य", "मानसिक_रोग"), "MENTAL_HEALTH"),
}


def review_types() -> set:
    """Types that are listed or "please check", never Failed (dictionaries/pii_fields.yaml, review: true)."""
    from .. import rulepack

    return {k for k, v in rulepack.load()["pii"]["categories"].items() if v.get("review")}


_HARM_WORDS = re.compile(
    r"health|diagnos|disease|medic|hiv|pregnan|caste|religion|dharm|jaati|salary|income|ctc|wage|loan|debt|child|"
    r"minor|kid|location|lat|lng|gps|address",
    re.I,
)
_NAMEISH = re.compile(r"^[A-Z][A-Za-z']+ [A-Z][A-Za-z']+$")
_FLAGS = {"0", "1", "true", "false", "t", "f", "y", "n", "yes", "no"}
# words a sync or load marker holds; any other word ("hiv positive" in sync_status) says something about the person
_MARKER_WORDS = _FLAGS | set(
    "ok done new open pending synced sync unsynced failed fail error success complete completed queued sent skipped "
    "processed running retry active inactive i u d insert update delete".split()
)
_NUMBER_OR_DATE = re.compile(r"^[-+]?\d[\d\s:.,/TZ+-]*$")
_HEX_HASH = re.compile(r"^(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64})$")


def value_facts(values: list) -> dict:
    """What a sample of one column says, without keeping any value: how many distinct values, whether they read as
    people's names, whether all are hex hashes, whether they are a known personal word list, and whether they are
    yes/no, a few numbers or dates, or the words of a sync marker. Other words never count as "few"."""
    from .. import gazetteer

    texts = [str(v).strip() for v in values if v is not None and str(v).strip() != ""]
    distinct = set(texts)
    lowered = {t.lower() for t in distinct}
    word_set = None
    if 2 <= len(lowered) <= 10:
        word_set = next(
            (
                k
                for k, s in WORD_SETS.items()
                if len(lowered & s) >= min(3, len(lowered)) and len(lowered & s) / len(lowered) >= 0.75
            ),
            None,
        )
    names = sum(bool(_NAMEISH.match(t)) or gazetteer.has_name(t) for t in texts) / len(texts) if texts else 0.0
    return {
        "n": len(texts),
        "distinct": len(distinct),
        "names": round(names, 2),
        "hex": bool(texts) and all(_HEX_HASH.match(t) for t in texts),
        "word_set": word_set,
        "few": bool(texts)
        and len(distinct) <= 20
        and all(t in _MARKER_WORDS or _NUMBER_OR_DATE.match(t) for t in lowered),
    }


def _words(name: str) -> list[str]:
    """Words of a name. Vowel signs of Indian scripts are marks, not letters: they must not split a word (मरीज़)."""
    return list(_split(name or ""))


@lru_cache(maxsize=50_000)
def _split(name: str) -> tuple[str, ...]:
    return tuple(split_ident(re.sub(r"[^\w\u0900-\u0DFF]+", "_", name)) or [name])


def _sing(word: str) -> str:
    a = word[:-1] if word.endswith("s") and not word.endswith("ss") else word
    b = _singular(word)
    return a if a in THING_WORDS | PERSON_WORDS else b


def account(
    cols: dict,
    keys: dict,
    edges_: dict,
    types: dict,
    found: dict,
    unread: dict,
    answers: list | None = None,
    has_values: bool = True,
    matched: dict | None = None,
    notes: dict | None = None,
) -> dict:
    """Every column of every table with a state and a reason (file 16, C1). Names only, never a value.

    cols: {key: [(column, type)]}; keys: {key: [pk columns]}; edges_: linkage.edges(...); types: {(key, column):
    category by name}; found: {key: {column: what the sample showed}} (hits, profile, facts); unread: {key: why the
    table's values were not read}; answers: earlier answers of a person (table or column), reused while the column has
    not changed; has_values: False in Quick mode (schema only);
    matched: links found by matching values (value_links.find); notes: {(key, column): what the database itself says about
    the column}: read for the category, never kept."""
    answers = answers or []
    matched = matched or {"links": {}, "mentions": {}, "hints": {}}
    if matched["links"]:
        edges_ = {k: dict(v) for k, v in edges_.items()}
        for (k, c), m in matched["links"].items():
            edges_.setdefault(k, {}).setdefault(c, (m["to"], False))
    by_table = {a["table"]: a for a in answers if not a.get("column")}
    by_column = {(a["table"], a["column"]): a for a in answers if a.get("column")}
    dates = by_table.pop("*record_dates", None)  # one answer for the whole database
    reopened: set = set()

    def tname(key):
        return ".".join(filter(None, key))

    # ---- which tables are about a person, which only mention one, which look like things
    info = {}
    for key, cl in cols.items():
        t = key[1]
        w = [
            _sing(x) for x in _words(t) if x not in _TABLE_NOISE and x not in ("tbl", "mst", "mstr") and not x.isdigit()
        ]
        thing = bool(w) and (w[-1] in THING_WORDS or "_".join(w) in THING_WORDS)
        someone = any(x in PERSON_WORDS for x in w)
        named_person = someone and not thing
        anchors, roles = [], []
        for c, ty in cl:
            f = (found.get(key) or {}).get(c) or {}
            facts = f.get("facts") or {}
            typ = types.get((key, c))
            if typ in ("PHONE", "EMAIL", "PAN", "AADHAAR") and (f.get("profile") or {}).get("length", [0, 99])[1] <= 2:
                typ = None  # a one- or two-character code is not a phone number, whatever the column is called
            proven = _proven_type(f)
            if (
                typ
                and thing
                and (any(x in ty.upper() for x in ("BOOL", "BIT")) or (facts.get("n") and typ != _proven_type(f, True)))
            ):
                typ = None  # in a table about things a name counts only when the values agree
            cw = [_sing(x) for x in _words(c)]
            if _EDITOR.search(c):
                roles.append(c)
                continue
            strong = (typ in PERSON_TYPES) or (proven in PERSON_TYPES and proven)
            nameish = (
                facts.get("names", 0) >= 0.7
                and facts.get("distinct", 0) >= 20
                and "CHAR" in ty.upper()
                or (facts.get("names", 0) >= 0.7 and facts.get("distinct", 0) >= 20 and "TEXT" in ty.upper())
            )
            json_person = any(  # a JSON column whose field names or values name a person (prototype: json_person)
                (x.get("category") in PERSON_TYPES)
                for x in ((f.get("json") or {}).get("fields") or [])
                if isinstance(x, dict)
            ) or bool(f.get("is_json") and set(f.get("inventory") or {}) & PERSON_TYPES)
            noun = (
                bool(cw)
                and cw[-1] in PERSON_WORDS - _NOT_A_PERSON_NOUN
                and facts.get("distinct", 0) >= 20
                and any(x in ty.upper() for x in ("CHAR", "TEXT", "STRING"))
            )
            if strong or nameish or json_person or noun:
                # "contact_person" of a supplier mentions someone; "head_of_family" of a ration card is the person
                role = set(cw) & ROLE_WORDS and (len(cw) > 1 or thing)
                if role and not thing and set(cw) & (PERSON_WORDS - ROLE_WORDS - {"contact"}):
                    role = False
                (roles if role else anchors).append(c)
        if thing and anchors:
            roles, anchors = roles + anchors, []
        answer = by_table.get(tname(key))
        if answer and answer.get("fingerprint") and answer["fingerprint"] != table_fingerprint(cl):
            reopened.add(key)  # the table's columns changed since the answer: ask again
            answer = None
        if answer and answer.get("answer") == "about":
            kind = "person"
        elif answer and answer.get("answer") == "not":
            kind = "not"
        else:
            kind = "person" if named_person or anchors else "mentions" if roles else None
        info[key] = {
            "thing": thing,
            "someone": someone,
            "anchors": anchors,
            "roles": roles,
            "kind": kind,
            "answer": answer,
        }

    # ---- follow links outward from tables about a person, up to three steps; never through "edited by"
    dist = {k: 0 for k, v in info.items() if v["kind"] == "person"}
    children: dict = {}
    for k, links in edges_.items():
        for c, (parent, declared) in links.items():
            if not _EDITOR.search(c):
                children.setdefault(parent, []).append((k, c, declared))
    queue = deque(dist)
    while queue:
        p = queue.popleft()
        for k, _c, declared in children.get(p, []):
            if k in dist or info[k]["kind"] == "not" or (info[k]["thing"] and dist[p] > 0 and not declared):
                continue  # a thing reached through another table is never pulled in ("never backwards")
            dist[k] = dist[p] + 1
            if dist[k] < MAX_HOPS:
                queue.append(k)
    route = paths(edges_, {k for k, d in dist.items() if d == 0})

    # ---- each column
    out, questions, bulk = [], [], []
    review = review_types()
    for key, cl in cols.items():
        t, i = tname(key), info[key]
        about = key in dist
        why_unread = unread.get(key)
        if about or i["kind"] == "not":
            table_state = None
        elif i["thing"] and not i["someone"]:
            table_state = "bulk"
        else:
            table_state = "table"
        harm = 0
        for c, ty in cl:
            f = (found.get(key) or {}).get(c) or {}
            facts = f.get("facts") or {}
            typ = types.get((key, c)) or SCRIPT_NAMES.get(c)
            if typ in review and not about:
                typ = None  # caste, religion, salary, pregnancy, mental health by name: only in tables about people
            if typ in ("PHONE", "EMAIL", "PAN", "AADHAAR") and (f.get("profile") or {}).get("length", [0, 99])[1] <= 2:
                typ = None
            proven = _proven_type(f, any_hit=True)
            if proven in _CONTEXT_TYPES and not about:
                proven = None  # an address, a place, a date or a device ID also describes things: the table decides
            if typ and not about and any(x in (ty or "").upper() for x in ("BOOL", "BIT")):
                typ = None  # a yes/no column of a table about things holds no phone number, whatever its name
            if typ and not about and i["thing"] and facts.get("n") and typ != _proven_type(f, any_hit=True):
                typ = None  # in a table about things, a name alone says nothing when the values read disagree
            link = route.get((key, c))
            link_text = " → ".join(tname(k) for k in [key, *link["path"]]) if link else None
            if not link and about and dist[key]:
                via = next((route.get((key, x)) for x, _ in cl if route.get((key, x))), None)
                link_text = " → ".join(tname(k) for k in [key, *via["path"]]) if via else None
            state, reason, question, kind = None, None, None, typ or proven
            col_answer = by_column.get((t, c))
            changed = bool(col_answer and col_answer.get("fingerprint") != fingerprint(ty, f, link))
            if changed:
                col_answer = None  # the column changed since the answer: ask again
            if proven and (f["hits"][proven].get("proven", True) or not typ):
                sure = f["hits"][proven].get("proven", True)
                state, reason = (
                    STATE_PROVEN if sure else STATE_LIKELY,
                    f"{_rows(f, proven)} have the format of {LABELS.get(proven, proven.lower())}"
                    + ("" if sure else ", which is too few to be sure"),
                )
            elif col_answer:
                state = STATE_NOT if col_answer["answer"] == "not" else STATE_ABOUT
                reason = f"{col_answer.get('reason') or 'Answered'} ({col_answer.get('by', 'a person')}, {col_answer.get('at', '')[:10]})"
            elif typ and (about or typ not in _CONTEXT_TYPES):
                state, reason = STATE_LIKELY, f"the column's name says {LABELS.get(typ, typ.lower())}"
            elif c in i["roles"]:
                state = STATE_LIKELY
                reason = (
                    (
                        "names the person who changed the row (never followed as a link)"
                        if re.search(r"by$", c, re.I)
                        else "names the person who owns or wrote this row (not followed as a link)"
                    )
                    if _EDITOR.search(c)
                    else "names a person in a table about something else"
                )
            elif (
                facts.get("word_set")
                and i["kind"] != "not"
                and (about or (not i["thing"] and facts["word_set"] not in WORD_SET_TYPES))
            ):
                state, reason = STATE_LIKELY, f"the values are a known personal list: {facts['word_set']}"
                kind = WORD_SET_TYPES.get(facts["word_set"])
            elif (key, c) in matched["mentions"] and not about:
                m = matched["mentions"][(key, c)]
                state, reason = STATE_ABOUT, f"points at a person: {_match_words(m)}"
                link_text = f"{t} → {tname(m['to'])}"
            elif why_unread and has_values:
                state, reason = STATE_UNCHECKED, f"not read: {why_unread}"
            elif i["kind"] == "not":
                a = i["answer"] or {}
                state = STATE_NOT
                reason = f"{a.get('reason') or 'a person said this table is not about people'} ({a.get('by', 'a person')}, {a.get('at', '')[:10]})"
            elif about and dates and dates.get("answer") == "not" and WRITE_TIME.search(c):
                state = STATE_NOT
                reason = f"a person said record dates are not personal here ({dates.get('by', 'a person')}, {dates.get('at', '')[:10]})"
            elif about:
                state, reason = _in_person_table(key, c, ty, f, facts, keys, dist[key], link, info, has_values)
                if (key, c) in matched["links"] and state == STATE_ABOUT:
                    reason = f"points at a person's record: {_match_words(matched['links'][(key, c)])}"
                elif state == STATE_ABOUT and dist[key] and any(k == key for k, _ in matched["links"]):
                    reason += ", found by matching values"
            else:
                state = STATE_UNCHECKED
                question = table_state
                reason = (
                    "this table looks like it is about a thing: confirm it in the list for this database"
                    if table_state == "bulk"
                    else "we could not tell whether this table is about people: one answer covers the table"
                )
            if changed or key in reopened:
                reason += " (asked again: it changed since the last answer)"
            harm += bool(_HARM_WORDS.search(c)) + (kind in ("HEALTH", "CHILD"))
            out.append(
                {
                    "table": t,
                    "column": c,
                    "state": state,
                    "reason": reason,
                    "type": kind if state in (STATE_PROVEN, STATE_LIKELY) else None,
                    **_category(c, kind if state in (STATE_PROVEN, STATE_LIKELY) else None, notes or {}, key, state),
                    "link": link_text if state in PERSONAL_STATES else None,
                    "question": question,
                    "data_type": ty,
                    "fingerprint": fingerprint(ty, f, link),
                }
            )
        if table_state == "table" and not why_unread:
            questions.append(
                {
                    "kind": "table",
                    "table": t,
                    "columns": len(cl),
                    "harm": harm,
                    "fingerprint": table_fingerprint(cl),
                    "asked_again": key in reopened,
                    "hint": matched["hints"].get(key, ""),
                }
            )
        elif table_state == "bulk" and not why_unread:
            bulk.append({"table": t, "harm": harm, "fingerprint": table_fingerprint(cl)})
    questions.sort(key=lambda q: (-q["harm"], q["table"]))
    if bulk:
        bulk.sort(key=lambda q: (-q["harm"], q["table"]))
        questions.append(
            {
                "kind": "bulk",
                "tables": [b["table"] for b in bulk],
                "fingerprints": {b["table"]: b["fingerprint"] for b in bulk},
                "text": "This table looks like a thing, not people. Confirm it, or open it."
                if len(bulk) == 1
                else f"These {len(bulk)} tables look like things, not people. Confirm all, or open any.",
            }
        )
    if RECORD_DATES_ARE_PERSONAL and any("record date" in (c["reason"] or "") for c in out):
        if not dates:
            questions.append(
                {
                    "kind": "record_dates",
                    "text": "Dates when a person's row was written are listed as that person's data. Confirm once for this database.",
                }
            )
    return {
        "columns": out,
        "questions": questions,
        "unknown": _unknown(out),
        "totals": totals(out),
        "tables": {  # for the search for links by values: what is known without it
            k: {
                "about": dist.get(k),
                "thing": v["thing"] and not v["someone"],
                "settled": bool(v["answer"]) or k in unread,
            }
            for k, v in info.items()
        },
    }


def _category(column: str, kind, notes: dict, key, state: str) -> dict:
    """What a column about a person is about (categories.py). A label only: no check goes by it."""
    if state not in PERSONAL_STATES:
        return {}
    found, by = categories.of_column(column, kind, str(notes.get((key, column)) or "")[:300])
    return {"category": found, "category_by": by} if found else {}


def _match_words(m: dict) -> str:
    """198 of 200 different values are a key of customers (loyalty)."""
    to = ".".join(filter(None, m["to"]))
    return f"{m['found']} of {m['values']} different values are found in {to}.{m['key']}"


LABELS = {
    "NAME": "a person's name",
    "EMAIL": "an e-mail address",
    "PHONE": "a phone number",
    "AADHAAR": "an Aadhaar number",
    "PAN": "a PAN",
    "PASSPORT": "a passport number",
    "VOTER_ID": "a voter ID",
    "CARD": "a payment card number",
    "BANK": "a bank account",
    "UPI": "a UPI ID",
    "DOB": "a date of birth",
    "ADDRESS": "an address",
    "CASTE": "caste or tribe",
    "RELIGION": "religion or belief",
    "INCOME": "income or salary",
    "PREGNANCY": "pregnancy or maternity",
    "MENTAL_HEALTH": "mental health",
}


def _proven_type(f: dict, any_hit: bool = False) -> str | None:
    """The type the values prove: at least 70% of sampled values for a table anchor; any validated value is proof that
    the column holds that type (an e-mail inside a log message)."""
    hits = f.get("hits") or {}
    if not hits:
        return None
    n = max(1, int(f.get("sampled") or 0))
    best = max(hits, key=lambda k: hits[k].get("count", 0))
    count = hits[best].get("count", 0)
    if any_hit:
        return best if count else None
    return best if count >= 0.7 * n else None


def _rows(f: dict, kind: str) -> str:
    hit = (f.get("hits") or {}).get(kind) or {}
    return f"{hit.get('count', 0)} of {f.get('sampled', 0)} values read"


def _in_person_table(key, c, ty, f, facts, keys, steps, link, info, has_values) -> tuple[str, str]:
    """A column of a table about a person: personal unless its name AND its values prove a technical reason."""
    n = facts.get("n", 0)
    if WRITE_TIME.search(c) and RECORD_DATES_ARE_PERSONAL:
        return STATE_ABOUT, "a record date of this person's row (confirm once for the whole database)"
    if has_values and n >= 20 and ROW_HASH.search(c) and facts.get("hex"):
        return STATE_NOT, "a hash of the row: the name says so and every value read is a hex hash"
    agree = (has_values and n >= 20 and facts.get("few")) or any(x in (ty or "").upper() for x in ("BOOL", "BIT"))
    if TECH_NAME.search(c) and agree:  # a yes/no column cannot hold more than a flag, whatever was read
        return STATE_NOT, "a sync or version marker: the name says so and the values are a few flags or numbers"
    if link:
        return STATE_ABOUT, "points at " + ".".join(filter(None, link["path"][-1])) + " (the person's record)"
    if c in (keys.get(key) or []):
        return STATE_ABOUT, "the row number of a record about a person"
    where = (
        "in a table about a person"
        if not steps
        else f"in a table linked to a person ({steps} step{'s' if steps > 1 else ''})"
    )
    return STATE_ABOUT, where


def table_fingerprint(columns: list) -> str:
    """A table's columns and their types, hashed: an answer about the table goes stale when they change."""
    import hashlib

    names = "|".join(sorted(f"{c}:{(ty or '').upper()}" for c, ty in columns))
    return hashlib.sha256(names.encode()).hexdigest()[:16]


def fingerprint(ty: str, f: dict, link) -> str:
    """What makes an answer go stale: the column's data type, the shape of its values in words, and its link. Never a
    value."""
    shape = (f.get("profile") or {}).get("shape", "")
    to = ".".join(filter(None, link["path"][-1])) if link else ""
    return f"{(ty or '').upper()}|{shape}|{to}"


def suggestions(columns: list, answers: list) -> list[dict]:
    """Columns that look like one a person answered about: the same last words, type, shape and kind of table. A person
    ticks them one by one; nothing is ever cleared by itself (file 16, C2).

    [{"table", "column", "answer", "columns": [{"table", "column"}]}]; answers: storage.column_answers."""
    by_name = {(c["table"], c["column"]): c for c in columns}
    done = {(a["table"], a["column"]) for a in answers if a.get("column")}
    open_ = [
        c
        for c in columns
        if (c["table"], c["column"]) not in done
        and not c.get("type")
        and (c["state"] == STATE_ABOUT or (c["state"] == STATE_UNCHECKED and c.get("question")))
    ]
    out, taken = [], set()
    for a in answers:
        mine = by_name.get((a["table"], a.get("column") or ""))
        if not mine or a.get("fingerprint") != mine.get("fingerprint"):
            continue  # an answer about a whole table, or about a column that has changed since
        _type, shape, to = (mine["fingerprint"].split("|") + ["", ""])[:3]
        if shape in ("", "mixed") or (a["answer"] == "not" and (to or _HARM_WORDS.search(mine["column"]))):
            continue
        same = [
            c
            for c in open_
            if c["fingerprint"] == mine["fingerprint"]
            and (c.get("question") or "") == (mine.get("question") or "")
            and _last_words(c["column"]) == _last_words(mine["column"])
            and not (a["answer"] == "not" and _HARM_WORDS.search(c["column"]))
            and (c["table"], c["column"]) not in taken
        ]
        if same:
            taken |= {(c["table"], c["column"]) for c in same}
            same.sort(key=lambda c: (c["table"], c["column"]))
            picked = [{"table": c["table"], "column": c["column"]} for c in same]
            out.append({"table": a["table"], "column": a["column"], "answer": a["answer"], "columns": picked})
    return out


def _last_words(column: str) -> tuple:
    """old_print_batch -> (print, batch). A name of one word is compared whole, so "batch" is not "exam_batch"."""
    words = [w.lower() for w in _words(column) if not w.isdigit()]
    return tuple(words[-2:])


def _unknown(columns: list) -> list:
    """What needs a person: columns about people with no known type, and columns of tables waiting for an answer."""
    return [
        {"table": c["table"], "column": c["column"], "about_people": c["state"] == STATE_ABOUT}
        for c in columns
        if c["state"] == STATE_ABOUT or (c["state"] == STATE_UNCHECKED and c["question"])
    ]


def totals(columns: list) -> dict:
    """Counts that add up: personal + not personal + not checked = every column."""
    personal = sum(c["state"] in PERSONAL_STATES for c in columns)
    unknown = sum(c["state"] == STATE_ABOUT for c in columns)
    notp = sum(c["state"] == STATE_NOT for c in columns)
    waiting = [c for c in columns if c["state"] == STATE_UNCHECKED and c["question"]]
    unread = sum(c["state"] == STATE_UNCHECKED and not c["question"] for c in columns)
    tables = len({c["table"] for c in waiting})
    line = (
        f"{len(columns)} columns: {personal} listed as personal ({unknown} type not known), "
        f"{notp} not personal with a reason, {len(waiting) + unread} not checked"
    )
    parts = []
    if waiting:
        parts.append(f"{len(waiting)} in {tables} table{'s' if tables != 1 else ''} waiting for your answer")
    if unread:
        parts.append(f"{unread} not read")
    if parts:
        line += " (" + ", ".join(parts) + ")"
    return {
        "columns": len(columns),
        "personal": personal,
        "type_not_known": unknown,
        "not_personal": notp,
        "not_checked": len(waiting) + unread,
        "waiting": len(waiting),
        "waiting_tables": tables,
        "unread": unread,
        "line": line + ".",
    }
