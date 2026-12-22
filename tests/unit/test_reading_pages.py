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
    assert all(_too_busy(page("/", ok=False, status=s)) for s in (403, 429, 503))
    assert _too_busy(page("/", ok=False, error_kind="timeout"))
    assert not _too_busy(page("/", ok=False, status=404, error_kind="http_error")) and not _too_busy(page("/"))
