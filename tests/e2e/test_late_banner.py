"""A cookie banner that appears after the page, inside a shadow root or a frame, in a real browser on a local made-up site.
Its text is not in the text of the page, and "by continuing you agree" in it must not give Passed (WEB-CON-009)."""

import pytest
from test_website_browser import local, rules  # noqa: F401  (the local fixture site)

from dpdp_guard.scanners.website import scan_website

pytestmark = pytest.mark.slow
SAYS = "We use cookies on this shop. By continuing to browse you agree."
CHOICE = "We use cookies on this shop. Nothing optional is set before you choose."
SHADOW = """<script>setTimeout(() => {{ const h = document.createElement('div'); document.body.append(h);
h.attachShadow({{mode: 'open'}}).innerHTML = `<div id="cookie-box" style="position:fixed;bottom:0;left:0;width:100%;height:90px">
<p>{}</p><button>Accept all</button><button>Reject all</button></div>`; }}, 700);</script>"""
FRAME = """<script>setTimeout(() => {{ const f = document.createElement('iframe'); f.srcdoc =
`<p>{}</p><button>Accept all</button><button>Reject all</button>`; f.style.cssText = 'position:fixed;bottom:0;width:100%;height:120px';
document.body.append(f); }}, 300);</script>"""
PAGE = """<!doctype html><html lang="en"><head><title>Shop</title><script src="http://www.google-analytics.com/analytics.js">
</script></head><body><h1>Shop</h1><p>Household goods for every home.</p>{}</body></html>"""


@pytest.mark.parametrize("kind", [SHADOW, FRAME], ids=["shadow", "frame"])
def test_the_words_of_a_late_banner_are_read_and_not_kept(local, tmp_path, kind):  # noqa: F811
    for n, (words, expected) in enumerate(((SAYS, "Needs Review"), (CHOICE, "Passed"))):
        folder = tmp_path / str(n)
        folder.mkdir()
        (folder / "index.html").write_text(PAGE.format(kind.format(words)), encoding="utf-8")
        res = scan_website(local(folder).url, lambda m: None, {})
        assert res["website"]["observations"]["banner"]["found"]
        assert rules(res)["WEB-CON-009"] == expected
        assert "by continuing to browse you agree" not in str(res).lower()
        assert "text" not in res["website"]["observations"]["banner"]
