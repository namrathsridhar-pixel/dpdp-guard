"""What the notice on a website says, beside what the organisation wrote in its records: the contact for privacy questions,
the contact for complaints, and how fast a complaint is answered.

The addresses are compared while the scan runs and are never kept: the result says "same" or "another one", and where. Each
comparison needs both sides. An address that cannot be read for sure is no difference."""

from __future__ import annotations

import re

from . import notice_language as said

_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# ways to write an address so that a program does not find it: dpo [at] example [dot] in
_AT = re.compile(r"\s*[\[({<]\s*(?:at|@)\s*[\])}>]\s*|\s+at\s+(?=[\w-]+\s*(?:\[|\(|\{|\s)\s*dot\b)", re.I)
_DOT = re.compile(r"\s*[\[({<]\s*(?:dot|\.)\s*[\])}>]\s*|\s+dot\s+(?=(?:com|in|org|net|co|gov|edu|example)\b)", re.I)
_GOES_ON = re.compile(r"^\W*(?:e-?mail|mail|contact|write|reach|you (?:can|may)|address)\b", re.I)
# a first answer, or a time of somebody else, is not the time for the complaint
_OTHER_TIME = re.compile(
    r"\backnowledg|\bconfirm (?:the )?receipt|\breceipt of\b.*\bwithin\b.*\backnowledg|\bauto(?:matic)? reply|\bbreach\b"
    r"|\bdata protection board\b|\bbefore (?:we )?(?:delet|eras)|\bunsubscrib|\brefund|\bdeliver",
    re.I,
)
_PRIVACY = [
    "data protection officer",
    "privacy officer",
    "dpo",
    "privacy questions",
    "questions about your personal data",
]


def _plain(text: str) -> str:
    text = re.sub("[\u00ad\u200b-\u200d\u2060\ufeff]", "", text or "")
    return _DOT.sub(".", _AT.sub("@", text))


def _mails(text: str, about) -> set[str]:
    """Addresses in a sentence about this contact, or in the next one when it goes on about it ("E-mail: ...")."""
    lines, out = said.sentences(text), set()
    for n, line in enumerate(lines):
        if not said.match(line, about) or said.for_others(line):
            continue
        found = _MAIL.findall(line)
        if not found and n + 1 < len(lines) and _GOES_ON.search(lines[n + 1]):
            found = _MAIL.findall(lines[n + 1])
        out |= {m.rstrip(".").lower() for m in found}
    return out


def _contact(texts: list[str], declared: str, about) -> str:
    """ "same", "other", or "" when one of the two sides is not known."""
    declared = (declared or "").strip().lower()
    if not _MAIL.fullmatch(declared):
        return ""
    whole = re.compile(rf"(?<![\w.+-]){re.escape(declared)}(?![\w-]|\.\w)")
    joined = lambda t: re.sub(
        r"(?<=\w)\.\s*\n\s*(?=[a-z])", ".", re.sub(r"\s*@\s*", "@", t)
    )  # a line ends in the middle  # noqa: E731
    if any(whole.search(t.lower()) or whole.search(joined(t.lower())) for t in texts):
        return "same"  # wherever it stands
    return "other" if any(_mails(t, about) for t in texts) else ""


def _days(texts: list[str], about) -> list[float]:
    out: list[float] = []
    amount = re.compile(rf"\d+|\b(?:{'|'.join(said.NUMBERS)})\b", re.I)
    for t in texts:  # the sentence stays, because the next one may go on about it. Only its numbers go
        lines = [amount.sub("some", s) if _OTHER_TIME.search(s) else s for s in said.sentences(t)]
        out += said.reply_days("\n".join(lines), about)
    return sorted(set(out))


def compare(notices: list[dict], own: dict, words: dict) -> dict:
    """{"contact", "complaints": same or other, "days": [stated in the notice], "page"}. Empty when there is nothing to
    compare. notices: the notices of this organisation that were read. own: {"dpo", "grievance"} as in the records."""
    read = [n for n in notices if n.get("inspected") and (n.get("text") or "").strip()]
    if not read:
        return {}
    texts = [_plain(n["text"]) for n in read]
    out = {
        "contact": _contact(texts, own.get("dpo") or "", _PRIVACY),
        "complaints": _contact(texts, own.get("grievance") or "", words["grievance"]),
        "days": _days(texts, words["grievance"]),
    }
    return {**out, "page": read[0]["url"]} if any(out.values()) else {}


def differs(stated: list[float], recorded: int | None) -> bool:
    """Does the notice name only other times than the records? 30 working days and 30 days are the same number, and "one
    month" is as good as 30 or 31 days."""
    if not stated or not recorded:
        return False
    near = lambda d: abs(d - recorded) <= 1 or abs(d * 5 / 7 - recorded) < 0.5  # noqa: E731
    return not any(map(near, stated))
