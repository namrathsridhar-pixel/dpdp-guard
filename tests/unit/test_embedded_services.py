"""A video or a plugin of another company on a page. Found on real public websites; the addresses here are invented.

The player of YouTube calls the advertising server of Google by itself, and the plugin of Facebook comes from the same host as
its advertising pixel. The scan said "Google Ads" and "Meta Pixel" on sites that have neither, and the check failed."""

from urllib.parse import urlparse

import pytest

from dpdp_guard.scanners import website

PLAYER = "https://www.youtube.com/embed/abc"
PAGE = "https://school.example/news"
AD = "https://googleads.g.doubleclick.net/pagead/id"


def services(url, frames):
    rec = {
        "requests": [
            {
                "host": urlparse(url).hostname,
                "embedded": website.embedded(url, frames),
                "phase": "load",
                "page": PAGE,
                "done": True,
            }
        ]
    }
    return website.Collector("https://school.example/")._services(rec)[0]


@pytest.mark.parametrize(
    ("url", "frames"),
    [
        (AD, [PLAYER, PAGE]),
        ("https://static.doubleclick.net/instream/ad_status.js", ["https://www.youtube-nocookie.com/embed/abc", PAGE]),
        ("https://connect.facebook.net/en_GB/sdk.js", [PAGE]),
        ("https://connect.facebook.net/en_US/sdk.js?hash=0a1b2c&ua=modern", [PAGE]),
        ("https://connect.facebook.net/en_GB/bundle/sdk.js/", [PAGE]),
        ("https://connect.facebook.net/hi_IN/sdk/xfbml.customerchat.js", [PAGE]),
    ],
)
def test_a_video_or_a_plugin_is_a_question(url, frames):
    (one,) = services(url, frames)
    assert one["category"] == "unclassified"  # the check then asks a person
    assert one["name"] in ("Embedded YouTube video", "Facebook plugin")


@pytest.mark.parametrize(
    ("url", "frames"),
    [
        (AD, [PAGE]),  # an advertisement of the site
        (AD, ["https://ads.example/slot", PAGE]),
        (AD, ["https://youtube.com.example.net/embed/abc", PAGE]),  # only looks like YouTube
        ("https://connect.facebook.net/en_US/fbevents.js", [PAGE]),
        ("https://connect.facebook.net/signals/config/1234", [PAGE]),
        ("https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js", [PLAYER, PAGE]),
        ("https://static.hotjar.com/c/hotjar-1.js", [PAGE]),
    ],
)
def test_real_advertising_and_analytics_still_fail(url, frames):
    (one,) = services(url, frames)
    assert one["category"] in ("advertising", "analytics")
