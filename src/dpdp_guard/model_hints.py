"""What an optional open model on this computer may add: a hint beside what the rules say, never a result.

Off until the owner installs the model (local_models.py). Without it nothing here runs and every result is the same.
- A part of a notice: which of twelve statements it seems to make, where the rules did not find that statement.
- A column that no rule knows: the kind of data its values look like, the delicate facts its texts speak of, or what
  its name says.
The model runs after the rules, so it can never take time from them. Texts are read in memory on this computer. Only a
kind, a place and counts are kept, never a text. How it was taught and tested: bench/teach and docs/user/models.md."""

from __future__ import annotations

import base64
import json
import re
import time
from functools import lru_cache
from pathlib import Path

from . import model_reader
from .scanners import linkage

SAYS, LOOK = "A model on this computer suggests", "A person should look."
MOST_COLUMNS, MOST_TEXTS, LONGEST = 1000, 40, 300  # what waits in memory until the rules have finished
FIRST = 10  # so many different values show what a column holds
SECONDS = 60  # the longest time the model may add to a scan
FEW = 2  # so many texts of a column must speak of the same delicate fact

COLUMN_KINDS = {
    "NAME": "a person's name",
    "ADDRESS": "an address",
    "CASTE": "caste",
    "RELIGION": "religion",
    "GENDER": "gender",
    "MARITAL_STATUS": "marital status",
    "BLOOD_GROUP": "a blood group",
    "ILLNESS": "an illness",
    "JOB_TITLE": "a job",
    "EDUCATION": "education",
    "EMPLOYER": "a place of work",
    "SALARY": "income",
    "AGE": "age",
}
NAME_KINDS = {  # what the name of a column can say
    **linkage.LABELS,
    "BIOMETRIC": "a fingerprint, a face or other body data",
    "CHILD": "a child, a parent or a guardian",
    "CREDENTIAL": "a password or another secret",
    "DEVICE_ID": "a device or an online identifier",
    "DRIVING_LICENSE": "a driving licence",
    "GENDER": "gender",
    "GOV_ID": "a government ID",
    "HEALTH": "health",
    "ISSUED_ID": "a number given to one person",
    "LOCATION": "a person's location",
    "PERSONAL": "a detail about a person",
}
FACTS = {
    "health": "health",
    "pregnancy": "pregnancy",
    "disability": "a disability",
    "mental_health": "mental health",
    "caste_tribe": "caste or tribe",
    "religion": "religion",
    "political_union": "politics or a union",
    "sexual_orientation": "sexual orientation",
    "criminal": "a crime or a police case",
}
# What a part of a notice can say: the check that looks for it, the part of that check or "", and plain words
STATEMENTS = {
    "1": ("WEB-NOT-003", "", "how to take consent back"),
    "2": ("WEB-NOT-004", "right:access", "how to see one's data"),
    "3": ("WEB-NOT-004", "right:correction", "how to correct it"),
    "4": ("WEB-NOT-004", "right:erasure", "how to have it deleted"),
    "5": ("WEB-DPO-001", "", "who answers questions about personal data"),
    "6": ("WEB-NOT-005", "", "complaints to the Data Protection Board"),
    "7": ("WEB-DPR-004", "", "naming another person for one's rights"),
    "8": ("WEB-NOT-002", "", "which data is collected"),
    "9": ("", "", "what it is used for"),  # too often wrong in English, so it is never shown
    "10": ("WEB-NOT-007", "", "who gets the data"),
    "11": ("WEB-NOT-008", "", "how long it is kept"),
    "12": ("WEB-NOT-011", "", "consent of a parent for a child"),
}
NOT_FOUND = {  # only where the rules found no statement: a refusal or a missing route is a result of its own
    "no_phrase_match",
    "limited_notice_evidence",
    "generic_wording_only",
    "generic_purpose_only",
    "right_not_matched",
    "not_located",
}
# A number at the start of a line: its parts, the sign after it, the words. "1 week after" is no heading
NUMBER = re.compile(r"^\s*(\d{1,2})(?:\.(\d{1,2}))?(?:([.):])\s+|\s+(?![a-z]))(\S.*)", re.M)
EMPTY = re.compile(
    r"(?:|[\W_]+|n[./]?a\.?|null|none|nil|nan|not (?:available|applicable|known|given)|unknown|undefined|\(blank\)|"
    r"\(null\)|<null>|test|dummy|xxx+)",
    re.I,
)


# ---------------------------------------------------------------- what the model was taught


@lru_cache(maxsize=1)
def lessons() -> dict:
    """{job: {"labels", "cut", "table"}} from bench/teach/build.py: plain numbers that belong to one exact model."""
    import numpy as np

    raw = json.loads(Path(__file__).with_name("model_lessons.json").read_text(encoding="utf-8"))
    for job in raw["jobs"].values():
        numbers = np.frombuffer(base64.b64decode(job.pop("numbers")), dtype="<f2").astype(np.float32)
        job["table"] = numbers.reshape(-1, len(job["labels"]))
    return raw


def words(name: str) -> str:
    """The words in the name of a table or a column: emp_DOBYear -> emp dob year."""
    # only plain signs part two words: a vowel sign of an Indian script is no letter for a pattern, but part of a word
    apart = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", re.sub(r"[\s!-/:-@\[-`{-~]+", " ", name))
    apart = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", apart)
    return " ".join(re.sub(r"([A-Za-z])(\d)", r"\1 \2", apart).split()).lower()


def views(job: str, things: list, vectors) -> object:
    """The numbers of each thing: a text, a list of values (columns), or a table and a column (names)."""
    import numpy as np

    if job == "names":
        own = vectors([words(c) for _, c in things])
        placed = vectors([f"{words(t)}: {words(c)}" for t, c in things])
        return np.hstack([own, placed]) / 2**0.5
    if job != "columns":
        return vectors(list(things))
    firsts = [[v[:120] for v in x[:FIRST]] for x in things]
    joined = vectors(["; ".join(v[:80] for v in x)[:600] for x in firsts])
    single = sorted({v for x in firsts for v in x})
    at = dict(zip(single, vectors(single), strict=True))
    mean = np.array([np.mean([at[v] for v in x], axis=0) for x in firsts])
    mean /= np.linalg.norm(mean, axis=1, keepdims=True) + 1e-9
    return np.hstack([joined, mean]) / 2**0.5


def _marks(job: str, things: list) -> list[dict]:
    """How sure the model is of each label, 0 to 1, for each thing."""
    import numpy as np

    reader, lesson = model_reader.get(), lessons()["jobs"][job]
    if reader is None:
        raise RuntimeError("the model cannot be loaded")
    seen = views(job, things, reader.vectors)
    sure = 1 / (1 + np.exp(-(seen @ lesson["table"][:-1] + lesson["table"][-1])))
    return [dict(zip(lesson["labels"], (float(x) for x in row), strict=True)) for row in sure]


def _cut(job: str) -> float:
    return lessons()["jobs"][job]["cut"]


# ---------------------------------------------------------------- columns of a database or a file


def basket() -> dict | None:
    """Where the texts of columns wait until the rules have finished. None without a model: then nothing is kept."""
    return {} if model_reader.name() else None


def keep(waiting: dict | None, table: str, column: str, values: list) -> None:
    """A few different texts of a column that no rule could name. Numbers alone say nothing, so they are left out."""
    if waiting is None or len(waiting) >= MOST_COLUMNS:
        return
    texts = dict.fromkeys(" ".join(v[:LONGEST].split()) for v in values if isinstance(v, str))
    few = [t for t in texts if not EMPTY.fullmatch(t)][:MOST_TEXTS]
    if sum(any(ch.isalpha() for ch in t) for t in few) * 2 > len(few):
        waiting[(table, column)] = few


def _open(c: dict) -> bool:
    """A column that no rule knows. A link, a row number, a record date or an answer of a person is known."""
    return not c.get("type") and (
        c["state"] == linkage.STATE_UNCHECKED
        or (c["state"] == linkage.STATE_ABOUT and (c.get("reason") or "").startswith("in a table"))
    )


def _is_text(texts: list[str]) -> bool:
    """Sentences, not words from a list."""
    return sum(len(t.split()) >= 4 or len(t) >= 25 for t in texts) * 2 >= len(texts)


def _best(marks: dict, cut: float) -> str | None:
    top = max(marks, key=lambda k: marks[k], default=None)
    return top if top and marks[top] >= cut else None


def _from_texts(texts: list[str]) -> dict | None:
    """A delicate fact, when at least FEW texts of the column surely speak of the same one."""
    cut, count = _cut("facts"), dict.fromkeys(FACTS, 0)
    for m in _marks("facts", texts):
        if m.get("any", 0) >= cut:
            for k in FACTS:
                count[k] += m.get(k, 0) >= cut
    kinds = sorted((k for k in FACTS if count[k] >= FEW), key=lambda k: -count[k])
    if not kinds:
        return None
    said = " and ".join(FACTS[k] for k in kinds[:3])
    n = count[kinds[0]]
    return {
        "kinds": kinds,
        "from": "texts",
        "count": n,
        "of": len(texts),
        "short": said,
        "text": f"{SAYS} that {n} of {len(texts)} texts speak about {said}. {LOOK}",
    }


def _hint(kind: str, said: str, where: str) -> dict:
    by = "the column's name" if where == "name" else "the values"
    return {"kinds": [kind], "from": where, "short": said, "text": f"{SAYS}, from {by}: {said}. {LOOK}"}


def columns(accounted: dict, waiting: dict | None, stopped=lambda: False, seconds: float = SECONDS) -> dict:
    """Adds a "suggestion" to the columns that no rule knows, and names them in the questions about their tables. States,
    reasons and totals stay as the rules set them. Returns what the model looked at, or {} without a model."""
    if waiting is None:
        return {}
    t0, todo = time.monotonic(), [c for c in accounted["columns"] if _open(c)]
    late = lambda: stopped() or time.monotonic() - t0 >= seconds
    done, suggested = 0, 0
    try:
        for a in range(0, len(todo), 50):
            if late():
                break
            part = todo[a : a + 50]
            named = _marks("names", [(c["table"], c["column"]) for c in part])
            for c, by_name in zip(part, named, strict=True):
                if late():
                    break
                texts, hint = waiting.get((c["table"], c["column"])) or [], None
                if texts and (kind := _best(_marks("columns", [texts])[0], _cut("columns"))):
                    hint = _hint(kind, COLUMN_KINDS[kind], "values")
                elif texts and _is_text(texts):
                    hint = _from_texts(texts)
                if not hint and (kind := _best(by_name, _cut("names"))):
                    hint = _hint(kind, NAME_KINDS[kind], "name")
                if hint:
                    c["suggestion"] = hint
                    suggested += 1
                done += 1
    except Exception as e:
        return {**_report(done, suggested, len(todo) - done), "text": _broken(e)}
    _tell_questions(accounted)
    return _report(done, suggested, len(todo) - done)


def _tell_questions(accounted: dict) -> None:
    """A question about a table is easier to answer with what the model saw in its columns."""
    hints: dict = {}
    for c in accounted["columns"]:
        if c.get("suggestion"):
            said = {"table": c["table"], "column": c["column"], "says": c["suggestion"]["short"]}
            hints.setdefault(c["table"], []).append(said)
    for q in accounted.get("questions") or []:
        tables = [q["table"]] if q["kind"] == "table" else q["tables"] if q["kind"] == "bulk" else []
        if said := [x for t in tables for x in hints.get(t, [])]:
            q["suggested"] = said


def _some(n: int, what: str) -> str:
    return f"{n} {what}{'s' if n != 1 else ''}"


def _broken(e: Exception) -> str:
    """The message of an error could quote a text: only its kind is said."""
    why = (
        f"The model on this computer could not be used ({type(e).__name__}). To see why, run: dpdp-guard models check."
    )
    return f"{why} No result depends on it."


def _report(done: int, suggested: int, left: int) -> dict:
    text = f"A model on this computer looked at {_some(done, 'column')} that no rule knows and suggests something for {suggested}."
    if left:
        text += f" It had no time for {_some(left, 'column')}: they were not looked at by the model."
    return {
        "name": model_reader.name(),
        "columns": done,
        "suggested": suggested,
        "left": left,
        "text": f"{text} Its suggestions change no result. {LOOK}",
    }


# ---------------------------------------------------------------- the notice of a website


def parts(text: str) -> list[tuple[int, str]]:
    """[(where it starts, text)]: the paragraphs of a notice. A long one is cut between sentences, a short line such as
    a heading goes with the line after it."""
    out: list = []
    for m in re.finditer(r"[^\n]+", text):
        at, piece = m.start(), " ".join(m.group().split())
        while len(piece) > 420:
            stop = max((x.end() for x in re.finditer(r"[.!?।؟۔]\s", piece[:420])), default=0) or 420
            out.append((at, piece[:stop].strip()))
            at, piece = at + stop, piece[stop:].strip()
        if piece:
            out.append((at, piece))
    joined: list = []
    for at, piece in out:
        if joined and len(joined[-1][1]) < 40 and len(joined[-1][1]) + len(piece) <= 420:
            joined[-1] = (joined[-1][0], f"{joined[-1][1]} {piece}")
        else:
            joined.append((at, piece))
    return [(at, p) for at, p in joined if len(p) >= 20]


def _section(text: str) -> str:
    """The number of the last section that starts in a text, or "" when its numbers are not clear. They run on: 1, 2, 2.1,
    3. A number further on stands in a sentence ("30 days after"). Numbers that start again are a list inside a section:
    then none is named, unless the same headings come again, because that was a table of contents."""
    at, heads = (0, 0), {}
    for major, minor, sign, head in NUMBER.findall(text):
        new, again = (int(major), int(minor or 0)), (int(major), int(minor or 0)) <= at
        if again and heads.get(new) != head.strip():
            return ""
        next_one = new in ((at[0] + 1, 0), (at[0] + 1, 1), (at[0], at[1] + 1))
        if again or next_one or not heads and (sign or minor):
            at, heads[new] = new, head.strip()
    return ".".join(str(n) for n in at if n)


def _place(text: str, at: int) -> str:
    """Where to look, without a word of the notice: how far down, and the number of the section when it is clear."""
    down = round(100 * at / max(1, len(text)) / 5) * 5
    where = f"about {down}% down the notice" if down else "at the top of the notice"
    line_ends = text.find("\n", at)
    section = _section(text if line_ends < 0 else text[:line_ends])
    return where + (f" (section {section})" if section else "")


def notice(result: dict, obs: dict, seconds: float = 30) -> dict:
    """Adds a "suggestion" to the checks on a notice that found no statement: where the model thinks it is said. The
    outcome of the check stays. Returns what the model did, or {} without a model or without a question for it."""
    if not model_reader.name():
        return {}
    from .scanners import website_rules

    wanted: dict = {}
    for label, (rid, component, _) in STATEMENTS.items():
        for i in (result["rules"].get(rid) or {}).get("instances") or []:
            if i["reason"] in NOT_FOUND and (not component or i["component"] == component):
                wanted.setdefault(label, []).append(i)
    pieces = [(n["text"], at, p) for n in website_rules.notices_read(obs) for at, p in parts(n["text"])]
    if not wanted or not pieces:
        return {}
    t0, best, read = time.monotonic(), {}, 0
    try:
        while read < len(pieces) and time.monotonic() - t0 < seconds:
            some = pieces[read : read + 40]
            for (text, at, _), m in zip(some, _marks("notices", [p for _, _, p in some]), strict=True):
                for label in wanted:
                    if m.get(label, 0) >= max(_cut("notices"), best.get(label, (0,))[0]):
                        best[label] = (m[label], _place(text, at))
            read += len(some)
    except Exception as e:
        return {
            "name": model_reader.name(),
            "asked": len(wanted),
            "suggested": 0,
            "left": len(pieces),
            "text": _broken(e),
        }
    for label, (_, place) in best.items():
        for i in wanted[label]:
            i.setdefault("suggestion", f"{SAYS} that this is said {place}. {LOOK}")
    left = len(pieces) - read
    text = (
        f"A model on this computer read the notice for {_some(len(wanted), 'statement')} that no rule found, and points "
        f"to a part of the notice for {len(best)}."
    )
    if left:
        text += f" It had no time for {_some(left, 'part')} of the notice."
    points = [{"says": STATEMENTS[k][2], "at": best[k][1]} for k in wanted if k in best]
    out = {"name": model_reader.name(), "asked": len(wanted), "suggested": len(best), "left": left, "points": points}
    return {**out, "text": f"{text} Its suggestions change no result. {LOOK}"}
