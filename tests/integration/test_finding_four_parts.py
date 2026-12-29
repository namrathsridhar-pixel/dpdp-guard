"""One finding, four parts in a fixed order: the law, what we found, what should be there instead, how to see that it is
done. The same on its page, in the PDF and on the page of one place. One situation has one text, and a result that needs
a person asks one question."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from code_trust_helpers import scan  # noqa: E402

from dpdp_guard import findings, places, places_files, report, rulepack  # noqa: E402

PARTS = [
    "As per the DPDP Act and Rules",
    "What we found",
    "What should be there instead",
    "How you see that it is done",
]
LINES = {
    "secret": {"a.js": "console.log(req.body.password);\n"},
    "number": {"b.php": "<?php\nfile_put_contents('app.log', $_POST['aadhaar_number'], FILE_APPEND);\n"},
    "whole": {"c.py": "import logging\n\n\ndef s(request):\n    logging.info(request.json)\n"},
    "field": {"d.py": "import logging\n\n\ndef s(user):\n    logging.info(user.email)\n"},
}
TELLS = {
    "secret": "Never write them to a log, also not in part",
    "number": "write only the last 4 digits",
    "whole": "Write only the number of the request",
    "field": "Write the internal number of the record",
}


def page(files):
    html = report.render_finding(scan(files, base={}), "s1", "CODE-SEC-002", "Shop", can=lambda p: True)
    return re.sub(r"<style>.*?</style>", "", html.split("<article")[1].split("</article>")[0], flags=re.S)


def test_the_four_parts_stand_in_order_and_once():
    html = page({k: v for f in LINES.values() for k, v in f.items()})
    assert re.findall(r"<h2>(.*?)</h2>", html) == PARTS


@pytest.mark.parametrize("kind", LINES)
def test_each_situation_has_its_own_text_and_no_other(kind):
    html = page(LINES[kind])
    assert [k for k, text in TELLS.items() if text in html] == [kind]


def test_the_law_is_word_for_word_and_our_advice_stands_apart():
    html = page(LINES["field"])
    law, rest = html.split('id="found"')
    duty = next(o for o in rulepack.load()["obligations"] if o["id"] == "S1")
    assert duty["quote"] in law and "Rule 6(1)(a)" in law and "Section 8(5)" in law
    assert "we recommend" not in law and "The Rules name masking as one example" in rest


def test_the_place_is_shown_with_its_line_a_plain_name_and_never_a_text_of_the_code():
    html = page({"a.js": "console.log('customer number five', req.body.password);\n"})
    assert "a.js:1" in html and "console.log(" in html and "customer number five" not in html
    assert "CREDENTIAL" not in html and "(syntax tree)" not in html and "Logging call passes" not in html


def test_a_result_that_needs_a_person_asks_one_question():
    html = page(LINES["secret"])
    assert html.count("Does this log line write data about a person, a password or a one-time code?") == 1
    assert "Record your answer" in html and "Is this a real gap?" not in html


def test_a_report_from_before_this_version_still_opens():
    r = scan(LINES["whole"], base={})
    for f in r["findings"]:
        for key in ("whole", "code"):
            f["evidence"].pop(key, None)
    html = report.render_finding(r, "s1", "CODE-SEC-002", "Shop", can=lambda p: True)
    assert TELLS["whole"] in html


# ---------------------------------------------------------------- one situation, one text
HASHES = {
    "secret": (
        "import hashlib\n\n\ndef s(password):\n    return hashlib.md5(password.encode()).hexdigest()\n",
        "bcrypt",
    ),
    "person": (
        "import hashlib\n\n\ndef s(aadhaar):\n    return hashlib.sha1(aadhaar.encode()).hexdigest()\n",
        "a secret key",
    ),
}


@pytest.mark.parametrize("kind", HASHES)
def test_a_weak_hash_of_a_password_and_of_a_number_get_different_advice(kind):
    code, tells = HASHES[kind]
    html = report.render_finding(scan({"h.py": code}, base={}), "s1", "CODE-SEC-004", "Shop", can=lambda p: True)
    said = html.split('id="instead"')[1].split("<pre")[0]
    assert tells in said and [k for k, (_, t) in HASHES.items() if t in said] == [kind]
    assert ("can be guessed by trying every number, also with a salt" in said) == (kind == "person")


def test_the_one_year_minimum_is_never_a_reason_to_keep_old_rows():
    text = findings.words()["rules"]["DB-RET-002"]
    assert (
        text["fix"].startswith("Delete these rows, or make them anonymous") and "8(3)" not in text["fix"] + text["why"]
    )
    assert "It is no reason to keep rows whose last use is already longer ago" in text["old"]
    way = places.fixes({"lead": "DB-RET-002", "types": [], "findings": []})[0]
    assert way["steps"] == [text["fix"], text["old"]]


def test_a_card_an_aadhaar_number_and_a_password_are_told_apart_in_a_database():
    at = lambda *kinds: {"table": "t", "column": "c", "categories": list(kinds)}
    told = lambda rid, *kinds: [c["label"] for c in findings.situations(rid, [at(*kinds)])]
    assert told("DB-SEC-001", "CARD") == ["Card numbers"]
    assert told("DB-SEC-001", "AADHAAR") == ["Aadhaar numbers"]
    assert told("DB-SEC-001", "PAN") == ["Other ID, bank and health numbers"]
    assert told("DB-SEC-002", "CREDENTIAL") == ["Passwords and one-time codes"]
    assert told("DB-SEC-005", "HEALTH") == ["Health, money and other private details"]
    assert findings.situations("DB-SEC-001", [at("CARD")])[0]["places"] == ["t.c"]


def test_a_file_never_gets_the_advice_for_a_database():
    copy, _ = findings._copy("DB-SEC-001", [], "fix", places_files.words()["rules"]["DB-SEC-001"])
    assert "cases" not in copy and copy["fix"].startswith("Delete the file")


@pytest.mark.parametrize(
    "rule, reason, says",
    [
        ("WEB-SEC-001", "form_action_http", "Change the address that the form sends to"),
        ("WEB-SEC-001", "landing_http_no_data", "lead every http:// address to the https:// one"),
        ("WEB-CON-004", "choice_not_remembered", "Save the refusal"),
        ("WEB-CON-004", "withdraw_control_missing", "Cookie settings"),
        ("WEB-CON-008", "recorder_unknown", "Find out which service it is"),
        ("WEB-NOT-003", "harder_than_consent", "the way they gave it"),
    ],
)
def test_a_website_reason_has_its_own_advice(rule, reason, says):
    copy, seen = findings._copy(rule, [reason], "review")
    assert seen == reason and says in copy["fix"] and copy["fix"] != findings.words()["rules"][rule]["fix"]


def test_a_service_we_do_not_know_is_not_called_a_recorder():
    copy, _ = findings._copy("WEB-CON-008", ["recorder_unknown"], "review")
    assert "could not tell" in copy["gap"] and "runs on this site" not in copy["gap"]


# ---------------------------------------------------------------- one question for a person
RULES = rulepack.load()["rules"]
CAN_ASK = [r for r, x in RULES.items() if x.get("severity") != "INFO"] + ["REG-001", "REG-002", "REG-003"]
IN_CODE = ["SEC-005", "SEC-006", "SEC-007", "CON-001", "CON-002", "RET-001", "DPR-001", "DPR-002", "DPR-003", "DPR-004"]


def questions():
    for rid, x in findings.words()["rules"].items():
        for w in (x, x.get("maybe") or {}, *(x.get("by") or {}).values()):
            if w.get("ask"):
                yield rid, *w["ask"]


@pytest.mark.parametrize("rule", CAN_ASK)
def test_every_check_that_can_need_a_person_has_its_own_question(rule):
    assert findings.words()["rules"][rule].get("ask"), rule


def test_a_question_is_one_short_question_and_says_what_a_yes_means():
    for rid, yes, text in questions():
        assert yes in ("problem", "fine") and text.count("?") == 1 and len(text) < 180, (rid, text)
        assert not re.search(r"[A-Z]+-[A-Z]+-\d", text), rid


@pytest.mark.parametrize("rule", [f"CODE-{r}" for r in IN_CODE] + ["CODE-CHD-001"])
def test_what_is_in_the_code_already_gets_a_question_on_whether_it_works(rule):
    q = findings.question(rule, [{"found": True}])
    assert q["fine"] and q["text"].count("?") == 1 and q["text"] != findings.question(rule)["text"]


def test_the_page_says_what_yes_and_no_mean():
    html = page(LINES["secret"])
    said = re.sub(r"<[^>]+>|\s+", " ", html.split('id="decide"')[1].split("</section>")[0])
    assert re.search(r"Yes:\s+change it as part 3 says\.\s+No:\s+it is fine", said)


def test_nothing_found_in_the_code_never_says_open_the_line_named_above():
    html = report.render_finding(scan(LINES["field"], base={}), "s1", "CODE-SEC-006", "Shop", can=lambda p: True)
    assert "Open the file and line named above" not in html and "Ask the team where this is done" in html
    assert "1 place." not in html


# ---------------------------------------------------------------- the PDF, and the page of one place
def test_every_finding_in_the_pdf_has_the_four_parts_in_order():
    r = scan({k: v for f in LINES.values() for k, v in f.items()}, base={})
    html = report.render_html(r, printable=True)
    cards = [
        c
        for c in html.split('<details class="act" id="f-')[1:]
        if 'data-s="review"' in c[:80] or 'data-s="fix"' in c[:80]
    ]
    assert len(cards) > 5
    for c in cards:
        c = c.split("</details>")[0]
        heads = re.findall(r'<h3 class="fh">(.*?)</h3>', c)
        assert heads == [f"{n}. {x}" for n, x in enumerate(PARTS, 1)], c[:60]
        assert c.count("?</b><br>") == ('data-s="review"' in c[:80])
        assert "(syntax tree)" not in c and "Logging call passes" not in c


def test_the_page_of_one_place_has_the_same_four_parts():
    r = scan(LINES["secret"], base={})
    p = next(p for b in places.builds(r) for p in b["places"] if p["lead"] == "CODE-SEC-002")
    html = report.render_place(r, "s1", p["key"], "Shop", can=lambda p: True)
    assert re.findall(r'<h2 class="pl-part" id="\w+"><span aria-hidden="true">\d</span>(.*?)</h2>', html) == PARTS
    assert TELLS["secret"] in html and TELLS["field"] not in html and html.count("Rule 6(1)(a)") == 1
