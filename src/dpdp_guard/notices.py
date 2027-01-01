"""Privacy notices: a list with a version, a date and the text itself, as a link or as a file.

The text is read with the checks that a scan uses for a notice (scanners/documents.py, scanners/website_rules.py). For each
point of section 5 and Rule 3 the page shows Found, Not found or Needs review, with the sentence. A person corrects only what
is wrong, and their answer stands beside what was read, never in place of it. A link is opened only when a person asks."""

from __future__ import annotations

import hashlib
import io
import re
import time
import uuid
from datetime import date
from typing import Any

from . import declared, ownwords, records, storage

MOST = 10_000_000  # bytes: the same limit as for the documents of a duty
TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "word",
    "text/plain": "text",
}
SIZE = {"name": 120, "version": 40, "link": 300}
WHERE = 300  # characters of the sentence, or the page, where a person found a part
_ANSWERS = re.compile(
    r"(?i)question|quer(?:y|ies)|enquir|data protection officer|\bdpo\b|privacy (?:officer|team|desk|contact)|प्रश्न|सवाल"
)
_REACH = re.compile(r"(?i)[\w.+-]+@[\w-]+\.|https?://|\bcall\b|\bwrite to\b|\+?\d[\d\s-]{8,}")
NOT_ABOUT_QUESTIONS = "This sentence is about complaints. Section 8(9) asks for the contact of somebody who answers questions about personal data."
EARLIER = {"nobody": "Nobody", "sent": "Yes, and the notice was sent to them", "open": "Yes, and it was not sent yet"}
POINTS = {  # the points of section 5 and Rule 3, in the order of the law, and the words for each
    "WEB-NOT-002": "Which data, and what for",
    "WEB-NOT-003": "How to take consent back",
    "WEB-NOT-004": "How to see, correct and delete data",
    "WEB-NOT-005": "How to complain to the Data Protection Board, with a link",
    "WEB-DPO-001": "Who answers questions",
    "WEB-GRV-001": "How to complain to you, and when you answer",
    "WEB-DPR-004": "How to name another person",
    "WEB-CON-009": "A sentence that takes a visit as consent",
    "WEB-CON-010": "A term that takes away a right",
}
AGAINST = (
    "WEB-CON-009",
    "WEB-CON-010",
)  # these must not be in a notice: "found" means here that the text is without them
LANGUAGES = {  # English and the languages of the Eighth Schedule, by their code
    **{
        "en": "English",
        "as": "Assamese",
        "bn": "Bengali",
        "brx": "Bodo",
        "doi": "Dogri",
        "gu": "Gujarati",
        "hi": "Hindi",
    },
    **{"kn": "Kannada", "ks": "Kashmiri", "kok": "Konkani", "mai": "Maithili", "ml": "Malayalam", "mni": "Manipuri"},
    **{
        "mr": "Marathi",
        "ne": "Nepali",
        "or": "Odia",
        "pa": "Punjabi",
        "sa": "Sanskrit",
        "sat": "Santali",
        "sd": "Sindhi",
    },
    **{"ta": "Tamil", "te": "Telugu", "ur": "Urdu"},
}
WORDS = {"found": "Found", "missing": "Not found", "review": "Needs review"}
ASKED = {
    "name": "Name is missing",
    "version": "Version is missing",
    "valid_from": "Valid from is missing",
    "text": "Link or file is missing",
}
_PLAIN = ("name", "version", "valid_from", "link", "file_name", "file_type", "file_hash", "earlier", "earlier_on")


def word(rid: str, state: str) -> str:
    """A state in words: "Found", or "Not in the text" for a sentence that must not be there."""
    if rid in AGAINST:
        return {"found": "Not in the text", "missing": "In the text"}.get(state) or WORDS.get(state, "Not read")
    return WORDS.get(state, "Not read")


# ---------------------------------------------------------------- reading a text
def points(name: str, text: str) -> dict[str, dict]:
    """{point: {"state": found | missing | review, "said": the sentence, "why": what was seen}} of a notice."""
    from .scanners.documents import NOT_PUBLISHED, notice_result

    out = {}
    for rid, rule in notice_result([(name, text)])["website"]["rules"].items():
        if rid not in POINTS or not rule["instances"]:
            continue
        i = next((x for x in rule["instances"] if x["outcome"] == rule["summary"]["outcome"]), rule["instances"][0])
        # "found, but nobody can see here whether it is published": for this list the text itself is the question
        there = i["outcome"] == "Passed" or i["reason"] == NOT_PUBLISHED["reason"]
        state = "found" if there else "missing" if i["reason"] == "no_phrase_match" else "review"
        said = sentence(text, str(i["evidence"][0])) if i["evidence"] else ""
        out[rid] = {
            "state": state,
            "said": said,
            "why": "" if there else str(i["observed"]),
            "reason": "" if there else str(i["reason"]),
        }
    if (contact := out.get("WEB-DPO-001")) and contact["state"] == "found" and not _ANSWERS.search(contact["said"]):
        out["WEB-DPO-001"] = _who_answers(text, contact["said"])
    return out


def _who_answers(text: str, said: str) -> dict:
    """The check of the scanner takes a grievance officer as the contact. Section 8(9) and Rule 9 ask for somebody who answers
    questions about the data, so this page looks for a sentence that says so, with a way to reach them."""
    from .scanners import notice_language

    every = [*notice_language.sentences(text), ""]
    for x, after in zip(every, every[1:], strict=False):
        if x.rstrip().endswith("?"):  # "Do you have questions about your data? Write to ..."
            x = f"{x} {after}"
        if _ANSWERS.search(x) and _REACH.search(x):
            return {"state": "found", "said": hidden(x), "why": "", "reason": ""}
    return {"state": "review", "said": said, "why": NOT_ABOUT_QUESTIONS, "reason": "complaints_only"}


def since() -> str:
    """The day from which a notice to people who agreed earlier is due (section 5(2)), from the rule pack."""
    from . import rulepack

    return str(next((o["effective"] for o in rulepack.load()["obligations"] if o["id"] == "N8"), ""))


def sentence(text: str, match: str) -> str:
    """The sentence that a check means by "Text match (78 characters)". Scans keep only its length, because the text of a
    strange site is not theirs to keep; here it is the organisation's own notice. Empty when two sentences have this length.
    An address or a number in it is hidden."""
    from .scanners import notice_language

    m = re.fullmatch(r"Text match \((\d+) characters\)", match)
    same = {x for x in notice_language.sentences(text) if len(x) == int(m[1])} if m else set()
    if len(same) != 1:
        return ""
    return hidden(same.pop())


def hidden(out: str) -> str:
    """A text of a notice with its addresses and numbers hidden, and not too long."""
    from . import validators

    for cat, _, a, b, *_ in sorted(validators.detect_all(out), key=lambda h: -h[2]):
        out = out[:a] + ("[e-mail address]" if cat == "EMAIL" else "[number]") + out[b:]
    out = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[e-mail address]", out)
    return out if len(out) <= 320 else out[:319].rsplit(" ", 1)[0] + "…"


def read_file(name: str, data: bytes, media: str) -> dict:
    """What the checks see in the text of a file: {"state": "done" | "failed", "points", "why", "missed", "at"}."""
    from .scanners import documents
    from .scanners.xlsx_reader import Unreadable

    at = {"at": time.time(), "from": "file"}
    try:
        if TYPES[media] == "text":
            text, missed = data.decode("utf-8-sig"), []
        else:
            told = documents.read(io.BytesIO(data), len(data), TYPES[media])
            text = (" " if TYPES[media] == "pdf" else "\n").join(line for _, line in told["lines"])
            missed = told["missed"]
    except Unreadable as why:
        return at | {"state": "failed", "why": str(why)}
    except UnicodeDecodeError:
        return at | {"state": "failed", "why": "it is not a text in UTF-8"}
    if len(text.split()) < 20:
        return at | {"state": "failed", "why": "it holds too little text to be a notice"}
    return at | {"state": "done", "points": points(name, text), "missed": missed}


INSIDE = "This address is inside a network. Only public pages are read, so it was not opened"
LEADS_INSIDE = "This page leads to an address inside a network, so it was not opened"
UNKNOWN = "This address does not exist, or it is not public. Look at it in a browser"


def _leads_to(address: str) -> tuple[str, str]:
    """(the address where a link ends, why it may not be opened). Each redirect is looked at before it is followed, because a
    public page can lead to an address inside the network."""
    import urllib.error
    import urllib.request
    from urllib.parse import urljoin, urlparse

    from .scanners import website

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(Stay)
    for hop in range(6):
        if website.is_demo_site(address):
            return address, ""
        if website.inside_a_network(address):
            return address, LEADS_INSIDE if hop else INSIDE
        if not website._is_public(urlparse(address).hostname or ""):
            return address, LEADS_INSIDE if hop else UNKNOWN
        try:
            with opener.open(urllib.request.Request(address, headers={"User-Agent": "DPDP Guard"}), timeout=10):
                return address, ""
        except urllib.error.HTTPError as e:
            to = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            if not to:
                return address, ""  # the browser says what is wrong with it
            address = website.prepare_url(urljoin(address, to))
        except (OSError, ValueError):
            return address, ""
    return address, "This page leads to another one too many times"


def read_link(url: str) -> dict:
    """The same for a page on the web. It is opened once, like the first page of a scan: no button is pressed, and the
    same addresses are refused."""
    from playwright.sync_api import sync_playwright

    from .scanners import website

    at: dict[str, Any] = {"at": time.time(), "from": "link"}
    try:
        address, why = _leads_to(website.safe_url(website.prepare_url(url)))
        if why:
            return at | {"state": "failed", "why": why}
        col = website.Collector(address, {"page_limit": 1, "cookie_choices": False, "accept_journey": False, "preferences_journey": False})  # fmt: skip
        with sync_playwright() as p:
            browser = website._launch(p, demo=col.demo)
            try:
                seen = col.run(browser)
            finally:
                browser.close()
    except ValueError as why:
        return at | {"state": "failed", "why": str(why) or "this address cannot be opened"}
    except Exception as why:  # the message of an unknown fault can hold an address: only its kind is said
        return at | {"state": "failed", "why": f"the page could not be opened ({type(why).__name__})"}
    page = next((x for x in seen.get("pages") or [] if x.get("ok")), None)
    if not page:
        return at | {
            "state": "failed",
            "why": str((seen.get("start") or {}).get("error") or "the page did not open")[:200],
        }
    if len((page.get("text") or "").split()) < 20:
        return at | {"state": "failed", "why": "it holds too little text to be a notice"}
    spoken = {str(x).lower().split("-")[0] for x in [page.get("lang") or "", *(page.get("language_variants") or [])]}
    named = [name for code, name in LANGUAGES.items() if code in spoken]
    return at | {"state": "done", "points": points(address, page["text"]), "missed": [], "languages": named}


# ---------------------------------------------------------------- the list
def said_only(n: dict) -> dict:
    """What a person said, without what was read and without the times of the row."""
    return {k: n[k] for k in (*_PLAIN, "answers")}


def _read(conn, org_id: str) -> list[dict]:
    cols = ", ".join(("id", *_PLAIN, "found", "answers", "updated_by", "updated_at"))  # not the file itself
    out = []
    sql = f"SELECT {cols} FROM notices WHERE org_id=? ORDER BY name COLLATE NOCASE, valid_from DESC, id"
    for r in conn.execute(sql, (org_id,)).fetchall():
        n: dict[str, Any] = {k: r[k] or "" for k in _PLAIN}
        n |= {"found": records.load(r["found"], {}), "answers": records.load(r["answers"], {})}
        n |= {k: r[k] for k in ("id", "updated_by", "updated_at")}
        out.append({**n, "mark": records.mark(said_only(n))})
    return out


def every(org_id: str = "default") -> list[dict]:
    with storage.together() as conn:
        return _read(conn, org_id)


def one(nid: str, org_id: str = "default") -> dict | None:
    return next((n for n in every(org_id) if n["id"] == nid), None)


def file_of(nid: str, org_id: str = "default") -> tuple[str, str, bytes] | None:
    """(name, type, content) of the file of a notice."""
    with storage.together() as conn:
        r = conn.execute(
            "SELECT file_name, file_type, content FROM notices WHERE org_id=? AND id=?", (org_id, nid)
        ).fetchone()
    return (r["file_name"], r["file_type"], bytes(r["content"])) if r and r["content"] else None


def missing(n: dict) -> list[str]:
    has = {k: not declared.is_nothing(n[k]) for k in ("name", "version", "valid_from")} | {
        "text": bool(n["link"] or n["file_name"])
    }
    return [words for k, words in ASKED.items() if not has[k]]


def shown(n: dict) -> list[dict]:
    """Each part as the page shows it: what a person said, else what was read. For an open part also why, and what to write."""
    from . import findings

    seen = (n["found"] or {}).get("points") or {}
    out = []
    for rid, words in POINTS.items():
        read, mine = seen.get(rid), n["answers"].get(rid)
        if rid == "WEB-DPO-001" and read and read["state"] == "found" and not _ANSWERS.search(read["said"]):
            read = {**read, "state": "review", "reason": "complaints_only"}  # read by an earlier version
        state = mine["said"] if mine else read["state"] if read else ""
        part = {"id": rid, "words": words, "state": state, "read": read, "mine": mine, "why": "", "write": ""}
        if state in ("missing", "review"):
            copy, reason = findings.words()["rules"].get(rid) or {}, (read or {}).get("reason") or ""
            by = (copy.get("by") or {}).get(reason) or {}
            part["write"] = copy.get("wording") or by.get("fix") or copy.get("fix") or ""
            if mine:
                part["why"] = "You said that it is in the text." if rid in AGAINST else "You said that it is missing."
            elif reason == "complaints_only":
                part["why"] = NOT_ABOUT_QUESTIONS
            elif state == "review" and not by:
                part["why"] = (
                    f"We found words about it and cannot say whether they are enough. {(copy.get('ask') or ['', ''])[1]}"
                )
            else:
                part["why"] = re.sub(r"\bThe scan\b", "We", str(by.get("say") or copy.get("say") or ""))
        out.append(part)
    return out


def valid(org_id: str = "default", today: str = "") -> list[dict]:
    """The notices that count today and whose text was read: for each name the version that started last."""
    today = today or date.today().isoformat()
    out: dict[str, dict] = {}
    for n in every(org_id):
        key = " ".join(n["name"].lower().split())
        if n["valid_from"] <= today and (key not in out or n["valid_from"] >= out[key]["valid_from"]):
            out[key] = n
    return [n for n in out.values() if (n["found"] or {}).get("points")]


def says(n: dict, part: str) -> str:
    """Whether a part is in the text of a notice: "yes", "no" when a person said that it is missing, "" when it is open."""
    p = next(x for x in shown(n) if x["id"] == part)
    return "yes" if p["state"] == "found" else "no" if p["mine"] and p["state"] == "missing" else ""


def told(n: dict) -> dict[str, str]:
    """A notice in words, for its history."""
    from . import dates

    day = lambda k: dates.day(n[k]) if n.get(k) else ""
    said = lambda rid, a: (
        f"{POINTS[rid]}: {word(rid, a['said']).lower()}" + (f" ({a['where']})" if a.get("where") else "")
    )
    return {
        "Name": n.get("name") or "",
        "Version": n.get("version") or "",
        "Valid from": day("valid_from"),
        "Link": n.get("link") or "",
        "File": n.get("file_name") or "",
        "What the text says": "; ".join(said(k, a) for k, a in (n.get("answers") or {}).items() if k in POINTS),
        "People who agreed earlier": ", ".join(
            t for t in (EARLIER.get(n.get("earlier") or "", ""), day("earlier_on")) if t
        ),
    }


def counted(n: dict) -> dict[str, int]:
    return {k: sum(p["state"] == k for p in shown(n)) for k in WORDS}


# ---------------------------------------------------------------- saving
def read(form, now: dict) -> tuple[dict, dict[str, str]]:
    """(the notice as the person wants it, {field: what to correct}), without its file."""
    wrong: dict[str, str] = {}
    one_ = lambda k: " ".join(v.split()) if isinstance(v := form.get(k), str) else ""
    n = {**now}
    for k in ("name", "version"):
        n[k] = one_(k)
        if why := ownwords.text_fault(n[k], SIZE[k], strict=False):
            wrong[k], n[k] = why, "" if ownwords.holds_value(why) else n[k]
    if not n["name"] and "name" not in wrong:
        wrong["name"] = "Write a name, for example: Website privacy notice"
    n["link"] = one_("link")
    if re.fullmatch(
        r"[\w-]+(?:\.[\w-]+)+(?::\d{1,5})?(?:[/?#]\S*)?", n["link"]
    ):  # as people write it: vidya.example/privacy
        n["link"] = "https://" + n["link"]
    if why := ownwords.link_fault(n["link"]):
        wrong["link"], n["link"] = why, "" if ownwords.holds_value(why) else n["link"]
    for k, words in (("valid_from", "Choose a date"), ("earlier_on", "Choose a date that is not in the future")):
        n[k] = one_(k)
        try:
            day = date.fromisoformat(n[k]) if n[k] else None
        except ValueError:
            wrong[k] = "Choose a date"
            continue
        if day and k == "earlier_on" and day > date.today():
            wrong[k] = words
    n["earlier"] = x if (x := one_("earlier")) in EARLIER else ""
    if n["earlier"] != "sent":
        n["earlier_on"] = ""
        wrong.pop("earlier_on", None)
    n["answers"] = {**now["answers"]}
    for rid in POINTS:
        said, where = one_("p-" + rid), one_("w-" + rid)
        before = now["answers"].get(rid) or {}
        if said == "read":
            n["answers"].pop(rid, None)
        elif said in ("found", "missing") and (said != before.get("said") or where):
            if (said == "found") != (rid in AGAINST) and not where:  # "it is there" needs the place
                wrong["w-" + rid] = "Write the sentence, or the page where it stands"
            elif why := ownwords.text_fault(where, WHERE, strict=False):
                wrong["w-" + rid] = why
            else:
                n["answers"][rid] = {"said": said, "where": hidden(where)}
    return n, wrong


def save(body: dict, actor: str, org_id: str = "default", nid: str = "", seen: str | None = None, file=None) -> str:
    """file: (name, type, content) of a new file; None keeps the one that is there. storage.Changed when somebody else
    saved it meanwhile."""
    with storage.together() as conn:
        was = next((n for n in _read(conn, org_id) if n["id"] == nid), None)
        if nid and not was:
            raise storage.NotYours(nid)
        if was and seen is not None and was["mark"] != seen:
            raise storage.Changed(nid)
        return put(conn, body, actor, org_id, nid, file)


def put(conn, body: dict, actor: str, org_id: str = "default", nid: str = "", file=None) -> str:
    """save() inside storage.together()."""
    was = next((n for n in _read(conn, org_id) if n["id"] == nid), None)
    kept = (
        conn.execute("SELECT content FROM notices WHERE org_id=? AND id=?", (org_id, nid)).fetchone() if was else None
    )
    now, nid = time.time(), nid or uuid.uuid4().hex[:12]
    row = {
        "id": nid,
        "org_id": org_id,
        **{k: str(body.get(k) or "") for k in _PLAIN},
        "content": kept[0] if kept else None,
    }
    if file:
        row |= {
            "file_name": file[0][:200],
            "file_type": file[1],
            "content": file[2],
            "file_hash": hashlib.sha256(file[2]).hexdigest(),
        }
    answers = {k: v if "by" in v else v | {"by": actor, "at": now} for k, v in (body.get("answers") or {}).items()}
    same_text = was and not file and was["link"] == row["link"]
    found = was["found"] if was and same_text else {}
    row |= {"answers": records.text(answers if same_text or not was else {}), "found": records.text(found)}
    records.write(conn, "notices", row | {"updated_by": actor, "updated_at": now})
    new = next(n for n in _read(conn, org_id) if n["id"] == nid)
    if not was or was["mark"] != new["mark"]:
        records.changed(conn, "notice", nid, was and said_only(was), said_only(new), actor, org_id)
    return nid


def found(nid: str, what: dict, org_id: str = "default") -> None:
    """Keep what was read. It is no change by a person, so the history says nothing about it."""
    storage._exec("UPDATE notices SET found=? WHERE org_id=? AND id=?", (records.text(what), org_id, nid))


def drop(conn, nid: str, actor: str, org_id: str = "default") -> None:
    was = next((n for n in _read(conn, org_id) if n["id"] == nid), None)
    if not was:
        raise storage.NotYours(nid)
    conn.execute("DELETE FROM notices WHERE org_id=? AND id=?", (org_id, nid))
    records.changed(conn, "notice", nid, said_only(was), None, actor, org_id)


def delete(nid: str, actor: str, org_id: str = "default") -> None:
    with storage.together() as conn:
        drop(conn, nid, actor, org_id)
