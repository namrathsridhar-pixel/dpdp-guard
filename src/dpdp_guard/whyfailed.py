"""Why a website could not be opened, in plain words: what happened, the likely reason and what to do.

What happened is what the browser or the website reported. The likely reason is worded as likely, because a website does
not say why it closed a connection. The scanner always says who it is and never tries to get around a refusal."""

from __future__ import annotations

import re

TRY_AGAIN = "Open the address in your own browser on this computer. If it opens there, scan again in a few minutes."
OWN_SITE = (
    "If it is your website, ask the web team to allow the scanner, or scan a test copy that has no such protection."
)
OTHERS = "If it is someone else's website, respect the refusal. DPDP Guard does not try to get around it."
OFFICE = (
    "On an office network, a firewall, VPN or proxy may block it: try another network, or ask IT to allow this address."
)
REFUSES = (
    "Many large websites refuse automatic visitors to protect themselves. A firewall on your network can look the same."
)

# code reported by the browser -> (what happened, most likely why, what to do)
CODES = {
    "NAME_NOT_RESOLVED": (
        "No website was found at this address",
        "The address may be mistyped, or this computer cannot look up addresses right now.",
        ["Check the spelling, and try it with or without www.", OFFICE],
    ),
    "INTERNET_DISCONNECTED": (
        "This computer is not connected to the internet",
        "The connection was off when the scan started.",
        ["Connect to the internet and scan again."],
    ),
    "CONNECTION_REFUSED": (
        "The website refused the connection",
        "The website may be down, or nothing is running at this address.",
        ["Check the address, including any port number.", TRY_AGAIN],
    ),
    "CONNECTION_TIMED_OUT": (
        "The website did not answer in time",
        "It may be slow or down, or a firewall may be ignoring the request.",
        [TRY_AGAIN, OFFICE],
    ),
    "ADDRESS_UNREACHABLE": (
        "This computer could not reach the website",
        "The network has no route to it.",
        [TRY_AGAIN, OFFICE],
    ),
    "NETWORK_CHANGED": (
        "The internet connection changed during the scan",
        "This happens when Wi-Fi or a VPN switches on or off.",
        ["Scan again."],
    ),
    "TUNNEL_CONNECTION_FAILED": (
        "Your network's proxy did not let the scan reach this website",
        "An office proxy decides which addresses can be opened.",
        ["Ask IT to allow this address, or try another network."],
    ),
    "CLOSED": (
        "The website closed the connection without showing a page",
        REFUSES,
        [TRY_AGAIN, OWN_SITE, OTHERS, OFFICE],
    ),
}
SAME = {
    "ADDRESS_UNREACHABLE": ("ADDRESS_UNREACHABLE", "CONNECTION_FAILED", "NETWORK_ACCESS_DENIED"),
    "CONNECTION_TIMED_OUT": ("CONNECTION_TIMED_OUT", "TIMED_OUT"),
    "TUNNEL_CONNECTION_FAILED": ("TUNNEL_CONNECTION_FAILED", "PROXY_CONNECTION_FAILED"),
    "CLOSED": (
        "HTTP2_PROTOCOL_ERROR",
        "QUIC_PROTOCOL_ERROR",
        "CONNECTION_RESET",
        "CONNECTION_CLOSED",
        "CONNECTION_ABORTED",
        "SOCKET_NOT_CONNECTED",
        "EMPTY_RESPONSE",
    ),
}
KINDS = {
    "timeout": CODES["CONNECTION_TIMED_OUT"],
    "dns": CODES["NAME_NOT_RESOLVED"],
    "tls": (
        "The website's security certificate could not be accepted",
        "It may be expired, made for another address, or replaced by a security product on your network.",
        [
            "Open the address in your browser and look for a certificate warning.",
            "If it is your website, renew or correct the certificate.",
            OFFICE,
        ],
    ),
    "challenge": (
        "The website showed an “are you human?” or access-denied page",
        "It protects itself from automatic visitors, so the real page was never shown.",
        [OWN_SITE, OTHERS],
    ),
    "redirects": (
        "The website kept sending the browser from one address to another",
        "Its redirects may be set up in a loop.",
        ["Open it in your browser, copy the final address and scan that one."],
    ),
    "scope": (
        "The website sent the browser to a different website",
        "The address has moved, and the scan stays on the website you asked for.",
        ["Open it in your browser, copy the final address and scan that one."],
    ),
    "not_html": (
        "This address opens a file, not a web page",
        "The scan reads web pages.",
        ["Use the address of the home page."],
    ),
    "budget": (
        "The time limit ended before the page opened",
        "The website is very slow, or this computer is busy.",
        ["Scan again, or choose In-depth, which has more time."],
    ),
    "inspection": (
        "The page changed while it was being read",
        "It may move visitors to another page by itself.",
        ["Open it in your browser, copy the final address and scan that one."],
    ),
}
UNKNOWN = ("The website could not be opened", "The browser gave no clearer reason.", [TRY_AGAIN, OFFICE])


def code_of(message: str) -> str:
    """The browser's own error code in a message, or "". Never the rest of it: that can hold an address."""
    m = re.search(r"\bERR_[A-Z0-9_]{2,60}", message or "")
    return m.group(0) if m else ""


def _of(kind: str, code: str, status: int | None) -> tuple[str, str, list[str]]:
    if status and status >= 400:
        if status in (401, 403, 406, 429, 451):
            return (
                "The website said there were too many visits"
                if status == 429
                else "The website refused to show the page",
                "It limits how often one visitor may ask for a page." if status == 429 else REFUSES,
                [TRY_AGAIN, OWN_SITE, OTHERS],
            )
        if status in (404, 410):
            return "There is no page at this address", "The page was moved or removed.", ["Use the home page address."]
        if status >= 500:
            return (
                "The website had an error of its own",
                "It may be down or overloaded. Some websites also answer automatic visitors this way.",
                [TRY_AGAIN, OWN_SITE],
            )
        return "The website did not accept the request", "The address may be incomplete.", [TRY_AGAIN]
    short = code.removeprefix("ERR_")
    for name, (what, why, do) in CODES.items():
        if short in SAME.get(name, (name,)):
            return what, why, do
    return KINDS.get(kind, UNKNOWN)


def happened(kind: str, code: str = "", status: int | None = None) -> str:
    """One line for lists: what happened and the technical code."""
    tech = code or (f"HTTP {status}" if status else "")
    return _of(kind, code, status)[0] + (f" ({tech})" if tech else "")


def explain(start: dict) -> dict | None:
    """The box of a report whose website could not be opened. None when the start page opened."""
    if not start or start.get("ok"):
        return None
    kind, code, status = start.get("error_kind") or "", start.get("error_code") or "", start.get("status")
    if kind == "blocked":  # our own safety rule, already in plain words
        return {
            "what": start.get("error") or UNKNOWN[0],
            "why": "DPDP Guard opens public websites only.",
            "do": ["Use the public address of the website."],
            "code": "",
            "tries": 1,
        }
    what, why, do = _of(kind, code, status)
    return {
        "what": what,
        "why": why,
        "do": do,
        "code": code or (f"HTTP {status}" if status else ""),
        "tries": start.get("tries") or 1,
    }
