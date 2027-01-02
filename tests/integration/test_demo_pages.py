"""The website of the demo company, before and after. Its results are in tests/fixtures/safety_net.json (they come from a real
scan); here stands what a visitor sees: the pages are there, every link works, and nothing leads to a real place."""

import re
from pathlib import Path

import pytest

import dpdp_guard

SITE = Path(dpdp_guard.__file__).parent / "demo_site"
PAGES = {"index", "courses", "course", "register", "contact", "privacy"}
MORE = {"before": set(), "after": {"privacy-settings"}}  # the page that the privacy notice names
TRACKERS = (
    "http://www.google-analytics.com/",
    "http://connect.facebook.net/",
)  # mapped to this computer in a demo scan
each_page = pytest.mark.parametrize("page", sorted(SITE.rglob("*.html")), ids=lambda p: p.relative_to(SITE).as_posix())


@pytest.mark.parametrize("version", ["before", "after"])
def test_the_pages_are_there(version):
    assert {p.stem for p in (SITE / version).glob("*.html")} == PAGES | MORE[version]


def test_the_notice_names_no_page_that_does_not_exist():
    notice = (SITE / "after" / "privacy.html").read_text("utf-8")
    named = re.findall(
        r"(?<![\w/<.])/([a-z][\w-]+)", re.sub(r"<head>.*?</head>|<[^>]+>|https?://\S+", "", notice, flags=re.S)
    )
    assert named == ["privacy-settings"]
    assert '<a href="privacy-settings.html">/privacy-settings</a>' in notice


def test_the_address_in_the_notice_opens_the_page(monkeypatch):
    from fastapi.testclient import TestClient

    from dpdp_guard import app

    monkeypatch.setenv("DPDP_DEMO_SITE", "1")
    got = TestClient(app.app).get("/demo-site/after/privacy-settings")
    assert got.status_code == 200 and "<h1>Privacy settings</h1>" in got.text
    assert TestClient(app.app).get("/demo-site/before/privacy-settings").status_code == 404


@each_page
def test_every_link_leads_to_a_page(page):
    text = page.read_text(encoding="utf-8")
    for link in re.findall(r'(?:href|src)="([^"]+)"', text):
        assert link.startswith(TRACKERS) or (page.parent / link).is_file(), link
    assert "<h1>" in text and 'name="viewport"' in text


@each_page
def test_every_address_is_made_up(page):
    text = page.read_text(encoding="utf-8")
    assert all(a.endswith("@academy.example") for a in re.findall(r"[\w.]+@[\w-]+\.\w+", text))
    assert not re.search(r"\b[6-9]\d{9}\b|\+91|lorem|coming soon|TODO", text, re.I)
    assert "made-up school" in text or page.parent.name == "hi"


def test_the_same_school_before_and_after():
    """Only what has to do with personal data differs. The courses are the same."""
    courses = lambda v: re.findall(r"<h3>.*?</article>", (SITE / v / "courses.html").read_text("utf-8"))  # noqa: E731
    assert len(courses("before")) == 6 and courses("before") == courses("after")
    assert (SITE / "before" / "site.css").read_bytes() == (SITE / "after" / "site.css").read_bytes()
