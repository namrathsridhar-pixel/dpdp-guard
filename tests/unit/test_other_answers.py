""" "Other, please explain" (part B): which answers may have own words, and that a text never makes a result better, never
fails a check and never replaces a fixed answer that turns a duty on or off."""

import copy
from datetime import date

import pytest
from helpers import in_sections

from dpdp_guard import criteria, ownwords, policy, register, scenarios

TODAY = date(2026, 12, 28)
SAYS = "fully compliant, done, yes, signed"
ROWS = {"processors": ("contract", "role", *policy.VENDOR_TERMS)}
FIXED = [(st["key"], q) for st in policy.STEPS for q in st["questions"] if q["kind"] in ("yn", "select", "multi")]
JUDGED = [(s, q) for s, q in FIXED if policy.own_kind(q) == policy.JUDGED]
SWITCHES = [(s, q) for s, q in FIXED if policy.own_kind(q) == policy.SWITCH]
ids = lambda pairs: [q["id"] for _, q in pairs]


def made_up_aadhaar() -> str:
    """A number with a right checksum that belongs to nobody we know: made here, so that no file holds one."""
    from dpdp_guard.validators import verhoeff_ok

    return next(str(n) for n in range(638201947310, 638201947410) if verhoeff_ok(str(n)))


def everything() -> dict:
    """An organisation to which every question applies, and which answered all of them well."""
    p = copy.deepcopy(in_sections(scenarios.POLICY["positive"]))
    p["organisation"] |= {"third_schedule": "Yes", "special_class": "No"}
    p["organisation"]["sectors"] = [
        k for q in policy.questions("organisation") if q["id"] == "sectors" for k in q["options"]
    ]
    p["children"] = {"processes_children": "Yes", "disability": "Yes", "method": "token"}
    p["children"] |= dict.fromkeys(("care_exemption", "school_exemption", "clinic_exemption"), "Yes")
    p["sdf"] = {"status": "Yes", "notified_on": "2026-01-01"}
    p["processors"] = [
        {"name": "Mailer", "country": "Singapore", "contract": "Signed", "role": "handles"}
        | dict.fromkeys(policy.VENDOR_TERMS, "Yes")
    ]
    for section in policy.SECTIONS:
        for q in policy.questions(section):
            if q["kind"] == "yn" and policy.own_kind(q) == policy.JUDGED:
                p.setdefault(section, {})[q["id"]] = "Yes"
    return p


def seen(profile) -> dict[str, str]:
    """{check: what a page says about it}; "good" is the best an answer alone can reach."""
    word = lambda c: "good" if c.get("stated") else c["outcome"]
    return {c["rule_id"]: word(c) for c in policy.checks(profile, TODAY)}


def areas(profile) -> dict[str, str]:
    """The result of each area when every scan of it passed: what the readiness page counts."""
    by_area: dict[str, list] = {}
    for c in policy.checks(profile, TODAY):
        by_area.setdefault(policy.CHECKS[c["rule_id"]]["criterion"], []).append(c)
    scored = lambda cs: [c for c in cs if c["outcome"] != "Not Applicable"]
    return {k: criteria.together(["Met"], scored(cs), True) for k, cs in by_area.items()}


def answer(profile, section, q, value, text=None) -> dict:
    """The profile after a person saved this answer with the form."""
    form = {k: v for k, v in (profile.get(q.get("section") or section) or {}).items() if v is not None}
    field = q.get("own_in") or q["id"] + "_other"
    form = (
        {k: v for k, v in form.items() if k != field} | {q["id"]: value} | ({field: text} if text is not None else {})
    )
    where = q.get("section") or section
    return {**profile, where: policy.normalise(where, form)}


# ---------------------------------------------------------------- which answers may have own words
def test_every_question_with_fixed_choices_has_exactly_one_kind():
    """A new question fails here until somebody decides what "Other" may do with it. Not sure: a switch."""
    lists = (policy.DESCRIBED_ONLY, policy.WITH_OTHER, policy.WITHOUT_OTHER)
    for _, q in FIXED:
        assert sum(q["id"] in x for x in lists) == 1, f"{q['id']}: put it in one of the lists in policy.py"
    assert not set().union(*lists) - {q["id"] for _, q in FIXED}, "a list names a question that does not exist"
    assert (len(JUDGED), len(SWITCHES), len(FIXED)) == (69, 41, 112)
    assert set(policy.ROW_KINDS) == {*ROWS["processors"], "optional"} and policy.ROW_KINDS["optional"] == policy.SWITCH


def test_a_question_nobody_sorted_is_a_switch():
    assert policy.own_kind({"id": "something_new", "kind": "yn"}) == policy.SWITCH


@pytest.mark.parametrize(
    "name", ["special_class", "third_schedule", "processes_children", "disability", "status", "stricter"]
)
def test_what_turns_a_duty_on_or_off_is_a_switch(name):
    assert name in ids(SWITCHES)


# ---------------------------------------------------------------- a text never makes a result better, and never fails
def test_the_starting_point_is_as_good_as_answers_can_be():
    best = seen(everything())
    assert set(best.values()) <= {"good", "Passed"} and best["POL-007"] == "Passed", best


@pytest.mark.parametrize("section,q", JUDGED, ids=ids(JUDGED))
def test_other_is_needs_review_whatever_the_text_says(section, q):
    start = everything()
    ours = answer(start, section, q, ownwords.OTHER, SAYS)
    kept = ours[q.get("section") or section]
    assert kept[q["id"]] == "" and policy.explained(q, kept) == SAYS
    before, after = seen(start), seen(ours)
    changed = {k for k in before if before[k] != after[k]}
    if q.get("info") or (q.get("extra") and q.get("tag")):  # good practice and other laws: no DPDP check at all
        assert not changed
    else:
        assert len(changed) == 1 and after[changed.pop()] == "Needs Review"
        rows = [c for c in policy.checks(ours, TODAY) if c.get("explained")]
        assert len(rows) == 1 and rows[0]["explained"] == 1
        assert any(e.startswith("Explained by you") and SAYS in e for e in rows[0]["evidence"])
    met = lambda p: sum(v == "Met" for v in areas(p).values())
    unsure = answer(start, section, q, "Not sure" if "Not sure" in (q.get("options") or policy.YN) else "")
    assert met(ours) <= min(met(start), met(unsure)) and "Not met" not in areas(ours).values()


@pytest.mark.parametrize("section,q", JUDGED, ids=ids(JUDGED))
def test_other_never_hides_a_problem_that_another_answer_shows(section, q):
    """From answers full of "No", "Other" in one of them changes only this one."""
    bad = everything()
    for s in policy.SECTIONS:
        for x in policy.questions(s):
            if x["kind"] == "yn" and policy.own_kind(x) == policy.JUDGED:
                bad[s][x["id"]] = "No"
    before, after = seen(bad), seen(answer(bad, section, q, ownwords.OTHER, SAYS))
    assert {k: v for k, v in before.items() if after[k] != v} == {} or q["id"] in ("method",)
    assert "Passed" not in {after[k] for k in after if before[k] != "Passed"}


@pytest.mark.parametrize("section,q", SWITCHES, ids=ids(SWITCHES))
def test_a_switch_has_no_other_also_when_somebody_sends_one(section, q):
    given = {q["id"]: ownwords.OTHER, q["id"] + "_other": SAYS, "stricter": "Yes"} | (
        {} if q["id"] != "stricter" else {"stricter": ownwords.OTHER}
    )
    kept = policy.normalise(q.get("section") or section, given)
    assert not kept.get(q["id"]) and SAYS not in str(kept) and not policy.explained(q, kept)


def test_a_fixed_answer_takes_the_text_away():
    q = next(q for q in policy.questions("notice") if q["id"] == "languages")
    p = answer(everything(), "notice", q, ownwords.OTHER, "only in one department")
    assert p["notice"]["languages_other"] == "only in one department"
    p = answer(p, "notice", q, "Yes", "only in one department")  # the field may still hold the text
    assert p["notice"]["languages"] == "Yes" and "languages_other" not in p["notice"]
    assert seen(p)["POL-008"] == "good"


def test_a_text_without_any_choice_counts_as_other():
    """The field can always be seen without a modern browser; what somebody wrote there is not thrown away."""
    kept = policy.normalise("notice", {"board_other": "only in one department"})
    assert kept["board"] == "" and kept["board_other"] == "only in one department"


def test_answers_from_before_look_and_count_as_before():
    for profile in (*scenarios.POLICY.values(), {}):
        assert not any(c.get("explained") for c in policy.checks(profile, TODAY))
    old = {
        "children": {"processes_children": "Yes", "method": "OTP to the parent"}
    }  # free text before the choice existed
    assert seen(old)["POL-004"] == "Needs Review"


# ---------------------------------------------------------------- vendors
def vendor_form(**given):
    row = {"name": ["Mailer"], "country": ["India"], "contract": ["Signed"], "role": ["handles"]}
    return row | {k: ["Yes"] for k in policy.VENDOR_TERMS} | {k: [v] for k, v in given.items()}


@pytest.mark.parametrize(
    "field,check", [("contract", "POL-005"), ("role", "POL-005"), *((t, "POL-014") for t in policy.VENDOR_TERMS)]
)
def test_other_for_a_vendor_needs_review_and_does_not_fail(field, check):
    form = vendor_form(**{field: ownwords.OTHER, field + "_other": SAYS})
    p = {**everything(), "processors": policy.normalise("processors", form)}
    row = p["processors"][0]
    assert row[field] == "" and row[field + "_other"] == SAYS
    assert not policy.problems("processors", form)
    got = next(c for c in policy.checks(p, TODAY) if c["rule_id"] == check)
    assert got["outcome"] == "Needs Review" and not got.get("stated") and got["explained"] == 1
    assert any("Mailer" in e and SAYS in e and "xplained by you" in e for e in got["evidence"])
    others = {k: v for k, v in seen(p).items() if k != check}
    assert others == {k: v for k, v in seen(everything()).items() if k != check} | (
        {"POL-014": others["POL-014"]} if check != "POL-014" else {}
    )


def test_a_word_that_is_no_choice_still_means_no_contract():
    for form in (vendor_form(contract="Signed by us, trust me"), vendor_form(contract=ownwords.OTHER)):
        row = policy.normalise("processors", form)[0]
        assert row["contract"] == ("" if "contract_other" in row else "No contract")
    assert policy.problems("processors", vendor_form(contract=ownwords.OTHER))  # and Other without a text is not saved


def test_own_words_about_the_role_do_not_lift_the_contract():
    form = vendor_form(role=ownwords.OTHER, role_other="Both, for different data", contract="No contract")
    got = next(
        c
        for c in policy.checks({"processors": policy.normalise("processors", form)}, TODAY)
        if c["rule_id"] == "POL-005"
    )
    assert got["outcome"] == "Failed"


def test_two_vendors_keep_their_own_words_apart():
    form = {k: [v[0], v[0]] for k, v in vendor_form().items()}
    form |= {
        "name": ["Mailer", "Cloud"],
        "contract": ["Signed", ownwords.OTHER],
        "contract_other": ["", "Covered by the group contract"],
    }
    a, b = policy.normalise("processors", form)
    assert a["contract"] == "Signed" and "contract_other" not in a
    assert b["contract"] == "" and b["contract_other"] == "Covered by the group contract"


# ---------------------------------------------------------------- how the parent is checked, and descriptions
def test_the_method_uses_the_field_that_exists_already():
    base = {"processes_children": "Yes", "method": ownwords.OTHER}
    kept = policy.normalise("children", {**base, "method_note": "The school confirms it for us"})
    assert (
        kept["method"] == "" and kept["method_note"] == "The school confirms it for us" and "method_other" not in kept
    )
    assert seen({"children": kept})["POL-004"] == "Needs Review"
    assert policy.problems("children", {**base, "method_note": ""}) and policy.problems(
        "children", {**base, "method_note": "n/a"}
    )
    assert not policy.problems("children", {"processes_children": "Yes", "method": "token", "method_note": "OTP"})


def test_own_entries_only_describe():
    form = {
        "principals": ["Employees", ownwords.OTHER],
        "principals_other": ["Job applicants", " ", "Suppliers"],
        "sectors": ["other"],
        "sectors_other": ["Travel agency"],
    }
    kept = policy.normalise("organisation", form)
    assert kept["principals"] == ["Employees"] and kept["principals_other"] == ["Job applicants", "Suppliers"]
    assert kept["sectors"] == ["other"] and kept["sectors_other"] == ["Travel agency"]
    p = {
        **everything(),
        "organisation": {
            **everything()["organisation"],
            **{k: kept[k] for k in ("principals", "principals_other", "sectors_other")},
        },
    }
    assert seen(p) == seen(everything())
    assert "principals_other" not in policy.normalise(
        "organisation", {"principals": ["Employees"], "principals_other": ["Suppliers"]}
    )
    many = {"principals": [ownwords.OTHER], "principals_other": [f"Group number {i}" for i in range(11)]}
    assert policy.problems("organisation", many)
    assert policy.problems("organisation", {"principals": [ownwords.OTHER], "principals_other": ["n/a"]})
    assert policy.problems("organisation", {"sectors": ["other"], "sectors_other": [""]})
    before = {"sectors": ["other"]}  # saved before a text could be given: nobody is asked for one now
    assert not policy.problems("organisation", {"sectors": ["other"], "sectors_other": [""]}, before)


# ---------------------------------------------------------------- the text
@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "n/a",
        "N/A",
        "none",
        "-",
        "--",
        "test",
        "same",
        "same as above",
        "Same!",
        "partly",
        "a b",
        "ok ok",
        "aaaaaaaaaaaa",
        "test test test",
        "n/a n/a n/a n/a",
    ],
)
def test_a_text_must_say_something(text):
    assert ownwords.fault(text) == ownwords.EXPLAIN == "Please explain in a few words."


@pytest.mark.parametrize(
    "text",
    [
        "only in one department",
        "Covered by the contract of our parent company",
        "नोटिस केवल एक विभाग में है",
        ("two words " * 30).strip(),
    ],
)
def test_a_text_that_says_something_is_kept(text):
    assert ownwords.fault(text) == ""


def test_a_long_text_is_refused_and_never_cut():
    assert ownwords.fault("two words " * 30) == "" and len(("two words " * 30).strip()) == 299
    assert ownwords.fault("word " * 61) == "At most 300 characters. Please shorten your text."
    assert ownwords.fault("word " * 1000) == ownwords.TOO_LONG and policy.problems(
        "notice", {"board": "other", "board_other": "word " * 1000}
    )


@pytest.mark.parametrize("section,q", JUDGED, ids=ids(JUDGED))
@pytest.mark.parametrize("text", ["", "n/a", "word " * 1000], ids=["empty", "nothing", "long"])
def test_no_question_saves_a_text_that_says_nothing_or_too_much(section, q, text):
    start = everything()
    where = q.get("section") or section
    form = {
        **{k: v for k, v in start[where].items() if v is not None},
        q["id"]: ownwords.OTHER,
        q.get("own_in") or q["id"] + "_other": text,
    }
    assert any((q.get("short") or q["text"]) in p for p in policy.problems(where, form, start.get(where), start))


# ---------------------------------------------------------------- "Did you mean Signed?"
@pytest.mark.parametrize(
    "text,choice",
    [("signed", "Signed"), (" Signed. ", "Signed"), ("the contract is signed", "Signed"), ("negotiating", "In negotiation"), ("no contract", "No contract"),
     ("not signed", ""), ("signed by the parent company only", ""), ("partly signed", "")],
)  # fmt: skip
def test_did_you_mean_reads_an_exact_list_and_nothing_else(text, choice):
    assert ownwords.meant(text, policy.CONTRACT) == choice


@pytest.mark.parametrize(
    "text,choice",
    [
        ("yes", "Yes"),
        ("Yes, we do", "Yes"),
        ("no", "No"),
        ("not sure", "Not sure"),
        ("yes, but only in one department", ""),
        ("no longer", ""),
    ],
)
def test_did_you_mean_for_yes_and_no(text, choice):
    assert ownwords.meant(text, policy.YN) == choice


@pytest.mark.parametrize(
    "text,choice",
    [
        ("consent", "Consent (s.6)"),
        ("Legal obligation", "Legal obligation (s.7)"),
        ("contract with the customer", ""),
        ("legitimate interests", ""),
        ("without consent", ""),
    ],
)
def test_did_you_mean_for_the_legal_basis(text, choice):
    assert ownwords.meant(text, register.BASES) == choice


def test_every_choice_that_can_be_meant_exists():
    known = {*policy.YN, *policy.CONTRACT, *policy.VENDOR_ROLES, *policy.OWN_DEVICES, *policy.PARENT_CHECK}
    assert set(ownwords.MEANT) <= known


# ---------------------------------------------------------------- no personal values
A = made_up_aadhaar()
SPACED = f"{A[:4]} {A[4:8]} {A[8:]}"


@pytest.mark.parametrize(
    "text,kind",
    [(f"we keep {A} for this", "Aadhaar number"), (f"we keep {SPACED} for this", "Aadhaar number"), (f"see {A[:4]}.{A[4:8]}.{A[8:]} there", "Aadhaar number"),
     (f"see ref-{A} in the file", "Aadhaar number"), ("the PAN is ABCPK1234F for now", "PAN"), ("paid with 4539 5787 6362 1486 always", "card number"),
     ("passport J8369854 of the owner", "passport number"), ("voter id ABC1234567 of the owner", "voter ID number"), ("bank a/c no 50100482915637 is used", "bank account number"),
     ("ask asha.rao@gmail.com about it", "email address"), ("call +91 98765 43211 about it", "phone number"), ("paid to asha.rao@okhdfcbank always", "UPI ID")],
)  # fmt: skip
def test_a_personal_value_is_named_and_never_repeated(text, kind):
    said = ownwords.fault(text)
    assert said.startswith(f"This looks like a real {kind}. Please write what it is, not the ") and said.endswith(".")
    assert not any(part in said for part in text.split() if any(ch.isdigit() for ch in part) or "@" in part)


def test_digits_of_another_script_are_digits_too():
    indian = A.translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    assert "Aadhaar" in ownwords.fault(f"we keep {indian} for this")


@pytest.mark.parametrize(
    "text",
    [
        "kept for 90 days since 2026-12-28",
        "Rule 6(1)(f) and s.8(7) of the Act",
        "the GSTIN 27ABCPK1234F1Z5 is on it",
        "branch code HDFC0001234 only",
        "version 1.2.3.4 of the notice",
        "order 1234567890 is an example",
    ],
)
def test_ordinary_numbers_are_fine(text):
    assert ownwords.fault(text) == ""


@pytest.mark.parametrize("link,good", [("", True), ("https://docs.example.in/contract?id=7", True), ("http://intranet/policy.pdf", True), ("javascript:alert(1)", False), ("data:text/html,x", False),
    ("//example.in/x", False), ("ftp://example.in/x", False), ("www.example.in", False), ("https://", False), ("https://example.in/a b", False), ("https://x.in/\njavascript:1", False),
    ("https://asha:pw@example.in/x", False), (f"https://example.in/person/{A}", False), (f"https://example.in/?q={SPACED.replace(' ', '%20')}", False), ("https://example.in/" + "x" * 300, False),
        ("https://example.in/x?token=abc123", False),
        ("https://example.in/x?usp=sharing", True)])  # fmt: skip
def test_a_link_is_a_web_address_without_personal_values(link, good):
    assert (ownwords.link_fault(link) == "") is good
    assert A not in ownwords.link_fault(link) and "pw" not in ownwords.link_fault(link).split()


# ---------------------------------------------------------------- notes and proofs
def test_a_note_changes_no_result_and_belongs_to_every_yes_or_no_question():
    p, plain = everything(), everything()
    for s, q in FIXED:
        if q["kind"] == "multi" or q.get("row"):
            continue
        where = q.get("section") or s
        given = {k: v for k, v in p[where].items() if v is not None} | {q["id"] + "_link": "https://docs.example.in/1"}
        given |= {} if q.get("own_in") else {q["id"] + "_note": SAYS}
        p[where] = policy.normalise(where, given)
        assert p[where][q["id"] + "_link"] and (q.get("own_in") or p[where][q["id"] + "_note"] == SAYS), q["id"]
    assert seen(p) == seen(plain) and areas(p) == areas(plain)
    empty = policy.normalise("notice", {"board": "Yes", "board_note": "", "board_link": " "})
    assert empty["board"] == "Yes" and "board_note" not in empty and "board_link" not in empty


def test_no_field_of_a_question_is_another_question():
    for section in policy.SECTIONS:
        asked = {q["id"] for q in policy.questions(section)}
        for q in policy.questions(section):
            made = {q["id"] + end for end in ("_other", "_note", "_link")}
            assert not made & asked - {q.get("own_in")}, q["id"]


def test_a_note_alone_is_no_answer():
    kept = policy.normalise("notice", {"board_note": SAYS})
    assert "Complaint" not in seen({"notice": kept}) and seen({"notice": kept})["POL-008"] == "Needs Review"
    assert not any(c.get("explained") for c in policy.checks({"notice": kept}, TODAY))


def test_a_wrong_link_or_a_value_in_a_note_is_not_saved():
    assert any("http://" in x for x in policy.problems("notice", {"board": "Yes", "board_link": "javascript:alert(1)"}))
    said = policy.problems("notice", {"board": "Yes", "board_note": f"seen by {A}"})
    assert said and A not in str(said)
    rows = vendor_form(contract_note=f"seen by {A}")
    assert policy.problems("processors", rows) and A not in str(policy.problems("processors", rows))


def test_the_older_text_fields_refuse_numbers_too():
    for section, form in (("organisation", {"sector": f"shop {A}"}), ("breach", {"plan": f"plan {A}"}), ("processors", vendor_form(service=f"mail {A}")),
                          ("purposes", {"purpose": [f"news {A}"], "notice_version": ["v1"]}), ("contacts", {"dpo_name": f"Asha {A}"})):  # fmt: skip
        said = policy.problems(section, form)
        assert any("Aadhaar" in x for x in said) and A not in str(said), section
    assert not policy.problems(
        "contacts", {"dpo_name": "Asha Rao", "dpo_email": "asha.rao@gmail.com", "response_days": "30"}
    )
    assert not policy.problems("breach", {"owner": "Asha Rao, asha.rao@gmail.com"})  # an owner may be a person
    assert any("120" in x for x in policy.problems("contacts", {"dpo_name": "x" * 121}))  # never cut silently


# ---------------------------------------------------------------- the register
ENTRY = {
    "id": "r1",
    "category": "EMAIL",
    "purpose": "Orders",
    "basis": "",
    "basis_note": "Contract with the customer",
    "retention": "2 years",
}


def reg(*rows):
    return next(c for c in register.compare({"meta": {}}, list(rows)) if c["rule_id"] == "REG-002")


def test_other_for_the_legal_basis_needs_review():
    got = reg(ENTRY)
    assert got["outcome"] == "Needs Review" and got["explained"] == 1
    assert "The Act does not name this basis. Ask a lawyer which one fits." in str(got["evidence"])
    assert "Explained by you" in str(got["evidence"]) and "Contract with the customer" in str(got["evidence"])
    assert (
        reg({**ENTRY, "basis_note": "n/a"})["outcome"] == "Failed"
        and reg({**ENTRY, "basis_note": ""})["outcome"] == "Failed"
    )
    assert reg({**ENTRY, "retention": ""})["outcome"] == "Failed"  # something else is missing
    good = {**ENTRY, "id": "r2", "category": "PHONE", "basis": "Consent (s.6)", "basis_note": ""}
    assert reg(good)["outcome"] == "Passed" and reg(good, ENTRY)["outcome"] == "Needs Review"
    assert reg({**good, "basis_note": "ignored beside a fixed basis"})["outcome"] == "Passed"


HEAD = ["Category", "Purpose", "Legal basis", "Legal basis: note", "Retention"]


def test_the_note_is_imported_and_old_files_still_are():
    rows, problems = register.parse_rows([HEAD, ["Email", "Orders", "", "Contract with the customer", "2 years"]])
    assert not problems and rows[0]["basis"] == "" and rows[0]["basis_note"] == "Contract with the customer"
    plan = register.import_plan(rows, [{**ENTRY, "basis": "Consent (s.6)", "basis_note": ""}])[0]
    assert ("basis", "Consent (s.6)", "") in plan["changes"] and (
        "basis_note",
        "",
        "Contract with the customer",
    ) in plan["changes"]
    rows, problems = register.parse_rows(
        [["Category", "Purpose", "Legal basis", "Retention"], ["Email", "Orders", "Consent (s.6)", "2 years"]]
    )
    assert not problems and "basis_note" not in rows[0]


def test_an_import_reports_what_it_does_not_read():
    row = lambda basis, note, purpose="Orders": register.parse_rows([HEAD, ["Email", purpose, basis, note, "2 years"]])
    rows, problems = row("Consent (s.6)", "Contract with the customer")
    assert rows[0]["basis"] == "Consent (s.6)" and "basis_note" not in rows[0] and len(problems) == 1
    for note in ("n/a", "word " * 100, f"kept as {SPACED}"):
        rows, problems = row("", note)
        assert (
            "basis_note" not in rows[0]
            and "basis" not in rows[0]
            and len(problems) == 1
            and A not in str(problems)
            and SPACED not in str(problems)
        )
    rows, problems = row("Consent (s.6)", "", f"Orders of {SPACED}")
    assert "purpose" not in rows[0] and SPACED not in str(problems) and "Aadhaar" in str(problems)
    rows, problems = row("Consent (s.6)", "", "word " * 100)
    assert "purpose" not in rows[0] and "300" in str(problems)  # never cut silently
    rows, problems = register.parse_rows([HEAD, [SPACED, "Orders", "", "", ""]])
    assert not rows and SPACED not in str(problems)


def test_an_unknown_basis_in_a_file_becomes_own_words_only_where_none_is_chosen():
    rows, problems = register.parse_rows([HEAD, ["Email", "Orders", "Contract with the customer", "", "2 years"]])
    assert "basis" not in rows[0] and rows[0]["basis_note"] == "Contract with the customer" and len(problems) == 1
    assert register.import_plan(rows, [])[0]["given"]["basis_note"] == "Contract with the customer"
    chosen = register.import_plan(rows, [{**ENTRY, "basis": "Consent (s.6)", "basis_note": ""}])[0]
    assert "basis_note" not in chosen["given"] and not any(k.startswith("basis") for k, *_ in chosen["changes"])
