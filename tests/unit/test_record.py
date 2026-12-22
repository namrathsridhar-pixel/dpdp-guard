"""The life of a gap (record.py): what opens it, what may close it, and what never does."""

import json

from dpdp_guard import record

DAY = 86400


def scan(n, state, mode="standard", run="complete", pack="1", short=False, rule="DB-SEC-001"):
    """An entry on day n. state None: the scan says nothing about the check."""
    results = (
        {}
        if state is None
        else {rule: {"s": state} | ({"v": "MAJOR", "n": 1, "w": ["t.c"]} if state in record.OPEN else {})}
    )
    return {
        "id": f"s{n}",
        "at": n * DAY,
        "mode": mode,
        "state": run,
        "short": short,
        "pack": pack,
        "results": results,
        "read": {},
    }


def lives(*scans):
    return [
        (g["status"], g["first"]["id"], g["last"]["id"], g.get("days"), g["times"]) for g in record.gaps(list(scans))
    ]


def test_a_gap_is_fixed_when_a_scan_as_deep_checks_it_again_and_it_passes():
    assert lives(scan(1, "fix"), scan(5, "fix"), scan(9, "pass")) == [("fixed", "s1", "s5", 8, 0)]
    assert lives(scan(1, "check"), scan(2, "pass", mode="deep")) == [("fixed", "s1", "s1", 1, 0)]


def test_a_lighter_partial_or_shortened_scan_never_closes_a_gap():
    for weak in (
        scan(9, "pass", mode="quick"),  # a quick scan reads less
        scan(9, "pass", run="partial"),
        scan(9, "pass", short=True),  # pages were left out by the time limit
        scan(9, "untested"),  # left out by the person, or could not run
        scan(9, None),
    ):
        assert lives(scan(1, "fix"), weak) == [("unchecked", "s1", "s1", None, 0)]
    assert lives(scan(1, "fix", mode="deep"), scan(2, "fix", mode="quick"), scan(3, "pass"))[0][0] == "unchecked"
    assert lives(scan(1, "fix"), scan(2, "untested"), scan(3, "fix")) == [("open", "s1", "s3", None, 0)]  # one gap


def test_a_gap_that_returns_is_a_new_line_that_says_so():
    seen = lives(scan(1, "fix"), scan(2, "pass"), scan(6, "fix"))
    assert seen == [("open", "s6", "s6", None, 1), ("fixed", "s1", "s1", 1, 0)]


def test_a_pass_after_our_own_check_changed_is_not_called_a_fix():
    assert lives(scan(1, "fix"), scan(2, "pass", pack="2"))[0][0] == "changed"
    assert lives(scan(1, "fix"), scan(2, "na"))[0][0] == "gone"  # for example the form was removed
    assert record.totals(record.gaps([scan(1, "fix"), scan(2, "pass", pack="2")]))["fixed"] == 0


def test_changes_say_what_was_new_and_fixed_at_each_scan():
    a, b, c = scan(1, "fix"), scan(2, "pass"), scan(3, "fix")
    b["results"]["DB-SEC-003"] = {"s": "check", "v": "MAJOR", "n": 1, "w": []}
    c["results"]["DB-SEC-003"] = {"s": "check", "v": "MAJOR", "n": 1, "w": []}
    seen = record.changes([a, b, c])
    assert seen["s1"]["first"] and not seen["s1"]["new"]  # nothing to compare the first scan with
    assert seen["s2"]["new"] == ["DB-SEC-003"] and seen["s2"]["fixed"] == ["DB-SEC-001"]
    assert seen["s3"]["new"] == seen["s3"]["back"] == ["DB-SEC-001"] and not seen["s3"]["fixed"]
    assert (seen["s2"]["fix"], seen["s2"]["check"], seen["s2"]["passed"]) == (0, 1, 1)


def test_first_seen_is_told_as_it_was_known_at_that_scan():
    history = [scan(1, "fix"), scan(4, "fix"), scan(5, "pass"), scan(9, "fix")]
    assert record.seen_since(history, "s4")["DB-SEC-001"] == {"at": DAY, "scans": 2, "back": False, "new": False}
    assert not record.seen_since(history, "s1")["DB-SEC-001"]["new"]  # nothing came before the first scan
    assert record.seen_since(history, "s9")["DB-SEC-001"]["back"] and record.seen_since(history, "s5") == {}
    assert record.seen_since(history, "unknown") == {}


def test_the_usual_time_to_fix_is_the_middle_one():
    fixed = lambda rule, days: [scan(0, "fix", rule=rule), scan(days, "pass", rule=rule)]
    every = [g for r, d in (("A", 2), ("B", 5), ("C", 400)) for g in record.gaps(fixed(r, d))]
    assert record.totals(every) == {"open": 0, "open_fix": 0, "fixed": 3, "back": 0, "days": 5}


def test_a_warning_sign_never_gets_the_words_of_a_clear_failure():
    assert record.gap_words("WEB-CON-001", "fix") == "Trackers load before people choose"
    assert record.gap_words("WEB-CON-001", "check") == "Something may load before people choose"


def test_the_file_keeps_names_that_look_like_formulas_as_text():
    g = record.gaps([scan(1, "fix")])[0] | {"source": '=HYPERLINK("http://x")'}
    assert "'=HYPERLINK" in record.gaps_csv([g])


def test_an_entry_holds_places_and_counts_never_a_value(tmp_path):
    from dpdp_guard import report, scenarios

    path = scenarios.write_database(tmp_path / "x.db", "negative")
    r = report.run_scan(db_url=f"sqlite:///{path}", mode="standard")
    e = record.entry(r)
    assert e["results"]["DB-SEC-001"]["s"] == "fix" and "payments.card_number" in str(e["results"])
    import sqlite3

    c = sqlite3.connect(path)
    values = [
        v for row in c.execute("SELECT aadhaar_number, mobile, full_name, email FROM learners LIMIT 300") for v in row
    ]
    c.close()
    text = json.dumps(e)
    assert not [v for v in values if v and str(v) in text] and len(text) < 8000
