"""Pages left out by the time limit: partial only when a kind of key page was never read."""

import pytest

from dpdp_guard.scanners.website import _key_page, _too_busy, run_state


def page(path, text="", ok=True, **more):
    return {"ok": ok, "path": path, "link_text": text, "error_kind": None, "status": 200, "kind": "link", **more}


def obs(*pages, **scope):
    return {"start": {"ok": True}, "pages": [page("/"), *pages], "scope": {"failed": 0, **scope}, "journeys": {}}


def test_ordinary_pages_left_out_do_not_take_the_result_away():
    assert run_state(obs(page("/privacy-policy"), time_cut=43)) == ("Completed", "")


def test_a_key_page_that_was_never_read_makes_the_run_partial():
    state, why = run_state(obs(time_cut=2, time_cut_key=["privacy notice", "contact"]))
    assert state == "Partial" and "privacy notice, contact" in why


def test_another_page_of_the_same_kind_is_enough():
    seen = obs(page("/contact"), page("/privacy"), time_cut=3, time_cut_key=["contact", "privacy notice"])
    assert run_state(seen)[0] == "Completed"
    unread = obs(page("/contact", ok=False, error_kind="http_error", status=404), time_cut=1, time_cut_key=["contact"])
    assert run_state(unread)[0] == "Partial"  # it was asked for, but never read


def test_a_cookie_test_cut_short_is_still_partial():
    o = obs(time_cut=1)
    o["journeys"] = {"reject": {"state": "not_run", "reason": "Time budget reached"}}
    assert run_state(o)[0] == "Partial"


@pytest.mark.parametrize(
    "text, kind", [("Privacy Policy /p", "privacy notice"), ("/contact-us", "contact"), ("/blog", "")]
)
def test_key_pages_are_recognised(text, kind):
    assert _key_page(text) == kind


def test_only_failures_that_speed_can_cause_are_asked_for_again():
    assert all(_too_busy(page("/", ok=False, status=s)) for s in (403, 429, 500, 502, 503, 504))
    assert _too_busy(page("/", ok=False, error_kind="timeout"))
    assert not _too_busy(page("/", ok=False, status=404, error_kind="http_error")) and not _too_busy(page("/"))


def down(path, text="", status=500):
    return page(
        path, text, ok=False, error_kind="http_error", status=status, error="the website had an error of its own"
    )


def test_a_website_that_mostly_did_not_answer_is_not_judged():
    good = [page(f"/a/{i}") for i in range(6)]
    assert run_state(obs(*good, down("/b/1"), down("/b/2")))[0] == "Completed"
    state, why = run_state(obs(*good, down("/b/1"), down("/b/2"), down("/b/3")))
    assert state == "Partial" and "3 of 10 pages did not open" in why
    assert run_state(obs(*good, *(down(f"/b/{i}", status=404) for i in range(5))))[0] == "Completed"  # broken links


def test_a_key_page_that_did_not_open_is_named_once():
    state, why = run_state(obs(down("/privacy", "Privacy policy"), down("/privacy-choices", "Privacy choices")))
    assert state == "Partial" and why.count("Privacy notice page") == 1
    assert run_state(obs(page("/privacy", "Privacy policy"), down("/privacy-old", "Privacy archive")))[0] == "Completed"


@pytest.mark.parametrize(
    "name, state", [("reject", "Partial"), ("before_choice", "Partial"), ("preferences", "Completed")]
)
def test_only_the_main_cookie_tests_hold_the_result_back(name, state):
    o = obs()
    o["journeys"] = {name: {"state": "error", "reason": "it closed the connection"}}
    assert run_state(o)[0] == state


def test_a_page_that_did_not_open_is_shown_and_closes_no_gap():
    from dpdp_guard import findings, record

    rep = {"website": {"observations": {"pages": [page("/"), down("/offers")], "scope": {}}}}
    assert findings._unread(rep) == ["1 page that did not open: /offers"]
    assert record._lost(rep) and not record._lost({"website": {"observations": {"pages": [down("/x", status=404)]}}})
