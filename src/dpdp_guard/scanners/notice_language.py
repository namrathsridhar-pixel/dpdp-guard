"""What a sentence of a privacy notice really says.

"You can withdraw your consent", "You cannot withdraw your consent" and "Withdrawal is coming soon" hold the same words. The
checks on a notice ask this module three things: is the phrase given or refused, does it tell people a real way to act, and
does the text say what data is used for what. All word lists are in rulepack/dictionaries/website_v1.yaml (notice_language).

Refusal is judged around the phrase, not in the whole sentence: "You may withdraw at any time, and this does not affect
earlier use" gives the right."""

from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import urljoin, urlsplit

from .. import rulepack

NUMBERS = {
    **{"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "fifteen": 15},
    **{"thirty": 30, "forty-five": 45, "sixty": 60, "ninety": 90},
}
UNIT_DAYS = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365, "दिन": 1, "घंट": 1 / 24, "महीन": 30}


@lru_cache(maxsize=1)
def _words() -> dict:
    return rulepack.load()["website_v1"]["notice_language"]


@lru_cache(maxsize=64)
def _rx(name: str) -> re.Pattern:
    return re.compile("|".join(_words()[name]), re.I)


def sentences(text: str) -> list[str]:
    """The sentences and lines of a text, in order."""
    return [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\n+", text or "") if s.strip()]


def match(sentence: str, phrases, regex: bool = False) -> re.Match | None:
    """The first phrase found in a sentence, on word boundaries."""
    low = sentence.lower()
    for p in phrases:
        if m := re.search(p if regex else rf"(?<!\w){re.escape(p)}(?!\w)", low):
            return m
    return None


def refused(sentence: str, start: int, end: int) -> bool:
    """True when the words around a phrase refuse it, take it away or put it off. start and end: where the phrase is."""
    before = _rx("harmless_not").sub(lambda m: "·" * len(m.group()), sentence[:start])
    before = _rx("clause").split(before)[-1]
    after = _rx("harmless_not").sub(" ", sentence[end:])
    after = _rx("clause").split(after)[0]
    if _rx("refused_before").search(before) or _rx("refused_after").match(after):
        return True
    return bool(_rx("used_anyway").search(sentence) or _rx("indian_not").search(sentence))


def hard_to_do(sentence: str) -> bool:
    """True when acting needs a visit, a notary or paper, and no easier way is offered (Rule 3(c)(i): comparable ease)."""
    return bool(_rx("burden").search(sentence)) and not _rx("easier").search(sentence)


def by_someone_else(sentence: str, start: int) -> bool:
    """True when the action belongs to the organisation or a supplier: "vendors may access your data"."""
    before = _rx("clause").split(sentence[:start])[-1]
    actor = _rx("other_actor").search(before)
    return bool(actor) and not _rx("person_asks").search(before[: actor.start()])  # "you may ask that we correct it"


def statements(text: str, phrases, regex: bool = False) -> list[tuple[str, bool]]:
    """[(sentence, given)] for every sentence with one of the phrases. given is False when it is refused or put off."""
    out = []
    for s in sentences(text):
        if m := match(s, phrases, regex):
            out.append((s, not refused(s, m.start(), m.end())))
    return out


# ---------------------------------------------------------------- what is collected, and why
def without_lookalikes(sentence: str) -> str:
    """The sentence without words that only look like personal data: "domain name", "e-mail provider", "PAN India"."""
    return _rx("not_personal_data").sub(" ", sentence)


def says_what_and_why(text: str) -> bool:
    """True when the text tells people that their data is used and for what. A label, a title or a consent box does not.
    The purpose may follow in the next sentence: "We collect your e-mail address. We use it to send receipts."."""
    lines = sentences(text)
    for i, s in enumerate(lines):
        clean = without_lookalikes(s)
        data = _rx("data").search(clean)
        use = _rx("use").search(clean)
        if not data or not use or refused(clean, use.start(), use.end()):
            continue
        if _rx("purpose").search(clean):
            return True
        after = lines[i + 1] if i + 1 < len(lines) else ""
        if _rx("same_data").match(after) and _rx("use").search(after) and _rx("purpose").search(after):
            return True
    return False


def is_empty_page(text: str) -> bool:
    """True for a page that stands in for a notice: "Page not found", "Coming soon", filler text."""
    body = re.sub(r"\s+", " ", text or "").strip()
    return len(body) < 1500 and bool(_rx("empty_page").search(body))


def reads_as_notice(text: str) -> bool:
    """Does a linked page say what is collected and why, apart from its line about cookies and from what it asks the reader
    to do ("Enter your email address to receive offers")?"""
    if is_empty_page(text):
        return False
    own = [s for s in sentences(text) if not _rx("cookie_line").search(s) and not _rx("asks_reader").match(s)]
    return says_what_and_why("\n".join(own))


def for_others(sentence: str) -> bool:
    """A right that the notice gives only to people somewhere else: "If you live in the European Economic Area ..."."""
    return bool(_rx("somewhere_else").search(sentence)) and not re.search(
        r"\bindia\w*\b", re.sub(_rx("not_in_india"), " ", sentence), re.I
    )


def is_written_in(text: str, lang: str) -> bool | None:
    """True when the text is in the language the page declares. None for a language this module cannot tell."""
    lang = (lang or "").split("-")[0].lower()
    letters = [ch for ch in text if ch.isalpha()]
    if lang == "en":
        words = re.findall("[a-z]+", text.lower())
        return len(words) >= 5 and sum(w in _words()["english"] for w in words) * 6 >= len(words)
    block = _words()["scripts"].get(lang)
    if not block or not letters:
        return None
    return sum(block <= ord(ch) < block + 128 for ch in letters) >= max(10, 0.3 * len(letters))


def names(text: str, terms) -> bool:
    """True when the text says that one of these kinds of data is used: "domain name" and "we never ask for your e-mail
    address" do not."""
    for s in map(without_lookalikes, sentences(text)):
        if (m := match(s, terms)) and not refused(s, m.start(), m.end()):
            return True
    return False


def consent_by_use(text: str) -> str | None:
    """A sentence that takes a visit as consent (s.6(1)): "By using this site you consent to our use of your data",
    "By scrolling you agree", "Still here? Then you agree." English, Hindi and Hinglish; see unread_language."""
    lines = sentences(text)
    for i, s in enumerate(lines):
        before, after = lines[i - 1] if i else "", lines[i + 1] if i + 1 < len(lines) else ""
        if _rx("consent_by_use").search(s):
            return s
        if _taken_from_use(s, bool(_rx("cookie_line").search(before) or _rx("cookie_line").search(after))):
            return s
        if _rx("still_here").search(before) and _rx("then_agrees").search(s):
            return f"{before} {s}"
    return None


def _taken_from_use(sentence: str, beside_cookies: bool) -> bool:
    """Does this sentence make consent out of scrolling, staying, going on or closing the banner? Agreeing to terms of sale
    is another matter, unless the sentence or the one beside it is about cookies or personal data."""
    if _rx("asks_or_quotes").search(sentence):
        return False
    for act, consent in (("passive_act", "taken_as_consent"), ("passive_name", "named_as_consent")):
        for a in _rx(act).finditer(sentence):
            rest = sentence[a.end() : a.end() + 240]
            m = _rx(consent).search(rest)
            if not m or _rx("consent_words_after").search(rest[m.end() :]):
                continue
            if act == "passive_name" and not _rx("means").search(a.group() + rest[: m.start()]):
                continue
            if _rx("no_consent").search(rest[: m.end()][: m.end() - len(_last_word(m.group()))]):
                continue
            about = sentence[: a.start()] + rest
            if _rx("consent_about_data").search(about) or beside_cookies or not _rx("consent_about_terms").search(rest):
                return True
    for m in _rx("agrees_by_use").finditer(sentence):  # the other way round: "You agree by scrolling"
        if _rx("consent_about_data").search(sentence) or beside_cookies or not _rx("consent_about_terms").search(m[0]):
            return True
    return False


def _last_word(text: str) -> str:
    return text.split()[-1] if text.split() else ""


def unread_language(text: str, reads=("en",)) -> str | None:
    """The language of a sentence that the wording checks cannot read, or None. reads: "en", "hi" (with Hinglish).
    A name in a language menu or in a page header is not a sentence."""
    for s in sentences(text):
        words = s.split()
        letters = [ord(ch) for ch in s if ch.isalpha()]
        if len(words) < 5 or len(letters) < 20:
            continue
        for block, name in _words()["script_names"].items():
            size = 256 if block == 0x0600 else 128
            if sum(block <= n < block + size for n in letters) * 2 > len(letters):
                return name
        if sum(0x0900 <= n < 0x0980 for n in letters) * 2 > len(letters):
            if _rx("other_devanagari").search(s):
                return "Marathi or Nepali"
            if "hi" not in reads:
                return "Hindi"
            continue
        plain = re.findall(r"[^\W\d_]+", s.lower())
        if sum(w in _words()["english"] for w in plain) * 8 >= len(plain):
            continue
        if len({w for w in plain if w in _words()["other_latin"]}) >= 3:
            return "a language other than English or Hindi"
        if "hi" not in reads and len({w for w in plain if w in _words()["hinglish"]}) >= 3:
            return "Hindi in Latin letters"
    return None


def right_given_up(text: str) -> str | None:
    """A sentence that makes people give up a right of the Act: "You agree not to complain to the Board" (s.6(2))."""
    return next((s for s in sentences(text) if _rx("right_given_up").search(s)), None)


# ---------------------------------------------------------------- how to act
def organisation(host: str) -> str:
    """The name an organisation registered: "acme" for www.acme.in and privacy.acme.com."""
    from ..validators import tldextract

    host = (host or "").lower().rstrip(".")
    ext = tldextract.extract(host)
    if ext.suffix:
        return ext.domain
    labels = host.split(".")  # an address inside the company, or an ending that is not on the public list
    return host if is_local(host) else labels[-2]


def is_own(host: str, owner: str) -> bool:
    return bool(host and owner) and organisation(host) == organisation(owner)


def is_local(host: str) -> bool:
    """True for an address inside a computer or network: a test copy, whose name says nothing about the organisation."""
    labels = (host or "").split(".")
    return len(labels) < 2 or labels[-1].isdigit()


def way_to_act(text: str, owner: str, links=()) -> str | None:
    """A real way to act that belongs to the organisation: an address, a page, a telephone number. A word such as "form"
    or "settings" is not one. owner: the website's host name. links: [{"text", "href"}] of the page, for "click here"."""
    for token in re.findall(r"https?://[^\s<>()\"]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text):
        token = token.rstrip(".,;:।")
        if "://" not in token:
            if is_own(token.rsplit("@", 1)[1], owner) or is_local(owner):
                return token
        elif _own_page(token, owner):
            return token
    if m := re.search(r"(?<![\w/.])/(?!/)[\w-][\w./-]*", text):
        if ".." not in m.group():
            return m.group().rstrip(".")
    if _rx("call").search(text) and (m := re.search(r"(?<![\d/-])\+?\d(?:[ -]?\d){9,12}(?!\d)", text)):
        return m.group()
    low = text.lower()
    for link in links:
        name = str(link.get("text") or "").strip().lower()
        if len(name) >= 4 and name in low and _own_page(str(link.get("href") or ""), owner):
            return f"link '{name[:40]}'"
    return None


def _own_page(url: str, owner: str) -> bool:
    try:
        parts = urlsplit(url)
        if parts.scheme == "mailto":
            return is_own(parts.path.rsplit("@", 1)[-1], owner)
        return (
            not (parts.username or parts.password)
            and is_own(parts.hostname or "", owner)
            and bool(parts.path.strip("/"))
        )
    except ValueError:
        return False


def board_link(text: str) -> bool:
    """True when the text links to a government site, where the Data Protection Board takes complaints."""
    hosts = re.findall(r"https?://([\w.-]+)", text)
    return any(h.lower().rstrip(".").endswith((".gov.in", ".nic.in")) for h in hosts)


def around(sentence: str, text: str) -> str:
    """The sentence and the next one, when that says how to act."""
    lines = sentences(text)
    i = lines.index(sentence) if sentence in lines else -1
    after = lines[i + 1] if 0 <= i < len(lines) - 1 else ""
    if m := _rx("invites").search(after):
        if not refused(after, m.start(), m.end()):
            return f"{sentence} {after}"
    return sentence


def answers_questions(text: str, owner: str, links=(), roles=()) -> tuple[str, str] | None:
    """(the sentence about questions, route) of the place where a notice sends questions about personal data (section 8(9)), or None.
    roles: names such as "grievance officer": questions without a subject may go to them, but not to just anybody.

    The same words stand around orders, jobs, other companies and mailboxes that nobody reads. In doubt the answer is None."""
    lines = sentences(text)
    known = owner if not is_local(owner) else ""
    senders = {organisation(h) for h in re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", text)}
    for i, s in enumerate(lines):
        if not (m := _rx("question").search(s)):
            continue
        before = lines[i - 1] if i else ""
        here = s if way_to_act(s, owner, links) else _with_the_next(s, lines[i + 1] if i + 1 < len(lines) else "")
        route = way_to_act(here, owner, links)
        role = bool(match(here, roles))
        if (
            not route and before and (match(before, roles) or _rx("back_to").search(s))
        ):  # "She answers questions about ..."
            route, role = way_to_act(before, owner, links), bool(match(before, roles))
            here = f"{before} {s}"
        if not route or not _is_contact(route) or not _rx("question_goes").search(s[: m.start()]):
            continue
        said_ = _rx("harmless_in_question").sub(" ", here)
        if any(_rx(k).search(said_) for k in ("nobody_answers", "not_an_invitation", "other_company")) or for_others(
            here
        ):
            continue
        if not known and not _rx("our_own").search(here):  # a file does not say whose address this is
            if len(senders) > 1 or _rx("other_company").search(before):
                continue
        about = _subject(s, m)
        if about is None:
            if not role and not _rx("privacy_mailbox").search(route.split("@")[0] if "@" in route else ""):
                continue
        elif not about:
            continue
        return s, route
    return None


def only_for_complaints(sentence: str, officers, roles) -> bool:
    """True when a sentence names a grievance officer, and neither a data protection officer nor questions."""
    return bool(match(sentence, roles)) and not match(sentence, officers) and not _rx("question").search(sentence)


def _with_the_next(sentence: str, after: str) -> str:
    """ "Questions about your data? Write to ...": both sentences, when the second says where to write and nothing else."""
    plain = re.sub(r"\S+@\S+|https?:\S+", " ", after)
    other = any(_rx(k).search(plain) for k in ("about_goods", "about_other", "one_more_aim"))
    good = _rx("asks_first").search(sentence) and _rx("then_write").search(after) and not other
    return f"{sentence} {after}" if good else sentence


def _subject(sentence: str, question) -> bool | None:
    """What the questions are about: True personal data, False something else, None the sentence does not say."""
    after = sentence[question.end() :]
    if m := _rx("question_about").match(after):
        rest = after[m.end() :]
        ends = _rx("question_ends").finditer(rest)
        if re.match(
            r"\s*(?:how|what|why|where|which|when)\b", rest, re.I
        ):  # "how your data is used" does not end at "is"
            ends = (x for x in ends if not _rx("then_sent").match(rest[x.start() :]))
        end = next(iter(ends), None)
        about = rest[: end.start()] if end else rest
        if end and _rx("then_sent").match(rest[end.start() :]):
            return False
        words = re.findall(r"[^\W\d_]+|\d+", about)
        return bool(_rx("about_data").search(about)) and all(_rx("about_words").search(w) for w in words)
    before = sentence[: question.start()]
    before = before if re.search(r"[^\x00-\x7f]", sentence) else before[-40:]
    plain = re.sub(r"\S+@\S+|https?:\S+", " ", after)
    if any(_rx(k).search(x) for k in ("about_goods", "about_other") for x in (before, plain)):
        return False
    return True if _rx("about_before").search(before) and _rx("about_data").search(before) else None


def _is_contact(route: str) -> bool:
    """An address or a number, or a page to write on. Not a mailbox for orders, jobs or sales."""
    if "@" in route and "://" not in route:
        return not _rx("other_mailbox").search(route)
    return bool(re.fullmatch(r"\+?[\d -]+", route) or _rx("contact_page").search(route))


def links_of(page_url: str, pages) -> list[dict]:
    """The links of an inspected page, with full addresses."""
    page = next((p for p in pages if p.get("url") == page_url), {})
    found = page.get("links") if isinstance(page.get("links"), list) else []
    return [{"text": l.get("text"), "href": urljoin(page_url, str(l.get("href") or ""))} for l in found]


# ---------------------------------------------------------------- how fast
def reply_days(text: str, about) -> list[float]:
    """The reply times stated near a phrase, in days: "within 30 days", "one month", "72 hours"."""
    lines, out = sentences(text), []
    near = {j for i, s in enumerate(lines) if match(s, about) for j in range(i - 1, i + 4)}
    amount = rf"(\d{{1,4}}|{'|'.join(NUMBERS)})(?:\s*\([\w-]+\))?"
    for i in sorted(near & set(range(len(lines)))):
        if not _rx("reply").search(lines[i]):
            continue
        unit_names = "|".join(UNIT_DAYS)
        said = re.findall(rf"\b{amount}[\s-]*((?:working|business|calendar) )?({unit_names})", lines[i], re.I)
        for n, kind, unit in said:
            days = (int(n) if n.isdigit() else NUMBERS[n.lower()]) * UNIT_DAYS[unit.lower()]
            weeks = 7 / 5 if kind.lower().strip() in ("working", "business") and UNIT_DAYS[unit.lower()] == 1 else 1
            out.append(round(days * weeks, 2))  # 90 working days are 126 days
    return out
