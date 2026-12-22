"""A website that could not be opened always says what happened, the likely reason and what to do."""

import pytest

from dpdp_guard import whyfailed


@pytest.mark.parametrize(
    "start,what",
    [
        ({"error_kind": "network", "error_code": "ERR_HTTP2_PROTOCOL_ERROR"}, "closed the connection"),
        ({"error_kind": "network", "error_code": "ERR_CONNECTION_RESET"}, "closed the connection"),
        ({"error_kind": "network", "error_code": "ERR_SOCKET_NOT_CONNECTED"}, "closed the connection"),
        ({"error_kind": "network", "error_code": "ERR_CONNECTION_REFUSED"}, "refused the connection"),
        ({"error_kind": "network", "error_code": "ERR_TUNNEL_CONNECTION_FAILED"}, "proxy"),
        ({"error_kind": "network", "error_code": "ERR_INTERNET_DISCONNECTED"}, "not connected to the internet"),
        ({"error_kind": "dns", "error_code": "ERR_NAME_NOT_RESOLVED"}, "No website was found"),
        ({"error_kind": "timeout"}, "did not answer in time"),
        ({"error_kind": "tls", "error_code": "ERR_CERT_DATE_INVALID"}, "certificate"),
        ({"error_kind": "http_error", "status": 403}, "refused to show"),
        ({"error_kind": "http_error", "status": 429}, "too many visits"),
        ({"error_kind": "http_error", "status": 503}, "error of its own"),
        ({"error_kind": "http_error", "status": 404}, "no page at this address"),
        ({"error_kind": "challenge", "status": 200}, "are you human"),
        ({"error_kind": "network"}, "could not be opened"),
        ({"error_kind": "network", "error_code": "ERR_SOMETHING_NEW"}, "could not be opened"),
    ],
)
def test_every_failure_has_a_reason_and_a_next_step(start, what):
    x = whyfailed.explain({"ok": False, **start})
    assert what in x["what"] and x["why"] and x["do"]


def test_an_open_page_needs_no_reason():
    assert whyfailed.explain({"ok": True}) is None and whyfailed.explain({}) is None


def test_only_the_code_is_kept_never_the_address():
    msg = "Page.goto: net::ERR_CONNECTION_RESET at https://shop.example/?token=abc"
    assert whyfailed.code_of(msg) == "ERR_CONNECTION_RESET" and whyfailed.code_of("Timeout 20000ms") == ""
    assert whyfailed.happened("network", "ERR_CONNECTION_RESET").endswith("(ERR_CONNECTION_RESET)")
